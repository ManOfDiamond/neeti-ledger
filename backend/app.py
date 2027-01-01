"""NeetiLedger Python backend HTTP server & REST API.

Serves:
  - Static editorial dashboard from /frontend
  - JSON REST API under /api/*
      GET    /api/health
      GET    /api/meta             (tabs, counts, categories, statuses, source registry)
      GET    /api/decisions        (filters: jurisdiction, category, status, origin, min_confidence, q, bookmarked, sort)
      GET    /api/decisions/<id>
      POST   /api/decisions/<id>/bookmark
      DELETE /api/decisions/<id>
      POST   /api/analyze          (live decision filter + multi-source summarizer + confidence calculator)
      POST   /api/decisions        (save analyzed/submitted decision to SQLite)
      POST   /api/sync             (pull live PIB & news RSS feeds)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import re
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.classifier import (
    classify_government_decision,
    detect_category,
    detect_decision_type,
    detect_jurisdiction,
    detect_status,
    extract_budget_or_figure,
    extract_ministry,
)
from backend.config import (
    ALL_STATES_AND_UTS,
    CATEGORIES,
    DECISION_STATUSES,
    DECISION_TYPES,
    DEFAULT_RETENTION_DAYS,
    DEFAULT_SYNC_INTERVAL_MIN,
    FRONTEND_DIR,
    RSS_FEEDS,
    SOURCE_REGISTRY,
    TIER_LABELS,
)
from backend.confidence import calculate_confidence_score
from backend.database import (
    count_decisions,
    delete_decision,
    get_decision_by_id,
    get_tabs_and_counts,
    init_db,
    prune_old_decisions,
    query_decisions,
    toggle_bookmark,
    upsert_decision,
)
from backend.ingestion import (
    get_scheduler_status,
    start_background_sync,
    stop_background_sync,
    sync_live_feeds,
)
from backend.seed_data import BASELINE_DECISIONS
from backend.summarizer import detect_beneficiaries, extract_key_points, summarize_texts


def bootstrap_database(force_seed: bool = False) -> None:
    """Initialize SQLite schema and populate baseline decisions on first run."""
    init_db()
    if force_seed or count_decisions() == 0:
        for item in BASELINE_DECISIONS:
            upsert_decision(item)


def _analyze_submission(payload: dict[str, Any]) -> dict[str, Any]:
    """Run decision filter, metadata extraction, summarization, and confidence scoring."""
    headline = str(payload.get("headline") or "").strip()
    sources = payload.get("sources") or []
    jurisdiction_in = str(payload.get("jurisdiction") or "AUTO").strip()
    effective_date = str(payload.get("effective_date") or "").strip()
    decision_date = str(payload.get("decision_date") or datetime.now(timezone.utc).date().isoformat()).strip()

    cleaned_sources: list[dict[str, Any]] = []
    texts: list[str] = []
    for s in sources:
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "").strip()
        domain = str(s.get("domain") or "").strip()
        excerpt = str(s.get("excerpt") or "").strip()
        title = str(s.get("title") or headline).strip()
        name = str(s.get("name") or "").strip()
        tier = s.get("tier")
        if not (url or domain or excerpt):
            continue
        cleaned_sources.append(
            {
                "url": url,
                "domain": domain or url,
                "name": name or None,
                "tier": int(tier) if tier in (1, 2, 3, 4, "1", "2", "3", "4") else None,
                "title": title,
                "excerpt": excerpt,
                "published_at": str(s.get("published_at") or decision_date),
            }
        )
        if excerpt:
            texts.append(excerpt)

    if not headline and cleaned_sources:
        headline = cleaned_sources[0]["title"]

    combined_text = " ".join(texts)
    verdict = classify_government_decision(headline, combined_text)
    jurisdiction = (
        jurisdiction_in
        if jurisdiction_in and jurisdiction_in.upper() != "AUTO"
        else detect_jurisdiction(headline, combined_text)
    )
    summary = summarize_texts(texts, headline=headline, max_sentences=3)
    key_points = extract_key_points(summary, texts, max_points=4)
    category = str(payload.get("category") or "").strip() or detect_category(headline, combined_text)
    decision_type = str(payload.get("decision_type") or "").strip() or detect_decision_type(headline, combined_text)
    status = (
        str(payload.get("status") or "").strip() or detect_status(headline, combined_text)
        if verdict["is_decision"]
        else "Filtered (Not a Decision)"
    )
    ministry = str(payload.get("ministry") or "").strip() or extract_ministry(headline, combined_text, jurisdiction)
    outlay = str(payload.get("outlay") or "").strip() or extract_budget_or_figure(f"{headline} {combined_text}")
    beneficiaries = str(payload.get("beneficiaries") or "").strip() or detect_beneficiaries(f"{headline} {combined_text}")
    eff = effective_date or "Per official notification"

    confidence = calculate_confidence_score(
        cleaned_sources,
        effective_date=eff if effective_date else "",
        ministry=ministry,
        summary=summary,
        decision_date=decision_date,
    )

    slug_hash = hashlib.sha1(f"{jurisdiction}:{headline.lower()}".encode("utf-8")).hexdigest()[:10]
    tags = [w for w in re.findall(r"[a-z]{4,}", headline.lower()) if w not in {"with", "from", "that", "this", "over", "under"}][:5]

    return {
        "decision_check": verdict,
        "preview": {
            "slug": f"user-{jurisdiction.lower().replace(' ', '-')}-{slug_hash}",
            "headline": headline,
            "jurisdiction": jurisdiction,
            "category": category,
            "decision_type": decision_type,
            "status": status,
            "ministry": ministry,
            "decision_date": decision_date,
            "effective_date": eff,
            "outlay": outlay,
            "beneficiaries": beneficiaries,
            "summary": summary,
            "key_points": key_points,
            "tags": tags,
            "origin": "submitted",
            "sources": confidence["sources"],
            "confidence_score": confidence["score"],
            "confidence_level": confidence["level"],
            "confidence_breakdown": confidence["breakdown"],
            "source_count": confidence["source_count"],
            "official_backed": confidence["official_backed"],
        },
    }


class NeetiHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static assets and JSON REST endpoints."""

    server_version = "NeetiLedger/1.0"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console logs concise and readable
        print(f"[{self.log_date_time_string()}] {self.address_string()} {format % args}")

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        if length > 2 * 1024 * 1024:
            raise ValueError("Payload too large (max 2 MB).")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        if clean == "":
            clean = "index.html"
        target = (FRONTEND_DIR / clean).resolve()
        if not str(target).startswith(str(FRONTEND_DIR.resolve())) or not target.is_file():
            target = FRONTEND_DIR / "index.html"
        if not target.is_file():
            self._send_json({"error": "Frontend asset not found"}, status=404)
            return
        mime, _ = mimetypes.guess_type(str(target))
        content = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}" + ("; charset=utf-8" if (mime or "").startswith("text/") or mime == "application/javascript" else ""))
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        def q(name: str, default: str = "") -> str:
            vals = qs.get(name)
            return vals[0] if vals else default

        try:
            if path == "/api/health":
                self._send_json({"status": "ok", "service": "NeetiLedger", "timestamp": datetime.now(timezone.utc).isoformat()})
                return

            if path == "/api/meta":
                tabs_info = get_tabs_and_counts()
                registry_list = [
                    {"domain": d, **meta, "tier_label": TIER_LABELS.get(int(meta["tier"]), "Other")}
                    for d, meta in SOURCE_REGISTRY.items()
                ]
                registry_list.sort(key=lambda x: (int(x["tier"]), -float(x["weight"])))
                self._send_json(
                    {
                        **tabs_info,
                        "categories": CATEGORIES,
                        "statuses": DECISION_STATUSES,
                        "decision_types": DECISION_TYPES,
                        "all_state_names": ALL_STATES_AND_UTS,
                        "tier_labels": TIER_LABELS,
                        "source_registry": registry_list,
                        "rss_feeds": RSS_FEEDS,
                        "auto_sync": get_scheduler_status(),
                    }
                )
                return

            if path == "/api/sync":
                # Vercel Cron sends GET /api/sync with Authorization: Bearer <CRON_SECRET> when configured.
                cron_secret = os.environ.get("CRON_SECRET", "").strip()
                if cron_secret:
                    auth_header = (self.headers.get("Authorization") or "").strip()
                    if auth_header != f"Bearer {cron_secret}":
                        self._send_json({"error": "Unauthorized cron request."}, status=401)
                        return
                jur = q("jurisdiction", "").strip() or None
                target = jur if jur and jur.upper() != "ALL" else None
                result = sync_live_feeds(jurisdiction=target)
                self._send_json(result, status=200)
                return

            if path == "/api/decisions":
                try:
                    min_conf = max(0, min(100, int(q("min_confidence", "0"))))
                except ValueError:
                    min_conf = 0
                result = query_decisions(
                    jurisdiction=q("jurisdiction", "ALL"),
                    category=q("category", ""),
                    status=q("status", ""),
                    origin=q("origin", ""),
                    min_confidence=min_conf,
                    search=q("q", ""),
                    bookmarked_only=q("bookmarked", "0") in ("1", "true"),
                    sort=q("sort", "latest"),
                )
                self._send_json(result)
                return

            m = re.fullmatch(r"/api/decisions/(\d+)", path)
            if m:
                item = get_decision_by_id(int(m.group(1)))
                if not item:
                    self._send_json({"error": "Decision not found"}, status=404)
                else:
                    self._send_json(item)
                return

            # Static frontend routes
            self._serve_static(path)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, status=500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            if path == "/api/sync":
                qs = parse_qs(parsed.query)
                jur = qs.get("jurisdiction", [None])[0]
                target = jur if jur and jur.upper() != "ALL" else None
                result = sync_live_feeds(jurisdiction=target)
                self._send_json(result, status=200)
                return

            if path == "/api/analyze":
                payload = self._read_json_body()
                if not payload.get("headline") and not payload.get("sources"):
                    self._send_json({"error": "Provide a headline and at least one source report."}, status=400)
                    return
                analysis = _analyze_submission(payload)
                self._send_json(analysis, status=200)
                return

            if path == "/api/decisions":
                payload = self._read_json_body()
                analysis = _analyze_submission(payload)
                preview = analysis["preview"]
                if not preview["headline"]:
                    self._send_json({"error": "Headline is required."}, status=400)
                    return
                if not preview["sources"]:
                    self._send_json({"error": "At least one source is required."}, status=400)
                    return
                allow_override = bool(payload.get("force_save"))
                if not analysis["decision_check"]["is_decision"] and not allow_override:
                    self._send_json(
                        {
                            "error": "Filtered as non-decision political content.",
                            "decision_check": analysis["decision_check"],
                        },
                        status=422,
                    )
                    return
                new_id = upsert_decision(preview)
                saved = get_decision_by_id(new_id)
                self._send_json({"saved": saved, "decision_check": analysis["decision_check"]}, status=201)
                return

            m = re.fullmatch(r"/api/decisions/(\d+)/bookmark", path)
            if m:
                state = toggle_bookmark(int(m.group(1)))
                if state is None:
                    self._send_json({"error": "Decision not found"}, status=404)
                else:
                    self._send_json({"id": int(m.group(1)), "is_bookmarked": state})
                return

            self._send_json({"error": "Endpoint not found"}, status=404)
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body."}, status=400)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, status=400)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, status=500)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        m = re.fullmatch(r"/api/decisions/(\d+)", parsed.path)
        if not m:
            self._send_json({"error": "Endpoint not found"}, status=404)
            return
        deleted = delete_decision(int(m.group(1)))
        if not deleted:
            self._send_json({"error": "Decision not found"}, status=404)
        else:
            self._send_json({"deleted": True, "id": int(m.group(1))})


def run_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    sync_on_start: bool = False,
    sync_interval_min: int = DEFAULT_SYNC_INTERVAL_MIN,
    retention_days: int = DEFAULT_RETENTION_DAYS,
) -> None:
    bootstrap_database()
    if retention_days > 0:
        pruned = prune_old_decisions(retention_days=retention_days)
        if pruned:
            print(f"Pruned {pruned} expired live decision(s) older than {retention_days} days.")
    if sync_on_start:
        print("Running initial live RSS sync...")
        res = sync_live_feeds(retention_days=retention_days)
        print(f"Sync status: {res['status']} — {res['message']}")

    if sync_interval_min > 0:
        start_background_sync(interval_minutes=sync_interval_min, retention_days=retention_days)
        print(f"Background auto-sync enabled: every {sync_interval_min} min (retention: {retention_days} days).")

    server = ThreadingHTTPServer((host, port), NeetiHandler)
    print(f"NeetiLedger server running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down NeetiLedger server...")
        stop_background_sync()
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="NeetiLedger Government Decisions Platform")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8080, help="Bind port (default: 8080)")
    parser.add_argument("--sync", action="store_true", help="Attempt live RSS feed sync on startup")
    parser.add_argument(
        "--sync-interval",
        type=int,
        default=DEFAULT_SYNC_INTERVAL_MIN,
        help=f"Background auto-sync interval in minutes; 0 disables (default: {DEFAULT_SYNC_INTERVAL_MIN})",
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=DEFAULT_RETENTION_DAYS,
        help=f"Prune unbookmarked live decisions older than N days; 0 disables (default: {DEFAULT_RETENTION_DAYS})",
    )
    parser.add_argument("--reseed", action="store_true", help="Refresh baseline decisions before starting")
    args = parser.parse_args()

    if args.reseed:
        bootstrap_database(force_seed=True)
    run_server(
        host=args.host,
        port=args.port,
        sync_on_start=args.sync,
        sync_interval_min=args.sync_interval,
        retention_days=args.retention_days,
    )


if __name__ == "__main__":
    main()

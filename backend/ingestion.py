"""Multi-source RSS ingestion, noise filtering, clustering & summarization pipeline.

Fetches live XML/RSS feeds from official government portals (PIB) and established
national newspapers, filters out partisan commentary/rhetoric, clusters articles
covering the same government decision across publishers, synthesizes a brief
citizen-friendly summary, computes the multi-source Confidence Score, and saves
the resulting verified records into SQLite.
"""

from __future__ import annotations

import hashlib
import html
import re
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import requests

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
    DEFAULT_RETENTION_DAYS,
    DEFAULT_SYNC_INTERVAL_MIN,
    RSS_FEEDS,
    build_state_feed,
)
from backend.confidence import STOP_WORDS, extract_domain
from backend.database import prune_old_decisions, record_sync_log, upsert_decision
from backend.summarizer import detect_beneficiaries, extract_key_points, summarize_texts

_SYNC_LOCK = threading.Lock()
_SCHEDULER_STATE: dict[str, Any] = {
    "enabled": False,
    "interval_minutes": DEFAULT_SYNC_INTERVAL_MIN,
    "retention_days": DEFAULT_RETENTION_DAYS,
    "next_sync_at": None,
    "last_sync_at": None,
}
_STOP_EVENT = threading.Event()


def get_scheduler_status() -> dict[str, Any]:
    return dict(_SCHEDULER_STATE)


def _clean_html(raw: str) -> str:
    text = html.unescape(raw or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _strip_publisher_suffix(title: str, pub_name: str = "") -> str:
    cleaned = title.strip()
    if pub_name:
        for sep in (" - ", " | ", " – "):
            suffix = f"{sep}{pub_name.strip()}"
            if cleaned.endswith(suffix):
                cleaned = cleaned[: -len(suffix)].strip()
    # Strip trailing " | Outlet" or " - Outlet" boilerplate tails
    m = re.match(r"^(.*)\s+(?:-|\|)\s+([A-Za-z0-9&.,' ]{2,40})$", cleaned)
    if m and len(m.group(1)) >= 25:
        return m.group(1).strip()
    return cleaned


def _normalize_pubdate(raw: str) -> str:
    """Return full UTC ISO-8601 timestamp when available, or YYYY-MM-DD fallback."""
    if not raw:
        return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except (ValueError, TypeError):
        raw_clean = raw.strip()
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})", raw_clean):
            try:
                dt = datetime.fromisoformat(raw_clean.replace("Z", "+00:00"))
                return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
            except ValueError:
                pass
        m = re.search(r"\d{4}-\d{2}-\d{2}", raw_clean)
        return m.group(0) if m else datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _is_non_english(text: str) -> bool:
    """Skip non-English titles when English feeds occasionally mix scripts."""
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return False
    ascii_letters = sum(1 for c in letters if ord(c) < 128)
    return (ascii_letters / len(letters)) < 0.65


def _parse_rss_xml(xml_bytes: bytes, feed: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    root = ET.fromstring(xml_bytes)
    is_multi = bool(feed.get("multi_source"))

    # Standard RSS 2.0 <item>
    for el in root.findall(".//item"):
        raw_title = _clean_html(el.findtext("title") or "")
        desc = _clean_html(el.findtext("description") or "")
        link = (el.findtext("link") or "").strip()
        pub = _normalize_pubdate(el.findtext("pubDate") or "")

        src_el = el.find("source")
        src_name = feed["name"]
        src_domain = feed["domain"]
        if src_el is not None:
            el_name = (src_el.text or "").strip()
            el_url = (src_el.attrib.get("url") or "").strip()
            if el_name:
                src_name = el_name
            if el_url:
                src_domain = extract_domain(el_url)
            title = _strip_publisher_suffix(raw_title, el_name)
        elif is_multi:
            title = _strip_publisher_suffix(raw_title)
        else:
            title = raw_title

        if not title or _is_non_english(title):
            continue

        # Clean Google News boilerplate descriptions that just echo the title + publisher
        if is_multi and desc:
            if src_name and src_name.lower() in desc.lower():
                desc = re.sub(re.escape(src_name), "", desc, flags=re.IGNORECASE).strip()
            # If remaining desc adds almost nothing beyond title, blank it so summarizer composes cleanly
            if len(desc) < len(title) + 25:
                desc = ""

        items.append(
            {
                "title": title,
                "excerpt": desc[:600],
                "url": link,
                "domain": src_domain,
                "name": src_name,
                "published_at": pub,
                "default_jurisdiction": feed["default_jurisdiction"],
            }
        )

    # Atom fallback <entry>
    if not items:
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for el in root.findall(".//atom:entry", ns):
            title = _clean_html(el.findtext("atom:title", namespaces=ns) or "")
            desc = _clean_html(
                el.findtext("atom:summary", namespaces=ns)
                or el.findtext("atom:content", namespaces=ns)
                or ""
            )
            link_el = el.find("atom:link", ns)
            link = (link_el.attrib.get("href") if link_el is not None else "") or ""
            pub = _normalize_pubdate(el.findtext("atom:updated", namespaces=ns) or "")
            if title:
                items.append(
                    {
                        "title": title,
                        "excerpt": desc[:600],
                        "url": link,
                        "domain": feed["domain"],
                        "name": feed["name"],
                        "published_at": pub,
                        "default_jurisdiction": feed["default_jurisdiction"],
                    }
                )
    return items


CLUSTER_STOP_WORDS = STOP_WORDS | {
    "cabinet", "approves", "approved", "clears", "cleared", "govt", "government",
    "assembly", "passes", "passed", "launches", "launched", "notifies", "notified",
    "scheme", "policy", "bill", "project", "projects", "crore", "lakh", "gives", "nod",
    "minister", "chief", "state", "union", "centre", "center", "news", "latest",
}


def _title_tokens(text: str, for_cluster: bool = False) -> set[str]:
    words = re.findall(r"[a-z0-9]{3,}", text.lower())
    sw = CLUSTER_STOP_WORDS if for_cluster else STOP_WORDS
    return {w for w in words if w not in sw}


def cluster_articles(articles: list[dict[str, Any]], similarity_threshold: float = 0.36) -> list[list[dict[str, Any]]]:
    """Group articles reporting the same government decision within the same jurisdiction.

    Matches against each cluster's anchor tokens (instead of union-chaining) to prevent
    large cross-feed syncs from snowballing unrelated stories together.
    """
    clusters: list[tuple[str, set[str], list[dict[str, Any]]]] = []
    for art in articles:
        toks = _title_tokens(art["title"], for_cluster=True)
        if not toks:
            continue
        jur = detect_jurisdiction(
            art["title"],
            art.get("excerpt", ""),
            default=art.get("default_jurisdiction", "CENTER"),
        )
        best_idx = -1
        best_sim = 0.0
        for idx, (cjur, anchor_toks, _) in enumerate(clusters):
            if cjur != jur:
                continue
            union = len(toks | anchor_toks)
            sim = len(toks & anchor_toks) / union if union else 0.0
            if sim > best_sim:
                best_sim = sim
                best_idx = idx
        if best_idx >= 0 and best_sim >= similarity_threshold:
            clusters[best_idx][2].append(art)
        else:
            clusters.append((jur, toks, [art]))
    return [arts for _, _, arts in clusters]


def build_decision_from_cluster(cluster: list[dict[str, Any]], origin: str = "live") -> dict[str, Any]:
    """Synthesize a single structured decision record from 1+ clustered source reports."""
    # Prefer official or longest informative headline as canonical title
    cluster_sorted = sorted(
        cluster,
        key=lambda a: (0 if a["domain"].endswith(".gov.in") else 1, -len(a["title"])),
    )
    primary = cluster_sorted[0]
    headline = primary["title"].strip()
    all_excerpts = [a["excerpt"] for a in cluster_sorted if a.get("excerpt")]
    combined_body = " ".join(all_excerpts)

    jurisdiction = detect_jurisdiction(
        headline, combined_body, default=primary.get("default_jurisdiction", "CENTER")
    )
    category = detect_category(headline, combined_body)
    decision_type = detect_decision_type(headline, combined_body)
    status = detect_status(headline, combined_body)
    ministry = extract_ministry(headline, combined_body, jurisdiction=jurisdiction)
    outlay = extract_budget_or_figure(f"{headline} {combined_body}")
    beneficiaries = detect_beneficiaries(f"{headline} {combined_body}")

    # Deduplicate source headlines for concise summary when excerpts are sparse
    distinct_titles = []
    seen_t = set()
    for a in cluster_sorted:
        norm = a["title"].lower().strip()
        if norm not in seen_t:
            seen_t.add(norm)
            distinct_titles.append(a["title"].strip())

    if combined_body and len(combined_body) >= 90:
        summary = summarize_texts(all_excerpts, headline=headline, max_sentences=3)
        key_points = extract_key_points(summary, all_excerpts, max_points=4)
    else:
        src_names = list(dict.fromkeys(a.get("name") or a["domain"] for a in cluster_sorted))
        jur_phrase = "the Union Government" if jurisdiction == "CENTER" else f"the {jurisdiction} Government"
        src_phrase = ", ".join(src_names[:3])
        if len(src_names) > 3:
            src_phrase += f" and {len(src_names) - 3} more"
        summary = (
            f"Reported by {src_phrase}: {headline}. "
            f"This {decision_type.lower()} under {category} is classified as '{status}' "
            f"from {jur_phrase}, impacting {beneficiaries}."
        )
        key_points = [
            f"Status: {status} ({decision_type}) issued by {ministry}.",
            f"Scope / Figure: {outlay}.",
            f"Primary beneficiaries: {beneficiaries}.",
        ]
        if len(distinct_titles) > 1:
            key_points.append(f"Corroborated headline: {distinct_titles[1]}.")

    # Stable deterministic slug for idempotent re-syncs
    norm_key = " ".join(sorted(_title_tokens(headline))[:10]) or headline.lower()
    digest = hashlib.sha1(f"{jurisdiction}:{norm_key}".encode("utf-8")).hexdigest()[:12]
    slug = f"{origin}-{jurisdiction.lower().replace(' ', '-')}-{digest}"

    tags = sorted(list(_title_tokens(headline)))[:5]
    raw_timestamps = [a.get("published_at", "") for a in cluster_sorted if a.get("published_at")]
    # Earliest reporting source timestamp across the cluster
    first_reported_at = (
        min(raw_timestamps)
        if raw_timestamps
        else datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    )
    decision_date = first_reported_at[:10]

    return {
        "slug": slug,
        "headline": headline,
        "jurisdiction": jurisdiction,
        "category": category,
        "decision_type": decision_type,
        "status": status,
        "ministry": ministry,
        "decision_date": decision_date,
        "first_reported_at": first_reported_at,
        "effective_date": "Per official notification",
        "outlay": outlay,
        "beneficiaries": beneficiaries,
        "summary": summary,
        "key_points": key_points,
        "tags": tags,
        "origin": origin,
        "sources": [
            {
                "domain": a["domain"],
                "name": a.get("name"),
                "url": a.get("url", ""),
                "title": a["title"],
                "excerpt": a.get("excerpt", ""),
                "published_at": a.get("published_at", decision_date),
            }
            for a in cluster_sorted
        ],
    }


def sync_live_feeds(
    timeout: int = 12,
    max_per_feed: int = 100,
    retention_days: int | None = None,
    jurisdiction: str | None = None,
    db_path=None,
) -> dict[str, Any]:
    """Fetch configured RSS feeds in parallel, filter decisions, cluster, score, persist, and prune."""
    if not _SYNC_LOCK.acquire(blocking=False):
        return {
            "status": "busy",
            "fetched_items": 0,
            "accepted_decisions": 0,
            "filtered_noise": 0,
            "feeds_ok": 0,
            "feeds_failed": 0,
            "pruned_count": 0,
            "message": "A live sync is already in progress. Please wait a few seconds.",
        }
    try:
        return _sync_live_feeds_locked(
            timeout=timeout,
            max_per_feed=max_per_feed,
            retention_days=DEFAULT_RETENTION_DAYS if retention_days is None else retention_days,
            jurisdiction=jurisdiction,
            db_path=db_path,
        )
    finally:
        _SYNC_LOCK.release()


def _fetch_one_feed(feed: dict[str, str], headers: dict[str, str], timeout: int, max_per_feed: int) -> tuple[list[dict[str, Any]], str | None]:
    last_exc: Exception | None = None
    for attempt in range(2):
        try:
            resp = requests.get(feed["url"], headers=headers, timeout=timeout)
            if resp.status_code in (429, 502, 503, 504) and attempt == 0:
                time.sleep(0.8)
                continue
            resp.raise_for_status()
            return _parse_rss_xml(resp.content, feed)[:max_per_feed], None
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == 0:
                time.sleep(0.5)
    return [], f"{feed['name']}: {type(last_exc).__name__}"


def _sync_live_feeds_locked(
    *,
    timeout: int,
    max_per_feed: int,
    retention_days: int,
    jurisdiction: str | None = None,
    db_path=None,
) -> dict[str, Any]:
    started_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    raw_articles: list[dict[str, Any]] = []
    feeds_ok = 0
    feeds_failed = 0
    feed_errors: list[str] = []

    if jurisdiction and jurisdiction.upper() == "CENTER":
        feeds_to_poll = [
            f
            for f in RSS_FEEDS
            if f["default_jurisdiction"] == "CENTER"
            or f["name"] in ("The Hindu - National", "The Economic Times - Economy Policy", "Mint - Politics & Policy")
        ]
        target_label = "Center"
    elif jurisdiction and jurisdiction in ALL_STATES_AND_UTS:
        feeds_to_poll = [build_state_feed(jurisdiction, days=max(90, retention_days or 90))]
        target_label = jurisdiction
    else:
        feeds_to_poll = RSS_FEEDS
        target_label = None

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }

    with ThreadPoolExecutor(max_workers=min(6, max(1, len(feeds_to_poll)))) as pool:
        futures = [pool.submit(_fetch_one_feed, feed, headers, timeout, max_per_feed) for feed in feeds_to_poll]
        for fut in as_completed(futures):
            parsed, err = fut.result()
            if err:
                feeds_failed += 1
                feed_errors.append(err)
            else:
                raw_articles.extend(parsed)
                feeds_ok += 1

    accepted_articles: list[dict[str, Any]] = []
    filtered_noise = 0
    for art in raw_articles:
        verdict = classify_government_decision(art["title"], art.get("excerpt", ""))
        if verdict["is_decision"]:
            accepted_articles.append(art)
        else:
            filtered_noise += 1

    clusters = cluster_articles(accepted_articles)
    saved_count = 0
    for cluster in clusters:
        record = build_decision_from_cluster(cluster, origin="live")
        upsert_decision(record, db_path=db_path)
        saved_count += 1

    pruned_count = prune_old_decisions(retention_days=retention_days, db_path=db_path)
    finished_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    _SCHEDULER_STATE["last_sync_at"] = finished_at

    prune_note = (
        f" Pruned {pruned_count} unbookmarked live item(s) older than {retention_days} days."
        if pruned_count > 0
        else ""
    )

    if feeds_ok == 0:
        status = "offline"
        message = (
            "Could not reach live RSS feeds (no outbound internet or feed blocked). "
            f"Showing existing verified records.{prune_note}"
        )
    elif target_label:
        status = "ok"
        message = (
            f"Synced {target_label}: {saved_count} government decision(s) verified, "
            f"{filtered_noise} noise item(s) filtered out.{prune_note}"
        )
    elif feeds_failed > 0:
        status = "partial"
        message = (
            f"Synced {feeds_ok}/{len(feeds_to_poll)} feeds: {saved_count} government decision(s) "
            f"stored, {filtered_noise} non-decision item(s) filtered out.{prune_note}"
        )
    else:
        status = "ok"
        message = (
            f"Synced all {feeds_ok} feeds: {saved_count} government decision(s) "
            f"clustered & verified, {filtered_noise} noise item(s) filtered out.{prune_note}"
        )

    result = {
        "started_at": started_at,
        "finished_at": finished_at,
        "status": status,
        "fetched_items": len(raw_articles),
        "accepted_decisions": saved_count,
        "filtered_noise": filtered_noise,
        "feeds_ok": feeds_ok,
        "feeds_failed": feeds_failed,
        "pruned_count": pruned_count,
        "retention_days": retention_days,
        "feed_errors": feed_errors,
        "message": message,
    }
    record_sync_log(result, db_path=db_path)
    return result


def start_background_sync(
    interval_minutes: int = DEFAULT_SYNC_INTERVAL_MIN,
    retention_days: int = DEFAULT_RETENTION_DAYS,
    db_path=None,
) -> threading.Thread | None:
    """Start a daemon thread that periodically syncs live feeds and prunes expired rows."""
    _SCHEDULER_STATE["interval_minutes"] = interval_minutes
    _SCHEDULER_STATE["retention_days"] = retention_days
    if interval_minutes <= 0:
        _SCHEDULER_STATE["enabled"] = False
        _SCHEDULER_STATE["next_sync_at"] = None
        return None

    _STOP_EVENT.clear()
    _SCHEDULER_STATE["enabled"] = True

    def _loop() -> None:
        interval_sec = max(60, interval_minutes * 60)
        while not _STOP_EVENT.is_set():
            next_dt = datetime.now(timezone.utc) + timedelta(seconds=interval_sec)
            _SCHEDULER_STATE["next_sync_at"] = next_dt.replace(microsecond=0).isoformat()
            if _STOP_EVENT.wait(interval_sec):
                break
            res = sync_live_feeds(retention_days=retention_days, db_path=db_path)
            print(f"[auto-sync] {res['status']}: {res['message']}")

    t = threading.Thread(target=_loop, name="neeti-auto-sync", daemon=True)
    t.start()
    return t


def stop_background_sync() -> None:
    _STOP_EVENT.set()
    _SCHEDULER_STATE["enabled"] = False
    _SCHEDULER_STATE["next_sync_at"] = None

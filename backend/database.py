"""SQLite persistence layer for NeetiLedger."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from backend.config import ALL_STATES_AND_UTS, DB_PATH, PRIMARY_TABS
from backend.confidence import calculate_confidence_score


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    headline TEXT NOT NULL,
    jurisdiction TEXT NOT NULL,
    category TEXT NOT NULL,
    decision_type TEXT NOT NULL,
    status TEXT NOT NULL,
    ministry TEXT NOT NULL,
    decision_date TEXT NOT NULL,
    first_reported_at TEXT,
    effective_date TEXT,
    outlay TEXT,
    beneficiaries TEXT,
    summary TEXT NOT NULL,
    key_points_json TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    confidence_score INTEGER NOT NULL,
    confidence_level TEXT NOT NULL,
    confidence_breakdown_json TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0,
    official_backed INTEGER NOT NULL DEFAULT 0,
    origin TEXT NOT NULL DEFAULT 'baseline',
    is_bookmarked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    domain TEXT NOT NULL,
    url TEXT,
    tier INTEGER NOT NULL,
    tier_label TEXT NOT NULL,
    weight REAL NOT NULL,
    official INTEGER NOT NULL DEFAULT 0,
    agreement TEXT NOT NULL,
    title TEXT,
    excerpt TEXT,
    published_at TEXT,
    FOREIGN KEY (decision_id) REFERENCES decisions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS sync_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    status TEXT NOT NULL,
    fetched_items INTEGER NOT NULL DEFAULT 0,
    accepted_decisions INTEGER NOT NULL DEFAULT 0,
    filtered_noise INTEGER NOT NULL DEFAULT 0,
    feeds_ok INTEGER NOT NULL DEFAULT 0,
    feeds_failed INTEGER NOT NULL DEFAULT 0,
    message TEXT
);

CREATE INDEX IF NOT EXISTS idx_decisions_jurisdiction ON decisions(jurisdiction);
CREATE INDEX IF NOT EXISTS idx_decisions_category ON decisions(category);
CREATE INDEX IF NOT EXISTS idx_decisions_confidence ON decisions(confidence_score DESC);
CREATE INDEX IF NOT EXISTS idx_decisions_date ON decisions(decision_date DESC);
CREATE INDEX IF NOT EXISTS idx_sources_decision ON decision_sources(decision_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@contextmanager
def get_conn(db_path=None) -> Iterator[sqlite3.Connection]:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path=None) -> None:
    with get_conn(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        # Lightweight forward migrations for existing DBs
        log_cols = {r["name"] for r in conn.execute("PRAGMA table_info(sync_logs)").fetchall()}
        if "pruned_count" not in log_cols:
            conn.execute("ALTER TABLE sync_logs ADD COLUMN pruned_count INTEGER NOT NULL DEFAULT 0")
        dec_cols = {r["name"] for r in conn.execute("PRAGMA table_info(decisions)").fetchall()}
        if "first_reported_at" not in dec_cols:
            conn.execute("ALTER TABLE decisions ADD COLUMN first_reported_at TEXT")


def _row_to_decision(row: sqlite3.Row, sources: list[sqlite3.Row]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "slug": row["slug"],
        "headline": row["headline"],
        "jurisdiction": row["jurisdiction"],
        "category": row["category"],
        "decision_type": row["decision_type"],
        "status": row["status"],
        "ministry": row["ministry"],
        "decision_date": row["decision_date"],
        "first_reported_at": row["first_reported_at"] or row["decision_date"],
        "effective_date": row["effective_date"] or "TBD",
        "outlay": row["outlay"] or "Policy / Regulatory",
        "beneficiaries": row["beneficiaries"] or "General Public",
        "summary": row["summary"],
        "key_points": json.loads(row["key_points_json"]),
        "tags": json.loads(row["tags_json"]),
        "confidence_score": row["confidence_score"],
        "confidence_level": row["confidence_level"],
        "confidence_breakdown": json.loads(row["confidence_breakdown_json"]),
        "source_count": row["source_count"],
        "official_backed": bool(row["official_backed"]),
        "origin": row["origin"],
        "is_bookmarked": bool(row["is_bookmarked"]),
        "updated_at": row["updated_at"],
        "sources": [
            {
                "id": s["id"],
                "name": s["name"],
                "domain": s["domain"],
                "url": s["url"],
                "tier": s["tier"],
                "tier_label": s["tier_label"],
                "weight": s["weight"],
                "official": bool(s["official"]),
                "agreement": s["agreement"],
                "title": s["title"],
                "excerpt": s["excerpt"],
                "published_at": s["published_at"],
            }
            for s in sources
        ],
    }


def upsert_decision(item: dict[str, Any], db_path=None) -> int:
    """Compute confidence score and insert or update a decision record with its sources."""
    conf = calculate_confidence_score(
        item.get("sources", []),
        effective_date=item.get("effective_date", ""),
        ministry=item.get("ministry", ""),
        summary=item.get("summary", ""),
        decision_date=item.get("decision_date", ""),
    )
    now = _now_iso()

    with get_conn(db_path) as conn:
        existing = conn.execute("SELECT id, is_bookmarked FROM decisions WHERE slug = ?", (item["slug"],)).fetchone()
        if existing:
            decision_id = existing["id"]
            conn.execute(
                """
                UPDATE decisions SET
                    headline = ?, jurisdiction = ?, category = ?, decision_type = ?,
                    status = ?, ministry = ?, decision_date = ?, first_reported_at = ?, effective_date = ?,
                    outlay = ?, beneficiaries = ?, summary = ?, key_points_json = ?,
                    tags_json = ?, confidence_score = ?, confidence_level = ?,
                    confidence_breakdown_json = ?, source_count = ?, official_backed = ?,
                    origin = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    item["headline"],
                    item["jurisdiction"],
                    item["category"],
                    item["decision_type"],
                    item["status"],
                    item["ministry"],
                    item["decision_date"],
                    item.get("first_reported_at") or item["decision_date"],
                    item.get("effective_date", "TBD"),
                    item.get("outlay", "Policy / Regulatory"),
                    item.get("beneficiaries", "General Public"),
                    item["summary"],
                    json.dumps(item.get("key_points", [])),
                    json.dumps(item.get("tags", [])),
                    conf["score"],
                    conf["level"],
                    json.dumps(conf["breakdown"]),
                    conf["source_count"],
                    1 if conf["official_backed"] else 0,
                    item.get("origin", "baseline"),
                    now,
                    decision_id,
                ),
            )
            conn.execute("DELETE FROM decision_sources WHERE decision_id = ?", (decision_id,))
        else:
            cur = conn.execute(
                """
                INSERT INTO decisions (
                    slug, headline, jurisdiction, category, decision_type, status,
                    ministry, decision_date, first_reported_at, effective_date, outlay, beneficiaries,
                    summary, key_points_json, tags_json, confidence_score,
                    confidence_level, confidence_breakdown_json, source_count,
                    official_backed, origin, is_bookmarked, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    item["slug"],
                    item["headline"],
                    item["jurisdiction"],
                    item["category"],
                    item["decision_type"],
                    item["status"],
                    item["ministry"],
                    item["decision_date"],
                    item.get("first_reported_at") or item["decision_date"],
                    item.get("effective_date", "TBD"),
                    item.get("outlay", "Policy / Regulatory"),
                    item.get("beneficiaries", "General Public"),
                    item["summary"],
                    json.dumps(item.get("key_points", [])),
                    json.dumps(item.get("tags", [])),
                    conf["score"],
                    conf["level"],
                    json.dumps(conf["breakdown"]),
                    conf["source_count"],
                    1 if conf["official_backed"] else 0,
                    item.get("origin", "baseline"),
                    now,
                    now,
                ),
            )
            decision_id = int(cur.lastrowid)

        for src in conf["sources"]:
            conn.execute(
                """
                INSERT INTO decision_sources (
                    decision_id, name, domain, url, tier, tier_label,
                    weight, official, agreement, title, excerpt, published_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id,
                    src["name"],
                    src["domain"],
                    src.get("url", ""),
                    src["tier"],
                    src["tier_label"],
                    src["weight"],
                    1 if src["official"] else 0,
                    src.get("agreement", "Corroborates"),
                    src.get("title", ""),
                    src.get("excerpt", ""),
                    src.get("published_at", item["decision_date"]),
                ),
            )
    return decision_id


def count_decisions(db_path=None) -> int:
    with get_conn(db_path) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0])


def query_decisions(
    *,
    jurisdiction: str = "ALL",
    category: str = "",
    status: str = "",
    origin: str = "",
    min_confidence: int = 0,
    search: str = "",
    bookmarked_only: bool = False,
    sort: str = "latest",
    limit: int = 2500,
    db_path=None,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []

    if jurisdiction and jurisdiction.upper() != "ALL":
        if jurisdiction.upper() == "STATES":
            clauses.append("jurisdiction != 'CENTER'")
        else:
            clauses.append("jurisdiction = ?")
            params.append(jurisdiction.upper() if jurisdiction.upper() == "CENTER" else jurisdiction)

    if category and category != "ALL":
        clauses.append("category = ?")
        params.append(category)

    if status and status != "ALL":
        clauses.append("status = ?")
        params.append(status)

    if origin and origin != "ALL":
        clauses.append("origin = ?")
        params.append(origin)

    if min_confidence > 0:
        clauses.append("confidence_score >= ?")
        params.append(min_confidence)

    if bookmarked_only:
        clauses.append("is_bookmarked = 1")

    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append(
            "(headline LIKE ? OR summary LIKE ? OR ministry LIKE ? OR beneficiaries LIKE ? OR tags_json LIKE ? OR jurisdiction LIKE ?)"
        )
        params.extend([like, like, like, like, like, like])

    where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    order_map = {
        "latest": "COALESCE(NULLIF(first_reported_at, ''), decision_date) DESC, confidence_score DESC",
        "confidence_desc": "confidence_score DESC, COALESCE(NULLIF(first_reported_at, ''), decision_date) DESC",
        "confidence_asc": "confidence_score ASC, COALESCE(NULLIF(first_reported_at, ''), decision_date) DESC",
        "sources_desc": "source_count DESC, confidence_score DESC, COALESCE(NULLIF(first_reported_at, ''), decision_date) DESC",
    }
    order_sql = order_map.get(sort, order_map["latest"])

    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM decisions {where_sql} ORDER BY {order_sql} LIMIT ?",
            [*params, limit],
        ).fetchall()

        ids = [r["id"] for r in rows]
        sources_by_decision: dict[int, list[sqlite3.Row]] = {i: [] for i in ids}
        if ids:
            placeholders = ",".join("?" for _ in ids)
            srows = conn.execute(
                f"SELECT * FROM decision_sources WHERE decision_id IN ({placeholders}) ORDER BY tier ASC, weight DESC",
                ids,
            ).fetchall()
            for sr in srows:
                sources_by_decision[sr["decision_id"]].append(sr)

        items = [_row_to_decision(r, sources_by_decision[r["id"]]) for r in rows]

        # Filtered summary metrics
        total_filtered = len(items)
        avg_conf = round(sum(x["confidence_score"] for x in items) / total_filtered) if total_filtered else 0
        official_pct = round(100 * sum(1 for x in items if x["official_backed"]) / total_filtered) if total_filtered else 0
        high_conf_count = sum(1 for x in items if x["confidence_score"] >= 80)
        total_sources_checked = sum(x["source_count"] for x in items)
        live_count = sum(1 for x in items if x["origin"] == "live")

    return {
        "items": items,
        "metrics": {
            "total": total_filtered,
            "avg_confidence": avg_conf,
            "official_backed_pct": official_pct,
            "high_confidence_count": high_conf_count,
            "total_sources_checked": total_sources_checked,
            "live_count": live_count,
        },
    }


def get_decision_by_id(decision_id: int, db_path=None) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        if not row:
            return None
        srows = conn.execute(
            "SELECT * FROM decision_sources WHERE decision_id = ? ORDER BY tier ASC, weight DESC",
            (decision_id,),
        ).fetchall()
        return _row_to_decision(row, srows)


def toggle_bookmark(decision_id: int, db_path=None) -> bool | None:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT is_bookmarked FROM decisions WHERE id = ?", (decision_id,)).fetchone()
        if not row:
            return None
        new_val = 0 if row["is_bookmarked"] else 1
        conn.execute("UPDATE decisions SET is_bookmarked = ? WHERE id = ?", (new_val, decision_id))
        return bool(new_val)


def delete_decision(decision_id: int, db_path=None) -> bool:
    with get_conn(db_path) as conn:
        cur = conn.execute("DELETE FROM decisions WHERE id = ?", (decision_id,))
        return cur.rowcount > 0


def prune_old_decisions(retention_days: int = 90, db_path=None) -> int:
    """Remove unbookmarked live decisions older than retention_days.

    Preserves bookmarked entries, user-submitted decisions, and curated baseline records.
    Also keeps only the most recent 200 sync_logs entries to bound log growth.
    """
    if retention_days <= 0:
        return 0
    cutoff = (datetime.now(timezone.utc).date() - timedelta(days=retention_days)).isoformat()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            DELETE FROM decisions
            WHERE origin = 'live'
              AND is_bookmarked = 0
              AND decision_date < ?
            """,
            (cutoff,),
        )
        pruned = int(cur.rowcount or 0)
        conn.execute(
            """
            DELETE FROM sync_logs
            WHERE id NOT IN (SELECT id FROM sync_logs ORDER BY id DESC LIMIT 200)
            """
        )
        return pruned


def get_tabs_and_counts(db_path=None) -> dict[str, Any]:
    with get_conn(db_path) as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0])
        rows = conn.execute(
            "SELECT jurisdiction, COUNT(*) AS cnt FROM decisions GROUP BY jurisdiction"
        ).fetchall()
        counts = {r["jurisdiction"]: int(r["cnt"]) for r in rows}
        last_sync = conn.execute(
            "SELECT * FROM sync_logs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        live_total = int(conn.execute("SELECT COUNT(*) FROM decisions WHERE origin = 'live'").fetchone()[0])
        bookmark_total = int(conn.execute("SELECT COUNT(*) FROM decisions WHERE is_bookmarked = 1").fetchone()[0])

    primary_tabs = []
    for tab in PRIMARY_TABS:
        tid = tab["id"]
        cnt = total if tid == "ALL" else counts.get(tid, 0)
        primary_tabs.append({**tab, "count": cnt})

    all_states = [
        {"id": s, "label": s, "count": counts.get(s, 0)}
        for s in ALL_STATES_AND_UTS
    ]

    return {
        "primary_tabs": primary_tabs,
        "all_states": all_states,
        "active_jurisdictions": len(counts),
        "total_decisions": total,
        "live_total": live_total,
        "bookmark_total": bookmark_total,
        "last_sync": dict(last_sync) if last_sync else None,
    }


def record_sync_log(entry: dict[str, Any], db_path=None) -> None:
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO sync_logs (
                started_at, finished_at, status, fetched_items, accepted_decisions,
                filtered_noise, feeds_ok, feeds_failed, pruned_count, message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry["started_at"],
                entry["finished_at"],
                entry["status"],
                entry["fetched_items"],
                entry["accepted_decisions"],
                entry["filtered_noise"],
                entry["feeds_ok"],
                entry["feeds_failed"],
                entry.get("pruned_count", 0),
                entry.get("message", ""),
            ),
        )

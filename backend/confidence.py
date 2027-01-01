"""Transparent multi-source Confidence Score Engine.

Score (0–100) is decomposed into four citizen-auditable components:
  1. Official Verification    (0–40 pts): Primary gazette/PIB/ministry/state IPR source
  2. Source Corroboration     (0–30 pts): Independent multi-domain, multi-tier coverage
  3. Cross-Source Consistency (0–20 pts): Token & numeric agreement across reports
  4. Metadata Completeness    (0–10 pts): Effective date, ministry, summary, recency
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from backend.config import SOURCE_REGISTRY, TIER_LABELS

STOP_WORDS = {
    "the", "and", "for", "with", "that", "this", "from", "have", "has", "was",
    "were", "will", "would", "could", "should", "into", "over", "under", "more",
    "than", "also", "been", "being", "about", "after", "before", "their", "they",
    "its", "it's", "are", "is", "in", "on", "at", "of", "to", "a", "an", "by",
    "as", "or", "be", "new", "govt", "government", "india", "indian", "state",
    "said", "today", "says", "which", "who", "while", "during", "among",
}


def extract_domain(url_or_domain: str) -> str:
    """Normalize a URL or bare domain string to its canonical registry key."""
    if not url_or_domain:
        return ""
    raw = url_or_domain.strip().lower()
    if "://" in raw:
        host = urlparse(raw).netloc
    else:
        host = raw.split("/")[0]
    host = host.removeprefix("www.")
    # Match exact or parent domain in registry
    if host in SOURCE_REGISTRY:
        return host
    for known in SOURCE_REGISTRY:
        if host.endswith("." + known):
            return known
    return host


def lookup_source_meta(source: dict[str, Any]) -> dict[str, Any]:
    """Resolve tier, weight, display name, and official flag for a source item."""
    domain = extract_domain(str(source.get("domain") or source.get("url") or ""))
    reg = SOURCE_REGISTRY.get(domain)
    if reg:
        return {
            "domain": domain,
            "name": source.get("name") or reg["name"],
            "tier": int(source.get("tier") or reg["tier"]),
            "weight": float(reg["weight"]),
            "official": bool(reg["official"]),
        }
    # Automatically recognize any official Indian government portal (*.gov.in / *.nic.in)
    if domain.endswith(".gov.in") or domain.endswith(".nic.in"):
        return {
            "domain": domain,
            "name": source.get("name") or f"Official Portal ({domain})",
            "tier": 1,
            "weight": 0.94,
            "official": True,
        }
    tier = int(source.get("tier") or 4)
    fallback_weights = {1: 0.95, 2: 0.80, 3: 0.65, 4: 0.42}
    return {
        "domain": domain or "unknown",
        "name": source.get("name") or domain or "External Source",
        "tier": tier,
        "weight": fallback_weights.get(tier, 0.42),
        "official": tier == 1,
    }


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z]{3,}", text.lower())
    return {w for w in words if w not in STOP_WORDS}


def _extract_numbers(text: str) -> set[str]:
    """Normalize numbers (stripping commas) to compare fiscal/date claims."""
    raw_nums = re.findall(r"\b\d[\d,]*(?:\.\d+)?%?\b", text)
    return {n.replace(",", "") for n in raw_nums if len(n.replace(",", "")) >= 2 or n.endswith("%")}


def _compute_consistency(sources: list[dict[str, Any]]) -> tuple[float, list[dict[str, Any]]]:
    """Evaluate factual & numeric agreement across sources.

    Returns (score_out_of_20, annotated_sources_with_agreement_status).
    """
    annotated = []
    if len(sources) <= 1:
        for s in sources:
            annotated.append({**s, "agreement": "Single Source"})
        # Single source cannot earn high cross-source agreement points
        return 8.5 if len(sources) == 1 else 0.0, annotated

    token_sets = [_tokenize(f"{s.get('title', '')} {s.get('excerpt', '')}") for s in sources]
    num_sets = [_extract_numbers(f"{s.get('title', '')} {s.get('excerpt', '')}") for s in sources]

    # Build consensus token set (appearing in >= 2 sources)
    token_counts: dict[str, int] = {}
    for ts in token_sets:
        for tok in ts:
            token_counts[tok] = token_counts.get(tok, 0) + 1
    consensus_tokens = {tok for tok, cnt in token_counts.items() if cnt >= 2}

    # Build numeric overlap across sources
    num_counts: dict[str, int] = {}
    for ns in num_sets:
        for num in ns:
            num_counts[num] = num_counts.get(num, 0) + 1
    shared_nums = {num for num, cnt in num_counts.items() if cnt >= 2}
    all_nums = set(num_counts.keys())

    pairwise_scores: list[float] = []
    for i in range(len(sources)):
        for j in range(i + 1, len(sources)):
            a, b = token_sets[i], token_sets[j]
            if not a or not b:
                continue
            union = len(a | b)
            jaccard = len(a & b) / union if union else 0.0
            # Jaccard on short headlines/excerpts typically ranges 0.15–0.65 for same event
            norm = min(1.0, jaccard / 0.45)
            pairwise_scores.append(norm)

    lex_agreement = sum(pairwise_scores) / len(pairwise_scores) if pairwise_scores else 0.55

    # Numeric consistency check (only compare when >=2 sources actually cite figures,
    # so omitting a figure isn't penalized as a contradiction).
    sources_with_nums = sum(1 for ns in num_sets if ns)
    if sources_with_nums >= 2 and all_nums:
        num_ratio = len(shared_nums) / max(1, len(all_nums))
        combined_agreement = 0.65 * lex_agreement + 0.35 * min(1.0, num_ratio + 0.15)
    else:
        combined_agreement = max(lex_agreement, 0.50 if lex_agreement >= 0.22 else lex_agreement)

    score = round(min(20.0, max(5.0, combined_agreement * 20.0)), 1)

    for idx, s in enumerate(sources):
        explicit_stance = s.get("agreement")
        if explicit_stance in ("Agrees", "Corroborates", "Partial", "Conflicting"):
            annotated.append(s)
            continue
        ts = token_sets[idx]
        if not consensus_tokens or not ts:
            status = "Corroborates"
        else:
            overlap = len(ts & consensus_tokens) / max(1, min(len(ts), len(consensus_tokens)))
            if num_sets[idx] and shared_nums and not (num_sets[idx] & shared_nums):
                status = "Details differ"
            elif overlap >= 0.42:
                status = "Agrees"
            elif overlap >= 0.22:
                status = "Partial"
            else:
                status = "Details differ"
        annotated.append({**s, "agreement": status})

    # Penalize explicitly conflicting reports
    conflicts = sum(1 for s in annotated if s.get("agreement") in ("Conflicting", "Details differ"))
    if conflicts:
        penalty = min(8.0, conflicts * 3.0)
        score = round(max(3.0, score - penalty), 1)

    return score, annotated


def calculate_confidence_score(
    sources: list[dict[str, Any]],
    *,
    effective_date: str = "",
    ministry: str = "",
    summary: str = "",
    decision_date: str = "",
) -> dict[str, Any]:
    """Calculate a transparent 0–100 confidence score with component breakdown."""
    if not sources:
        return {
            "score": 0,
            "level": "Unverified",
            "breakdown": {
                "official_verification": {"score": 0, "max": 40, "detail": "No sources attached."},
                "corroboration": {"score": 0, "max": 30, "detail": "0 independent outlets."},
                "consistency": {"score": 0, "max": 20, "detail": "Cannot verify agreement."},
                "completeness": {"score": 0, "max": 10, "detail": "Missing decision metadata."},
            },
            "sources": [],
            "source_count": 0,
            "official_backed": False,
        }

    # Deduplicate by domain while preserving the highest-tier entry per domain
    unique_by_domain: dict[str, dict[str, Any]] = {}
    for raw in sources:
        meta = lookup_source_meta(raw)
        enriched = {
            **raw,
            "domain": meta["domain"],
            "name": meta["name"],
            "tier": meta["tier"],
            "tier_label": TIER_LABELS.get(meta["tier"], "Independent / Other"),
            "weight": meta["weight"],
            "official": meta["official"],
        }
        prev = unique_by_domain.get(meta["domain"])
        if prev is None or enriched["weight"] > prev["weight"]:
            unique_by_domain[meta["domain"]] = enriched

    deduped = list(unique_by_domain.values())
    deduped.sort(key=lambda s: (s["tier"], -s["weight"]))

    # 1. Official Verification (0–40)
    official_sources = [s for s in deduped if s["tier"] == 1]
    tier2_sources = [s for s in deduped if s["tier"] == 2]
    if official_sources:
        official_score = min(40.0, 34.0 + 4.0 * (len(official_sources) - 1) + 2.0 * min(1, len(tier2_sources)))
        official_detail = f"Confirmed by {len(official_sources)} official/statutory source(s)."
    elif len(tier2_sources) >= 2:
        official_score = 22.0
        official_detail = "No direct gazette/PIB link yet; backed by 2+ national wire/print outlets."
    elif len(tier2_sources) == 1:
        official_score = 15.0
        official_detail = "No official record attached; single national press report."
    else:
        official_score = 7.0
        official_detail = "No official or national paper-of-record confirmation yet."

    # 2. Independent Multi-Source Corroboration (0–30)
    weighted_sum = sum(s["weight"] for s in deduped)
    distinct_tiers = len({s["tier"] for s in deduped})
    # Diminishing returns curve: 1 weak source ≈ 10 pts, 3 diverse high-trust sources ≈ 28–30 pts
    corroboration_raw = 30.0 * (1.0 - math.exp(-0.78 * weighted_sum))
    diversity_bonus = min(3.0, max(0, distinct_tiers - 1) * 1.5)
    corroboration_score = round(min(30.0, corroboration_raw + diversity_bonus), 1)
    corroboration_detail = f"{len(deduped)} unique publisher(s) across {distinct_tiers} source tier(s)."

    # 3. Cross-Source Consistency (0–20)
    consistency_score, annotated_sources = _compute_consistency(deduped)
    agree_count = sum(1 for s in annotated_sources if s.get("agreement") in ("Agrees", "Corroborates"))
    if len(deduped) == 1:
        consistency_detail = "Awaiting second independent source for cross-verification."
    else:
        consistency_detail = f"{agree_count}/{len(deduped)} source(s) show consistent core facts."

    # 4. Metadata Completeness & Freshness (0–10)
    comp = 0.0
    comp_notes = []
    if effective_date and effective_date.lower() not in ("tbd", "unknown", ""):
        comp += 3.0
        comp_notes.append("effective date")
    if ministry and len(ministry.strip()) > 3:
        comp += 3.0
        comp_notes.append("issuing authority")
    if summary and len(summary.strip()) >= 80:
        comp += 2.0
        comp_notes.append("verified brief")
    if decision_date:
        try:
            dt = datetime.fromisoformat(decision_date.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_days = max(0, (datetime.now(timezone.utc) - dt).days)
            comp += 2.0 if age_days <= 180 else 1.5
            comp_notes.append("dated record")
        except ValueError:
            comp += 1.0
    completeness_score = round(min(10.0, comp), 1)
    completeness_detail = (
        f"Verified {', '.join(comp_notes)}." if comp_notes else "Limited structured metadata."
    )

    total = int(round(min(100.0, official_score + corroboration_score + consistency_score + completeness_score)))
    if total >= 80:
        level = "High"
    elif total >= 55:
        level = "Moderate"
    else:
        level = "Low"

    return {
        "score": total,
        "level": level,
        "breakdown": {
            "official_verification": {
                "score": round(official_score, 1),
                "max": 40,
                "detail": official_detail,
            },
            "corroboration": {
                "score": corroboration_score,
                "max": 30,
                "detail": corroboration_detail,
            },
            "consistency": {
                "score": consistency_score,
                "max": 20,
                "detail": consistency_detail,
            },
            "completeness": {
                "score": completeness_score,
                "max": 10,
                "detail": completeness_detail,
            },
        },
        "sources": annotated_sources,
        "source_count": len(annotated_sources),
        "official_backed": bool(official_sources),
    }

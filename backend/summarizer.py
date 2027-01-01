"""Extractive plain-language summarizer & multi-source takeaway builder.

Turns one or more verbose government releases / news articles into:
  - A concise 2–3 sentence brief readable by any citizen
  - Structured "What Changes for You" bullet takeaways
  - Extracted beneficiaries / affected groups
"""

from __future__ import annotations

import math
import re
from collections import Counter

from backend.confidence import STOP_WORDS

DECISION_CUE_WORDS = {
    "approved", "approves", "enacted", "notified", "launches", "launched",
    "scheme", "policy", "cabinet", "bill", "act", "reform", "effective",
    "beneficiaries", "citizens", "crore", "lakh", "percent", "subsidy",
    "pension", "tax", "mandates", "free", "exempt", "eligible", "deadline",
    "implemented", "rules", "gazette", "ministry", "outlay", "budget",
    "revised", "amendment", "waiver", "scholarship", "students", "farmers",
}

BENEFICIARY_PATTERNS: list[tuple[str, str]] = [
    (r"\b(?:farmers?|kisan|agricultur)", "Farmers & Rural Households"),
    (r"\b(?:students?|schools?|universit|scholarship|youth)\b", "Students & Youth"),
    (r"\b(?:women|female|girls?|mothers?|maternal)\b", "Women & Families"),
    (r"\b(?:senior\s+citizens?|pensioners?|elderly|retirees?|employees?)\b", "Employees & Pensioners"),
    (r"\b(?:msme|startups?|small\s+business|entrepreneurs?|industry|manufactur)\b", "MSMEs & Businesses"),
    (r"\b(?:taxpayers?|salaried|middle\s+class|income\s+tax)\b", "Taxpayers & Salaried Class"),
    (r"\b(?:patients?|hospitals?|health|insurance|ayushman)\b", "Patients & Healthcare Users"),
    (r"\b(?:commuters?|passengers?|metro|highway|ev\s+buyers?|vehicles?|drivers?)\b", "Daily Commuters & Consumers"),
    (r"\b(?:households?|families|consumers?|residents?|urban|citizens?)\b", "General Public & Households"),
]


def _split_sentences(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9₹])", clean)
    result = []
    for p in parts:
        p = p.strip()
        if len(p) >= 28:
            result.append(p)
    return result


def _sentence_tokens(sentence: str) -> list[str]:
    words = re.findall(r"[a-z]{3,}", sentence.lower())
    return [w for w in words if w not in STOP_WORDS]


def summarize_texts(texts: list[str], headline: str = "", max_sentences: int = 3) -> str:
    """Create a concise extractive multi-source summary using TF scoring + policy cues."""
    all_sentences: list[tuple[int, str]] = []
    seen_norm: set[str] = set()

    for t_idx, raw in enumerate(texts):
        for s_idx, sent in enumerate(_split_sentences(raw)):
            norm = re.sub(r"[^a-z0-9]+", " ", sent.lower()).strip()
            if len(norm) < 25 or norm in seen_norm:
                continue
            seen_norm.add(norm)
            all_sentences.append((s_idx, sent))

    if not all_sentences:
        return headline.strip() if headline else "Official decision summary unavailable."
    if len(all_sentences) <= max_sentences:
        return " ".join(s for _, s in all_sentences)

    # Term frequencies across corpus
    tf: Counter[str] = Counter()
    doc_freqs: Counter[str] = Counter()
    tokenized = []
    for _, sent in all_sentences:
        toks = _sentence_tokens(sent)
        tokenized.append(toks)
        tf.update(toks)
        doc_freqs.update(set(toks))

    n_docs = len(all_sentences)
    headline_tokens = set(_sentence_tokens(headline))

    scored: list[tuple[float, int, str]] = []
    for idx, ((s_idx, sent), toks) in enumerate(zip(all_sentences, tokenized)):
        if not toks:
            continue
        # TF-IDF average importance
        tfidf_sum = sum(
            (tf[w] / max(1, len(tf))) * math.log((n_docs + 1) / (doc_freqs[w] + 1))
            for w in set(toks)
        )
        base = tfidf_sum * 12.0
        # Reward sentences with policy action words or concrete figures
        cue_hits = sum(1 for w in set(toks) if w in DECISION_CUE_WORDS)
        num_bonus = 0.35 if re.search(r"(?:₹|rs\.?|%|\d{4}|\bcrore\b|\blakh\b)", sent.lower()) else 0.0
        headline_overlap = len(set(toks) & headline_tokens) * 0.12
        lead_bonus = 0.45 if s_idx == 0 else (0.2 if s_idx == 1 else 0.0)
        length_penalty = 0.0 if 55 <= len(sent) <= 260 else -0.25

        score = base + cue_hits * 0.28 + num_bonus + headline_overlap + lead_bonus + length_penalty
        scored.append((score, idx, sent))

    scored.sort(key=lambda x: x[0], reverse=True)

    # Greedy diversity selection to avoid near-duplicate sentences across sources
    chosen: list[tuple[int, str]] = []
    chosen_sets: list[set[str]] = []
    for _, idx, sent in scored:
        stoks = set(_sentence_tokens(sent))
        if any(len(stoks & cs) / max(1, len(stoks | cs)) > 0.55 for cs in chosen_sets):
            continue
        chosen.append((idx, sent))
        chosen_sets.append(stoks)
        if len(chosen) >= max_sentences:
            break

    # Preserve original narrative order
    chosen.sort(key=lambda x: x[0])
    return " ".join(sent for _, sent in chosen)


def extract_key_points(summary: str, full_texts: list[str], max_points: int = 4) -> list[str]:
    """Extract crisp citizen-facing bullet takeaways from the combined text."""
    combined = " ".join([summary] + full_texts)
    sentences = _split_sentences(combined)
    ranked: list[tuple[float, str]] = []
    seen: set[str] = set()

    for sent in sentences:
        # Skip overly long sentences for bullet display
        if len(sent) > 220:
            continue
        norm = re.sub(r"[^a-z0-9]+", " ", sent.lower()).strip()
        if norm in seen:
            continue
        seen.add(norm)
        low = sent.lower()
        score = 0.0
        if re.search(r"(?:₹|rs\.?|inr|\bcrore\b|\blakh\b|\d+%)", low):
            score += 2.0
        if re.search(r"\b(?:effective|from\s+[a-z]+\s+\d{4}|deadline|by\s+\d{4}|april|january|march|july)\b", low):
            score += 1.6
        if re.search(r"\b(?:beneficiar|eligible|citizens?|farmers?|students?|women|taxpayers?|households?|consumers?|msme)\b", low):
            score += 1.5
        if re.search(r"\b(?:approves?|enacted|notified|waives?|exempts?|mandates?|reduces?|increases?|launches?|replaces?)\b", low):
            score += 1.2
        if score >= 1.2:
            ranked.append((score, sent))

    ranked.sort(key=lambda x: x[0], reverse=True)
    points: list[str] = []
    point_sets: list[set[str]] = []
    for _, sent in ranked:
        stoks = set(_sentence_tokens(sent))
        if any(len(stoks & ps) / max(1, len(stoks | ps)) > 0.50 for ps in point_sets):
            continue
        points.append(sent.rstrip(".") + ".")
        point_sets.append(stoks)
        if len(points) >= max_points:
            break

    if not points and summary:
        points = [s.rstrip(".") + "." for s in _split_sentences(summary)[:3]]
    return points


def detect_beneficiaries(text: str) -> str:
    """Identify the primary citizen groups impacted by a decision."""
    low = text.lower()
    found: list[str] = []
    for pattern, label in BENEFICIARY_PATTERNS:
        if re.search(pattern, low) and label not in found:
            found.append(label)
        if len(found) >= 3:
            break
    return ", ".join(found) if found else "General Public"

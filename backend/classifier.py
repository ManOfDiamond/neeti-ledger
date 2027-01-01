"""Decision relevance classifier and structured metadata extractor.

Filters out political noise (rallies, partisan attacks, speculation, opinion)
and retains only concrete government decisions, reforms, bills, cabinet
approvals, orders, notifications, budgets, and welfare schemes.
"""

from __future__ import annotations

import re
from typing import Any

from backend.config import STATE_KEYWORDS

# Strong indicators of an enacted/official government action.
DECISION_STRONG_PATTERNS: list[tuple[str, float]] = [
    (r"\bcabinet\s+(?:approves|clears|gives\s+nod|nod\s+to|passed|sanctions)\b", 3.5),
    (r"\bgazette\s+notification\b|\bnotifies\s+(?:rules|regulations|guidelines|amendments)\b", 3.5),
    (r"\b(?:parliament|assembly|lok\s+sabha|rajya\s+sabha)\s+(?:passes|enacts|clears)\b", 3.5),
    (r"\bpresident(?:'s)?\s+assent\b|\bgovernor(?:'s)?\s+assent\b", 3.5),
    (r"\bapproves?\s+(?:policy|scheme|bill|proposal|budget|package|ordinance|subsidy|tariff|framework)\b", 3.0),
    (r"\b(?:launches?|rolls?\s+out|implements?|enacts?|promulgates?|issues?\s+order|mandates?)\b", 2.4),
    (r"\b(?:sanctions?|allocates?|releases?|earmarks?)\s+(?:rs\.?|inr|₹)?\s*[\d,]+", 2.6),
    (r"\b(?:amends?|amendment\s+to|repeals?|revises?|hikes?|cuts?|waives?|exempts?|slashes?)\b", 2.2),
    (r"\b(?:rules\s+notified|executive\s+order|government\s+order|g\.o\.|circular\s+issued|memorandum)\b", 2.8),
    (r"\b(?:msp|gst|tariff|customs\s+duty|repo\s+rate|income\s+tax|cess|subsidy|pension|reservation|quota)\b", 1.8),
    (r"\b(?:scheme|yojana|mission|bill|act|ordinance|reform|policy|budget|corridor|expressway)\b", 1.4),
]

# Indicators of non-decision political noise (rallies, rhetoric, gossip).
NOISE_PATTERNS: list[tuple[str, float]] = [
    (r"\b(?:slams|hits\s+out|attacks|mocks|jibes|taunts|lambasts|takes\s+dig|accuses)\b", 2.8),
    (r"\b(?:rally|roadshow|campaign\s+trail|public\s+meeting|election\s+speech|manifesto\s+promise)\b", 2.6),
    (r"\b(?:opinion\s+poll|exit\s+poll|seat\s+sharing|defects?\s+to|resigns?\s+from\s+party|joins?\s+(?:bjp|congress|aap|tmc|dmk))\b", 3.0),
    (r"\b(?:editorial|opinion:|comment:|column:|why\s+the|will\s+they|could\s+it|rumour|speculation)\b", 2.5),
    (r"\b(?:promises\s+to|vows\s+to|if\s+voted\s+to\s+power|slammed\s+by\s+opposition)\b", 2.2),
    (r"\b(?:twitter|x\s+post|viral\s+video|meme|war\s+of\s+words|he\s+said)\b", 2.6),
]

CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Economy & Tax": [
        "tax", "gst", "budget", "fiscal", "customs", "duty", "tariff", "rbi", "repo",
        "inflation", "msme", "subsidy", "disinvestment", "fdi", "export", "import", "credit",
        "income tax", "corporate tax", "pli", "manufacturing", "gdp", "revenue",
    ],
    "Welfare & Social": [
        "pension", "welfare", "ration", "pds", "beneficiar", "stipend", "assistance",
        "women", "widow", "senior citizen", "sc/st", "obc", "reservation", "quota",
        "yojana", "direct benefit", "dbt", "cash transfer", "social security", "labour",
    ],
    "Infrastructure & Transit": [
        "highway", "expressway", "railway", "rail", "metro", "airport", "port", "bridge",
        "tunnel", "corridor", "flyover", "transit", "bus", "bullet train", "freight", "road",
    ],
    "Education & Skills": [
        "school", "university", "college", "education", "nep", "curriculum", "exam",
        "scholarship", "student", "teacher", "skill", "apprentice", "iit", "neet", "ugc",
        "textbook", "literacy", "hostel", "mid-day meal",
    ],
    "Health & Sanitation": [
        "health", "hospital", "medical", "doctor", "vaccine", "ayushman", "insurance",
        "medicine", "drug", "pharma", "sanitation", "clinic", "maternal", "nutrition",
        "drinking water", "jal jeevan", "aiims", "disease",
    ],
    "Environment & Energy": [
        "solar", "renewable", "wind", "ev", "electric vehicle", "carbon", "emission",
        "climate", "forest", "pollution", "battery", "green hydrogen", "power", "electricity",
        "energy", "water conservation", "plastic", "waste", "net zero",
    ],
    "Governance & Law": [
        "act", "bill", "court", "law", "criminal", "judicial", "election", "constitution",
        "police", "governance", "audit", "transparency", "rti", "tribunal", "amendment",
        "bns", "citizenship", "civil", "ordinance", "assembly", "parliament",
    ],
    "Digital & Tech": [
        "data", "privacy", "dpdp", "ai", "artificial intelligence", "semiconductor", "chip",
        "telecom", "5g", "6g", "upi", "digital", "cyber", "broadband", "satellite",
        "spectrum", "startup", "software", "drone", "aadhaar", "dpi",
    ],
    "Agriculture & Rural": [
        "farmer", "crop", "msp", "mandi", "irrigation", "fertilizer", "fertiliser", "kisan",
        "seed", "wheat", "paddy", "rice", "cotton", "sugarcane", "dairy", "panchayat",
        "rural", "mgnrega", "agriculture", "agri", "horticulture",
    ],
    "Urban & Housing": [
        "housing", "awas", "affordable home", "slum", "urban", "municipal", "smart city",
        "property", "rera", "water supply", "drainage", "master plan", "town planning",
        "rental", "real estate",
    ],
}

STATUS_PATTERNS: list[tuple[str, str]] = [
    (r"\b(?:enacted|assent|became\s+law|passed\s+by\s+parliament)\b", "Enacted"),
    (r"\b(?:gazette|notifies|notified\s+rules|notification\s+issued)\b", "Notified"),
    (r"\b(?:rolls?\s+out|live|implemented|comes?\s+into\s+effect|effective\s+from)\b", "In Implementation"),
    (r"\b(?:amended|amends|revised\s+guidelines|modification)\b", "Amended"),
    (r"\b(?:draft|consultation|proposed|tabled|introduced)\b", "Proposed Draft"),
    (r"\b(?:approves?|approved|cleared|clears|sanctioned|nod)\b", "Approved"),
]

DECISION_TYPE_PATTERNS: list[tuple[str, str]] = [
    (r"\bcabinet\b", "Cabinet Approval"),
    (r"\b(?:gazette|notification|rules\s+notified)\b", "Gazette Notification"),
    (r"\b(?:bill|act|ordinance|parliament|assembly)\b", "Bill / Act"),
    (r"\b(?:budget|tax|gst|duty|fiscal|allocation|outlay)\b", "Budget / Finance"),
    (r"\b(?:yojana|scheme|pension|stipend|subsidy|assistance)\b", "Welfare Scheme"),
    (r"\b(?:circular|regulator|rbi|sebi|trai|directive)\b", "Regulatory Directive"),
    (r"\b(?:executive\s+order|government\s+order|order\s+issued)\b", "Executive Order"),
]


def classify_government_decision(title: str, body: str = "") -> dict[str, Any]:
    """Return whether text represents an actionable government decision.

    Returns:
        dict with keys: is_decision (bool), decision_score (float 0..1),
        matched_signals (list[str]), noise_flags (list[str]), reason (str)
    """
    combined = f"{title}. {title}. {body}".lower()
    pos_score = 0.0
    neg_score = 0.0
    matched: list[str] = []
    noise: list[str] = []

    for pattern, weight in DECISION_STRONG_PATTERNS:
        m = re.search(pattern, combined)
        if m:
            pos_score += weight
            matched.append(m.group(0))

    for pattern, weight in NOISE_PATTERNS:
        m = re.search(pattern, combined)
        if m:
            neg_score += weight
            noise.append(m.group(0))

    # Bonus for institutional actors appearing with action verbs
    if re.search(r"\b(?:government|govt|ministry|cabinet|centre|center|state|rbi|sebi|trai|cm|pm|parliament|assembly)\b", combined):
        pos_score += 1.0

    # Normalize raw net score to [0, 1]
    raw = max(0.0, pos_score - neg_score)
    decision_score = round(min(1.0, raw / 6.5), 3)
    is_decision = decision_score >= 0.42 and neg_score < pos_score

    if is_decision:
        reason = f"Matched {len(matched)} policy/decision signal(s) with low rhetoric noise."
    elif noise:
        reason = f"Filtered out as political commentary/rhetoric (signals: {', '.join(noise[:3])})."
    else:
        reason = "Insufficient indicators of a formal government decision or reform."

    return {
        "is_decision": is_decision,
        "decision_score": decision_score,
        "matched_signals": matched[:6],
        "noise_flags": noise[:4],
        "reason": reason,
    }


def detect_jurisdiction(title: str, body: str = "", default: str = "CENTER") -> str:
    """Detect whether a policy decision belongs to Center or a specific state/UT."""
    title_lower = title.lower()
    text = f"{title} {body}".lower()

    # Check explicit state/UT mentions (strong boost for "<state> cabinet/govt/assembly")
    best_state = None
    best_hits = 0
    explicit_state_actor = False

    for state, keywords in STATE_KEYWORDS.items():
        hits = 0
        state_low = state.lower()
        # Explicit state actor phrasing (e.g., "Delhi Cabinet approves", "Maharashtra govt clears")
        actor_patterns = [rf"\b{re.escape(state_low)}\s+(?:cabinet|govt|government|assembly|ministry|cm)\b"]
        if state == "Uttar Pradesh":
            actor_patterns.append(r"\bup\s+(?:cabinet|govt|government|assembly)\b")
        elif state == "Madhya Pradesh":
            actor_patterns.append(r"\bmp\s+(?:cabinet|govt|government|assembly)\b")
        elif state == "Himachal Pradesh":
            actor_patterns.append(r"\b(?:hp|himachal)\s+(?:cabinet|govt|government|assembly)\b")
        elif state == "Tamil Nadu":
            actor_patterns.append(r"\btn\s+(?:cabinet|govt|government|assembly)\b")

        is_actor = False
        for ap in actor_patterns:
            if re.search(ap, title_lower):
                hits += 6
                is_actor = True
                break
            elif re.search(ap, text):
                hits += 3

        for kw in keywords:
            if kw in title_lower:
                hits += 2
            elif kw in text:
                hits += 1
        if hits > best_hits:
            best_hits = hits
            best_state = state
            explicit_state_actor = is_actor

    # Strong central indicators override incidental location names
    # (e.g. "Union Cabinet approves two railway lines in Odisha" -> CENTER)
    central_hits = sum(
        6 if (p in (r"\bunion\s+cabinet\b", r"\bmodi\s+cabinet\b") and re.search(p, title_lower))
        else (3 if re.search(p, title_lower) else (1 if re.search(p, text) else 0))
        for p in [
            r"\bunion\s+cabinet\b",
            r"\bmodi\s+cabinet\b",
            r"\bcentre\b|\bcentral\s+government\b|\bgovernment\s+of\s+india\b",
            r"\bparliament\b|\blok\s+sabha\b|\brajya\s+sabha\b",
            r"\bministry\s+of\b|\bpib\b|\brbi\b|\bsebi\b|\btrai\b",
            r"\bnational\s+(?:policy|mission|scheme|highway)\b|\bpm\s+[a-z]",
        ]
    )

    # Bare "Cabinet approves/clears ..." about national infrastructure (NH-*, railway, port) is Union Cabinet
    if not explicit_state_actor and re.search(r"^\s*cabinet\s+(?:approves|clears|gives\s+nod|nod\s+to)\b", title_lower):
        if re.search(r"\b(?:nh-\d+|railway|rail\s+lines?|6-laning|4-laning|national\s+highway|ship\s+repair|vistar|airport|semiconductor\s+mission)\b", title_lower):
            return "CENTER"

    if central_hits >= 3 and (central_hits >= best_hits or not explicit_state_actor):
        return "CENTER"
    if best_state and (explicit_state_actor or best_hits >= 3):
        return best_state
    if default != "AUTO":
        return default
    return "CENTER"


def detect_category(title: str, body: str = "") -> str:
    """Classify a policy decision into one canonical citizen-facing category."""
    title_lower = title.lower()
    body_lower = body.lower()

    best_cat = "Governance & Law"
    best_score = 0
    for category, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        for kw in keywords:
            if kw in title_lower:
                score += 3
            elif kw in body_lower:
                score += 1
        if score > best_score:
            best_score = score
            best_cat = category
    return best_cat


def detect_status(title: str, body: str = "") -> str:
    """Infer current lifecycle status of a government decision."""
    text = f"{title}. {body}".lower()
    for pattern, status in STATUS_PATTERNS:
        if re.search(pattern, text):
            return status
    return "Approved"


def detect_decision_type(title: str, body: str = "") -> str:
    """Infer formal instrument type (Cabinet Approval, Bill/Act, Notification, etc.)."""
    text = f"{title}. {body}".lower()
    for pattern, dtype in DECISION_TYPE_PATTERNS:
        if re.search(pattern, text):
            return dtype
    return "Policy Reform"


def extract_ministry(title: str, body: str = "", jurisdiction: str = "CENTER") -> str:
    """Extract ministry/department name if present in text."""
    text = f"{title}. {body}"
    patterns = [
        r"(Ministry\s+of\s+[A-Z][A-Za-z&,\-\s]{3,45}?)(?:\s+(?:has|on|today|issued|notified|announced|approved|said|will)|[.,;:])",
        r"(Department\s+of\s+[A-Z][A-Za-z&,\-\s]{3,40}?)(?:\s+(?:has|on|today|issued|notified|announced|approved|said|will)|[.,;:])",
        r"(Union\s+Cabinet|Reserve\s+Bank\s+of\s+India|Parliament\s+of\s+India|SEBI|TRAI)",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            return m.group(1).strip(" ,;:")
    return "Union Government" if jurisdiction == "CENTER" else f"{jurisdiction} State Cabinet"


def extract_budget_or_figure(text: str) -> str:
    """Extract headline monetary outlay or percentage figure if mentioned."""
    patterns = [
        r"(?:₹|Rs\.?|INR)\s*[\d,]+(?:\.\d+)?\s*(?:lakh\s+crore|crore|billion|million|lakh|thousand)?",
        r"\b\d+(?:\.\d+)?%\s*(?:hike|cut|subsidy|quota|reservation|rebate|exemption|tariff|interest|rate)?",
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            return m.group(0).strip()
    return "Policy / Regulatory"

"""Configuration, source reliability registry, jurisdictions, and RSS feeds."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"
DB_PATH = Path(os.environ.get("NEETI_DB_PATH", str(DATA_DIR / "neeti_ledger.db")))
DEFAULT_RETENTION_DAYS = int(os.environ.get("NEETI_RETENTION_DAYS", "90"))
DEFAULT_SYNC_INTERVAL_MIN = int(os.environ.get("NEETI_SYNC_INTERVAL_MIN", "30"))

# Featured tabs rendered directly in the primary navigation bar.
# Additional states/UTs are accessible via the "+ More States" selector.
PRIMARY_TABS: list[dict[str, str]] = [
    {"id": "ALL", "label": "All", "kind": "all"},
    {"id": "CENTER", "label": "Center", "kind": "center"},
    {"id": "Maharashtra", "label": "Maharashtra", "kind": "state"},
    {"id": "Karnataka", "label": "Karnataka", "kind": "state"},
    {"id": "Tamil Nadu", "label": "Tamil Nadu", "kind": "state"},
    {"id": "Uttar Pradesh", "label": "Uttar Pradesh", "kind": "state"},
    {"id": "Delhi", "label": "Delhi", "kind": "ut"},
    {"id": "Gujarat", "label": "Gujarat", "kind": "state"},
    {"id": "Kerala", "label": "Kerala", "kind": "state"},
    {"id": "Rajasthan", "label": "Rajasthan", "kind": "state"},
    {"id": "West Bengal", "label": "West Bengal", "kind": "state"},
    {"id": "Telangana", "label": "Telangana", "kind": "state"},
]

ALL_STATES_AND_UTS: list[str] = [
    "Andhra Pradesh",
    "Arunachal Pradesh",
    "Assam",
    "Bihar",
    "Chhattisgarh",
    "Delhi",
    "Goa",
    "Gujarat",
    "Haryana",
    "Himachal Pradesh",
    "Jammu and Kashmir",
    "Jharkhand",
    "Karnataka",
    "Kerala",
    "Ladakh",
    "Madhya Pradesh",
    "Maharashtra",
    "Manipur",
    "Meghalaya",
    "Mizoram",
    "Nagaland",
    "Odisha",
    "Puducherry",
    "Punjab",
    "Rajasthan",
    "Sikkim",
    "Tamil Nadu",
    "Telangana",
    "Tripura",
    "Uttar Pradesh",
    "Uttarakhand",
    "West Bengal",
]

CATEGORIES: list[str] = [
    "Economy & Tax",
    "Welfare & Social",
    "Infrastructure & Transit",
    "Education & Skills",
    "Health & Sanitation",
    "Environment & Energy",
    "Governance & Law",
    "Digital & Tech",
    "Agriculture & Rural",
    "Urban & Housing",
]

DECISION_STATUSES: list[str] = [
    "Enacted",
    "Notified",
    "Approved",
    "In Implementation",
    "Proposed Draft",
    "Amended",
]

DECISION_TYPES: list[str] = [
    "Cabinet Approval",
    "Bill / Act",
    "Gazette Notification",
    "Budget / Finance",
    "Welfare Scheme",
    "Policy Reform",
    "Executive Order",
    "Regulatory Directive",
]

# Source reliability registry.
# tier: 1 = Official Government / Statutory Record
#       2 = Established National Wire / Paper of Record
#       3 = Regional Daily / Public Broadcaster / Business Press
#       4 = Other / Secondary / Unclassified Outlet
SOURCE_REGISTRY: dict[str, dict[str, object]] = {
    "pib.gov.in": {"name": "Press Information Bureau (PIB)", "tier": 1, "weight": 1.00, "official": True},
    "egazette.gov.in": {"name": "The Gazette of India", "tier": 1, "weight": 1.00, "official": True},
    "prsindia.org": {"name": "PRS Legislative Research", "tier": 1, "weight": 0.96, "official": True},
    "indiacode.nic.in": {"name": "India Code (Legislative Dept)", "tier": 1, "weight": 1.00, "official": True},
    "sansad.in": {"name": "Parliament of India (Sansad)", "tier": 1, "weight": 1.00, "official": True},
    "rbi.org.in": {"name": "Reserve Bank of India (RBI)", "tier": 1, "weight": 1.00, "official": True},
    "meity.gov.in": {"name": "Ministry of Electronics & IT", "tier": 1, "weight": 0.98, "official": True},
    "finmin.gov.in": {"name": "Ministry of Finance", "tier": 1, "weight": 0.98, "official": True},
    "maharashtra.gov.in": {"name": "Govt of Maharashtra (DGIPR)", "tier": 1, "weight": 0.96, "official": True},
    "karnataka.gov.in": {"name": "Govt of Karnataka (DIPR)", "tier": 1, "weight": 0.96, "official": True},
    "tn.gov.in": {"name": "Govt of Tamil Nadu (DIPR)", "tier": 1, "weight": 0.96, "official": True},
    "information.up.gov.in": {"name": "UP Information Department", "tier": 1, "weight": 0.95, "official": True},
    "delhi.gov.in": {"name": "Govt of NCT of Delhi", "tier": 1, "weight": 0.95, "official": True},
    "gujaratinformation.gujarat.gov.in": {"name": "Gujarat Information Bureau", "tier": 1, "weight": 0.95, "official": True},
    "prd.kerala.gov.in": {"name": "Kerala Information & PRD", "tier": 1, "weight": 0.95, "official": True},
    "dipr.rajasthan.gov.in": {"name": "Rajasthan DIPR", "tier": 1, "weight": 0.95, "official": True},
    "wb.gov.in": {"name": "Govt of West Bengal (Egiye Bangla)", "tier": 1, "weight": 0.95, "official": True},
    "ipr.telangana.gov.in": {"name": "Telangana I&PR Department", "tier": 1, "weight": 0.95, "official": True},
    "ptinews.com": {"name": "Press Trust of India (PTI)", "tier": 2, "weight": 0.85, "official": False},
    "thehindu.com": {"name": "The Hindu", "tier": 2, "weight": 0.84, "official": False},
    "indianexpress.com": {"name": "The Indian Express", "tier": 2, "weight": 0.84, "official": False},
    "business-standard.com": {"name": "Business Standard", "tier": 2, "weight": 0.82, "official": False},
    "livemint.com": {"name": "Mint", "tier": 2, "weight": 0.82, "official": False},
    "ddnews.gov.in": {"name": "DD News (Prasar Bharati)", "tier": 2, "weight": 0.80, "official": False},
    "economictimes.indiatimes.com": {"name": "The Economic Times", "tier": 2, "weight": 0.78, "official": False},
    "hindustantimes.com": {"name": "Hindustan Times", "tier": 2, "weight": 0.78, "official": False},
    "timesofindia.indiatimes.com": {"name": "The Times of India", "tier": 3, "weight": 0.70, "official": False},
    "deccanherald.com": {"name": "Deccan Herald", "tier": 3, "weight": 0.74, "official": False},
    "telegraphindia.com": {"name": "The Telegraph", "tier": 3, "weight": 0.72, "official": False},
    "ndtv.com": {"name": "NDTV", "tier": 3, "weight": 0.68, "official": False},
    "scroll.in": {"name": "Scroll.in", "tier": 3, "weight": 0.68, "official": False},
    "theprint.in": {"name": "ThePrint", "tier": 3, "weight": 0.68, "official": False},
    "moneycontrol.com": {"name": "Moneycontrol", "tier": 3, "weight": 0.70, "official": False},
    "newindianexpress.com": {"name": "The New Indian Express", "tier": 3, "weight": 0.72, "official": False},
    "onmanorama.com": {"name": "Onmanorama", "tier": 3, "weight": 0.68, "official": False},
    "telanganatoday.com": {"name": "Telangana Today", "tier": 3, "weight": 0.66, "official": False},
}

TIER_LABELS: dict[int, str] = {
    1: "Official Record",
    2: "National Press / Wire",
    3: "Regional / Broadcast",
    4: "Independent / Other",
}

from urllib.parse import quote_plus


def build_state_feed(state_name: str, days: int = 90) -> dict[str, str]:
    """Build a dedicated multi-publisher RSS feed targeting one state/UT's government decisions."""
    short = "UP" if state_name == "Uttar Pradesh" else ("MP" if state_name == "Madhya Pradesh" else ("TN" if state_name == "Tamil Nadu" else ""))
    state_clauses = [
        f'"{state_name} cabinet"',
        f'"{state_name} govt"',
        f'"{state_name} government"',
        f'"{state_name} assembly"',
    ]
    if short:
        state_clauses.extend([f'"{short} cabinet"', f'"{short} govt"'])
    query = (
        f"({' OR '.join(state_clauses)}) "
        f"(approves OR clears OR notifies OR launches OR passes OR policy OR scheme OR subsidy OR budget OR bill OR order) "
        f"when:{days}d"
    )
    return {
        "name": f"{state_name} Govt & Cabinet Wire",
        "domain": "news.google.com",
        "url": f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=en-IN&gl=IN&ceid=IN:en",
        "default_jurisdiction": state_name,
        "multi_source": "1",
    }


FEATURED_STATE_NAMES: list[str] = [
    tab["id"] for tab in PRIMARY_TABS if tab["id"] not in ("ALL", "CENTER")
]

# Live RSS feeds polled by POST /api/sync (verified English official & national sources + per-state wires)
RSS_FEEDS: list[dict[str, str]] = [
    {
        "name": "PIB Official Releases (English)",
        "domain": "pib.gov.in",
        "url": "https://news.google.com/rss/search?q=site:pib.gov.in+(cabinet+OR+approves+OR+scheme+OR+policy+OR+notification+OR+bill+OR+act+OR+rules)+when:30d&hl=en-IN&gl=IN&ceid=IN:en",
        "default_jurisdiction": "CENTER",
        "multi_source": "1",
    },
    {
        "name": "Union Cabinet, Parliament & Gazette Wire",
        "domain": "news.google.com",
        "url": "https://news.google.com/rss/search?q=(%22Union+Cabinet+approves%22+OR+%22Parliament+passes%22+OR+%22Gazette+notification%22+OR+%22Centre+notifies%22+OR+%22Cabinet+clears%22)+India+when:30d&hl=en-IN&gl=IN&ceid=IN:en",
        "default_jurisdiction": "CENTER",
        "multi_source": "1",
    },
    {
        "name": "State Cabinets, Bills & DIPR Wire",
        "domain": "news.google.com",
        "url": "https://news.google.com/rss/search?q=(%22cabinet+approves%22+OR+%22cabinet+clears%22+OR+%22govt+notifies%22+OR+%22assembly+passes%22+OR+%22government+launches%22)+India+when:30d&hl=en-IN&gl=IN&ceid=IN:en",
        "default_jurisdiction": "AUTO",
        "multi_source": "1",
    },
    *[build_state_feed(st, days=90) for st in FEATURED_STATE_NAMES],
    {
        "name": "The Hindu - National",
        "domain": "thehindu.com",
        "url": "https://www.thehindu.com/news/national/feeder/default.rss",
        "default_jurisdiction": "AUTO",
    },
    {
        "name": "The Hindu - States",
        "domain": "thehindu.com",
        "url": "https://www.thehindu.com/news/states/feeder/default.rss",
        "default_jurisdiction": "AUTO",
    },
    {
        "name": "The Indian Express - India",
        "domain": "indianexpress.com",
        "url": "https://indianexpress.com/section/india/feed/",
        "default_jurisdiction": "AUTO",
    },
    {
        "name": "The Economic Times - Economy Policy",
        "domain": "economictimes.indiatimes.com",
        "url": "https://economictimes.indiatimes.com/news/economy/policy/rssfeeds/1373380680.cms",
        "default_jurisdiction": "AUTO",
    },
    {
        "name": "Mint - Politics & Policy",
        "domain": "livemint.com",
        "url": "https://www.livemint.com/rss/politics",
        "default_jurisdiction": "AUTO",
    },
]

# State keyword lookup for automatic jurisdiction tagging during live sync / analysis.
STATE_KEYWORDS: dict[str, list[str]] = {
    "Maharashtra": ["maharashtra", "mumbai", "nagpur", "pune", "fadnavis", "shinde", "maha cabinet", "bmc"],
    "Karnataka": ["karnataka", "bengaluru", "bangalore", "mysuru", "siddaramaiah", "gruha lakshmi", "bbmp"],
    "Tamil Nadu": ["tamil nadu", "chennai", "coimbatore", "madurai", "stalin", "dmk govt", "pudhumai penn"],
    "Uttar Pradesh": ["uttar pradesh", "up govt", "up cabinet", "lucknow", "noida", "varanasi", "yogi adityanath"],
    "Delhi": ["delhi govt", "delhi cabinet", "nct of delhi", "arvind kejriwal", "atishi", "rekha gupta", "dda", "mcd"],
    "Gujarat": ["gujarat", "gandhinagar", "ahmedabad", "surat", "vadodara", "bhupendra patel"],
    "Kerala": ["kerala", "thiruvananthapuram", "kochi", "kozhikode", "pinarayi", "ldf govt"],
    "Rajasthan": ["rajasthan", "jaipur", "jodhpur", "udaipur", "bhajan lal", "rajasthan cabinet"],
    "West Bengal": ["west bengal", "kolkata", "mamata banerjee", "nabanna", "bengal cabinet"],
    "Telangana": ["telangana", "hyderabad", "revanth reddy", "telangana cabinet"],
    "Andhra Pradesh": ["andhra pradesh", "amaravati", "visakhapatnam", "chandrababu", "ap cabinet"],
    "Bihar": ["bihar", "patna", "nitish kumar", "bihar cabinet"],
    "Madhya Pradesh": ["madhya pradesh", "bhopal", "indore", "mohan yadav", "mp cabinet"],
    "Punjab": ["punjab", "chandigarh", "bhagwant mann", "punjab cabinet"],
    "Haryana": ["haryana", "gurugram", "gurgaon", "faridabad", "nayab singh saini", "haryana cabinet"],
    "Odisha": ["odisha", "bhubaneswar", "cuttack", "mohan majhi", "odisha cabinet"],
    "Assam": ["assam", "guwahati", "dispur", "himanta biswa", "assam cabinet"],
    "Jharkhand": ["jharkhand", "ranchi", "hemant soren", "jharkhand cabinet"],
    "Chhattisgarh": ["chhattisgarh", "raipur", "vishnu deo sai"],
    "Uttarakhand": ["uttarakhand", "dehradun", "pushkar singh dhami"],
    "Himachal Pradesh": ["himachal pradesh", "himachal cabinet", "himachal", "shimla", "sukhvinder singh sukhu"],
    "Goa": ["goa govt", "goa cabinet", "panaji", "pramod sawant"],
    "Jammu and Kashmir": ["jammu and kashmir", "j&k", "srinagar", "jammu", "omar abdullah"],
    "Ladakh": ["ladakh", "leh", "kargil"],
    "Tripura": ["tripura", "agartala"],
    "Meghalaya": ["meghalaya", "shillong"],
    "Manipur": ["manipur", "imphal"],
    "Nagaland": ["nagaland", "kohima"],
    "Mizoram": ["mizoram", "aizawl"],
    "Arunachal Pradesh": ["arunachal pradesh", "itanagar"],
    "Sikkim": ["sikkim", "gangtok"],
    "Puducherry": ["puducherry", "pondicherry"],
}

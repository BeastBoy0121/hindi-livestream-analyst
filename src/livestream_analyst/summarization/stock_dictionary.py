"""Cheap, always-on stock/index mention detection via a static alias table.

A starter list of major NSE/BSE names plus common indices/commodities
referenced in Hindi market commentary - not exhaustive, easy to extend by
adding a tuple below. Independent of and complementary to the LLM-based
extraction in llm_client.py: this pass needs no GPU/model and runs on every
new segment immediately.
"""

import re

# (canonical name, [aliases]) - aliases include English spellings/abbreviations
# and common Hindi/Devanagari transliterations as actually heard in broadcasts.
COMPANIES: list[tuple[str, list[str]]] = [
    ("Reliance Industries", ["reliance", "रिलायंस"]),
    ("Tata Consultancy Services", ["tcs", "टीसीएस"]),
    ("Infosys", ["infosys", "इंफोसिस"]),
    ("HDFC Bank", ["hdfc bank", "hdfc", "एचडीएफसी"]),
    ("ICICI Bank", ["icici bank", "icici", "आईसीआईसीआई"]),
    ("State Bank of India", ["sbi", "state bank", "एसबीआई"]),
    ("Adani Enterprises", ["adani enterprises", "अडानी एंटरप्राइजेज"]),
    ("Adani Green Energy", ["adani green", "अडानी ग्रीन"]),
    ("Adani Ports", ["adani ports", "अडानी पोर्ट्स"]),
    ("Tata Motors", ["tata motors", "टाटा मोटर्स"]),
    ("Tata Steel", ["tata steel", "टाटा स्टील"]),
    ("Bajaj Finance", ["bajaj finance", "बजाज फाइनेंस"]),
    ("Bajaj Finserv", ["bajaj finserv", "बजाज फिनसर्व"]),
    ("Bharti Airtel", ["airtel", "bharti airtel", "एयरटेल"]),
    ("ITC", ["itc", "आईटीसी"]),
    ("Larsen & Toubro", ["l&t", "larsen", "लार्सन"]),
    ("Wipro", ["wipro", "विप्रो"]),
    ("HCL Technologies", ["hcl tech", "hcl", "एचसीएल"]),
    ("Maruti Suzuki", ["maruti", "मारुति"]),
    ("Axis Bank", ["axis bank", "axis", "एक्सिस बैंक"]),
    ("Kotak Mahindra Bank", ["kotak", "कोटक"]),
    ("Sun Pharma", ["sun pharma", "सन फार्मा"]),
    ("NTPC", ["ntpc", "एनटीपीसी"]),
    ("ONGC", ["ongc", "ओएनजीसी"]),
    ("Power Grid Corporation", ["power grid", "पावर ग्रिड"]),
    ("Coal India", ["coal india", "कोल इंडिया"]),
    ("IndusInd Bank", ["indusind", "इंडसइंड"]),
    ("Asian Paints", ["asian paints", "एशियन पेंट्स"]),
    ("Titan Company", ["titan", "टाइटन"]),
    ("UltraTech Cement", ["ultratech", "अल्ट्राटेक"]),
    ("Hindustan Unilever", ["hul", "hindustan unilever", "एचयूएल"]),
    ("Mahindra & Mahindra", ["mahindra", "महिंद्रा"]),
    ("Zomato", ["zomato", "ज़ोमैटो", "जोमैटो"]),
    ("Paytm", ["paytm", "पेटीएम"]),
    ("Yes Bank", ["yes bank", "यस बैंक"]),
    ("Vodafone Idea", ["vodafone idea", "vi", "वोडाफोन आइडिया"]),
    ("Nifty 50", ["nifty", "निफ्टी"]),
    ("Sensex", ["sensex", "सेंसेक्स"]),
    ("Gold", ["gold", "सोना", "सोने"]),
    ("Crude Oil", ["crude oil", "crude", "कच्चा तेल"]),
]


def find_mentions(text: str) -> list[tuple[str, str]]:
    """Return (canonical_name, matched_alias) for every company hit in text.

    One hit per company per call, even if multiple of its aliases match.
    Latin aliases are matched case-insensitively with word boundaries;
    Devanagari aliases are matched as plain substrings (Hindi has no
    casing, and whitespace-based word boundaries are unreliable for it).
    """
    if not text:
        return []

    hits: list[tuple[str, str]] = []
    for canonical, aliases in COMPANIES:
        for alias in aliases:
            stripped = alias.strip()
            if not stripped:
                continue
            if _is_devanagari(stripped):
                matched = stripped in text
            else:
                matched = re.search(rf"\b{re.escape(stripped)}\b", text, re.IGNORECASE) is not None
            if matched:
                hits.append((canonical, alias))
                break
    return hits


def _is_devanagari(s: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in s)

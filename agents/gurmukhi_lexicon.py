"""
gurmukhi_lexicon.py
Dependency-free Punjabi (Gurmukhi) language resources shared by the OCR vocabulary agent
and the dashboard:

  * LEXICON           - agronomic Gurmukhi -> English glossary, grouped by category
  * STOPWORDS         - Punjabi function words that are not vocabulary
  * legacy_to_unicode - converts legacy ASCII-font Punjabi (AnmolLipi / GurbaniLipi /
                        GurbaniAkhar family) into Unicode Gurmukhi
  * romanize          - readable Latin transliteration for unglossed terms
  * lookup            - glossary lookup with light inflection stripping

Everything here is fixed code (no model decisions), so results are fully reproducible.
"""

import re
import unicodedata
from typing import Dict, Optional, Tuple

GURMUKHI_RE = re.compile(r"[਀-੿]")
GURMUKHI_WORD_RE = re.compile(r"[ਁ-੥ੰ-ੵ]+")
GURMUKHI_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")

# ---------------------------------------------------------------------------
# Glossary: category -> {gurmukhi: english}
# ---------------------------------------------------------------------------
_LEXICON_BY_CATEGORY: Dict[str, Dict[str, str]] = {
    "crop": {
        "ਕਣਕ": "wheat", "ਝੋਨਾ": "paddy (rice)", "ਬਾਸਮਤੀ": "basmati rice", "ਮੱਕੀ": "maize",
        "ਨਰਮਾ": "cotton (American)", "ਕਪਾਹ": "cotton", "ਗੰਨਾ": "sugarcane", "ਕਮਾਦ": "sugarcane",
        "ਸਰ੍ਹੋਂ": "mustard", "ਸਰੋਂ": "mustard", "ਰਾਇਆ": "raya (Indian mustard)", "ਤੋਰੀਆ": "toria",
        "ਗੋਭੀ": "cabbage / gobhi", "ਛੋਲੇ": "gram (chickpea)", "ਮੂੰਗੀ": "moong (green gram)",
        "ਮਾਂਹ": "mash (black gram)", "ਮਸਰ": "lentil", "ਅਰਹਰ": "arhar (pigeon pea)", "ਜੌਂ": "barley",
        "ਬਾਜਰਾ": "pearl millet", "ਜਵਾਰ": "sorghum", "ਚਾਰਾ": "fodder", "ਬਰਸੀਮ": "berseem",
        "ਸੂਰਜਮੁਖੀ": "sunflower", "ਮੂੰਗਫਲੀ": "groundnut", "ਤਿਲ": "sesame", "ਸੋਇਆਬੀਨ": "soybean",
        "ਆਲੂ": "potato", "ਪਿਆਜ਼": "onion", "ਲਸਣ": "garlic", "ਟਮਾਟਰ": "tomato", "ਮਿਰਚ": "chilli",
        "ਮਟਰ": "pea", "ਗਾਜਰ": "carrot", "ਮੂਲੀ": "radish", "ਭਿੰਡੀ": "okra", "ਬੈਂਗਣ": "brinjal",
        "ਖੀਰਾ": "cucumber", "ਕੱਦੂ": "pumpkin / gourd", "ਪਾਲਕ": "spinach", "ਹਲਦੀ": "turmeric",
        "ਕਿੰਨੂ": "kinnow", "ਅਮਰੂਦ": "guava", "ਅੰਬ": "mango", "ਨਾਸ਼ਪਾਤੀ": "pear", "ਆੜੂ": "peach",
        "ਅੰਗੂਰ": "grape", "ਬੇਰ": "ber", "ਨਿੰਬੂ": "lemon", "ਸਬਜ਼ੀ": "vegetable", "ਫ਼ਲ": "fruit",
        "ਫਲ": "fruit", "ਫ਼ਸਲ": "crop", "ਫਸਲ": "crop", "ਦਾਲ": "pulse", "ਅਨਾਜ": "grain",
        "ਖੁੰਬ": "mushroom", "ਫੁੱਲ": "flower", "ਬੂਟਾ": "plant", "ਬੂਟੇ": "plants", "ਰੁੱਖ": "tree",
        "ਪਨੀਰੀ": "nursery seedlings", "ਪਰਾਲੀ": "paddy straw", "ਤੂੜੀ": "wheat straw", "ਨਾੜ": "stubble",
    },
    "practice": {
        "ਬਿਜਾਈ": "sowing", "ਬੀਜ": "seed", "ਕਿਸਮ": "variety", "ਕਿਸਮਾਂ": "varieties", "ਝਾੜ": "yield",
        "ਵਾਢੀ": "harvest", "ਕਟਾਈ": "harvesting", "ਗਹਾਈ": "threshing", "ਲੁਆਈ": "transplanting",
        "ਗੋਡੀ": "hoeing", "ਵਹਾਈ": "ploughing", "ਸਿੰਚਾਈ": "irrigation", "ਖੇਤੀ": "farming",
        "ਖੇਤੀਬਾੜੀ": "agriculture", "ਖੇਤ": "field", "ਕਾਸ਼ਤ": "cultivation", "ਉਤਪਾਦਨ": "production",
        "ਰਕਬਾ": "area under crop", "ਰਕਬੇ": "area under crop", "ਸੋਧ": "seed treatment",
        "ਛਿੜਕਾਅ": "spray", "ਛਿੜਕਾਅ ਕਰੋ": "spray", "ਮੰਡੀਕਰਨ": "marketing", "ਭੰਡਾਰਨ": "storage",
        "ਵਰਤੋਂ": "use / application", "ਸਿਫ਼ਾਰਸ਼": "recommendation", "ਸਿਫਾਰਸ਼": "recommendation", "ਸਲਾਹ": "advisory",
        "ਫ਼ਸਲੀ ਵਿਭਿੰਨਤਾ": "crop diversification", "ਵਿਭਿੰਨਤਾ": "diversification",
        "ਸਿੱਧੀ ਬਿਜਾਈ": "direct seeding", "ਜੈਵਿਕ": "organic", "ਕੁਦਰਤੀ": "natural",
        "ਪਸ਼ੂ": "livestock", "ਪਸ਼ੂ ਪਾਲਣ": "animal husbandry", "ਡੇਅਰੀ": "dairy", "ਦੁੱਧ": "milk",
        "ਮੱਖੀ ਪਾਲਣ": "beekeeping", "ਸ਼ਹਿਦ": "honey", "ਸਿਖਲਾਈ": "training", "ਮਸ਼ੀਨਰੀ": "machinery",
        "ਮਸ਼ੀਨ": "machine", "ਟਰੈਕਟਰ": "tractor", "ਕੰਬਾਈਨ": "combine harvester",
    },
    "input": {
        "ਖਾਦ": "fertilizer", "ਖਾਦਾਂ": "fertilizers", "ਯੂਰੀਆ": "urea", "ਡੀ.ਏ.ਪੀ.": "DAP",
        "ਪੋਟਾਸ਼": "potash", "ਜ਼ਿੰਕ": "zinc", "ਜ਼ਿੰਕ ਸਲਫੇਟ": "zinc sulphate", "ਨਾਈਟ੍ਰੋਜਨ": "nitrogen",
        "ਫਾਸਫੋਰਸ": "phosphorus", "ਗੰਧਕ": "sulphur", "ਰੂੜੀ": "farmyard manure", "ਰੂੜੀ ਦੀ ਖਾਦ": "farmyard manure",
        "ਹਰੀ ਖਾਦ": "green manure", "ਜੰਤਰ": "dhaincha (green manure)", "ਨਦੀਨਨਾਸ਼ਕ": "herbicide",
        "ਕੀਟਨਾਸ਼ਕ": "insecticide", "ਉੱਲੀਨਾਸ਼ਕ": "fungicide", "ਦਵਾਈ": "chemical / medicine",
        "ਜ਼ਹਿਰ": "pesticide (poison)", "ਰਸਾਇਣ": "chemical", "ਤੱਤ": "nutrient", "ਖੁਰਾਕੀ ਤੱਤ": "nutrient",
    },
    "pest_disease": {
        "ਨਦੀਨ": "weed", "ਨਦੀਨਾਂ": "weeds", "ਕੀੜੇ": "insect pests", "ਕੀੜਾ": "insect", "ਬਿਮਾਰੀ": "disease",
        "ਬਿਮਾਰੀਆਂ": "diseases", "ਰੋਗ": "disease", "ਪੀਲੀ ਕੁੰਗੀ": "yellow rust", "ਕੁੰਗੀ": "rust",
        "ਕਾਂਗਿਆਰੀ": "smut", "ਝੁਲਸ": "blight", "ਝੁਲਸ ਰੋਗ": "blight", "ਸੁੰਡੀ": "caterpillar / borer",
        "ਗੁਲਾਬੀ ਸੁੰਡੀ": "pink bollworm", "ਚਿੱਟੀ ਮੱਖੀ": "whitefly", "ਤੇਲਾ": "jassid / aphid",
        "ਚੇਪਾ": "aphid", "ਸਿਉਂਕ": "termite", "ਗੁੱਲੀ ਡੰਡਾ": "Phalaris minor (weed)", "ਉੱਲੀ": "fungus",
        "ਹਮਲਾ": "attack / infestation", "ਰੋਕਥਾਮ": "control", "ਚੂਹੇ": "rodents", "ਟਿੱਡੇ": "hoppers",
    },
    "soil_water": {
        "ਪਾਣੀ": "water", "ਜ਼ਮੀਨ": "land / soil", "ਜ਼ਮੀਨੀ": "ground (adj.)", "ਮਿੱਟੀ": "soil",
        "ਧਰਤੀ": "earth", "ਜ਼ਮੀਨੀ ਪਾਣੀ": "groundwater", "ਨਹਿਰ": "canal", "ਨਹਿਰੀ": "canal (adj.)",
        "ਟਿਊਬਵੈੱਲ": "tubewell", "ਤੁਪਕਾ ਸਿੰਚਾਈ": "drip irrigation", "ਰੇਤਲੀ": "sandy", "ਮੈਰਾ": "loam",
        "ਭਾਰੀ": "heavy (soil)", "ਕੱਲਰ": "saline / alkali soil", "ਨਮੀ": "moisture", "ਵੱਤਰ": "field moisture (wattar)",
        "ਮਿੱਟੀ ਪਰਖ": "soil test", "ਉਪਜਾਊ": "fertile", "ਵਾਤਾਵਰਨ": "environment", "ਬੱਚਤ": "saving (of water/inputs)", "ਤੁਪਕਾ": "drip", "ਸਰੋਤ": "resource",
        "ਸਰੋਤਾਂ": "resources",
    },
    "weather": {
        "ਮੌਸਮ": "weather", "ਤਾਪਮਾਨ": "temperature", "ਮੀਂਹ": "rain", "ਬਾਰਿਸ਼": "rainfall", "ਵਰਖਾ": "rainfall",
        "ਗਰਮੀ": "heat / summer", "ਸਰਦੀ": "winter / cold", "ਕੋਰਾ": "frost", "ਧੁੰਦ": "fog", "ਹਵਾ": "wind / air",
        "ਹਨੇਰੀ": "storm", "ਗੜੇ": "hail", "ਸੋਕਾ": "drought", "ਹੜ੍ਹ": "flood", "ਹਾੜ੍ਹੀ": "rabi season",
        "ਸਾਉਣੀ": "kharif season", "ਬਹਾਰ": "spring", "ਰੁੱਤ": "season", "ਜਲਵਾਯੂ": "climate",
    },
    "unit": {
        "ਕੁਇੰਟਲ": "quintal", "ਏਕੜ": "acre", "ਹੈਕਟੇਅਰ": "hectare", "ਕਿਲੋ": "kilogram", "ਕਿੱਲੋ": "kilogram",
        "ਗ੍ਰਾਮ": "gram (weight)", "ਲਿਟਰ": "litre", "ਮਿਲੀਲਿਟਰ": "millilitre", "ਪ੍ਰਤੀ": "per", "ਫ਼ੀਸਦੀ": "per cent",
        "ਫੀਸਦੀ": "per cent", "ਲੱਖ": "lakh", "ਕਰੋੜ": "crore", "ਟਨ": "tonne", "ਰੁਪਏ": "rupees",
        "ਸੈਂਟੀਮੀਟਰ": "centimetre",
    },
    "time": {
        "ਦਿਨ": "day", "ਦਿਨਾਂ": "days", "ਹਫ਼ਤੇ": "weeks", "ਮਹੀਨਾ": "month", "ਸਾਲ": "year",
        "ਜਨਵਰੀ": "January", "ਫਰਵਰੀ": "February", "ਮਾਰਚ": "March", "ਅਪ੍ਰੈਲ": "April", "ਮਈ": "May",
        "ਜੂਨ": "June", "ਜੁਲਾਈ": "July", "ਅਗਸਤ": "August", "ਸਤੰਬਰ": "September", "ਅਕਤੂਬਰ": "October",
        "ਨਵੰਬਰ": "November", "ਦਸੰਬਰ": "December",
    },
    "place": {
        "ਪੰਜਾਬ": "Punjab", "ਲੁਧਿਆਣਾ": "Ludhiana", "ਅੰਮ੍ਰਿਤਸਰ": "Amritsar", "ਬਠਿੰਡਾ": "Bathinda",
        "ਪਟਿਆਲਾ": "Patiala", "ਸੰਗਰੂਰ": "Sangrur", "ਜਲੰਧਰ": "Jalandhar", "ਗੁਰਦਾਸਪੁਰ": "Gurdaspur",
        "ਹੁਸ਼ਿਆਰਪੁਰ": "Hoshiarpur", "ਫ਼ਿਰੋਜ਼ਪੁਰ": "Firozpur", "ਫ਼ਰੀਦਕੋਟ": "Faridkot", "ਮਾਨਸਾ": "Mansa",
        "ਮੋਗਾ": "Moga", "ਬਰਨਾਲਾ": "Barnala", "ਕਪੂਰਥਲਾ": "Kapurthala", "ਰੂਪਨਗਰ": "Rupnagar",
        "ਫ਼ਾਜ਼ਿਲਕਾ": "Fazilka", "ਪਠਾਨਕੋਟ": "Pathankot", "ਤਰਨ ਤਾਰਨ": "Tarn Taran", "ਮਲੇਰਕੋਟਲਾ": "Malerkotla",
        "ਫ਼ਤਹਿਗੜ੍ਹ ਸਾਹਿਬ": "Fatehgarh Sahib", "ਮੁਕਤਸਰ": "Muktsar", "ਭਾਰਤ": "India", "ਸੂਬਾ": "state",
        "ਸੂਬੇ": "state", "ਜ਼ਿਲ੍ਹਾ": "district", "ਜ਼ਿਲ੍ਹੇ": "district", "ਪਿੰਡ": "village", "ਮੰਡੀ": "market (mandi)",
    },
    "institution": {
        "ਯੂਨੀਵਰਸਿਟੀ": "university", "ਐਗਰੀਕਲਚਰਲ": "agricultural", "ਕਿਸਾਨ": "farmer", "ਕਿਸਾਨਾਂ": "farmers",
        "ਕਿਸਾਨ ਮੇਲਾ": "farmers' fair (kisan mela)", "ਮੇਲਾ": "fair", "ਕ੍ਰਿਸ਼ੀ ਵਿਗਿਆਨ ਕੇਂਦਰ": "Krishi Vigyan Kendra",
        "ਕੇਂਦਰ": "centre", "ਵਿਗਿਆਨੀ": "scientist", "ਮਾਹਿਰ": "expert", "ਮਾਹਿਰਾਂ": "experts", "ਖੋਜ": "research",
        "ਪਸਾਰ": "extension", "ਸਰਕਾਰ": "government", "ਵਿਭਾਗ": "department", "ਚੰਗੀ ਖੇਤੀ": "Changi Kheti (PAU monthly)",
        "ਰਸਾਲਾ": "magazine", "ਮਾਸਿਕ": "monthly", "ਸੰਪਾਦਕ": "editor",
    },
}



def nfc(text: str) -> str:
    """Normalise so nukta letters (e.g. ਸ਼, ਜ਼) always use one representation."""
    return unicodedata.normalize("NFC", text)


LEXICON: Dict[str, Tuple[str, str]] = {
    nfc(term): (english, category)
    for category, terms in _LEXICON_BY_CATEGORY.items()
    for term, english in terms.items()
}
PHRASES = sorted((t for t in LEXICON if " " in t), key=len, reverse=True)

STOPWORDS = frozenset(nfc("""
ਦਾ ਦੇ ਦੀ ਦੀਆਂ ਦਿਆਂ ਨੂੰ ਨੇ ਤੇ ਤੋਂ ਵਿੱਚ ਵਿਚ ਵਿੱਚੋਂ ਵਿਚੋਂ ਅਤੇ ਜਾਂ ਹੈ ਹਨ ਸੀ ਸਨ ਹੋ ਹੋਣ ਹੋਵੇ ਹੋਇਆ ਹੋਈ ਹੋਏ ਹੀ ਵੀ ਕਿ ਜੋ ਇਹ
ਇਸ ਇਨ੍ਹਾਂ ਇਹਨਾਂ ਉਹ ਉਸ ਉਨ੍ਹਾਂ ਉਹਨਾਂ ਲਈ ਨਾਲ ਕਰ ਕਰਨ ਕਰੋ ਕਰਕੇ ਕਰਨਾ ਕਰਨੀ ਕਰਦੇ ਕਰਦਾ ਕੇ ਕੀਤਾ ਕੀਤੀ ਕੀਤੇ ਜਾ ਜਾਂਦਾ ਜਾਂਦੀ
ਜਾਂਦੇ ਜਾਵੇ ਜਾਣ ਗਿਆ ਗਈ ਗਏ ਰਹੇ ਰਿਹਾ ਰਹੀ ਰਹਿੰਦਾ ਰਹਿੰਦੀ ਤਾਂ ਪਰ ਜੇ ਜੇਕਰ ਜਦੋਂ ਜਿਵੇਂ ਜਿਸ ਜਿਨ੍ਹਾਂ ਕੋਈ ਕੁਝ ਕੁੱਝ ਸਭ ਹਰ ਆਪਣੇ
ਆਪਣੀ ਆਪਣਾ ਇੱਕ ਇਕ ਦੋ ਤਿੰਨ ਨਹੀਂ ਨਹੀ ਨਾ ਹੁਣ ਬਾਅਦ ਪਹਿਲਾਂ ਉੱਤੇ ਉੱਪਰ ਹੇਠ ਵੱਲ ਤੱਕ ਤਕ ਕਈ ਬਹੁਤ ਵੱਧ ਘੱਟ ਵਧੇਰੇ ਜ਼ਿਆਦਾ
ਸਗੋਂ ਇਸੇ ਉੱਥੇ ਇੱਥੇ ਜਿੱਥੇ ਕਿਉਂਕਿ ਦੌਰਾਨ ਅਨੁਸਾਰ ਰਾਹੀਂ ਵਾਲੇ ਵਾਲੀ ਵਾਲਾ ਵਾਲੀਆਂ ਸਕਦਾ ਸਕਦੀ ਸਕਦੇ ਚਾਹੀਦਾ ਚਾਹੀਦੀ ਚਾਹੀਦੇ
ਦਿੱਤਾ ਦਿੱਤੀ ਦਿੱਤੇ ਲੈ ਲੈਣ ਦੇਣ ਦੇਣਾ ਦੇਣੀ ਪਾ ਪਾਉਣ ਆਦਿ ਡਾ ਸ੍ਰੀ ਸ ਜੀ ਹੋਰ ਬਾਰੇ ਵਜੋਂ ਸਮੇਂ ਸਮੇ ਤਰ੍ਹਾਂ ਕਿਸੇ ਜਿਹੜੇ ਜਿਹੜੀ ਪੀ ਏ ਯੂ ਵੱਲੋਂ ਸਿੰਘ ਕੀਤੀਆਂ ਕੌਰ
""").split())

_SUFFIXES = ("ੀਆਂ", "ਿਆਂ", "ਾਂ", "ੋਂ", "ਾ", "ੇ", "ੀ", "ੋ", "ਂ")


def lookup(term: str) -> Optional[Tuple[str, str]]:
    """Glossary lookup: exact form first, then with one inflectional ending removed or swapped."""
    term = nfc(term)
    if term in LEXICON:
        return LEXICON[term]
    for suffix in _SUFFIXES:
        if term.endswith(suffix) and len(term) - len(suffix) >= 2:
            stem = term[: -len(suffix)]
            for candidate in (stem, stem + "ਾ", stem + "ੀ"):
                if candidate in LEXICON:
                    return LEXICON[candidate]
    return None


# ---------------------------------------------------------------------------
# Legacy ASCII-font Punjabi -> Unicode (AnmolLipi / GurbaniLipi / GurbaniAkhar family)
# ---------------------------------------------------------------------------
LEGACY_FONT_RE = re.compile(r"gurbani|anmol|gurmukhi|akhar|(^|[+\-_ ])gur($|[+\-_ ])|drchatrik|satluj|asees|amrlipi", re.I)

_BASE = {
    "a": "ੳ", "A": "ਅ", "e": "ੲ", "E": "ਓ", "s": "ਸ", "h": "ਹ", "k": "ਕ", "K": "ਖ", "g": "ਗ", "G": "ਘ",
    "|": "ਙ", "c": "ਚ", "C": "ਛ", "j": "ਜ", "J": "ਝ", "\\": "ਞ", "t": "ਟ", "T": "ਠ", "f": "ਡ", "F": "ਢ",
    "x": "ਣ", "q": "ਤ", "Q": "ਥ", "d": "ਦ", "D": "ਧ", "n": "ਨ", "p": "ਪ", "P": "ਫ", "b": "ਬ", "B": "ਭ",
    "m": "ਮ", "X": "ਯ", "r": "ਰ", "l": "ਲ", "v": "ਵ", "V": "ੜ", "S": "ਸ਼", "^": "ਖ਼", "Z": "ਗ਼", "z": "ਜ਼",
    "&": "ਫ਼", "L": "ਲ਼", "ƒ": "ਨੂੰ",
}
_SIGNS = {
    "w": "ਾ", "W": "ਾਂ", "I": "ੀ", "u": "ੁ", "ü": "ੁ", "U": "ੂ", "¨": "ੂ", "y": "ੇ", "Y": "ੈ", "o": "ੋ",
    "O": "ੌ", "M": "ੰ", "µ": "ੰ", "N": "ਂ", "ˆ": "ਂ", "~": "ੱ", "`": "ੱ", "R": "੍ਰ", "®": "੍ਰ", "H": "੍ਹ",
    "Í": "੍ਵ", "´": "੍ਯ", "æ": "਼", "[": "।", "]": "॥",
}
_CARRIERS = [  # independent vowels are typed as carrier + sign
    ("AW", "ਆਂ"), ("Aw", "ਆ"), ("AY", "ਐ"), ("AO", "ਔ"), ("au", "ਉ"), ("aU", "ਊ"), ("eI", "ਈ"), ("ey", "ਏ"),
]
_SUBJOINED = "RH®Í´"
_BASE = {k: nfc(v) for k, v in _BASE.items()}
_CHAR_MAP = {**_BASE, **_SIGNS}


def legacy_to_unicode(text: str) -> str:
    """
    Convert legacy-font Punjabi to Unicode Gurmukhi. In these fonts the sihari ("i") is typed
    before its consonant, so it is moved after the consonant (and any subjoined letter).
    Digits, punctuation and whitespace pass through unchanged.
    """
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        two = text[i : i + 2]
        if two == "ie":  # ਇ
            out.append("ਇ")
            i += 2
            continue
        if ch == "i" and i + 1 < n and text[i + 1] in _BASE:
            j = i + 2
            while j < n and text[j] in _SUBJOINED:
                j += 1
            out.append("".join(_CHAR_MAP[c] for c in text[i + 1 : j]) + "ਿ")
            i = j
            continue
        carrier = next((uni for asc, uni in _CARRIERS if two == asc), None)
        if carrier:
            out.append(carrier)
            i += 2
            continue
        out.append(_CHAR_MAP.get(ch, ch))
        i += 1
    result = "".join(out)
    # Canonical order: addak/tippi/bindi follow the vowel sign, not the other way round.
    result = re.sub(r"([ੱੰਂ])([ਾ-ੌ])", r"\2\1", result)
    return nfc(result)


# ---------------------------------------------------------------------------
# Romanisation (reading aid for terms the glossary does not cover)
# ---------------------------------------------------------------------------
_ROM_CONS = {
    "ਸ": "s", "ਹ": "h", "ਕ": "k", "ਖ": "kh", "ਗ": "g", "ਘ": "gh", "ਙ": "ng", "ਚ": "ch", "ਛ": "chh", "ਜ": "j",
    "ਝ": "jh", "ਞ": "ny", "ਟ": "t", "ਠ": "th", "ਡ": "d", "ਢ": "dh", "ਣ": "n", "ਤ": "t", "ਥ": "th", "ਦ": "d",
    "ਧ": "dh", "ਨ": "n", "ਪ": "p", "ਫ": "ph", "ਬ": "b", "ਭ": "bh", "ਮ": "m", "ਯ": "y", "ਰ": "r", "ਲ": "l",
    "ਵ": "v", "ੜ": "r", "ਸ਼": "sh", "ਖ਼": "kh", "ਗ਼": "g", "ਜ਼": "z", "ਫ਼": "f", "ਲ਼": "l",
}
_ROM_CONS = {nfc(k): v for k, v in _ROM_CONS.items()}
_ROM_SIGNS = {"ਾ": "aa", "ਿ": "i", "ੀ": "ee", "ੁ": "u", "ੂ": "oo", "ੇ": "e", "ੈ": "ai", "ੋ": "o", "ੌ": "au"}
_ROM_VOWELS = {"ਅ": "a", "ਆ": "aa", "ਇ": "i", "ਈ": "ee", "ਉ": "u", "ਊ": "oo", "ਏ": "e", "ਐ": "ai", "ਓ": "o", "ਔ": "au"}


def romanize(word: str) -> str:
    out = []
    chars = list(nfc(word))
    # fold nukta into the consonant
    folded = []
    for ch in chars:
        if ch == "਼" and folded and folded[-1] + ch in _ROM_CONS:
            folded[-1] = folded[-1] + ch
        else:
            folded.append(ch)
    n = len(folded)
    for idx, ch in enumerate(folded):
        nxt = folded[idx + 1] if idx + 1 < n else ""
        if ch in _ROM_CONS:
            out.append(_ROM_CONS[ch])
            is_last = idx == n - 1
            if nxt not in _ROM_SIGNS and nxt != "੍" and not is_last:
                out.append("a")
        elif ch in _ROM_SIGNS:
            out.append(_ROM_SIGNS[ch])
        elif ch in _ROM_VOWELS:
            out.append(_ROM_VOWELS[ch])
        elif ch in "ੰਂ":
            out.append("n")
        # addak, virama and anything else carry no separate sound here
    return "".join(out)

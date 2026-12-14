"""Google Translate word lookup & grammatical identity service with SQLite caching."""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable

import requests

from cholopori.config import DEFAULT_OLLAMA_BASE_URL, DEFAULT_OLLAMA_MODEL
from cholopori.database import DatabaseManager
from cholopori.models import WordLookupResult

_GT_ENDPOINT = "https://translate.googleapis.com/translate_a/single"
_MYMEMORY_ENDPOINT = "https://api.mymemory.translated.net/get"
_WORD_EXTRACT_RE = re.compile(r"[A-Za-z]+(?:[-'\u2019][A-Za-z]+)*")

WordLookupHttpGetFn = Callable[
    [str, dict[str, Any], float | tuple[float, float]], requests.Response
]
WordLookupHttpPostFn = Callable[
    [str, dict[str, Any], dict[str, Any], float | tuple[float, float]], requests.Response
]
OllamaPostFn = Callable[
    [str, dict[str, Any], float | tuple[float, float]], requests.Response
]


def _is_valid_bangla_text(text: str) -> bool:
    """
    Return True when `text` contains Bengali script and is free of hallucinated
    CJK or Devanagari characters occasionally emitted by small local LLMs.
    """
    if not text or not text.strip():
        return False
    has_bangla = False
    for ch in text:
        code = ord(ch)
        if 0x0980 <= code <= 0x09FF:
            has_bangla = True
        elif (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3040 <= code <= 0x30FF
            or 0x0900 <= code <= 0x097F
        ):
            return False
    return has_bangla

# Built-in offline core dictionary for highest-frequency English words so hovering
# common words works instantaneously with zero network requests.
_OFFLINE_CORE_DICT: dict[str, tuple[str, str]] = {
    # Articles & Determiners
    "the": ("টি / টা", "Definite Article"),
    "a": ("একটি", "Indefinite Article"),
    "an": ("একটি", "Indefinite Article"),
    "this": ("এই", "Demonstrative Pronoun"),
    "that": ("সেই / যে", "Demonstrative Pronoun"),
    "these": ("এগুলো", "Demonstrative Pronoun"),
    "those": ("সেগুলো", "Demonstrative Pronoun"),
    "each": ("প্রতিটি", "Determiner"),
    "every": ("প্রতিটি / প্রত্যেক", "Determiner"),
    "some": ("কিছু", "Determiner"),
    "any": ("কোনো / যেকোনো", "Determiner"),
    "many": ("অনেক", "Determiner"),
    "much": ("অনেক / বেশি", "Determiner"),
    "more": ("আরও / বেশি", "Adverb"),
    "most": ("সবচেয়ে / অধিকাংশ", "Adverb"),
    "few": ("অল্প / কয়েকটি", "Determiner"),
    "several": ("কয়েকটি", "Determiner"),
    "all": ("সব / সকল", "Determiner"),
    "both": ("উভয়", "Determiner"),
    "no": ("না / কোনো", "Determiner"),
    "other": ("অন্য", "Adjective"),
    "another": ("আরেকটি", "Determiner"),
    "such": ("এমন", "Determiner"),
    # Pronouns
    "i": ("আমি", "Personal Pronoun"),
    "me": ("আমাকে", "Personal Pronoun"),
    "you": ("আপনি / তুমি", "Personal Pronoun"),
    "he": ("সে / তিনি", "Personal Pronoun"),
    "him": ("তাকে", "Personal Pronoun"),
    "she": ("সে / তিনি", "Personal Pronoun"),
    "her": ("তার / তাকে", "Personal Pronoun"),
    "it": ("এটি / এটা", "Personal Pronoun"),
    "we": ("আমরা", "Personal Pronoun"),
    "us": ("আমাদেরকে", "Personal Pronoun"),
    "they": ("তারা", "Personal Pronoun"),
    "them": ("তাদেরকে", "Personal Pronoun"),
    "my": ("আমার", "Possessive Pronoun"),
    "your": ("আপনার / তোমার", "Possessive Pronoun"),
    "his": ("তার", "Possessive Pronoun"),
    "its": ("এর", "Possessive Pronoun"),
    "our": ("আমাদের", "Possessive Pronoun"),
    "their": ("তাদের", "Possessive Pronoun"),
    "who": ("কে / যিনি", "Relative Pronoun"),
    "whom": ("কাকে / যাকে", "Relative Pronoun"),
    "whose": ("কার / যার", "Relative Pronoun"),
    "which": ("কোনটি / যা", "Relative Pronoun"),
    "what": ("কী / যা", "Pronoun"),
    "myself": ("নিজে", "Reflexive Pronoun"),
    "yourself": ("নিজে", "Reflexive Pronoun"),
    "himself": ("সে নিজে", "Reflexive Pronoun"),
    "herself": ("সে নিজে", "Reflexive Pronoun"),
    "itself": ("নিজেই", "Reflexive Pronoun"),
    "themselves": ("তারা নিজেরা", "Reflexive Pronoun"),
    # Prepositions
    "in": ("মধ্যে / ভিতরে", "Preposition"),
    "on": ("উপরে / ওপর", "Preposition"),
    "at": ("তে / প্রতি", "Preposition"),
    "to": ("প্রতি / তে", "Preposition"),
    "for": ("জন্য", "Preposition"),
    "of": ("এর / র", "Preposition"),
    "by": ("দ্বারা / দিয়ে", "Preposition"),
    "with": ("সাথে / সঙ্গে", "Preposition"),
    "from": ("থেকে / হতে", "Preposition"),
    "about": ("সম্পর্কে / প্রায়", "Preposition"),
    "into": ("মধ্যে / ভিতরে", "Preposition"),
    "over": ("উপর দিয়ে / বেশি", "Preposition"),
    "under": ("নিচে / অধীনে", "Preposition"),
    "between": ("মধ্যে / মাঝে", "Preposition"),
    "through": ("মাধ্যমে / মধ্য দিয়ে", "Preposition"),
    "during": ("সময়ে / চলাকালীন", "Preposition"),
    "before": ("আগে / পূর্বে", "Preposition"),
    "after": ("পরে", "Preposition"),
    "above": ("উপরে", "Preposition"),
    "below": ("নিচে", "Preposition"),
    "across": ("জুড়ে / অপর পাশে", "Preposition"),
    "behind": ("পিছনে", "Preposition"),
    "beyond": ("বাইরে / অতিক্রম করে", "Preposition"),
    "within": ("ভিতরে / মধ্যে", "Preposition"),
    "without": ("ছাড়া / ব্যতীত", "Preposition"),
    "among": ("মধ্যে", "Preposition"),
    "against": ("বিরুদ্ধে", "Preposition"),
    "around": ("চারপাশে / প্রায়", "Preposition"),
    "towards": ("দিকে", "Preposition"),
    "toward": ("দিকে", "Preposition"),
    "despite": ("সত্ত্বেও", "Preposition"),
    "until": ("পর্যন্ত", "Preposition"),
    # Conjunctions
    "and": ("এবং / ও", "Coordinating Conjunction"),
    "but": ("কিন্তু", "Coordinating Conjunction"),
    "or": ("বা / অথবা", "Coordinating Conjunction"),
    "nor": ("না / এবং না", "Coordinating Conjunction"),
    "yet": ("তবুও / এখনো", "Coordinating Conjunction"),
    "so": ("তাই / সুতরাং", "Coordinating Conjunction"),
    "although": ("যদিও", "Subordinating Conjunction"),
    "though": ("যদিও", "Subordinating Conjunction"),
    "because": ("কারণ", "Subordinating Conjunction"),
    "since": ("যেহেতু / থেকে", "Subordinating Conjunction"),
    "unless": ("যদি না", "Subordinating Conjunction"),
    "whereas": ("অথচ / যেখানে", "Subordinating Conjunction"),
    "while": ("যখন / যদিও", "Subordinating Conjunction"),
    "if": ("যদি", "Subordinating Conjunction"),
    "whether": ("কিনা", "Subordinating Conjunction"),
    "however": ("তবে / যাইহোক", "Subordinating Conjunction"),
    "therefore": ("অতএব / তাই", "Subordinating Conjunction"),
    "moreover": ("তাছাড়া / অধিকন্তু", "Subordinating Conjunction"),
    "furthermore": ("উপরন্তু / আরও", "Subordinating Conjunction"),
    "meanwhile": ("ইতিমধ্যে / এদিকে", "Subordinating Conjunction"),
    "nevertheless": ("তা সত্ত্বেও", "Subordinating Conjunction"),
    "otherwise": ("অন্যথায়", "Subordinating Conjunction"),
    # Copulative, Modal & Auxiliary Verbs
    "be": ("হওয়া", "Copulative Verb"),
    "am": ("হই / আছি", "Copulative Verb"),
    "is": ("হয় / আছে", "Copulative Verb"),
    "are": ("হয় / আছে", "Copulative Verb"),
    "was": ("ছিল / ছিলেন", "Copulative Verb"),
    "were": ("ছিল / ছিলেন", "Copulative Verb"),
    "been": ("হয়েছে", "Copulative Verb"),
    "being": ("হচ্ছে / সত্তা", "Copulative Verb"),
    "seem": ("মনে হওয়া", "Copulative Verb"),
    "seems": ("মনে হয়", "Copulative Verb"),
    "seemed": ("মনে হয়েছিল", "Copulative Verb"),
    "become": ("হয়ে ওঠা / পরিণত হওয়া", "Copulative Verb"),
    "becomes": ("হয়ে ওঠে / পরিণত হয়", "Copulative Verb"),
    "became": ("হয়ে উঠল / পরিণত হলো", "Copulative Verb"),
    "appear": ("মনে হওয়া / উপস্থিত হওয়া", "Copulative Verb"),
    "remain": ("থাকা / বজায় থাকা", "Copulative Verb"),
    "remains": ("রয়েছে / থাকে", "Copulative Verb"),
    "stay": ("থাকা", "Copulative Verb"),
    "feel": ("অনুভব করা", "Copulative Verb"),
    "look": ("দেখানো / তাকানো", "Copulative Verb"),
    "can": ("পারা", "Modal Verb"),
    "could": ("পারত / পারা যেত", "Modal Verb"),
    "may": ("পারে / হতে পারে", "Modal Verb"),
    "might": ("হতে পারে", "Modal Verb"),
    "must": ("অবশ্যই", "Modal Verb"),
    "shall": ("হবে", "Modal Verb"),
    "should": ("উচিত", "Modal Verb"),
    "will": ("হবে / করবে", "Modal Verb"),
    "would": ("করত / হতো", "Modal Verb"),
    "do": ("করা", "Auxiliary Verb"),
    "does": ("করে", "Auxiliary Verb"),
    "did": ("করেছিল", "Auxiliary Verb"),
    "have": ("আছে / থাকা", "Auxiliary Verb"),
    "has": ("আছে / হয়েছে", "Auxiliary Verb"),
    "had": ("ছিল / হয়েছিল", "Auxiliary Verb"),
    # Common Adverbs & High-Frequency Editorial Words
    "not": ("না / নয়", "Adverb"),
    "only": ("শুধু / শুধুমাত্র", "Adverb"),
    "also": ("এছাড়াও / আরও", "Adverb"),
    "often": ("প্রায়ই", "Adverb"),
    "always": ("সর্বদা / সবসময়", "Adverb"),
    "never": ("কখনো না", "Adverb"),
    "sometimes": ("মাঝে মাঝে", "Adverb"),
    "usually": ("সাধারণত", "Adverb"),
    "frequently": ("ঘন ঘন / প্রায়শই", "Adverb"),
    "gradually": ("ধীরে ধীরে", "Adverb"),
    "rarely": ("খুব কমই / কদাচিৎ", "Adverb"),
    "very": ("খুব", "Adverb"),
    "even": ("এমনকি", "Adverb"),
    "still": ("এখনো / তবুও", "Adverb"),
    "already": ("ইতিমধ্যেই", "Adverb"),
    "now": ("এখন", "Adverb"),
    "then": ("তখন / তারপর", "Adverb"),
    "here": ("এখানে", "Adverb"),
    "there": ("সেখানে", "Adverb"),
    "when": ("যখন / কখন", "Adverb"),
    "where": ("যেখানে / কোথায়", "Adverb"),
    "why": ("কেন", "Adverb"),
    "how": ("কীভাবে / কেমন", "Adverb"),
    "well": ("ভালোভাবে", "Adverb"),
    "rather": ("বরং", "Adverb"),
    "instead": ("পরিবর্তে", "Adverb"),
    "together": ("একসাথে", "Adverb"),
    "quickly": ("দ্রুত", "Adverb"),
    "slowly": ("ধীরে", "Adverb"),
    "morning": ("সকাল", "Noun"),
    "city": ("শহর", "Noun"),
    "world": ("বিশ্ব / পৃথিবী", "Noun"),
    "news": ("সংবাদ / খবর", "Noun"),
    "reader": ("পাঠক", "Noun"),
    "readers": ("পাঠক / পাঠকরা", "Noun"),
    "reading": ("পড়া", "Noun / Verb"),
    "read": ("পড়া", "Verb"),
    "book": ("বই", "Noun"),
    "books": ("বইগুলো", "Noun"),
    "word": ("শব্দ", "Noun"),
    "words": ("শব্দগুলো", "Noun"),
    "sentence": ("বাক্য", "Noun"),
    "paragraph": ("অনুচ্ছেদ", "Noun"),
    "article": ("প্রবন্ধ / নিবন্ধ", "Noun"),
    "language": ("ভাষা", "Noun"),
    "meaning": ("অর্থ", "Noun"),
    "context": ("প্রসঙ্গ / প্রেক্ষাপট", "Noun"),
    "student": ("শিক্ষার্থী", "Noun"),
    "students": ("শিক্ষার্থীরা", "Noun"),
    "people": ("মানুষ / জনগণ", "Noun"),
    "person": ("ব্যক্তি", "Noun"),
    "time": ("সময়", "Noun"),
    "day": ("দিন", "Noun"),
    "year": ("বছর", "Noun"),
    "years": ("বছর", "Noun"),
    "country": ("দেশ", "Noun"),
    "government": ("সরকার", "Noun"),
    "public": ("জনসাধারণ / সরকারি", "Adjective / Noun"),
    "health": ("স্বাস্থ্য", "Noun"),
    "education": ("শিক্ষা", "Noun"),
    "knowledge": ("জ্ঞান", "Noun"),
    "freedom": ("স্বাধীনতা", "Noun"),
    "research": ("গবেষণা", "Noun"),
    "report": ("প্রতিবেদন", "Noun"),
    "policy": ("নীতি / নীতিমালা", "Noun"),
    "problem": ("সমস্যা", "Noun"),
    "solution": ("সমাধান", "Noun"),
    "system": ("ব্যবস্থা / পদ্ধতি", "Noun"),
    "development": ("উন্নয়ন", "Noun"),
    "environment": ("পরিবেশ", "Noun"),
    "climate": ("জলবায়ু", "Noun"),
    "water": ("পানি / জল", "Noun"),
    "food": ("খাদ্য / খাবার", "Noun"),
    "economic": ("অর্থনৈতিক", "Adjective"),
    "social": ("সামাজিক", "Adjective"),
    "important": ("গুরুত্বপূর্ণ", "Adjective"),
    "good": ("ভালো", "Adjective"),
    "new": ("নতুন", "Adjective"),
    "old": ("পুরানো", "Adjective"),
    "large": ("বড়", "Adjective"),
    "small": ("ছোট", "Adjective"),
    "long": ("দীর্ঘ", "Adjective"),
    "short": ("সংক্ষিপ্ত / ছোট", "Adjective"),
    "natural": ("স্বাভাবিক / প্রাকৃতিক", "Adjective"),
    "simple": ("সহজ / সরল", "Adjective"),
    "true": ("সত্য / প্রকৃত", "Adjective"),
    "familiar": ("পরিচিত", "Adjective"),
    "make": ("তৈরি করা / করা", "Verb"),
    "take": ("নেওয়া", "Verb"),
    "give": ("দেওয়া", "Verb"),
    "turn": ("ঘোরা / পরিণত হওয়া", "Verb"),
    "understand": ("বোঝা", "Verb"),
    "learn": ("শেখা", "Verb"),
    "teach": ("শেখানো", "Verb"),
    "teaches": ("শেখায়", "Verb"),
    "work": ("কাজ করা / কাজ", "Verb / Noun"),
    "works": ("কাজ করে", "Verb"),
    "use": ("ব্যবহার করা", "Verb"),
    "find": ("খুঁজে পাওয়া", "Verb"),
    "know": ("জানা", "Verb"),
    "think": ("চিন্তা করা / ভাবা", "Verb"),
    "see": ("দেখা", "Verb"),
    "come": ("আসা", "Verb"),
    "go": ("যাওয়া", "Verb"),
    "get": ("পাওয়া", "Verb"),
    "need": ("প্রয়োজন হওয়া", "Verb"),
    "try": ("চেষ্টা করা", "Verb"),
    "help": ("সাহায্য করা", "Verb"),
    "show": ("দেখানো", "Verb"),
    "change": ("পরিবর্তন করা", "Verb"),
    "changing": ("পরিবর্তনশীল", "Adjective / Verb"),
}


def _en_base_candidates(word: str) -> list[str]:
    """Return likely English base/lemma candidates for offline stem fallback."""
    low = word.strip().lower()
    if len(low) <= 3:
        return []
    candidates: list[str] = []
    if low.endswith(("'s", "\u2019s")) and len(low) > 3:
        candidates.append(low[:-2])
    if low.endswith("ies") and len(low) > 4:
        candidates.append(low[:-3] + "y")
    if low.endswith("es") and len(low) > 4:
        candidates.append(low[:-2])
    if low.endswith("s") and not low.endswith("ss") and len(low) > 4:
        candidates.append(low[:-1])
    if low.endswith("ied") and len(low) > 4:
        candidates.append(low[:-3] + "y")
    if low.endswith("ed") and len(low) > 4:
        candidates.append(low[:-2])
        candidates.append(low[:-1])
    if low.endswith("ing") and len(low) > 5:
        candidates.append(low[:-3])
        candidates.append(low[:-3] + "e")
    return [c for c in dict.fromkeys(candidates) if c and c != low]

# ---------------------------------------------------------------------------
# Grammatical Classification Knowledge Tables
# ---------------------------------------------------------------------------

_COPULATIVE_VERBS = {
    "be", "am", "is", "are", "was", "were", "been", "being",
    "seem", "seems", "seemed", "seeming",
    "become", "becomes", "became", "becoming",
    "appear", "appears", "appeared",
    "remain", "remains", "remained",
    "stay", "stays", "stayed",
    "feel", "feels", "felt",
    "look", "looks", "looked",
    "sound", "sounds", "sounded",
    "taste", "tastes", "tasted",
    "smell", "smells", "smelled",
    "prove", "proves", "proved",
}

_MODAL_VERBS = {
    "can", "could", "may", "might", "must", "shall", "should", "will", "would", "ought",
}

_AUXILIARY_VERBS = {
    "do", "does", "did", "have", "has", "had",
}

_DEFINITE_ARTICLES = {"the"}
_INDEFINITE_ARTICLES = {"a", "an"}

_PERSONAL_PRONOUNS = {
    "i", "me", "you", "he", "him", "she", "her", "it", "we", "us", "they", "them",
}
_POSSESSIVE_PRONOUNS = {
    "my", "mine", "your", "yours", "his", "hers", "its", "our", "ours", "their", "theirs",
}
_DEMONSTRATIVE_PRONOUNS = {"this", "that", "these", "those"}
_RELATIVE_PRONOUNS = {"who", "whom", "whose", "which", "whoever", "whichever"}
_REFLEXIVE_PRONOUNS = {
    "myself", "yourself", "himself", "herself", "itself", "ourselves", "yourselves", "themselves",
}

_PREPOSITIONS = {
    "in", "on", "at", "to", "for", "of", "by", "with", "from", "about", "into", "over",
    "under", "between", "through", "during", "before", "after", "above", "below", "across",
    "behind", "beyond", "within", "without", "among", "against", "towards", "toward",
    "upon", "around", "near", "beside", "beneath", "despite", "except", "until", "till",
}

_COORDINATING_CONJUNCTIONS = {"and", "but", "or", "nor", "yet", "so"}
_SUBORDINATING_CONJUNCTIONS = {
    "although", "though", "because", "since", "unless", "whereas", "while", "if",
    "whether", "whenever", "wherever", "nevertheless", "however", "therefore", "moreover",
    "furthermore", "meanwhile", "nonetheless", "otherwise",
}

_CLOSED_COMPOUND_NOUNS = {
    "airport", "armchair", "backdrop", "background", "backpack", "bandwidth", "baseball",
    "basketball", "bathroom", "bedroom", "benchmark", "birthday", "blackboard", "blueprint",
    "bookmark", "bookshelf", "bookstore", "brainstorm", "breakfast", "breakthrough",
    "broadcast", "businesswoman", "businessman", "butterfly", "byline", "childhood",
    "classroom", "coastline", "copyright", "countryside", "courthouse", "crackdown",
    "crossroads", "database", "daylight", "deadline", "downfall", "downpour", "downtown",
    "drawback", "earthquake", "eyewitness", "farmland", "feedback", "firefighter",
    "firewall", "fisherman", "flashlight", "floodplain", "football", "footprint",
    "forecast", "framework", "freelance", "friendship", "gateway", "grassroots",
    "greenhouse", "gridlock", "groundwork", "guideline", "handbook", "handshake",
    "hardware", "headline", "headquarters", "healthcare", "heartbreak", "highway",
    "homeland", "homework", "household", "housework", "keyboard", "keynote", "landmark",
    "landscape", "lawmaker", "lawsuit", "leadership", "lifetime", "lifestyle", "lighthouse",
    "lockdown", "mainstream", "marketplace", "masterpiece", "milestone", "moonlight",
    "mouthpiece", "neighborhood", "neighbourhood", "network", "newsroom", "newspaper",
    "nightmare", "notebook", "outbreak", "outcome", "outlook", "output", "outreach",
    "oversight", "overtime", "paperwork", "passport", "pathway", "paycheck", "playground",
    "policymaker", "postscript", "powerhouse", "rainfall", "railway", "raincoat",
    "roadmap", "roommate", "runway", "safeguard", "salesperson", "schoolboy", "schoolgirl",
    "screenshot", "seafood", "seashore", "setback", "shipyard", "shortage", "shortfall",
    "shortcut", "showdown", "sidewalk", "skyline", "skyscraper", "smartphone", "snapshot",
    "snowfall", "software", "spotlight", "spokesperson", "spokesman", "spokeswoman",
    "spreadsheet", "stakeholder", "standpoint", "starlight", "stepmother", "stepfather",
    "stockpile", "storyteller", "streetcar", "sunlight", "sunrise", "sunset", "sunshine",
    "supermarket", "tablecloth", "takeaway", "taxpayer", "teammate", "teamwork",
    "textbook", "threshold", "thunderstorm", "timeline", "timetable", "toothpaste",
    "touchstone", "township", "trademark", "tradeoff", "turnout", "turnover", "underdog",
    "underground", "underpass", "undertaking", "upbringing", "upgrade", "upheaval",
    "upkeep", "upshot", "upturn", "viewpoint", "warehouse", "warfare", "watchword",
    "waterfall", "waterfront", "watermark", "watershed", "waterway", "wavelength",
    "website", "weekday", "weekend", "weightlifting", "welfare", "wellspring", "wheelchair",
    "wildfire", "wildlife", "windmill", "windshield", "widespread", "workforce", "workload",
    "workplace", "workshop", "workspace", "worldview", "worldwide", "wristwatch", "yearbook",
}

_GT_POS_DISPLAY = {
    "noun": "Noun",
    "verb": "Verb",
    "adjective": "Adjective",
    "adverb": "Adverb",
    "pronoun": "Pronoun",
    "preposition": "Preposition",
    "conjunction": "Conjunction",
    "interjection": "Interjection",
    "exclamation": "Interjection",
    "article": "Article",
    "determiner": "Determiner",
    "abbreviation": "Abbreviation",
    "prefix": "Prefix",
    "suffix": "Suffix",
    "phrase": "Phrase",
}


def classify_grammatical_identity(
    word: str,
    gt_pos_tags: list[str] | None = None,
) -> str:
    """
    Determine a descriptive English grammatical identity for `word`
    (e.g., 'Compound Noun', 'Copulative Verb', 'Modal Verb', 'Adjective', etc.).
    """
    cleaned = word.strip()
    low = cleaned.lower()
    if not low:
        return "Word"

    # Strip possessive 's for base classification
    base_low = low[:-2] if low.endswith(("'s", "\u2019s")) and len(low) > 2 else low

    # Numeric tokens
    if base_low.replace(",", "").replace(".", "").isdigit():
        return "Numeral"

    # Closed-class & specialized grammatical categories
    if base_low in _DEFINITE_ARTICLES:
        return "Definite Article"
    if base_low in _INDEFINITE_ARTICLES:
        return "Indefinite Article"
    if base_low in _COPULATIVE_VERBS:
        return "Copulative Verb"
    if base_low in _MODAL_VERBS:
        return "Modal Verb"
    if base_low in _AUXILIARY_VERBS:
        return "Auxiliary Verb"
    if base_low in _REFLEXIVE_PRONOUNS:
        return "Reflexive Pronoun"
    if base_low in _POSSESSIVE_PRONOUNS:
        return "Possessive Pronoun"
    if base_low in _DEMONSTRATIVE_PRONOUNS:
        return "Demonstrative Pronoun"
    if base_low in _RELATIVE_PRONOUNS:
        return "Relative Pronoun"
    if base_low in _PERSONAL_PRONOUNS:
        return "Personal Pronoun"
    if base_low in _COORDINATING_CONJUNCTIONS:
        return "Coordinating Conjunction"
    if base_low in _SUBORDINATING_CONJUNCTIONS:
        return "Subordinating Conjunction"
    if base_low in _PREPOSITIONS:
        return "Preposition"

    # Normalize Google Translate POS tags
    normalized_pos: list[str] = []
    for raw_tag in gt_pos_tags or []:
        t = raw_tag.strip().lower()
        if t and t not in normalized_pos:
            normalized_pos.append(t)

    # Compound noun / compound adjective detection
    if "-" in base_low and len(base_low) > 3:
        if "adjective" in normalized_pos and "noun" not in normalized_pos:
            return "Compound Adjective"
        if "verb" in normalized_pos and "noun" not in normalized_pos:
            return "Compound Verb"
        return "Compound Noun"

    singular_candidate = base_low[:-1] if base_low.endswith("s") and len(base_low) > 5 else base_low
    if base_low in _CLOSED_COMPOUND_NOUNS or singular_candidate in _CLOSED_COMPOUND_NOUNS:
        return "Compound Noun"

    # Multi-word phrase check
    if " " in base_low:
        if normalized_pos and normalized_pos[0] == "noun":
            return "Compound Noun"
        if normalized_pos and normalized_pos[0] == "verb":
            return "Phrasal Verb"
        return "Phrase"

    # Use Google Translate dictionary POS tags if available
    if normalized_pos:
        primary = _GT_POS_DISPLAY.get(normalized_pos[0], normalized_pos[0].title())
        if len(normalized_pos) > 1:
            secondary = _GT_POS_DISPLAY.get(normalized_pos[1], normalized_pos[1].title())
            if secondary != primary:
                return f"{primary} / {secondary}"
        return primary

    # Offline morphological fallback when Google Translate dictionary POS is absent
    if base_low.endswith("ly") and len(base_low) > 4:
        return "Adverb"
    if base_low.endswith(("tion", "sion", "ment", "ness", "ity", "ship", "hood", "ism", "ist")):
        return "Noun"
    if base_low.endswith(("able", "ible", "ous", "ful", "less", "ive", "al", "ic")):
        return "Adjective"
    if base_low.endswith(("ize", "ise", "ify", "ate", "ing", "ed")):
        return "Verb"
    if cleaned[0].isupper() and cleaned[1:].islower():
        return "Proper Noun"
    return "Noun"


class WordLookupService:
    """
    Fetches Google Translate Bangla meaning and grammatical identity for a hovered
    English word, with instant in-memory and SQLite caching.
    """

    def __init__(
        self,
        db: DatabaseManager | None = None,
        http_get: WordLookupHttpGetFn | None = None,
        http_post: WordLookupHttpPostFn | None = None,
        timeout_seconds: float | tuple[float, float] = (2.5, 4.0),
        min_request_interval: float = 0.25,
        batch_pause_seconds: float = 0.9,
        ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL,
        ollama_model: str = DEFAULT_OLLAMA_MODEL,
        ollama_post: OllamaPostFn | None = None,
        enable_ollama_fallback: bool | None = None,
    ) -> None:
        self._db = db
        self._lock = threading.RLock()
        self._memory_cache: dict[str, WordLookupResult] = {}
        self._thread_local = threading.local()
        self._http_get: WordLookupHttpGetFn = http_get or self._default_get
        self._http_post: WordLookupHttpPostFn = http_post or self._default_post
        self._ollama_base_url = (ollama_base_url or DEFAULT_OLLAMA_BASE_URL).rstrip("/")
        self._ollama_model = ollama_model or DEFAULT_OLLAMA_MODEL
        self._ollama_post: OllamaPostFn = ollama_post or self._default_ollama_post
        if enable_ollama_fallback is not None:
            self._enable_ollama_fallback = bool(enable_ollama_fallback)
        else:
            # Keep mocked http_get-only unit tests isolated from live local Ollama
            self._enable_ollama_fallback = not (http_get is not None and ollama_post is None)
        self._timeout = timeout_seconds
        self._min_request_interval = max(0.0, float(min_request_interval))
        self._batch_pause_seconds = max(0.0, float(batch_pause_seconds))
        self._cooldown_until = 0.0
        self._ollama_unavailable_until = 0.0
        self._last_network_ts = 0.0
        self._in_flight_lock = threading.Lock()
        self._in_flight: dict[str, threading.Event] = {}

    def configure_ollama(self, base_url: str, model_name: str) -> None:
        """Update local Ollama endpoint/model and clear any transient outage backoff."""
        with self._lock:
            if base_url.strip():
                self._ollama_base_url = base_url.strip().rstrip("/")
            if model_name.strip():
                self._ollama_model = model_name.strip()
            self._ollama_unavailable_until = 0.0

    def _get_session(self) -> requests.Session:
        sess = getattr(self._thread_local, "session", None)
        if sess is None:
            sess = requests.Session()
            self._thread_local.session = sess
        return sess

    def _default_get(
        self, url: str, params: dict[str, Any], timeout: float | tuple[float, float]
    ) -> requests.Response:
        return self._get_session().get(
            url,
            params=params,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=timeout,
        )

    def _default_post(
        self,
        url: str,
        params: dict[str, Any],
        data: dict[str, Any],
        timeout: float | tuple[float, float],
    ) -> requests.Response:
        return self._get_session().post(
            url,
            params=params,
            data=data,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=timeout,
        )

    def _default_ollama_post(
        self,
        url: str,
        payload: dict[str, Any],
        timeout: float | tuple[float, float],
    ) -> requests.Response:
        return self._get_session().post(url, json=payload, timeout=timeout)

    def _throttle_network(self) -> None:
        if self._min_request_interval <= 0.0:
            return
        with self._lock:
            now = time.time()
            if self._last_network_ts > 0.0:
                elapsed = now - self._last_network_ts
                if elapsed < self._min_request_interval:
                    time.sleep(self._min_request_interval - elapsed)
            self._last_network_ts = time.time()

    def get_cached(self, word: str) -> WordLookupResult | None:
        """
        Return cached lookup result synchronously in 0ms if available
        (in-memory cache, SQLite cache, or built-in offline core dictionary).
        """
        cleaned = word.strip()
        key = cleaned.lower()
        if not key:
            return None

        with self._lock:
            if key in self._memory_cache:
                cached = self._memory_cache[key]
                return WordLookupResult(
                    word=cleaned,
                    bangla_meaning=cached.bangla_meaning,
                    grammatical_identity=cached.grammatical_identity,
                    extra_meanings=list(cached.extra_meanings),
                    from_cache=True,
                )

        if self._db is not None:
            row = self._db.get_word_details(key)
            if row:
                res = WordLookupResult(
                    word=cleaned,
                    bangla_meaning=row["bangla_meaning"],
                    grammatical_identity=row["grammatical_identity"],
                    extra_meanings=row["extra_meanings"],
                    from_cache=True,
                )
                with self._lock:
                    self._memory_cache[key] = res
                return res

        core = _OFFLINE_CORE_DICT.get(key)
        if core is not None:
            bn_meaning, grammar = core
            res = WordLookupResult(
                word=cleaned,
                bangla_meaning=bn_meaning,
                grammatical_identity=grammar,
                extra_meanings=[],
                from_cache=True,
            )
            with self._lock:
                self._memory_cache[key] = res
            return res

        return None

    def prefetch_words_for_text(self, english_text: str, *, max_words: int = 180) -> int:
        """
        Batch-prefetch Bangla meanings for uncached words in `english_text`.
        Tries newline-joined Google Translate POST batches first (60 words/request),
        and automatically hands off remaining words to local Ollama if Google is
        rate-limited or unavailable.
        """
        if not english_text or not english_text.strip():
            return 0

        extracted: list[str] = []
        seen: set[str] = set()
        for tok in _WORD_EXTRACT_RE.findall(english_text):
            low = tok.lower()
            if len(low) < 2 or low in seen:
                continue
            seen.add(low)
            extracted.append(low)
            if len(extracted) >= max_words:
                break

        if not extracted:
            return 0

        with self._lock:
            not_in_mem = [
                w
                for w in extracted
                if w not in self._memory_cache and w not in _OFFLINE_CORE_DICT
            ]

        if not not_in_mem:
            return 0

        db_cached: dict[str, dict[str, Any]] = {}
        if self._db is not None:
            db_cached = self._db.get_word_details_batch(not_in_mem)
            if db_cached:
                with self._lock:
                    for w_key, row in db_cached.items():
                        self._memory_cache[w_key] = WordLookupResult(
                            word=w_key,
                            bangla_meaning=row["bangla_meaning"],
                            grammatical_identity=row["grammatical_identity"],
                            extra_meanings=row["extra_meanings"],
                            from_cache=True,
                        )

        missing = [w for w in not_in_mem if w not in db_cached]
        if not missing:
            return 0

        newly_cached = 0
        fallback_words: list[str] = []
        post_timeout: float | tuple[float, float] = (
            (4.0, 10.0) if isinstance(self._timeout, tuple) else max(self._timeout, 10.0)
        )
        chunk_size = 60

        for idx in range(0, len(missing), chunk_size):
            if time.time() < self._cooldown_until:
                fallback_words.extend(missing[idx:])
                break
            chunk = missing[idx : idx + chunk_size]
            if idx > 0 and self._batch_pause_seconds > 0.0:
                time.sleep(self._batch_pause_seconds)

            try:
                resp = self._http_post(
                    _GT_ENDPOINT,
                    {"client": "gtx", "sl": "en", "tl": "bn", "dt": "t"},
                    {"q": "\n".join(chunk)},
                    post_timeout,
                )
            except Exception:
                fallback_words.extend(missing[idx:])
                break

            if resp.status_code == 429:
                with self._lock:
                    self._cooldown_until = time.time() + 300.0
                fallback_words.extend(missing[idx:])
                break
            if resp.status_code != 200:
                fallback_words.extend(chunk)
                continue

            try:
                payload = resp.json()
            except ValueError:
                fallback_words.extend(chunk)
                continue

            if not isinstance(payload, list) or not payload or not isinstance(payload[0], list):
                fallback_words.extend(chunk)
                continue

            joined = "".join(
                str(item[0])
                for item in payload[0]
                if isinstance(item, list) and item and isinstance(item[0], str)
            )
            lines = [ln.strip(" 。.,!?;:") for ln in joined.splitlines() if ln.strip()]
            if len(lines) != len(chunk):
                fallback_words.extend(chunk)
                continue

            batch_rows: list[tuple[str, str, str, list[str]]] = []
            for src_word, bn_text in zip(chunk, lines):
                cleaned_bn = bn_text.strip()
                if not cleaned_bn or cleaned_bn.lower() == src_word:
                    continue
                grammar = classify_grammatical_identity(src_word)
                res = WordLookupResult(
                    word=src_word,
                    bangla_meaning=cleaned_bn,
                    grammatical_identity=grammar,
                    extra_meanings=[],
                    from_cache=False,
                )
                with self._lock:
                    self._memory_cache[src_word] = res
                batch_rows.append((src_word, cleaned_bn, grammar, []))
                newly_cached += 1

            if batch_rows and self._db is not None:
                self._db.save_word_details_batch(batch_rows)

        if fallback_words and self._enable_ollama_fallback:
            newly_cached += self._batch_prefetch_via_ollama(fallback_words)

        return newly_cached

    def _batch_prefetch_via_ollama(self, words: list[str], *, max_words: int = 40) -> int:
        """Prefetch up to `max_words` uncached words in 10-word batches via local Ollama."""
        if not words or not self._enable_ollama_fallback:
            return 0
        if time.time() < self._ollama_unavailable_until:
            return 0

        url = f"{self._ollama_base_url}/api/chat"
        newly_cached = 0
        target_words = words[:max_words]
        chunk_size = 10

        for start in range(0, len(target_words), chunk_size):
            chunk = target_words[start : start + chunk_size]
            prompt = (
                f"Translate each English word below to Bangla on its own line in the exact same order "
                f"({len(chunk)} lines, Bengali script only, no numbering):\n\n" + "\n".join(chunk)
            )
            try:
                resp = self._ollama_post(
                    url,
                    {
                        "model": self._ollama_model,
                        "messages": [{"role": "user", "content": prompt}],
                        "stream": False,
                        "keep_alive": "15m",
                        "options": {"temperature": 0.0, "num_predict": 180},
                    },
                    (1.5, 25.0),
                )
            except requests.ConnectionError:
                with self._lock:
                    self._ollama_unavailable_until = time.time() + 60.0
                break
            except Exception:
                break

            if resp.status_code != 200:
                continue

            try:
                data = resp.json()
            except ValueError:
                continue

            content = str((data.get("message") or {}).get("content") or "")
            lines = [ln.strip(" 。.,!?;:\"'") for ln in content.splitlines() if ln.strip()]
            if len(lines) != len(chunk):
                continue

            batch_rows: list[tuple[str, str, str, list[str]]] = []
            for src_word, bn_text in zip(chunk, lines):
                cleaned_bn = bn_text.strip()
                if not _is_valid_bangla_text(cleaned_bn):
                    continue
                grammar = classify_grammatical_identity(src_word)
                res = WordLookupResult(
                    word=src_word,
                    bangla_meaning=cleaned_bn,
                    grammatical_identity=grammar,
                    extra_meanings=[],
                    from_cache=False,
                )
                with self._lock:
                    self._memory_cache[src_word] = res
                batch_rows.append((src_word, cleaned_bn, grammar, []))
                newly_cached += 1

            if batch_rows and self._db is not None:
                self._db.save_word_details_batch(batch_rows)

        return newly_cached

    def _lookup_via_ollama(self, word: str) -> str:
        """Fallback English→Bangla lookup using local Ollama LLM (no rate limits)."""
        if not self._enable_ollama_fallback:
            return ""
        if time.time() < self._ollama_unavailable_until:
            return ""

        url = f"{self._ollama_base_url}/api/chat"
        prompt = (
            f'Translate the English word "{word}" into Bangla. '
            "Output ONLY the Bangla meaning, nothing else."
        )
        try:
            resp = self._ollama_post(
                url,
                {
                    "model": self._ollama_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "keep_alive": "15m",
                    "options": {"temperature": 0.0, "num_predict": 32},
                },
                (1.5, 15.0),
            )
            if resp.status_code != 200:
                return ""
            data = resp.json()
            content = str((data.get("message") or {}).get("content") or "").strip()
            if not content:
                return ""
            first_line = next((ln.strip() for ln in content.splitlines() if ln.strip()), "")
            cleaned = first_line.strip(" 。.,!?;:\"'`")
            if not _is_valid_bangla_text(cleaned):
                return ""
            return cleaned
        except requests.ConnectionError:
            with self._lock:
                self._ollama_unavailable_until = time.time() + 60.0
            return ""
        except Exception:
            return ""

    def _lookup_via_mymemory(self, word: str) -> str:
        """Fallback English→Bangla lookup using MyMemory public translation API."""
        try:
            resp = self._http_get(
                _MYMEMORY_ENDPOINT,
                {"q": word, "langpair": "en|bn"},
                self._timeout,
            )
            if resp.status_code != 200:
                return ""
            payload = resp.json()
            if not isinstance(payload, dict):
                return ""
            txt = str((payload.get("responseData") or {}).get("translatedText") or "").strip()
            if not txt or txt.lower() == word.lower() or "MYMEMORY WARNING" in txt.upper():
                return ""
            return txt.strip(" 。.,!?;:")
        except Exception:
            return ""

    def lookup_word(self, word: str) -> WordLookupResult:
        """
        Look up the Bangla meaning and grammatical identity for `word`.
        Priority: local cache/core dict -> Google Translate -> Local Ollama LLM ->
        MyMemory -> offline stem fallback.
        """
        cleaned = word.strip()
        key = cleaned.lower()
        if not key:
            return WordLookupResult(
                word="",
                bangla_meaning="",
                grammatical_identity="",
                extra_meanings=[],
            )

        cached = self.get_cached(cleaned)
        if cached is not None:
            return cached

        # Deduplicate concurrent lookups for the same word
        owner = False
        wait_event: threading.Event | None = None
        with self._in_flight_lock:
            existing_ev = self._in_flight.get(key)
            if existing_ev is not None:
                wait_event = existing_ev
            else:
                owner = True
                wait_event = threading.Event()
                self._in_flight[key] = wait_event

        if not owner and wait_event is not None:
            wait_s = (
                sum(self._timeout) if isinstance(self._timeout, tuple) else float(self._timeout)
            ) + 2.0
            wait_event.wait(timeout=wait_s)
            after_wait = self.get_cached(cleaned)
            if after_wait is not None:
                return after_wait

        try:
            primary_meaning = ""
            gt_pos_tags: list[str] = []
            extra_meanings: list[str] = []

            # 1. Try Google Translate when not in 429 cooldown
            if time.time() >= self._cooldown_until:
                self._throttle_network()
                params = {
                    "client": "gtx",
                    "sl": "en",
                    "tl": "bn",
                    "dt": ["t", "bd"],
                    "q": cleaned,
                }
                try:
                    resp = self._http_get(_GT_ENDPOINT, params, self._timeout)
                    if resp.status_code == 429:
                        with self._lock:
                            self._cooldown_until = time.time() + 300.0
                    elif resp.status_code == 200:
                        payload = resp.json()
                        primary_meaning, gt_pos_tags, extra_meanings = self._parse_gt_payload(payload)
                except Exception:
                    pass

            # 2. Automatic Local Ollama LLM fallback (zero network rate limits)
            if not primary_meaning:
                primary_meaning = self._lookup_via_ollama(cleaned)

            # 3. Secondary MyMemory fallback if Ollama is unavailable or empty
            if not primary_meaning:
                self._throttle_network()
                primary_meaning = self._lookup_via_mymemory(cleaned)

            grammar = classify_grammatical_identity(cleaned, gt_pos_tags=gt_pos_tags)

            # 4. Offline stem fallback if all providers failed/offline
            if not primary_meaning:
                for base_cand in _en_base_candidates(key):
                    base_hit = self.get_cached(base_cand)
                    if base_hit is not None:
                        return WordLookupResult(
                            word=cleaned,
                            bangla_meaning=base_hit.bangla_meaning,
                            grammatical_identity=grammar,
                            extra_meanings=list(base_hit.extra_meanings),
                            from_cache=True,
                        )
                return WordLookupResult(
                    word=cleaned,
                    bangla_meaning="(Offline or unavailable)",
                    grammatical_identity=grammar,
                    extra_meanings=[],
                )

            result = WordLookupResult(
                word=cleaned,
                bangla_meaning=primary_meaning,
                grammatical_identity=grammar,
                extra_meanings=extra_meanings,
                from_cache=False,
            )

            with self._lock:
                self._memory_cache[key] = result
            if self._db is not None:
                self._db.save_word_details(
                    key,
                    primary_meaning,
                    grammar,
                    extra_meanings=extra_meanings,
                )
            return result
        finally:
            if owner:
                with self._in_flight_lock:
                    ev = self._in_flight.pop(key, None)
                if ev is not None:
                    ev.set()

    @staticmethod
    def _parse_gt_payload(payload: Any) -> tuple[str, list[str], list[str]]:
        """Extract primary Bangla translation, POS tags, and extra meanings from Google Translate JSON."""
        primary = ""
        pos_tags: list[str] = []
        extras: list[str] = []

        if not isinstance(payload, list) or not payload:
            return primary, pos_tags, extras

        # payload[0]: primary translation chunks
        if isinstance(payload[0], list):
            parts: list[str] = []
            for chunk in payload[0]:
                if isinstance(chunk, list) and chunk and isinstance(chunk[0], str):
                    parts.append(chunk[0])
            primary = "".join(parts).strip()

        # payload[1]: bilingual dictionary entries -> [[pos, [terms...], ...], ...]
        if len(payload) > 1 and isinstance(payload[1], list):
            seen_extra: set[str] = {primary} if primary else set()
            for group in payload[1]:
                if not isinstance(group, list) or not group:
                    continue
                pos = str(group[0]).strip().lower() if group[0] else ""
                if pos and pos not in pos_tags:
                    pos_tags.append(pos)
                if len(group) > 1 and isinstance(group[1], list):
                    for term in group[1]:
                        t_str = str(term).strip()
                        if t_str and t_str not in seen_extra:
                            seen_extra.add(t_str)
                            extras.append(t_str)
                            if len(extras) >= 5:
                                break

        return primary, pos_tags, extras

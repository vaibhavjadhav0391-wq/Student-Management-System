import re
from rapidfuzz import fuzz
from modules.db import get_db_connection

# Devanagari to Latin transliteration table for Marathi voice queries
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ng",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "ny",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ळ": "l",
    "क़": "q", "ख़": "kh", "ग़": "gh", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo",
    "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "अं": "am", "अः": "ah",
    "ऑ": "o", "ॲ": "a",
}
_MATRAS = {
    "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॅ": "a", "ॉ": "o",
}
_DIGITS = {
    "०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
    "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
}
_SPOKEN_NUMBERS = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    "शून्य": "0", "एक": "1", "दोन": "2", "तीन": "3", "चार": "4",
    "पाच": "5", "सहा": "6", "सात": "7", "आठ": "8", "नऊ": "9",
}


def devanagari_to_latin(text: str) -> str:
    """Transliterate Devanagari (Marathi) text into approximate Latin script for fuzzy matching."""
    if not text:
        return ""
    out = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        if ch in _DIGITS:
            out.append(_DIGITS[ch])
        elif ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch in _CONSONANTS:
            base = _CONSONANTS[ch]
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == "्":  # virama (halant)
                out.append(base)
                i += 1
            elif nxt in _MATRAS:
                out.append(base + _MATRAS[nxt])
                i += 1
            else:
                out.append(base + "a")
        elif ch in ("ं", "ँ"):
            out.append("n")
        elif ch == "ः":
            out.append("h")
        elif ch == "़":
            pass
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def normalize_search_query(query: str) -> list[str]:
    """Clean a text or voice query and return candidate normalized query strings."""
    if not query:
        return []
    cleaned = re.sub(r"[।.,!?;:\"'`~]+", " ", query).strip()
    # Remove common voice command filler phrases
    fillers = [
        r"\bsearch\s+for\b", r"\bsearch\s+student\b", r"\bfind\s+student\b",
        r"\bshow\s+me\b", r"\btell\s+me\b", r"\bgive\s+me\b",
        r"\bnot\s+roll\s+number\b", r"\bnot\s+enrollment\s+number\b",
        r"\bthat\s+means\b", r"\benroll?ment\s+number\b", r"\benroll?ment\s+no\b",
        r"\broll\s+number\b", r"\broll\s+no\b", r"\busn\s+number\b",
        r"\bstudent\s+name\b", r"\bwho\s+is\b",
        r"\b(search|find|show|enroll?ment|roll|number|usn|student|name|please|means|not|that|this|the|is|are|of|for|with|whose|a|an)\b",
        r"विद्यार्थी\s+शोधा", r"एनरोलमेंट\s+नंबर", r"रोल\s+नंबर", r"नाव\s+शोधा", r"शोधा", r"दाखवा", r"कोण\s+आहे",
    ]
    lowered = cleaned.lower()
    for pat in fillers:
        lowered = re.sub(pat, " ", lowered, flags=re.IGNORECASE)
    lowered = re.sub(r"\s+", " ", lowered).strip()

    candidates = []
    if lowered:
        candidates.append(lowered)
    elif cleaned:
        candidates.append(cleaned.lower())

    # Convert spoken digits if present
    tokens = lowered.split()
    digit_tokens = [_SPOKEN_NUMBERS.get(t, t) for t in tokens]
    joined_digits = " ".join(digit_tokens).strip()
    if joined_digits and joined_digits not in candidates:
        candidates.append(joined_digits)

    # Extract embedded numeric / alphanumeric ID tokens from conversational voice queries
    id_tokens = re.findall(r"\b[a-z0-9]*\d[a-z0-9]*\b", joined_digits)
    for tok in id_tokens:
        if len(tok) >= 2 and tok not in candidates:
            candidates.append(tok)

    # Compact alphanumeric version for spoken roll numbers like "1 s v 2 3 a i 0 0 1"
    compact = re.sub(r"\s+", "", joined_digits)
    if compact and len(compact) >= 3 and compact not in candidates:
        candidates.append(compact)

    # Transliterated Marathi -> Latin candidate
    if any("\u0900" <= c <= "\u097F" for c in cleaned):
        latin = devanagari_to_latin(lowered or cleaned).strip()
        latin = re.sub(r"\s+", " ", latin)
        if latin and latin not in candidates:
            candidates.append(latin)

    return [c for c in candidates if c]


def smart_search_students(query: str, students: list[dict], threshold: int = 70) -> list[dict]:
    """
    Perform fast exact + partial + RapidFuzz fuzzy search across all key student fields.
    Prioritizes exact/substring matches for Roll Number/USN, Mobile, and Email so
    searching a specific student ID returns only that student without irrelevant noise.
    """
    candidates = normalize_search_query(query)
    if not candidates:
        return students

    # 1. Exact unique-identifier match (Roll Number/USN, Phone, Email) -> return only exact hits
    exact_hits = []
    for s in students:
        usn = (s.get("usn") or "").lower()
        phone = (s.get("phone") or "").lower()
        email = (s.get("email") or "").lower()
        if any(q in (usn, phone, email) for q in candidates):
            item = dict(s)
            item["_match_score"] = 100.0
            exact_hits.append(item)
    if exact_hits:
        return exact_hits

    # 2. If query looks like a Roll Number / Phone (contains digits), match strictly on ID/contact fields
    has_digits = any(any(ch.isdigit() for ch in q) for q in candidates)
    if has_digits:
        id_substring_hits = []
        for s in students:
            usn = (s.get("usn") or "").lower()
            phone = (s.get("phone") or "").lower()
            email = (s.get("email") or "").lower()
            cls = (s.get("class_name") or "").lower()
            batch = (s.get("batch") or "").lower()
            if any(q in field for q in candidates for field in (usn, phone, email, cls, batch) if field):
                item = dict(s)
                item["_match_score"] = 95.0
                id_substring_hits.append(item)
        if id_substring_hits:
            return id_substring_hits

        # Strict fuzzy fallback for digit-containing queries (e.g. minor typo in roll number)
        digit_fuzzy = []
        for s in students:
            usn = (s.get("usn") or "").lower()
            phone = (s.get("phone") or "").lower()
            best = max((max(fuzz.WRatio(q, usn), fuzz.WRatio(q, phone)) for q in candidates), default=0)
            if best >= 82:
                item = dict(s)
                item["_match_score"] = round(best, 1)
                digit_fuzzy.append(item)
        digit_fuzzy.sort(key=lambda x: x["_match_score"], reverse=True)
        return digit_fuzzy

    # 3. Text / Name / Branch / Department search with RapidFuzz typo tolerance
    short_single = all(len(q) <= 6 and " " not in q for q in candidates)
    effective_threshold = max(threshold, 78) if short_single else threshold

    scored = []
    for s in students:
        name = (s.get("name") or "").lower()
        name_words = name.split()
        usn = (s.get("usn") or "").lower()
        phone = (s.get("phone") or "").lower()
        email = (s.get("email") or "").lower()
        dept = (s.get("department") or "").lower()
        branch = (s.get("branch") or "").lower()
        cls = (s.get("class_name") or "").lower()
        city = (s.get("city") or "").lower()
        state = (s.get("state") or "").lower()

        searchable_fields = [name, usn, phone, email, dept, branch, cls, city, state]

        best_score = 0
        for q in candidates:
            if q == name:
                best_score = max(best_score, 100)
                continue
            if q in name_words:
                best_score = max(best_score, 98)
                continue
            if any(q in field for field in searchable_fields if field):
                best_score = max(best_score, 92)
                continue

            word_best = max(
                (
                    min(90, fuzz.ratio(q, w) + (4 if q and w and q[0] == w[0] else 0))
                    for w in name_words
                ),
                default=0,
            )
            s_name = fuzz.WRatio(q, name)
            s_name_token = fuzz.token_set_ratio(q, name)
            s_name_partial = fuzz.partial_ratio(q, name) if len(q) >= 7 else 0
            s_branch = fuzz.WRatio(q, f"{dept} {branch} {cls}") if len(q) >= 3 else 0

            score = max(word_best, s_name, s_name_token * 0.95, s_name_partial * 0.9, s_branch * 0.85)
            if score > best_score:
                best_score = score

        if best_score >= effective_threshold:
            item = dict(s)
            item["_match_score"] = round(best_score, 1)
            scored.append(item)

    if scored:
        top_score = max(x["_match_score"] for x in scored)
        if top_score >= 90:
            scored = [x for x in scored if x["_match_score"] >= 88]
        elif top_score >= 80:
            scored = [x for x in scored if x["_match_score"] >= top_score - 6]

    scored.sort(key=lambda x: x["_match_score"], reverse=True)
    return scored


def get_filtered_students(filters: dict) -> list[dict]:
    """Fetch students from SQLite applying structured filters, smart search, and sorting."""
    conn = get_db_connection()
    sql = "SELECT * FROM students WHERE 1=1"
    params = []

    if filters.get("department"):
        sql += " AND department = ?"
        params.append(filters["department"])
    if filters.get("branch"):
        sql += " AND branch = ?"
        params.append(filters["branch"])
    if filters.get("class_name"):
        sql += " AND class_name = ?"
        params.append(filters["class_name"])
    if filters.get("gender"):
        sql += " AND gender = ?"
        params.append(filters["gender"])
    if filters.get("admission_year"):
        sql += " AND (admission_date LIKE ? OR batch LIKE ?)"
        yr = filters["admission_year"]
        params.extend([f"{yr}%", f"{yr}%"])

    sort = filters.get("sort", "")
    if sort == "name":
        sql += " ORDER BY name ASC"
    elif sort == "semester":
        sql += " ORDER BY semester ASC, name ASC"
    elif sort == "department":
        sql += " ORDER BY department ASC, name ASC"
    elif sort == "newest":
        sql += " ORDER BY id DESC"
    else:
        sql += " ORDER BY id ASC"

    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    conn.close()

    search_q = (filters.get("search") or "").strip()
    if search_q:
        rows = smart_search_students(search_q, rows)

    return rows


def get_filter_options() -> dict:
    """Return distinct filter dropdown values dynamically from the database."""
    conn = get_db_connection()
    departments = [r[0] for r in conn.execute("SELECT DISTINCT department FROM students WHERE department != '' ORDER BY department").fetchall()]
    branches = [r[0] for r in conn.execute("SELECT DISTINCT branch FROM students WHERE branch != '' ORDER BY branch").fetchall()]
    classes = [r[0] for r in conn.execute("SELECT DISTINCT class_name FROM students WHERE class_name != '' ORDER BY class_name").fetchall()]
    genders = [r[0] for r in conn.execute("SELECT DISTINCT gender FROM students WHERE gender != '' ORDER BY gender").fetchall()]
    years_raw = conn.execute("SELECT DISTINCT substr(admission_date, 1, 4) AS yr FROM students WHERE admission_date != '' ORDER BY yr DESC").fetchall()
    admission_years = [r[0] for r in years_raw if r[0] and r[0].isdigit()]
    conn.close()
    return {
        "departments": departments,
        "branches": branches,
        "classes": classes,
        "genders": genders,
        "admission_years": admission_years,
    }

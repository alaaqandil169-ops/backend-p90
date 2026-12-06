"""AI match engine — GPA (30 points) + semantic similarity (70 points) = 0..100.

Hard filter (eligibility): GPA >= scholarship minimum AND degree level matches.

Similarity has two backends, chosen with EMBEDDING_BACKEND:
  * lexical (default): skills/keywords found in the CV vs. the skills the scholarship asks for.
    No model download, works offline, and gives explainable reasons (SKILLS_MATCHED / SKILLS_MISSING).
  * sbert (optional): multilingual sentence-transformers embeddings (cosine similarity).
    The scholarship embedding is computed ONCE when the scholarship is created/edited and stored.
"""
import hashlib
import math
import re
from functools import lru_cache

from ..config import settings
from ..models import Scholarship, StudentProfile

# canonical skill -> aliases (English + Arabic). Matching is case/diacritics-insensitive.
VOCAB: dict[str, list[str]] = {
    "python": ["python", "بايثون"],
    "java": ["java", "جافا"],
    "javascript": ["javascript"],
    "c++": ["c++"],
    "sql": ["sql", "mysql", "postgresql", "sql server", "قواعد البيانات"],
    "machine learning": ["machine learning", "ml", "تعلم الآلة", "التعلم الآلي"],
    "deep learning": ["deep learning", "التعلم العميق"],
    "nlp": ["nlp", "natural language processing", "معالجة اللغات الطبيعية"],
    "data analysis": ["data analysis", "data analytics", "تحليل البيانات"],
    "statistics": ["statistics", "statistical", "الاحصاء", "إحصاء"],
    "algorithms": ["algorithms", "algorithm", "خوارزميات"],
    "research": ["research", "بحثية", "أبحاث", "بحث"],
    "software engineering": ["software engineering", "هندسة البرمجيات"],
    "leadership": ["leadership", "leader", "قيادة", "قيادي", "قيادات"],
    "management": ["management", "manager", "إدارة"],
    "project management": ["project management", "إدارة المشاريع", "إدارة المشروعات"],
    "community": ["community", "volunteer", "مجتمعية", "تطوع"],
    "teamwork": ["teamwork", "team work", "عمل جماعي"],
    "communication": ["communication", "تواصل"],
    "autocad": ["autocad"],
    "fastapi": ["fastapi"],
    "django": ["django"],
    "react": ["react"],
    "docker": ["docker"],
    "git": ["git"],
    "mathematics": ["mathematics", "math", "رياضيات"],
    "physics": ["physics", "فيزياء"],
    "engineering": ["engineering", "هندسة"],
    "business": ["business", "أعمال", "تجارة"],
    "policy": ["policy", "سياسات", "سياسة"],
}
# words that describe a field, not a skill → never auto-added to a student's skills from the CV
NOT_A_SKILL = {"engineering", "business", "policy", "physics", "mathematics", "community"}

_DISPLAY = {
    "sql": "SQL", "nlp": "NLP", "fastapi": "FastAPI", "autocad": "AutoCAD", "c++": "C++",
    "javascript": "JavaScript", "git": "Git", "django": "Django", "react": "React", "docker": "Docker",
}


def display_name(canonical: str) -> str:
    return _DISPLAY.get(canonical, canonical.title())


_AR_DIACRITICS = re.compile(r"[\u064B-\u0652\u0640]")


def _normalize(text: str) -> str:
    text = _AR_DIACRITICS.sub("", (text or "").lower())
    for src, dst in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه")):
        text = text.replace(src, dst)
    return text


@lru_cache(maxsize=512)
def _alias_regex(alias: str) -> re.Pattern:
    return re.compile(rf"(?<![a-z0-9+#]){re.escape(alias)}(?![a-z0-9+#])")


def _contains(text: str, alias: str) -> bool:
    return bool(_alias_regex(alias).search(text)) if alias.isascii() else alias in text


def extract_terms(text: str) -> list[str]:
    """Canonical skills mentioned in `text`, in VOCAB order."""
    normalized = _normalize(text)
    return [canon for canon, aliases in VOCAB.items() if any(_contains(normalized, _normalize(a)) for a in aliases)]


def extract_cv_skills(text: str) -> list[str]:
    return [display_name(t) for t in extract_terms(text) if t not in NOT_A_SKILL]


# ---------------------------------------------------------------- semantic part (optional)

_model = None


def _embed(text: str) -> list[float]:
    global _model
    if _model is None:
        from sentence_transformers import SentenceTransformer  # lazy: only when EMBEDDING_BACKEND=sbert

        _model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
    return _model.encode(text, normalize_embeddings=True).tolist()


@lru_cache(maxsize=256)
def _embed_cached(digest: str, text: str) -> tuple[float, ...]:
    return tuple(_embed(text))


def scholarship_text(s: Scholarship) -> str:
    return f"{s.title}. {s.description or ''}\n{s.requirements_text or ''}"


def profile_text(p: StudentProfile) -> str:
    return f"{p.major or ''}. Skills: {', '.join(p.skills or [])}. {p.extracted_cv_text or ''}"[:6000]


def index_scholarship(s: Scholarship) -> None:
    """Compute keywords (and the embedding, if enabled) once, when the scholarship is saved."""
    s.keywords = extract_terms(f"{s.title} {s.description or ''} {s.requirements_text or ''}")
    if settings.EMBEDDING_BACKEND == "sbert":
        try:
            s.embedding = _embed(scholarship_text(s))
        except Exception:  # model missing/offline → fall back to lexical scoring
            s.embedding = None


def _sbert_similarity(profile: StudentProfile, s: Scholarship) -> float | None:
    if settings.EMBEDDING_BACKEND != "sbert" or not s.embedding:
        return None
    try:
        text = profile_text(profile)
        vec = _embed_cached(hashlib.sha1(text.encode()).hexdigest(), text)
    except Exception:
        return None
    dot = sum(a * b for a, b in zip(vec, s.embedding))
    norm = math.sqrt(sum(a * a for a in vec)) * math.sqrt(sum(b * b for b in s.embedding)) or 1.0
    cosine = dot / norm
    return max(0.0, min(1.0, 0.2 + 0.9 * cosine))  # empirical mapping: cosine ~0.2-0.7 → 0.38-0.83


# ---------------------------------------------------------------- public API

round2 = lambda n: round(n * 100) / 100  # noqa: E731


def is_profile_ready(profile: StudentProfile | None) -> bool:
    return bool(profile and profile.gpa is not None and profile.degree_level and profile.cv_file_name)


def compute_match(profile: StudentProfile | None, s: Scholarship) -> dict:
    if not is_profile_ready(profile):
        return {
            "match_score": None, "gpa_score": 0, "similarity_score": 0, "is_eligible": False,
            "reasons": [], "weaknesses": [{"code": "PROFILE_INCOMPLETE", "params": {}}],
        }

    reasons: list[dict] = []
    weaknesses: list[dict] = []

    # --- GPA: 30 points if gpa >= min, else gpa/min*20
    gpa_ok = profile.gpa >= s.min_gpa
    if gpa_ok:
        gpa_score = 30.0
        reasons.append({"code": "GPA_OK", "params": {"gpa": profile.gpa, "min": s.min_gpa}})
    else:
        gpa_score = (profile.gpa / s.min_gpa) * 20 if s.min_gpa else 0.0
        weaknesses.append({"code": "GPA_BELOW_MIN", "params": {"gpa": profile.gpa, "min": s.min_gpa}})

    # --- degree
    degree_ok = profile.degree_level == s.target_degree
    if degree_ok:
        reasons.append({"code": "DEGREE_OK", "params": {"degree": s.target_degree}})
    else:
        weaknesses.append({"code": "DEGREE_MISMATCH", "params": {"degree": s.target_degree}})

    if s.required_major != "Any" and profile.major == s.required_major:
        reasons.append({"code": "MAJOR_OK", "params": {"major": s.required_major}})

    # --- skills / similarity (70 points)
    student_terms = set(extract_terms(f"{' '.join(profile.skills or [])} {profile.extracted_cv_text or ''}"))
    keywords = list(s.keywords or [])
    matched = [k for k in keywords if k in student_terms]
    missing = [k for k in keywords if k not in student_terms]
    if matched:
        reasons.append({"code": "SKILLS_MATCHED", "params": {"skills": ", ".join(display_name(k) for k in matched)}})
    if missing:
        weaknesses.append({"code": "SKILLS_MISSING", "params": {"skills": ", ".join(display_name(k) for k in missing[:4])}})

    similarity = _sbert_similarity(profile, s)
    if similarity is None:
        similarity = 0.35 + 0.6 * (len(matched) / len(keywords)) if keywords else 0.5
    similarity_score = round2(similarity * 70)

    return {
        "match_score": min(100.0, round2(gpa_score + similarity_score)),
        "gpa_score": round2(gpa_score),
        "similarity_score": similarity_score,
        "is_eligible": degree_ok and gpa_ok,  # hard filter
        "reasons": reasons,
        "weaknesses": weaknesses,
    }

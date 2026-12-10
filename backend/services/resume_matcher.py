import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


SKILLS_LIST = [
    "python",
    "java",
    "c++",
    "c",
    "sql",
    "mysql",
    "postgresql",
    "html",
    "css",
    "bootstrap",
    "javascript",
    "typescript",
    "react",
    "node.js",
    "flask",
    "django",
    "fastapi",
    "spring boot",
    "machine learning",
    "deep learning",
    "data science",
    "artificial intelligence",
    "nlp",
    "natural language processing",
    "scikit-learn",
    "tensorflow",
    "pytorch",
    "pandas",
    "numpy",
    "power bi",
    "excel",
    "mongodb",
    "git",
    "github",
    "docker",
    "rest api",
    "aws",
    "cloud computing",
    "data analysis",
    "communication",
    "problem solving",
    "computer networks",
    "operating systems"
]


def preprocess_nlp_text(text):
    """Normalize text for TF-IDF vectorization while preserving tech tokens."""
    if not text:
        return ""
    lowered = text.lower()
    # Keep alphanumeric characters, +, #, ., /, and whitespace
    cleaned = re.sub(r"[^a-z0-9+#./\s-]", " ", lowered)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _contains_skill(normalized_text, skill):
    """Check whether a skill token/phrase appears as a whole term in text."""
    pattern = r'(?<!\w)' + re.escape(skill.lower()) + r'(?!\w)'
    return bool(re.search(pattern, normalized_text))


def extract_skills(text):
    """Extract known technical and soft skills from text."""
    if not text:
        return []

    lowered = text.lower()
    found_skills = []

    for skill in SKILLS_LIST:
        if _contains_skill(lowered, skill):
            found_skills.append(skill)

    return sorted(set(found_skills))


def extract_required_skills_from_job(job_description, required_skills=""):
    """Extract required skills from both the job description and explicit skill list."""
    combined_text = f"{job_description or ''} {required_skills or ''}".strip()
    skills = set(extract_skills(combined_text))

    if required_skills:
        for raw_item in required_skills.split(","):
            cleaned = raw_item.strip().lower()
            if cleaned:
                skills.add(cleaned)

    return sorted(skills)


def match_skills_against_resume(resume_text, job_description, required_skills=""):
    """Compare required job skills against resume text."""
    required_job_skills = extract_required_skills_from_job(
        job_description, required_skills
    )

    if not resume_text or not resume_text.strip():
        return {
            "matched_skills": [],
            "missing_skills": required_job_skills,
            "resume_skills": [],
            "required_skills": required_job_skills,
        }

    lowered_resume = resume_text.lower()
    resume_skills = extract_skills(resume_text)

    matched_skills = []
    missing_skills = []
    for skill in required_job_skills:
        if skill in resume_skills or _contains_skill(lowered_resume, skill):
            matched_skills.append(skill)
        else:
            missing_skills.append(skill)

    return {
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "resume_skills": sorted(set(resume_skills).union(matched_skills)),
        "required_skills": required_job_skills,
    }


def calculate_job_match(resume_text, job_description):
    """Calculate TF-IDF cosine similarity and skill gaps between resume and job."""
    if not resume_text or not resume_text.strip() or not job_description or not job_description.strip():
        raise ValueError(
            "Resume and job description cannot be empty"
        )

    processed_resume = preprocess_nlp_text(resume_text)
    processed_job = preprocess_nlp_text(job_description)

    if not processed_resume or not processed_job:
        match_score = 0.0
    else:
        try:
            vectorizer = TfidfVectorizer(
                stop_words="english",
                ngram_range=(1, 2)
            )
            tfidf_matrix = vectorizer.fit_transform([
                processed_resume,
                processed_job
            ])
            similarity = cosine_similarity(
                tfidf_matrix[0:1],
                tfidf_matrix[1:2]
            )[0][0]
            match_score = round(float(similarity) * 100, 2)
        except ValueError:
            # Occurs if only stop words remain after tokenization
            match_score = 0.0

    # Extract skills
    resume_skills = extract_skills(resume_text)
    job_skills = extract_skills(job_description)

    # Find matching skills
    matched_skills = [
        skill for skill in job_skills
        if skill in resume_skills
    ]

    # Find missing skills
    missing_skills = [
        skill for skill in job_skills
        if skill not in resume_skills
    ]

    return {
        "job_match_score": match_score,
        "matched_skills": matched_skills,
        "missing_skills": missing_skills,
        "resume_skills": resume_skills,
        "required_skills": job_skills
    }


def evaluate_candidate_match(
    resume_text,
    job_description,
    required_skills="",
    stored_match_score=None,
    force_recalculate=False
):
    """Evaluate a candidate's match against a job safely, reusing reliable stored scores."""
    skill_data = match_skills_against_resume(
        resume_text, job_description, required_skills
    )

    if not resume_text or not resume_text.strip():
        return {
            "match_score": 0.0,
            "matched_skills": skill_data["matched_skills"],
            "missing_skills": skill_data["missing_skills"],
            "resume_skills": skill_data["resume_skills"],
            "required_skills": skill_data["required_skills"],
            "is_readable": False,
            "score_source": "unavailable",
        }

    job_text = f"{job_description or ''} {required_skills or ''}".strip()
    if not job_text:
        return {
            "match_score": 0.0,
            "matched_skills": skill_data["matched_skills"],
            "missing_skills": skill_data["missing_skills"],
            "resume_skills": skill_data["resume_skills"],
            "required_skills": skill_data["required_skills"],
            "is_readable": True,
            "score_source": "unavailable",
        }

    if (
        not force_recalculate
        and stored_match_score is not None
        and float(stored_match_score) > 0
    ):
        match_score = round(float(stored_match_score), 2)
        score_source = "stored"
    else:
        nlp_result = calculate_job_match(resume_text, job_text)
        match_score = nlp_result["job_match_score"]
        score_source = "calculated"

    return {
        "match_score": match_score,
        "matched_skills": skill_data["matched_skills"],
        "missing_skills": skill_data["missing_skills"],
        "resume_skills": skill_data["resume_skills"],
        "required_skills": skill_data["required_skills"],
        "is_readable": True,
        "score_source": score_source,
    }


def rank_job_candidates(candidates):
    """Rank candidates for a job from highest to lowest match score."""
    ranked = sorted(
        candidates,
        key=lambda item: (
            float(item.get("effective_match_score", 0.0)),
            len(item.get("matched_skills") or []),
            -len(item.get("missing_skills") or []),
        ),
        reverse=True,
    )
    for idx, candidate in enumerate(ranked, start=1):
        candidate["rank"] = idx
    return ranked

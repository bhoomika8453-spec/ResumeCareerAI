import re

def calculate_ats_score(resume_text, candidate_details):

    text = resume_text.lower()
    score = 0

    # 1. Education evaluation (15 marks)
    education_words = [
        "education", "degree", "bachelor", "master",
        "b.tech", "b.e", "cgpa", "university"
    ]

    education_count = sum(word in text for word in education_words)
    score += min(education_count * 2, 15)

    # 2. Technical skills (20 marks)
    skill_words = [
        "python", "java", "c++", "sql", "html",
        "css", "javascript", "machine learning",
        "flask", "data science", "tensorflow",
        "pandas", "numpy", "react", "mysql"
    ]

    found_skills = [word for word in skill_words if word in text]
    score += min(len(found_skills) * 2, 20)

    # 3. Internship and experience (20 marks)
    experience_words = [
        "internship", "intern", "work experience",
        "responsibilities", "duration", "worked",
        "company", "professional experience"
    ]

    experience_count = sum(word in text for word in experience_words)
    score += min(experience_count * 3, 20)

    # 4. Projects evaluation (20 marks)
    project_words = [
        "projects", "project", "developed",
        "implemented", "technology used",
        "database", "application", "system"
    ]

    project_count = sum(word in text for word in project_words)
    score += min(project_count * 2.5, 20)

    # 5. Certifications and achievements (10 marks)
    certificate_words = [
        "certification", "certificates",
        "achievements", "awards", "completed"
    ]

    certificate_count = sum(word in text for word in certificate_words)
    score += min(certificate_count * 2, 10)

    # 6. Contact information (5 marks)
    if candidate_details.get("email") != "Not found":
        score += 2.5

    if candidate_details.get("phone") != "Not found":
        score += 2.5

    # 7. Resume content completeness (10 marks)
    word_count = len(re.findall(r'\b\w+\b', text))

    if word_count >= 300:
        score += 10
    elif word_count >= 200:
        score += 7
    elif word_count >= 100:
        score += 4
    elif word_count >= 50:
        score += 2

    return round(min(score, 100), 2)
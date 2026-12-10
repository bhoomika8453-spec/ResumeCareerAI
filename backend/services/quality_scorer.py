import re


def calculate_quality_score(resume_text):

    text = resume_text.lower()
    score = 0

    # 1. Education details (15 marks)
    education_words = [
        "education", "degree", "university",
        "college", "cgpa", "graduation"
    ]
    education_count = sum(word in text for word in education_words)
    score += min(education_count * 3, 15)

    # 2. Technical skills and knowledge (10 marks)
    skill_words = [
        "python", "java", "sql", "machine learning",
        "html", "css", "flask", "data science",
        "javascript", "database"
    ]
    skill_count = sum(word in text for word in skill_words)
    score += min(skill_count * 2, 10)

    # 3. Project descriptions (25 marks)
    project_words = [
        "projects", "project", "developed",
        "implemented", "designed", "built",
        "technologies used", "application"
    ]
    project_count = sum(word in text for word in project_words)
    score += min(project_count * 3, 15)

    if len(re.findall(r'\b(project|projects)\b', text)) > 0:
        score += 10

    # 4. Internship and experience (20 marks)
    experience_words = [
        "internship", "intern", "experience",
        "responsibilities", "worked", "trained",
        "contributed", "duration"
    ]
    experience_count = sum(word in text for word in experience_words)
    score += min(experience_count * 2.5, 20)

    # 5. Achievements and certifications (10 marks)
    achievement_words = [
        "certification", "certificates",
        "achievements", "awards", "completed"
    ]
    achievement_count = sum(
        word in text for word in achievement_words
    )
    score += min(achievement_count * 2, 10)

    # 6. Practical contributions and results (10 marks)
    action_words = [
        "created", "developed", "managed",
        "improved", "implemented", "analyzed",
        "designed", "successfully"
    ]
    action_count = sum(word in text for word in action_words)
    score += min(action_count * 2, 6)

    if re.search(r'\b\d+%|\b\d+\s*(months|years|users|projects)\b', text):
        score += 4

    # 7. Content completeness (10 marks)
    word_count = len(text.split())

    if word_count >= 300:
        score += 10
    elif word_count >= 200:
        score += 7
    elif word_count >= 100:
        score += 4
    elif word_count >= 50:
        score += 2

    return round(min(score, 100), 2)
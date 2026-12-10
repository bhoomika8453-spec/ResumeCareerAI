import re

def extract_candidate_details(resume_text):

    # Extract email
    email_match = re.search(
        r'[\w.+-]+@[\w-]+\.[\w.-]+',
        resume_text
    )
    email = email_match.group(0) if email_match else "Not found"

    # Extract Indian mobile number
    phone_match = re.search(
        r'(?:\+91[\s-]?)?(?:0)?[6-9]\d(?:[\s-]?\d){8}',
        resume_text
    )
    phone = phone_match.group(0) if phone_match else "Not found"

    # Extract candidate name
    lines = [line.strip() for line in resume_text.splitlines() if line.strip()]

    name = "Not found"

    for line in lines[:10]:
        if (
            len(line) <= 60
            and not re.search(r'[@\d]', line)
            and line.lower() not in [
                "resume", "curriculum vitae", "contact",
                "career objective", "education"
            ]
        ):
            name = line
            break

    return {
        "candidate_name": name,
        "email": email,
        "phone": phone
    }
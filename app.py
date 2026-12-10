from flask import Flask, render_template, session
import os

from backend.models.user import get_db_connection

from backend.routes.auth import auth_bp
from backend.routes.resume import resume_bp
from backend.routes.jobs import jobs_bp
from backend.routes.recruiter import recruiter_bp

from backend.services.resume_matcher import calculate_job_match


app = Flask(
    __name__,
    template_folder="frontend/templates",
    static_folder="frontend/static"
)

# Flask session configuration
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "local-development-only-key"
)

# Register all blueprints
app.register_blueprint(auth_bp)
app.register_blueprint(resume_bp)
app.register_blueprint(jobs_bp)
app.register_blueprint(recruiter_bp)


# Home page
@app.route("/")
def home():
    return render_template("index.html")


# Job Seeker Dashboard
@app.route("/dashboard")
def dashboard():

    # Check login
    if "user_id" not in session:
        return "Please login first", 401

    # Check user role
    if session.get("role") != "job_seeker":
        return "Access denied", 403

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        user_id = session["user_id"]

        # Get uploaded resumes
        cursor.execute("""
            SELECT id, file_name, extracted_text,
                   ats_score, quality_score, uploaded_at
            FROM resumes
            WHERE user_id = %s
            ORDER BY uploaded_at DESC
        """, (user_id,))

        resumes = cursor.fetchall()

        total_resumes = len(resumes)

        # Latest resume scores
        latest_ats = None
        latest_quality = None

        if resumes:
            latest_ats = float(resumes[0]["ats_score"])
            latest_quality = float(resumes[0]["quality_score"])

        # Total applications
        cursor.execute("""
            SELECT COUNT(*) AS total
            FROM applications
            WHERE user_id = %s
        """, (user_id,))

        total_applications = cursor.fetchone()["total"]

        # Recent resume activity
        recent_resumes = []

        for resume in resumes:
            recent_resumes.append({
                "file_name": resume["file_name"],
                "ats_score": resume["ats_score"],
                "quality_score": resume["quality_score"],
                "uploaded_at": resume["uploaded_at"]
            })

        # Recommended jobs
        recommended_jobs = []

        if resumes:

            resume_text = resumes[0]["extracted_text"] or ""

            if resume_text.strip():

                cursor.execute("""
                    SELECT id, job_title, company_name,
                           job_description, required_skills, location
                    FROM jobs
                """)

                jobs = cursor.fetchall()

                for job in jobs:

                    job_text = (
                        (job["job_description"] or "") + " " +
                        (job["required_skills"] or "")
                    )

                    if not job_text.strip():
                        continue

                    result = calculate_job_match(
                        resume_text,
                        job_text
                    )

                    recommended_jobs.append({
                        "id": job["id"],
                        "job_title": job["job_title"],
                        "company_name": job["company_name"],
                        "location": job["location"],
                        "match_score": result["job_match_score"]
                    })

                # Highest matching jobs first
                recommended_jobs.sort(
                    key=lambda x: x["match_score"],
                    reverse=True
                )

                recommended_jobs = recommended_jobs[:5]

        return render_template(
            "dashboard.html",
            total_resumes=total_resumes,
            latest_ats=latest_ats,
            latest_quality=latest_quality,
            total_applications=total_applications,
            resumes=recent_resumes,
            recommended_jobs=recommended_jobs
        )

    except Exception as e:
        return f"Dashboard error: {e}", 500

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()


# Database connection test
@app.route("/test-db")
def test_db():

    try:
        connection = get_db_connection()
        connection.close()

        return "Database connected successfully!"

    except Exception as e:
        return f"Database connection failed: {e}", 500


if __name__ == "__main__":
    app.run(debug=True)
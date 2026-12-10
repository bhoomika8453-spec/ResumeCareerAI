import os
import uuid
import fitz

from docx import Document
from flask import (
    Blueprint,
    request,
    jsonify,
    render_template,
    session,
    redirect
)
from werkzeug.utils import secure_filename

from backend.models.user import get_db_connection
from backend.services.resume_matcher import calculate_job_match


jobs_bp = Blueprint("jobs", __name__)

UPLOAD_FOLDER = os.path.abspath("uploads")
ALLOWED_EXTENSIONS = {"pdf", "docx"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# ==========================================
# FILE VALIDATION
# ==========================================

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# ==========================================
# EXTRACT TEXT FROM PDF / DOCX
# ==========================================

def extract_resume_text(file_path):

    extension = file_path.rsplit(".", 1)[1].lower()

    if extension == "pdf":

        document = fitz.open(file_path)

        try:
            text = ""

            for page in document:
                text += page.get_text()

            return text

        finally:
            document.close()

    elif extension == "docx":

        document = Document(file_path)

        return "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )

    return ""


# ==========================================
# JOB SEEKER - BROWSE ALL JOBS
# ==========================================

@jobs_bp.route("/jobs", methods=["GET"])
def browse_jobs():

    if session.get("role") != "job_seeker":
        return redirect("/login")

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:

        cursor.execute("""
            SELECT *
            FROM jobs
            ORDER BY created_at DESC
        """)

        jobs = cursor.fetchall()

        return render_template(
            "jobs.html",
            jobs=jobs
        )

    finally:
        cursor.close()
        connection.close()


# ==========================================
# JOB SEEKER - JOB DETAILS
# ==========================================

@jobs_bp.route("/jobs/<int:job_id>", methods=["GET"])
def job_details(job_id):

    if session.get("role") != "job_seeker":
        return redirect("/login")

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:

        cursor.execute("""
            SELECT *
            FROM jobs
            WHERE id = %s
        """, (job_id,))

        job = cursor.fetchone()

        if not job:
            return "Job not found", 404

        return render_template(
            "job_details.html",
            job=job
        )

    finally:
        cursor.close()
        connection.close()


# ==========================================
# JOB SEEKER - CHECK RESUME MATCH
# Does not save an application
# ==========================================

@jobs_bp.route("/jobs/<int:job_id>/check-match", methods=["POST"])
def check_resume_match(job_id):

    if session.get("role") != "job_seeker":
        return jsonify({
            "message": "Please login as a job seeker."
        }), 403

    if "resume" not in request.files:
        return jsonify({
            "message": "Please upload your resume."
        }), 400

    resume_file = request.files["resume"]

    if not resume_file or not resume_file.filename:
        return jsonify({
            "message": "Please select a resume."
        }), 400

    if not allowed_file(resume_file.filename):
        return jsonify({
            "message": "Only PDF and DOCX files are allowed."
        }), 400

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    temporary_path = None

    try:

        cursor.execute("""
            SELECT *
            FROM jobs
            WHERE id = %s
        """, (job_id,))

        job = cursor.fetchone()

        if not job:
            return jsonify({
                "message": "Job not found."
            }), 404

        cursor.execute("""
            SELECT id
            FROM applications
            WHERE user_id = %s AND job_id = %s
        """, (
            session["user_id"],
            job_id
        ))

        if cursor.fetchone():
            return jsonify({
                "message": "You have already applied for this job."
            }), 409

        original_name = secure_filename(resume_file.filename)
        extension = original_name.rsplit(".", 1)[1].lower()

        temporary_name = f"preview_{uuid.uuid4().hex}.{extension}"

        temporary_path = os.path.join(
            UPLOAD_FOLDER,
            temporary_name
        )

        resume_file.save(temporary_path)

        resume_text = extract_resume_text(temporary_path)

        if not resume_text.strip():
            return jsonify({
                "message": "Unable to extract text from this resume. Please upload another file."
            }), 400

        match_result = calculate_job_match(
            resume_text,
            (job["job_description"] or "") + " " +
            (job["required_skills"] or "")
        )

        return jsonify({
            "message": "Resume comparison completed.",
            "match_score": match_result["job_match_score"],
            "matched_skills": match_result["matched_skills"],
            "missing_skills": match_result["missing_skills"],
            "resume_skills": match_result["resume_skills"],
            "required_skills": match_result["required_skills"]
        }), 200

    except ValueError as error:

        return jsonify({
            "message": str(error)
        }), 400

    except Exception as error:

        print("Resume match error:", error)

        return jsonify({
            "message": "Unable to compare the resume. Please try again."
        }), 500

    finally:

        if temporary_path and os.path.exists(temporary_path):
            os.remove(temporary_path)

        cursor.close()
        connection.close()


# ==========================================
# JOB SEEKER - APPLY WITH RESUME
# ==========================================

@jobs_bp.route("/jobs/<int:job_id>/apply", methods=["POST"])
def apply_job(job_id):

    if session.get("role") != "job_seeker":
        return jsonify({
            "message": "Please login as a job seeker."
        }), 403

    if "resume" not in request.files:
        return jsonify({
            "message": "Please upload your resume."
        }), 400

    resume_file = request.files["resume"]

    if not resume_file or not resume_file.filename:
        return jsonify({
            "message": "Please select a resume."
        }), 400

    if not allowed_file(resume_file.filename):
        return jsonify({
            "message": "Only PDF and DOCX files are allowed."
        }), 400

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    saved_path = None

    try:

        cursor.execute("""
            SELECT *
            FROM jobs
            WHERE id = %s
        """, (job_id,))

        job = cursor.fetchone()

        if not job:
            return jsonify({
                "message": "Job not found."
            }), 404

        cursor.execute("""
            SELECT id
            FROM applications
            WHERE user_id = %s AND job_id = %s
        """, (
            session["user_id"],
            job_id
        ))

        if cursor.fetchone():
            return jsonify({
                "message": "You have already applied for this job."
            }), 409

        original_name = secure_filename(resume_file.filename)
        extension = original_name.rsplit(".", 1)[1].lower()

        unique_name = f"{uuid.uuid4().hex}.{extension}"

        saved_path = os.path.join(
            UPLOAD_FOLDER,
            unique_name
        )

        resume_file.save(saved_path)

        resume_text = extract_resume_text(saved_path)

        if not resume_text.strip():
            raise ValueError(
                "Unable to extract text from this resume. Please upload another file."
            )

        match_result = calculate_job_match(
            resume_text,
            (job["job_description"] or "") + " " +
            (job["required_skills"] or "")
        )

        match_score = match_result["job_match_score"]

        # Save uploaded resume
        cursor.execute("""
            INSERT INTO resumes
            (user_id, file_name, file_path, extracted_text)
            VALUES (%s, %s, %s, %s)
        """, (
            session["user_id"],
            original_name,
            saved_path,
            resume_text
        ))

        # Save application
        cursor.execute("""
            INSERT INTO applications
            (user_id, job_id, match_score, status)
            VALUES (%s, %s, %s, 'Applied')
        """, (
            session["user_id"],
            job_id,
            match_score
        ))

        connection.commit()

        return jsonify({
            "message": "Successfully applied for the job!",
            "match_score": match_score
        }), 200

    except ValueError as error:

        connection.rollback()

        if saved_path and os.path.exists(saved_path):
            os.remove(saved_path)

        return jsonify({
            "message": str(error)
        }), 400

    except Exception as error:

        connection.rollback()

        print("Application error:", error)

        if saved_path and os.path.exists(saved_path):
            os.remove(saved_path)

        return jsonify({
            "message": "Application failed. Please try again."
        }), 500

    finally:

        cursor.close()
        connection.close()


# ==========================================
# JOB SEEKER - MY APPLICATIONS
# ==========================================

@jobs_bp.route("/my-applications", methods=["GET"])
def my_applications():

    if session.get("role") != "job_seeker":
        return redirect("/login")

    connection = None
    cursor = None

    try:

        user_id = session.get("user_id")

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                applications.id,
                applications.user_id,
                applications.job_id,
                applications.match_score,
                applications.status,
                applications.applied_at,
                jobs.job_title,
                jobs.company_name,
                jobs.location
            FROM applications
            INNER JOIN jobs
                ON applications.job_id = jobs.id
            WHERE applications.user_id = %s
            ORDER BY applications.applied_at DESC
        """, (user_id,))

        applications = cursor.fetchall()

        print("LOGGED-IN USER ID:", user_id, flush=True)
        print("APPLICATIONS FOUND:", len(applications), flush=True)

        return render_template(
            "my_applications.html",
            applications=applications
        )

    except Exception as error:

        print("MY APPLICATIONS ERROR:", error, flush=True)

        return f"Unable to load applications: {error}", 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()


# ==========================================
# JOB SEEKER - DELETE APPLICATION
# Deletes only the selected user's application
# Does NOT delete resume or job records
# ==========================================

@jobs_bp.route(
    "/my-applications/delete/<int:application_id>",
    methods=["POST"]
)
def delete_application(application_id):

    if session.get("role") != "job_seeker":
        return redirect("/login")

    connection = None
    cursor = None

    try:

        user_id = session.get("user_id")

        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            DELETE FROM applications
            WHERE id = %s
            AND user_id = %s
        """, (
            application_id,
            user_id
        ))

        connection.commit()

        if cursor.rowcount == 0:
            return "Application not found or access denied.", 404

        return redirect("/my-applications")

    except Exception as error:

        if connection:
            connection.rollback()

        print("DELETE APPLICATION ERROR:", error)

        return "Unable to delete application. Please try again.", 500

    finally:

        if cursor:
            cursor.close()

        if connection:
            connection.close()
# ========================================
# LEARNING ROADMAP
# ========================================

@jobs_bp.route("/learning-roadmap", methods=["GET"])
def learning_roadmap():

    if not session.get("user_id"):
        return redirect("/login/job-seeker")

    if session.get("role") != "job_seeker":
        return redirect("/login/job-seeker")

    # Get skills passed from Resume Matching
    skills_parameter = request.args.get("skills", "")

    if skills_parameter:
        missing_skills = [
            skill.strip()
            for skill in skills_parameter.split(",")
            if skill.strip()
        ]

        # Save skills in session for future visits
        session["missing_skills"] = missing_skills

    else:
        # Load previously detected missing skills
        missing_skills = session.get("missing_skills", [])

    return render_template(
        "learning_roadmap.html",
        missing_skills=missing_skills
    )
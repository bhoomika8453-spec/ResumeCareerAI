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
from backend.services.resume_parser import extract_candidate_details
from backend.services.ats_scorer import calculate_ats_score
from backend.services.quality_scorer import calculate_quality_score


resume_bp = Blueprint("resume", __name__)

UPLOAD_FOLDER = os.path.abspath("uploads")
ALLOWED_EXTENSIONS = {"pdf", "docx"}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# Extract text from PDF or DOCX
def extract_resume_text(file_path, extension):

    if extension == "pdf":
        with fitz.open(file_path) as pdf:
            return "\n".join(page.get_text() for page in pdf)

    elif extension == "docx":
        document = Document(file_path)

        return "\n".join(
            paragraph.text for paragraph in document.paragraphs
        )

    return ""


# Upload Resume Page
@resume_bp.route("/upload-resume", methods=["GET"])
def upload_resume_page():

    if "user_id" not in session:
        return redirect("/login")

    if session.get("role") != "job_seeker":
        return "Access denied", 403

    return render_template("upload_resume.html")


# Upload Resume Processing
@resume_bp.route("/upload-resume", methods=["POST"])
def upload_resume():

    if "user_id" not in session:
        return jsonify({"message": "Please login first"}), 401

    if session.get("role") != "job_seeker":
        return jsonify({"message": "Access denied"}), 403

    user_id = session["user_id"]

    if "resume" not in request.files:
        return jsonify({"message": "Please select a resume"}), 400

    file = request.files["resume"]

    if file.filename == "":
        return jsonify({"message": "No file selected"}), 400

    original_name = secure_filename(file.filename)

    if "." not in original_name:
        return jsonify({"message": "Invalid file name"}), 400

    extension = original_name.rsplit(".", 1)[-1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        return jsonify({
            "message": "Only PDF and DOCX files are allowed"
        }), 400

    connection = None
    cursor = None
    file_path = None

    try:

        connection = get_db_connection()
        cursor = connection.cursor()

        # Verify logged-in user
        cursor.execute(
            "SELECT id FROM users WHERE id = %s AND role = %s",
            (user_id, "job_seeker")
        )

        if cursor.fetchone() is None:
            return jsonify({
                "message": "Job seeker account not found"
            }), 404

        # Save resume file
        unique_name = str(uuid.uuid4()) + "." + extension
        file_path = os.path.join(UPLOAD_FOLDER, unique_name)

        file.save(file_path)

        # Extract resume text
        extracted_text = extract_resume_text(
            file_path,
            extension
        )

        if not extracted_text or not extracted_text.strip():
            raise ValueError("No readable text found in the resume")

        # Extract candidate details
        candidate_details = extract_candidate_details(extracted_text)

        # Calculate scores
        ats_score = calculate_ats_score(
            extracted_text,
            candidate_details
        )

        quality_score = calculate_quality_score(extracted_text)

        # Insert resume into database
        cursor.execute("""
            INSERT INTO resumes
            (
                user_id,
                file_name,
                file_path,
                extracted_text,
                ats_score,
                quality_score
            )
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            user_id,
            original_name,
            file_path,
            extracted_text,
            ats_score,
            quality_score
        ))

        connection.commit()

        return jsonify({
            "message": "Resume uploaded successfully!",
            "file_name": original_name,
            "ats_score": float(ats_score),
            "quality_score": float(quality_score)
        }), 201

    except Exception as e:

        if connection:
            connection.rollback()

        if file_path and os.path.exists(file_path):
            os.remove(file_path)

        return jsonify({"message": str(e)}), 500

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()


# My Results Page
@resume_bp.route("/results", methods=["GET"])
def my_results():

    if "user_id" not in session:
        return redirect("/login")

    if session.get("role") != "job_seeker":
        return "Access denied", 403

    connection = None
    cursor = None

    try:

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        # Fetch only the logged-in user's resumes
        cursor.execute("""
            SELECT
                id,
                user_id,
                file_name,
                extracted_text,
                ats_score,
                quality_score,
                uploaded_at
            FROM resumes
            WHERE user_id = %s
            ORDER BY uploaded_at DESC, id DESC
        """, (session["user_id"],))

        resumes = cursor.fetchall()

        # Extract candidate details
        for resume in resumes:

            resume["candidate_details"] = extract_candidate_details(
                resume["extracted_text"] or ""
            )

        # Separate latest resume and history
        latest_resume = resumes[0] if resumes else None
        resume_history = resumes[1:] if len(resumes) > 1 else []

        return render_template(
            "results.html",
            latest_resume=latest_resume,
            resume_history=resume_history
        )

    except Exception as e:

        return f"My Results error: {e}", 500

    finally:

        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

# Delete Resume from History
@resume_bp.route("/delete-resume/<int:resume_id>", methods=["POST"])
def delete_resume(resume_id):

    if "user_id" not in session:
        return redirect("/login")

    if session.get("role") != "job_seeker":
        return "Access denied", 403

    connection = None
    cursor = None
    file_path = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Find only the selected user's resume
        cursor.execute("""
            SELECT file_path
            FROM resumes
            WHERE id = %s AND user_id = %s
        """, (resume_id, session["user_id"]))

        resume = cursor.fetchone()

        if resume is None:
            return "Resume not found", 404

        file_path = resume[0]

        # Delete the database record
        cursor.execute("""
            DELETE FROM resumes
            WHERE id = %s AND user_id = %s
        """, (resume_id, session["user_id"]))

        connection.commit()

        # Delete the physical file safely
        if file_path:
            upload_folder = os.path.realpath(UPLOAD_FOLDER)
            saved_file = os.path.realpath(file_path)

            if os.path.commonpath(
                [upload_folder, saved_file]
            ) == upload_folder:

                if os.path.isfile(saved_file):
                    os.remove(saved_file)

        return redirect("/results")

    except Exception as e:

        if connection:
            connection.rollback()

        return f"Resume deletion error: {e}", 500

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()
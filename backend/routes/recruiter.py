import os
import tempfile
from functools import wraps
from flask import Blueprint, render_template, session, redirect, request, flash, send_file
from werkzeug.utils import secure_filename
from backend.models.user import get_db_connection
from backend.services.resume_matcher import evaluate_candidate_match, rank_job_candidates
from backend.services.resume_parser import extract_candidate_details
from backend.services.svm_classifier import (
    DEFAULT_MODELS_DIR,
    TARGET_CATEGORIES,
    get_svm_model_status,
    predict_resume_category,
    train_and_evaluate_svm,
)
from backend.utils.file_handler import extract_text_from_resume_file

recruiter_bp = Blueprint("recruiter", __name__)

UPLOAD_FOLDER = os.path.realpath(os.path.abspath("uploads"))
ALLOWED_APPLICATION_STATUSES = ("Applied", "Under Review", "Shortlisted", "Rejected")


def recruiter_required(view_func):
    """Ensure the user is authenticated and holds the recruiter role."""
    @wraps(view_func)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login/recruiter")

        if session.get("role") != "recruiter":
            flash("Access denied. Recruiter account required.", "danger")
            return redirect("/dashboard")

        return view_func(*args, **kwargs)

    return wrapped_view


def _resolve_safe_resume_file(file_path):
    """Verify the resume file exists inside the uploads directory."""
    if not file_path:
        return None
    real_path = os.path.realpath(file_path)
    if os.path.commonpath([UPLOAD_FOLDER, real_path]) != UPLOAD_FOLDER:
        return None
    if not os.path.isfile(real_path):
        return None
    return real_path


def _resolve_resume_for_application(cursor, user_id, applied_at):
    """Resolve the candidate's resume closest to the application timestamp."""
    if applied_at is not None:
        cursor.execute("""
            SELECT id, user_id, file_name, file_path, extracted_text,
                   ats_score, quality_score, uploaded_at
            FROM resumes
            WHERE user_id = %s
            ORDER BY ABS(TIMESTAMPDIFF(SECOND, uploaded_at, %s)) ASC, id DESC
            LIMIT 1
        """, (user_id, applied_at))
    else:
        cursor.execute("""
            SELECT id, user_id, file_name, file_path, extracted_text,
                   ats_score, quality_score, uploaded_at
            FROM resumes
            WHERE user_id = %s
            ORDER BY uploaded_at DESC, id DESC
            LIMIT 1
        """, (user_id,))
    return cursor.fetchone()


def _get_resume_text(resume_row):
    """Return stored extracted text or safely extract from the resume file on disk."""
    if not resume_row:
        return ""
    stored_text = (resume_row.get("extracted_text") or "").strip()
    if stored_text:
        return stored_text
    safe_path = _resolve_safe_resume_file(resume_row.get("file_path"))
    if not safe_path:
        return ""
    return extract_text_from_resume_file(safe_path)


def _enrich_applications(cursor, applications, job=None, force_recalculate=False):
    """Attach resolved resume metadata, NLP match scores, and skill breakdowns."""
    for app_row in applications:
        resume = _resolve_resume_for_application(
            cursor, app_row["user_id"], app_row.get("applied_at")
        )
        job_desc = job["job_description"] if job else app_row.get("job_description")
        req_skills = job["required_skills"] if job else app_row.get("required_skills")

        if resume:
            safe_file = _resolve_safe_resume_file(resume.get("file_path"))
            extracted_text = _get_resume_text(resume)
            match_eval = evaluate_candidate_match(
                extracted_text,
                job_desc,
                req_skills,
                stored_match_score=app_row.get("match_score"),
                force_recalculate=force_recalculate,
            )
            svm_pred = (
                predict_resume_category(extracted_text)
                if match_eval["is_readable"]
                else {"available": False, "status": "unreadable_resume", "predicted_category": None}
            )
            app_row["resume_id"] = resume["id"]
            app_row["resume_file_name"] = resume["file_name"]
            app_row["has_resume_file"] = bool(safe_file)
            app_row["has_extracted_text"] = match_eval["is_readable"]
            app_row["is_resume_readable"] = match_eval["is_readable"]
            app_row["effective_match_score"] = match_eval["match_score"]
            app_row["score_source"] = match_eval["score_source"]
            app_row["matched_skills"] = match_eval["matched_skills"]
            app_row["missing_skills"] = match_eval["missing_skills"]
            app_row["predicted_category"] = svm_pred["predicted_category"]
            app_row["svm_status"] = svm_pred["status"]
        else:
            match_eval = evaluate_candidate_match(
                "", job_desc, req_skills, stored_match_score=None
            )
            app_row["resume_id"] = None
            app_row["resume_file_name"] = None
            app_row["has_resume_file"] = False
            app_row["has_extracted_text"] = False
            app_row["is_resume_readable"] = False
            app_row["effective_match_score"] = 0.0
            app_row["score_source"] = "unavailable"
            app_row["matched_skills"] = match_eval["matched_skills"]
            app_row["missing_skills"] = match_eval["missing_skills"]
            app_row["predicted_category"] = None
            app_row["svm_status"] = "unreadable_resume"

    return applications


def _render_resume_inspection(application, resume, recruiter_applications):
    """Render candidate_details.html with consistent NLP skill and match evaluation."""
    extracted_text = _get_resume_text(resume)
    if resume and not (resume.get("extracted_text") or "").strip() and extracted_text:
        resume["extracted_text"] = extracted_text

    if application:
        match_eval = evaluate_candidate_match(
            extracted_text,
            application.get("job_description"),
            application.get("required_skills"),
            stored_match_score=application.get("match_score"),
        )
        application["effective_match_score"] = match_eval["match_score"]
        matched_skills = match_eval["matched_skills"]
        missing_skills = match_eval["missing_skills"]
        fallback_name = application["candidate_name"]
        fallback_email = application["candidate_email"]
    else:
        matched_skills, missing_skills = [], []
        fallback_name = resume["candidate_name"] if resume else "Candidate"
        fallback_email = resume["candidate_email"] if resume else ""

    candidate_details = (
        extract_candidate_details(extracted_text)
        if extracted_text.strip()
        else {"candidate_name": fallback_name, "email": fallback_email, "phone": "Not found"}
    )

    has_resume_file = bool(resume and _resolve_safe_resume_file(resume.get("file_path")))
    file_name = (resume.get("file_name") or "") if resume else ""
    is_pdf = file_name.lower().endswith(".pdf")
    svm_prediction = predict_resume_category(extracted_text)

    return render_template(
        "candidate_details.html",
        application=application,
        resume=resume,
        candidate_details=candidate_details,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        has_resume_file=has_resume_file,
        is_pdf=is_pdf,
        svm_prediction=svm_prediction,
        recruiter_applications=recruiter_applications,
    )


def _serve_resume_file(resume_row, as_attachment=True):
    """Safely send a resume file from the uploads directory or return 404."""
    safe_path = _resolve_safe_resume_file(resume_row.get("file_path"))
    if not safe_path:
        return "Resume file not found on server.", 404

    file_name = resume_row.get("file_name") or os.path.basename(safe_path)
    extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""

    if not as_attachment and extension == "pdf":
        return send_file(
            safe_path,
            mimetype="application/pdf",
            as_attachment=False,
            download_name=file_name
        )

    return send_file(
        safe_path,
        as_attachment=True,
        download_name=file_name
    )


def _extract_and_validate_job_form(form):
    """Parse and validate job creation/edit form inputs."""
    job_title = (form.get("job_title") or "").strip()
    company_name = (form.get("company_name") or "").strip()
    location = (form.get("location") or "").strip()
    office_address = (form.get("office_address") or "").strip()
    raw_skills = (form.get("required_skills") or "").strip()
    job_description = (form.get("job_description") or "").strip()

    normalized_skills = ", ".join(
        skill.strip() for skill in raw_skills.split(",") if skill.strip()
    )

    cleaned = {
        "job_title": job_title,
        "company_name": company_name,
        "location": location,
        "office_address": office_address,
        "required_skills": normalized_skills,
        "job_description": job_description,
    }

    if not job_title or not company_name or not location or not normalized_skills or not job_description:
        return cleaned, "Please fill in all required job fields (title, company, location, skills, and description)."

    if len(job_title) > 150:
        return cleaned, "Job title must be 150 characters or fewer."

    if len(company_name) > 150:
        return cleaned, "Company name must be 150 characters or fewer."

    if len(location) > 150:
        return cleaned, "Location must be 150 characters or fewer."

    return cleaned, None


@recruiter_bp.route("/recruiter/dashboard", methods=["GET"])
@recruiter_required
def recruiter_dashboard():
    """Render the recruiter dashboard with live statistics, recent jobs, and recent applications."""
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        recruiter_id = session["user_id"]

        cursor.execute(
            "SELECT COUNT(*) AS total_jobs FROM jobs WHERE recruiter_id = %s",
            (recruiter_id,)
        )
        total_jobs = cursor.fetchone()["total_jobs"]

        cursor.execute("""
            SELECT a.status, COUNT(*) AS cnt
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            WHERE j.recruiter_id = %s
            GROUP BY a.status
        """, (recruiter_id,))

        status_counts = {
            "Applied": 0,
            "Under Review": 0,
            "Shortlisted": 0,
            "Rejected": 0,
        }
        for row in cursor.fetchall():
            if row["status"] in status_counts:
                status_counts[row["status"]] = row["cnt"]

        total_applications = sum(status_counts.values())
        under_review = status_counts["Under Review"]
        shortlisted = status_counts["Shortlisted"]
        rejected = status_counts["Rejected"]

        cursor.execute("""
            SELECT j.id, j.job_title, j.company_name, j.location,
                   j.required_skills, j.created_at,
                   COUNT(a.id) AS applicant_count
            FROM jobs j
            LEFT JOIN applications a ON j.id = a.job_id
            WHERE j.recruiter_id = %s
            GROUP BY j.id, j.job_title, j.company_name, j.location,
                     j.required_skills, j.created_at
            ORDER BY j.created_at DESC, j.id DESC
            LIMIT 5
        """, (recruiter_id,))
        jobs = cursor.fetchall()

        cursor.execute("""
            SELECT a.id, a.job_id, a.match_score, a.status, a.applied_at,
                   j.job_title, j.company_name,
                   u.full_name AS candidate_name, u.email AS candidate_email
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            JOIN users u ON a.user_id = u.id
            WHERE j.recruiter_id = %s
            ORDER BY a.applied_at DESC, a.id DESC
            LIMIT 5
        """, (recruiter_id,))
        recent_applications = cursor.fetchall()

        return render_template(
            "recruiter_dashboard.html",
            jobs=jobs,
            recent_applications=recent_applications,
            total_jobs=total_jobs,
            total_applications=total_applications,
            under_review=under_review,
            shortlisted=shortlisted,
            rejected=rejected
        )

    except Exception as e:
        return f"Recruiter dashboard error: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/jobs", methods=["GET"])
@recruiter_required
def manage_jobs():
    """List all jobs posted by the logged-in recruiter with applicant counts."""
    connection = None
    cursor = None
    search_query = (request.args.get("q") or "").strip()

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        recruiter_id = session["user_id"]

        if search_query:
            like_term = f"%{search_query}%"
            cursor.execute("""
                SELECT j.id, j.job_title, j.company_name, j.location,
                       j.office_address, j.required_skills, j.job_description,
                       j.created_at, COUNT(a.id) AS applicant_count
                FROM jobs j
                LEFT JOIN applications a ON j.id = a.job_id
                WHERE j.recruiter_id = %s
                  AND (
                      j.job_title LIKE %s
                      OR j.company_name LIKE %s
                      OR j.location LIKE %s
                      OR j.required_skills LIKE %s
                  )
                GROUP BY j.id, j.job_title, j.company_name, j.location,
                         j.office_address, j.required_skills, j.job_description,
                         j.created_at
                ORDER BY j.created_at DESC, j.id DESC
            """, (recruiter_id, like_term, like_term, like_term, like_term))
        else:
            cursor.execute("""
                SELECT j.id, j.job_title, j.company_name, j.location,
                       j.office_address, j.required_skills, j.job_description,
                       j.created_at, COUNT(a.id) AS applicant_count
                FROM jobs j
                LEFT JOIN applications a ON j.id = a.job_id
                WHERE j.recruiter_id = %s
                GROUP BY j.id, j.job_title, j.company_name, j.location,
                         j.office_address, j.required_skills, j.job_description,
                         j.created_at
                ORDER BY j.created_at DESC, j.id DESC
            """, (recruiter_id,))

        jobs = cursor.fetchall()

        return render_template(
            "recruiter_jobs.html",
            jobs=jobs,
            search_query=search_query
        )

    except Exception as e:
        return f"Unable to load jobs: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/create-job", methods=["GET", "POST"])
@recruiter_required
def create_job():
    """Create a new job posting owned by the logged-in recruiter."""
    if request.method == "GET":
        return render_template("create_job.html", is_edit=False, job={})

    cleaned, error = _extract_and_validate_job_form(request.form)
    if error:
        flash(error, "danger")
        return render_template("create_job.html", is_edit=False, job=cleaned), 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("""
            INSERT INTO jobs (
                recruiter_id, job_title, company_name,
                job_description, required_skills, location, office_address
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (
            session["user_id"],
            cleaned["job_title"],
            cleaned["company_name"],
            cleaned["job_description"],
            cleaned["required_skills"],
            cleaned["location"],
            cleaned["office_address"] or None
        ))

        connection.commit()
        flash("Job posted successfully!", "success")
        return redirect("/recruiter/jobs")

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to post job: {e}", "danger")
        return render_template("create_job.html", is_edit=False, job=cleaned), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/jobs/<int:job_id>/edit", methods=["GET", "POST"])
@recruiter_required
def edit_job(job_id):
    """Edit an existing job posting owned by the logged-in recruiter."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, recruiter_id, job_title, company_name,
                   job_description, required_skills, location, office_address
            FROM jobs
            WHERE id = %s AND recruiter_id = %s
        """, (job_id, recruiter_id))

        existing_job = cursor.fetchone()
        if not existing_job:
            flash("Job not found or you do not have permission to edit it.", "danger")
            return redirect("/recruiter/jobs")

        if request.method == "GET":
            return render_template("create_job.html", is_edit=True, job=existing_job)

        cleaned, error = _extract_and_validate_job_form(request.form)
        if error:
            cleaned["id"] = job_id
            flash(error, "danger")
            return render_template("create_job.html", is_edit=True, job=cleaned), 400

        cursor.execute("""
            UPDATE jobs
            SET job_title = %s,
                company_name = %s,
                job_description = %s,
                required_skills = %s,
                location = %s,
                office_address = %s
            WHERE id = %s AND recruiter_id = %s
        """, (
            cleaned["job_title"],
            cleaned["company_name"],
            cleaned["job_description"],
            cleaned["required_skills"],
            cleaned["location"],
            cleaned["office_address"] or None,
            job_id,
            recruiter_id
        ))

        connection.commit()
        flash("Job updated successfully!", "success")
        return redirect("/recruiter/jobs")

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to update job: {e}", "danger")
        return redirect("/recruiter/jobs")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/jobs/<int:job_id>/delete", methods=["POST"])
@recruiter_required
def delete_job(job_id):
    """Safely delete a job owned by the recruiter only if no applications exist."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, job_title
            FROM jobs
            WHERE id = %s AND recruiter_id = %s
        """, (job_id, recruiter_id))

        job = cursor.fetchone()
        if not job:
            flash("Job not found or you do not have permission to delete it.", "danger")
            return redirect("/recruiter/jobs")

        cursor.execute(
            "SELECT COUNT(*) AS cnt FROM applications WHERE job_id = %s",
            (job_id,)
        )
        applicant_count = cursor.fetchone()["cnt"]

        if applicant_count > 0:
            flash(
                f"Cannot delete '{job['job_title']}' because {applicant_count} candidate application(s) already exist for this job.",
                "warning"
            )
            return redirect("/recruiter/jobs")

        cursor.execute(
            "DELETE FROM jobs WHERE id = %s AND recruiter_id = %s",
            (job_id, recruiter_id)
        )
        connection.commit()

        flash(f"Job '{job['job_title']}' deleted successfully.", "success")
        return redirect("/recruiter/jobs")

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to delete job: {e}", "danger")
        return redirect("/recruiter/jobs")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/applicants", methods=["GET"])
@recruiter_required
def all_applicants():
    """Display all applicants for jobs owned by the logged-in recruiter."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    raw_job_id = (request.args.get("job_id") or "").strip()
    selected_job_id = int(raw_job_id) if raw_job_id.isdigit() else None
    selected_status = (request.args.get("status") or "").strip()
    if selected_status not in ALLOWED_APPLICATION_STATUSES:
        selected_status = ""
    sort_by = (request.args.get("sort") or "recent").strip()
    if sort_by not in ("recent", "score"):
        sort_by = "recent"

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, job_title, company_name
            FROM jobs
            WHERE recruiter_id = %s
            ORDER BY created_at DESC, id DESC
        """, (recruiter_id,))
        recruiter_jobs = cursor.fetchall()

        query = """
            SELECT a.id, a.user_id, a.job_id, a.match_score, a.status, a.applied_at,
                   j.job_title, j.company_name, j.location,
                   j.job_description, j.required_skills,
                   u.full_name AS candidate_name, u.email AS candidate_email
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            JOIN users u ON a.user_id = u.id
            WHERE j.recruiter_id = %s
        """
        params = [recruiter_id]

        if selected_job_id is not None:
            query += " AND a.job_id = %s"
            params.append(selected_job_id)

        if selected_status:
            query += " AND a.status = %s"
            params.append(selected_status)

        query += " ORDER BY a.applied_at DESC, a.id DESC"

        cursor.execute(query, tuple(params))
        applications = cursor.fetchall()
        _enrich_applications(cursor, applications)

        if sort_by == "score":
            applications = sorted(
                applications,
                key=lambda item: float(item.get("effective_match_score", 0.0)),
                reverse=True,
            )

        return render_template(
            "recruiter_applicants.html",
            applications=applications,
            recruiter_jobs=recruiter_jobs,
            selected_job_id=selected_job_id,
            selected_status=selected_status,
            sort_by=sort_by,
            allowed_statuses=ALLOWED_APPLICATION_STATUSES
        )

    except Exception as e:
        return f"Unable to load applicants: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/jobs/<int:job_id>/candidates", methods=["GET"])
@recruiter_required
def job_candidates(job_id):
    """Display applicants for a specific job owned by the logged-in recruiter."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    selected_status = (request.args.get("status") or "").strip()
    if selected_status not in ALLOWED_APPLICATION_STATUSES:
        selected_status = ""

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, recruiter_id, job_title, company_name, location,
                   office_address, required_skills, job_description, created_at
            FROM jobs
            WHERE id = %s AND recruiter_id = %s
        """, (job_id, recruiter_id))

        job = cursor.fetchone()
        if not job:
            flash("Job not found or you do not have permission to view its candidates.", "danger")
            return redirect("/recruiter/jobs")

        query = """
            SELECT a.id, a.user_id, a.job_id, a.match_score, a.status, a.applied_at,
                   u.full_name AS candidate_name, u.email AS candidate_email
            FROM applications a
            JOIN users u ON a.user_id = u.id
            WHERE a.job_id = %s
        """
        params = [job_id]

        if selected_status:
            query += " AND a.status = %s"
            params.append(selected_status)

        query += " ORDER BY a.applied_at DESC, a.id DESC"

        cursor.execute(query, tuple(params))
        applications = cursor.fetchall()
        _enrich_applications(cursor, applications, job=job)
        applications = rank_job_candidates(applications)

        return render_template(
            "recruiter_job_candidates.html",
            job=job,
            applications=applications,
            selected_status=selected_status,
            allowed_statuses=ALLOWED_APPLICATION_STATUSES
        )

    except Exception as e:
        return f"Unable to load job candidates: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/jobs/<int:job_id>/screen", methods=["POST"])
@recruiter_required
def screen_job_candidates(job_id):
    """Recalculate TF-IDF cosine similarity scores for all applicants of an owned job."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]
    next_view = (request.form.get("next") or "candidates").strip()

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, job_title, job_description, required_skills
            FROM jobs
            WHERE id = %s AND recruiter_id = %s
        """, (job_id, recruiter_id))
        job = cursor.fetchone()

        if not job:
            flash("Job not found or you do not have permission to screen its candidates.", "danger")
            return redirect("/recruiter/jobs")

        cursor.execute("""
            SELECT id, user_id, job_id, match_score, applied_at
            FROM applications
            WHERE job_id = %s
        """, (job_id,))
        applications = cursor.fetchall()

        if not applications:
            flash("No applicants to screen for this job yet.", "info")
            if next_view == "screening":
                return redirect(f"/recruiter/screening?job_id={job_id}")
            return redirect(f"/recruiter/jobs/{job_id}/candidates")

        _enrich_applications(cursor, applications, job=job, force_recalculate=True)

        updated_count = 0
        unreadable_count = 0
        for app_row in applications:
            if app_row.get("is_resume_readable"):
                cursor.execute("""
                    UPDATE applications
                    SET match_score = %s
                    WHERE id = %s AND job_id = %s
                """, (app_row["effective_match_score"], app_row["id"], job_id))
                updated_count += 1
            else:
                unreadable_count += 1

        connection.commit()

        if unreadable_count > 0:
            flash(
                f"NLP screening updated {updated_count} applicant(s); {unreadable_count} applicant(s) had missing or unreadable resumes.",
                "warning"
            )
        else:
            flash(
                f"NLP screening completed and ranked {updated_count} applicant(s) for '{job['job_title']}'.",
                "success"
            )

        if next_view == "screening":
            return redirect(f"/recruiter/screening?job_id={job_id}")
        return redirect(f"/recruiter/jobs/{job_id}/candidates")

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to run candidate screening: {e}", "danger")
        return redirect(f"/recruiter/jobs/{job_id}/candidates")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/screening", methods=["GET"])
@recruiter_required
def candidate_screening():
    """Job-specific NLP candidate screening and ranking console."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]
    raw_job_id = (request.args.get("job_id") or "").strip()
    requested_job_id = int(raw_job_id) if raw_job_id.isdigit() else None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT j.id, j.job_title, j.company_name, j.location,
                   j.required_skills, j.job_description, j.created_at,
                   COUNT(a.id) AS applicant_count
            FROM jobs j
            LEFT JOIN applications a ON j.id = a.job_id
            WHERE j.recruiter_id = %s
            GROUP BY j.id, j.job_title, j.company_name, j.location,
                     j.required_skills, j.job_description, j.created_at
            ORDER BY applicant_count DESC, j.created_at DESC, j.id DESC
        """, (recruiter_id,))
        recruiter_jobs = cursor.fetchall()

        selected_job = None
        ranked_candidates = []
        screening_stats = {
            "total": 0,
            "readable": 0,
            "top_score": 0.0,
            "avg_score": 0.0,
        }

        if recruiter_jobs:
            if requested_job_id is not None:
                selected_job = next(
                    (j for j in recruiter_jobs if j["id"] == requested_job_id),
                    None
                )
                if not selected_job:
                    flash("Selected job was not found or belongs to another recruiter.", "warning")
                    selected_job = recruiter_jobs[0]
            else:
                selected_job = recruiter_jobs[0]

            cursor.execute("""
                SELECT a.id, a.user_id, a.job_id, a.match_score, a.status, a.applied_at,
                       u.full_name AS candidate_name, u.email AS candidate_email
                FROM applications a
                JOIN users u ON a.user_id = u.id
                WHERE a.job_id = %s
                ORDER BY a.applied_at DESC, a.id DESC
            """, (selected_job["id"],))
            applications = cursor.fetchall()

            _enrich_applications(cursor, applications, job=selected_job)
            ranked_candidates = rank_job_candidates(applications)

            if ranked_candidates:
                scores = [float(c["effective_match_score"]) for c in ranked_candidates]
                screening_stats = {
                    "total": len(ranked_candidates),
                    "readable": sum(1 for c in ranked_candidates if c.get("is_resume_readable")),
                    "top_score": round(max(scores), 2),
                    "avg_score": round(sum(scores) / len(scores), 2),
                }

        svm_status = get_svm_model_status()

        return render_template(
            "recruiter_screening.html",
            recruiter_jobs=recruiter_jobs,
            selected_job=selected_job,
            ranked_candidates=ranked_candidates,
            screening_stats=screening_stats,
            svm_status=svm_status
        )

    except Exception as e:
        return f"Unable to load candidate screening: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/applications/<int:application_id>/resume", methods=["GET"])
@recruiter_required
def application_resume(application_id):
    """Inspect or download the resume associated with an owned job's application."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT a.id, a.user_id, a.job_id, a.match_score, a.status, a.applied_at,
                   j.job_title, j.company_name, j.location,
                   j.job_description, j.required_skills,
                   u.full_name AS candidate_name, u.email AS candidate_email
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            JOIN users u ON a.user_id = u.id
            WHERE a.id = %s AND j.recruiter_id = %s
        """, (application_id, recruiter_id))

        application = cursor.fetchone()
        if not application:
            return "Application not found or access denied.", 404

        resume = _resolve_resume_for_application(
            cursor, application["user_id"], application.get("applied_at")
        )

        if request.args.get("download") == "1":
            if not resume:
                return "Resume not found for this application.", 404
            return _serve_resume_file(resume, as_attachment=True)

        if request.args.get("inline") == "1":
            if not resume:
                return "Resume not found for this application.", 404
            return _serve_resume_file(resume, as_attachment=False)

        return _render_resume_inspection(application, resume, [application])

    except Exception as e:
        return f"Unable to inspect application resume: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/resumes/<int:resume_id>/view", methods=["GET"])
@recruiter_required
def view_resume(resume_id):
    """Safely view or download a resume only if linked to an application on this recruiter's job."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT r.id, r.user_id, r.file_name, r.file_path, r.extracted_text,
                   r.ats_score, r.quality_score, r.uploaded_at,
                   u.full_name AS candidate_name, u.email AS candidate_email
            FROM resumes r
            JOIN users u ON r.user_id = u.id
            WHERE r.id = %s
        """, (resume_id,))
        resume = cursor.fetchone()

        if not resume:
            return "Resume not found or access denied.", 404

        cursor.execute("""
            SELECT a.id, a.user_id, a.job_id, a.match_score, a.status, a.applied_at,
                   j.job_title, j.company_name, j.location,
                   j.job_description, j.required_skills
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            WHERE a.user_id = %s AND j.recruiter_id = %s
            ORDER BY a.applied_at DESC, a.id DESC
        """, (resume["user_id"], recruiter_id))
        recruiter_applications = cursor.fetchall()

        matched_applications = []
        for app_row in recruiter_applications:
            resolved = _resolve_resume_for_application(
                cursor, app_row["user_id"], app_row.get("applied_at")
            )
            if resolved and resolved["id"] == resume_id:
                app_row["candidate_name"] = resume["candidate_name"]
                app_row["candidate_email"] = resume["candidate_email"]
                matched_applications.append(app_row)

        if not matched_applications:
            return "Resume not found or access denied.", 404

        if request.args.get("download") == "1":
            return _serve_resume_file(resume, as_attachment=True)

        if request.args.get("inline") == "1":
            return _serve_resume_file(resume, as_attachment=False)

        return _render_resume_inspection(
            matched_applications[0], resume, matched_applications
        )

    except Exception as e:
        return f"Unable to view resume: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/svm-model", methods=["GET", "POST"])
@recruiter_required
def svm_model_page():
    """Inspect SVM model status/evaluation metrics or train from a labelled CSV dataset."""
    if request.method == "POST":
        if "dataset" not in request.files or not request.files["dataset"].filename:
            flash("Please select a labelled CSV dataset file.", "danger")
            return redirect("/recruiter/svm-model")

        dataset_file = request.files["dataset"]
        original_name = secure_filename(dataset_file.filename)
        if not original_name.lower().endswith(".csv"):
            flash("Only CSV dataset files (.csv) are supported.", "danger")
            return redirect("/recruiter/svm-model")

        temp_csv_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as tmp:
                temp_csv_path = tmp.name
            dataset_file.save(temp_csv_path)

            metadata = train_and_evaluate_svm(
                csv_path=temp_csv_path,
                models_dir=DEFAULT_MODELS_DIR,
                dataset_source=original_name,
            )
            flash(
                f"SVM model trained on {metadata['total_usable_samples']} labelled resumes "
                f"(Test Accuracy: {metadata['metrics']['accuracy'] * 100:.2f}%).",
                "success"
            )
        except ValueError as err:
            flash(str(err), "danger")
        except Exception as err:
            flash(f"Unable to train SVM model: {err}", "danger")
        finally:
            if temp_csv_path and os.path.exists(temp_csv_path):
                os.remove(temp_csv_path)

        return redirect("/recruiter/svm-model")

    svm_status = get_svm_model_status(models_dir=DEFAULT_MODELS_DIR)
    return render_template(
        "recruiter_svm_model.html",
        svm_status=svm_status,
        target_categories=TARGET_CATEGORIES,
    )


def _safe_recruiter_redirect(target_url, default="/recruiter/applicants"):
    """Allow redirects only to internal /recruiter/ paths."""
    if (
        target_url
        and target_url.startswith("/recruiter/")
        and not target_url.startswith("//")
        and "\r" not in target_url
        and "\n" not in target_url
    ):
        return target_url
    return default


@recruiter_bp.route("/recruiter/applications/<int:application_id>/status", methods=["POST"])
@recruiter_required
def update_application_status(application_id):
    """Update an application's status only if the job belongs to the logged-in recruiter."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]
    new_status = (request.form.get("status") or "").strip()
    next_url = _safe_recruiter_redirect((request.form.get("next") or "").strip())

    if new_status not in ALLOWED_APPLICATION_STATUSES:
        flash("Invalid application status selected.", "danger")
        return redirect(next_url)

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT a.id, a.job_id, a.status, j.job_title, u.full_name AS candidate_name
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            JOIN users u ON a.user_id = u.id
            WHERE a.id = %s AND j.recruiter_id = %s
        """, (application_id, recruiter_id))

        app_row = cursor.fetchone()
        if not app_row:
            flash("Application not found or you do not have permission to update it.", "danger")
            return redirect(next_url)

        cursor.execute("""
            UPDATE applications a
            JOIN jobs j ON a.job_id = j.id
            SET a.status = %s
            WHERE a.id = %s AND j.recruiter_id = %s
        """, (new_status, application_id, recruiter_id))

        connection.commit()
        flash(
            f"Updated {app_row['candidate_name']}'s application for '{app_row['job_title']}' to '{new_status}'.",
            "success"
        )
        return redirect(next_url)

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to update application status: {e}", "danger")
        return redirect(next_url)

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/profile", methods=["GET"])
@recruiter_required
def recruiter_profile():
    """Display the logged-in recruiter's profile and associated company info."""
    connection = None
    cursor = None
    recruiter_id = session["user_id"]

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id, full_name, email, role, created_at
            FROM users
            WHERE id = %s AND role = 'recruiter'
        """, (recruiter_id,))
        user = cursor.fetchone()

        if not user:
            session.clear()
            return redirect("/login/recruiter")

        session["full_name"] = user["full_name"]
        session["email"] = user["email"]

        cursor.execute("""
            SELECT company_name,
                   COUNT(*) AS job_count,
                   GROUP_CONCAT(DISTINCT NULLIF(TRIM(location), '') ORDER BY location SEPARATOR ', ') AS locations,
                   MAX(created_at) AS latest_job_at
            FROM jobs
            WHERE recruiter_id = %s
              AND company_name IS NOT NULL
              AND TRIM(company_name) != ''
            GROUP BY company_name
            ORDER BY job_count DESC, latest_job_at DESC
        """, (recruiter_id,))
        companies = cursor.fetchall()

        cursor.execute(
            "SELECT COUNT(*) AS total_jobs FROM jobs WHERE recruiter_id = %s",
            (recruiter_id,)
        )
        total_jobs = cursor.fetchone()["total_jobs"]

        cursor.execute("""
            SELECT COUNT(*) AS total_applications
            FROM applications a
            JOIN jobs j ON a.job_id = j.id
            WHERE j.recruiter_id = %s
        """, (recruiter_id,))
        total_applications = cursor.fetchone()["total_applications"]

        return render_template(
            "recruiter_profile.html",
            user=user,
            companies=companies,
            total_jobs=total_jobs,
            total_applications=total_applications
        )

    except Exception as e:
        return f"Unable to load recruiter profile: {e}", 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@recruiter_bp.route("/recruiter/profile/update", methods=["POST"])
@recruiter_required
def update_recruiter_profile():
    """Update the logged-in recruiter's name and email."""
    recruiter_id = session["user_id"]
    full_name = (request.form.get("full_name") or "").strip()
    email = (request.form.get("email") or "").strip().lower()

    if not full_name or not email:
        flash("Full name and email are required.", "danger")
        return redirect("/recruiter/profile")

    if len(full_name) > 100:
        flash("Full name must be 100 characters or fewer.", "danger")
        return redirect("/recruiter/profile")

    if len(email) > 150 or "@" not in email or "." not in email.split("@")[-1]:
        flash("Please enter a valid email address.", "danger")
        return redirect("/recruiter/profile")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT id
            FROM users
            WHERE email = %s AND id != %s
        """, (email, recruiter_id))
        if cursor.fetchone():
            flash("This email is already registered to another account.", "danger")
            return redirect("/recruiter/profile")

        cursor.execute("""
            UPDATE users
            SET full_name = %s, email = %s
            WHERE id = %s AND role = 'recruiter'
        """, (full_name, email, recruiter_id))
        connection.commit()

        session["full_name"] = full_name
        session["email"] = email

        flash("Profile updated successfully!", "success")
        return redirect("/recruiter/profile")

    except Exception as e:
        if connection:
            connection.rollback()
        flash(f"Unable to update profile: {e}", "danger")
        return redirect("/recruiter/profile")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

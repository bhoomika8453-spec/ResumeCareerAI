from flask import (
    Blueprint, request, jsonify, render_template,
    session, redirect, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from backend.models.user import get_db_connection
import mysql.connector

auth_bp = Blueprint("auth", __name__)


# ================================================================
# ORIGINAL JSON APIs
# ================================================================

@auth_bp.route("/register", methods=["POST"])
def register():

    data = request.get_json(silent=True) or {}

    full_name = data.get("full_name")
    email = data.get("email")
    password = data.get("password")
    role = data.get("role")

    if not all([full_name, email, password, role]):
        return jsonify({"message": "All fields are required"}), 400

    if role not in ["job_seeker", "recruiter"]:
        return jsonify({"message": "Invalid role"}), 400

    hashed_password = generate_password_hash(password)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        query = """
            INSERT INTO users (full_name, email, password, role)
            VALUES (%s, %s, %s, %s)
        """
        cursor.execute(query, (full_name, email, hashed_password, role))
        connection.commit()

        return jsonify({"message": "Registration successful!"}), 201

    except mysql.connector.IntegrityError:
        return jsonify({"message": "Email already registered"}), 409

    except Exception as e:
        return jsonify({"message": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@auth_bp.route("/login", methods=["POST"])
def login():

    data = request.get_json(silent=True) or {}

    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"message": "Email and password are required"}), 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user is None:
            return jsonify({"message": "User not found"}), 404

        if not check_password_hash(user[3], password):
            return jsonify({"message": "Incorrect password"}), 401

        return jsonify({
            "message": "Login successful!",
            "user_id": user[0],
            "full_name": user[1],
            "email": user[2],
            "role": user[4]
        }), 200

    except Exception as e:
        return jsonify({"message": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ================================================================
# PAGE ROUTES
# ================================================================

@auth_bp.route("/register", methods=["GET"])
def register_page():

    if session.get("user_id"):
        return _redirect_by_role(session.get("role"))

    return render_template("register.html")


@auth_bp.route("/login/job-seeker", methods=["GET"])
def login_seeker_page():

    if session.get("user_id"):
        return _redirect_by_role(session.get("role"))

    return render_template("login_seeker.html")


@auth_bp.route("/login/recruiter", methods=["GET"])
def login_recruiter_page():

    if session.get("user_id"):
        return _redirect_by_role(session.get("role"))

    return render_template("login_recruiter.html")


@auth_bp.route("/login", methods=["GET"])
def login_page():
    return redirect("/register")


@auth_bp.route("/forgot-password", methods=["GET"])
def forgot_password_page():
    return render_template("forgot_password.html")


# ================================================================
# PROFILE - DISPLAY USER DETAILS
# ================================================================

@auth_bp.route("/profile", methods=["GET"])
def profile():

    if not session.get("user_id"):
        return redirect("/login/job-seeker")

    if session.get("role") != "job_seeker":
        return redirect("/login/job-seeker")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            SELECT id, full_name, email, role
            FROM users
            WHERE id = %s
            """,
            (session["user_id"],)
        )

        user = cursor.fetchone()

        if not user:
            session.clear()
            return redirect("/login/job-seeker")

        session["full_name"] = user[1]
        session["email"] = user[2]

        return render_template(
            "profile.html",
            user={
                "id": user[0],
                "full_name": user[1],
                "email": user[2],
                "role": user[3]
            }
        )

    except Exception as e:
        print("PROFILE ERROR:", e)
        flash("Unable to load your profile.", "danger")
        return redirect("/dashboard")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ================================================================
# PROFILE - UPDATE USER DETAILS
# ================================================================

@auth_bp.route("/profile/update", methods=["POST"])
def update_profile():

    if not session.get("user_id"):
        return redirect("/login/job-seeker")

    if session.get("role") != "job_seeker":
        return redirect("/login/job-seeker")

    full_name = request.form.get("full_name", "").strip()
    email = request.form.get("email", "").strip().lower()

    if not full_name or not email:
        flash("Name and email are required.", "danger")
        return redirect("/profile")

    if "@" not in email or "." not in email.split("@")[-1]:
        flash("Please enter a valid email address.", "danger")
        return redirect("/profile")

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        # Check whether another account already uses this email
        cursor.execute(
            """
            SELECT id
            FROM users
            WHERE email = %s AND id != %s
            """,
            (email, session["user_id"])
        )

        existing_user = cursor.fetchone()

        if existing_user:
            flash("This email is already registered to another account.", "danger")
            return redirect("/profile")

        # Update the existing user's details
        cursor.execute(
            """
            UPDATE users
            SET full_name = %s, email = %s
            WHERE id = %s
            """,
            (full_name, email, session["user_id"])
        )

        connection.commit()

        # Update session details
        session["full_name"] = full_name
        session["email"] = email

        flash("Profile updated successfully!", "success")
        return redirect("/profile")

    except mysql.connector.IntegrityError:
        if connection:
            connection.rollback()

        flash("This email is already registered.", "danger")
        return redirect("/profile")

    except Exception as e:
        if connection:
            connection.rollback()

        print("PROFILE UPDATE ERROR:", e)

        flash("Unable to update profile. Please try again.", "danger")
        return redirect("/profile")

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ================================================================
# SESSION REGISTER
# ================================================================

@auth_bp.route("/register-session", methods=["POST"])
def register_session():

    data = request.get_json(silent=True) or {}

    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip()
    password = data.get("password", "")
    confirm = data.get("confirm_password", "")
    role = data.get("role", "")

    if not all([full_name, email, password, confirm, role]):
        return jsonify({"message": "All fields are required"}), 400

    if password != confirm:
        return jsonify({"message": "Passwords do not match"}), 400

    if len(password) < 6:
        return jsonify({"message": "Password must be at least 6 characters"}), 400

    if role not in ["job_seeker", "recruiter"]:
        return jsonify({"message": "Please select a valid role"}), 400

    hashed_password = generate_password_hash(password)

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute(
            """
            INSERT INTO users (full_name, email, password, role)
            VALUES (%s, %s, %s, %s)
            """,
            (full_name, email, hashed_password, role)
        )

        connection.commit()

        login_url = (
            "/login/recruiter"
            if role == "recruiter"
            else "/login/job-seeker"
        )

        return jsonify({
            "message": "Registration successful! Please log in.",
            "redirect_url": login_url
        }), 201

    except mysql.connector.IntegrityError:
        return jsonify({"message": "This email is already registered"}), 409

    except Exception as e:
        if connection:
            connection.rollback()

        return jsonify({"message": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ================================================================
# SESSION LOGIN
# ================================================================

@auth_bp.route("/login-session", methods=["POST"])
def login_session():

    data = request.get_json(silent=True) or {}

    email = data.get("email", "").strip()
    password = data.get("password", "")
    expected_role = data.get("role", "")

    if not email or not password:
        return jsonify({"message": "Email and password are required"}), 400

    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor()

        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user is None:
            return jsonify({"message": "No account found with this email"}), 404

        if not check_password_hash(user[3], password):
            return jsonify({"message": "Incorrect password"}), 401

        actual_role = user[4]

        if expected_role and actual_role != expected_role:

            portal = (
                "HR Recruiter"
                if actual_role == "recruiter"
                else "Job Seeker"
            )

            return jsonify({
                "message": f"This account is registered as a {portal}. Please use the correct login page."
            }), 403

        session["user_id"] = user[0]
        session["full_name"] = user[1]
        session["email"] = user[2]
        session["role"] = actual_role

        redirect_url = (
            "/recruiter/dashboard"
            if actual_role == "recruiter"
            else "/dashboard"
        )

        return jsonify({
            "message": "Login successful!",
            "user_id": user[0],
            "full_name": user[1],
            "role": actual_role,
            "redirect_url": redirect_url
        }), 200

    except Exception as e:
        return jsonify({"message": str(e)}), 500

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


# ================================================================
# LOGOUT
# ================================================================

@auth_bp.route("/logout")
def logout():

    session.clear()
    return redirect("/register")


# ================================================================
# HELPER
# ================================================================

def _redirect_by_role(role):

    if role == "recruiter":
        return redirect("/recruiter/dashboard")

    return redirect("/dashboard")
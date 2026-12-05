import re
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from flask import Flask, abort, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
import os
from flask import send_from_directory
from image_upload import prepare_image
import secrets


from flask import Flask, abort, redirect, render_template, request, url_for
from openai import OpenAIError

from triage import suggest_triage

app = Flask(__name__)
app.config["DATABASE"] = Path(app.instance_path) / "work_orders.sqlite3"
app.config["UPLOAD_FOLDER"] = Path(app.instance_path) / "uploads"
app.config["MAX_IMAGE_SIZE"] = 5 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
app.config.update(
    SECRET_KEY=os.environ.get("FLASK_SECRET_KEY"),
    STAFF_USERNAME=os.environ.get("STAFF_USERNAME", "staff"),
    STAFF_PASSWORD_HASH=os.environ.get("STAFF_PASSWORD_HASH"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)


def ensure_work_orders_schema(connection):
    connection.execute("""
        CREATE TABLE IF NOT EXISTS work_orders (
            id INTEGER PRIMARY KEY,
            resident_name TEXT,
            resident_phone TEXT,
            resident_email TEXT,
            title TEXT,
            unit TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'New',
            staff_priority TEXT,
            appointment_at TEXT,
            assigned_technician TEXT,
            image_filename TEXT,
            tracking_token TEXT,
            archived_at TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """
    )
    # Add nullable fields to databases created before these features.
    columns = {
        column[1] for column in connection.execute("PRAGMA table_info(work_orders)")
    }
    migrations = {
        "resident_name": "ALTER TABLE work_orders ADD COLUMN resident_name TEXT",
        "resident_phone": "ALTER TABLE work_orders ADD COLUMN resident_phone TEXT",
        "resident_email": "ALTER TABLE work_orders ADD COLUMN resident_email TEXT",
        "title": "ALTER TABLE work_orders ADD COLUMN title TEXT",
        "staff_priority": "ALTER TABLE work_orders ADD COLUMN staff_priority TEXT",
        "appointment_at": "ALTER TABLE work_orders ADD COLUMN appointment_at TEXT",
        "assigned_technician": "ALTER TABLE work_orders ADD COLUMN assigned_technician TEXT",
        "archived_at": "ALTER TABLE work_orders ADD COLUMN archived_at TEXT",
        "image_filename": "ALTER TABLE work_orders ADD COLUMN image_filename TEXT",
        "tracking_token": "ALTER TABLE work_orders ADD COLUMN tracking_token TEXT",
    }

    for column, statement in migrations.items():
        if column not in columns:
            connection.execute(statement)

    connection.execute("""
    CREATE UNIQUE INDEX IF NOT EXISTS idx_work_orders_tracking_token
    ON work_orders(tracking_token)
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS resident_updates (
            id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL REFERENCES work_orders(id),
            message TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)

    connection.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_updates_order_id
        ON resident_updates(order_id)
    """)

def ensure_triage_suggestions_schema(connection):
    """Create the AI triage table and migrate older databases."""
    connection.execute("""
        CREATE TABLE IF NOT EXISTS triage_suggestions (
            order_id INTEGER PRIMARY KEY REFERENCES work_orders(id),
            category TEXT NOT NULL,
            priority TEXT NOT NULL,
            reason TEXT NOT NULL,
            external_specialist TEXT,
            specialist_type TEXT
        )
    """)

    # Preserve existing suggestions while supporting new AI fields.
    columns = {
        column[1]
        for column in connection.execute(
            "PRAGMA table_info(triage_suggestions)"
        )
    }

    migrations = {
        "external_specialist":
            "ALTER TABLE triage_suggestions ADD COLUMN external_specialist TEXT",
        "specialist_type":
            "ALTER TABLE triage_suggestions ADD COLUMN specialist_type TEXT",
    }

    for column, statement in migrations.items():
        if column not in columns:
            connection.execute(statement)

@app.before_request
def require_staff_login():
    staff_routes = {
        "maintenance",
        "update_status",
        "update_priority",
        "update_appointment",
        "update_coordination",
        "archive_request",
        "restore_request",
        "archived_requests",
        "view_request_image",
    }

    if request.endpoint in staff_routes and not session.get("staff_signed_in"):
        if request.method == "GET":
            return redirect(url_for("staff_login"))
        abort(403)


@app.route("/staff/login", methods=["GET", "POST"])
def staff_login():
    if session.get("staff_signed_in"):
        return redirect(url_for("maintenance"))

    if request.method == "POST":
        password_hash = app.config["STAFF_PASSWORD_HASH"]
        if not app.secret_key or not password_hash:
            return render_template(
                "staff_login.html",
                error="Staff sign-in is unavailable. Check the server configuration.",
            ), 503

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if username == app.config["STAFF_USERNAME"] and check_password_hash(
            password_hash, password
        ):
            session.clear()
            session["staff_signed_in"] = True
            return redirect(url_for("maintenance"), code=303)

        return render_template(
            "staff_login.html", error="Incorrect username or password."
        ), 401

    return render_template("staff_login.html")


@app.post("/staff/logout")
def staff_logout():
    session.clear()
    return redirect(url_for("staff_login"), code=303)

@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        request_id = request.args.get("submitted", type=int)
        tracking_url = None

        submitted = session.get("submitted_request")

        if submitted and submitted["id"] == request_id:
            tracking_url = url_for(
                "resident_tracking",
                token=submitted["token"],
            )
            

        response = app.make_response(
            render_template(
                "index.html",
                request_id=request_id,
                tracking_url=tracking_url,
            )
        )

        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Referrer-Policy"] = "no-referrer"

        return response

    resident_name = request.form.get("resident_name", "").strip()
    resident_phone = request.form.get("resident_phone", "").strip()
    resident_email = request.form.get("resident_email", "").strip()
    title = request.form.get("title", "").strip()
    unit = request.form.get("unit", "").strip()
    description = request.form.get("description", "").strip()

    error = None
    if not (
        1 <= len(resident_name) <= 100
        and 1 <= len(title) <= 100
        and 1 <= len(unit) <= 30
        and 1 <= len(description) <= 2000
    ):
        error = (
            "Enter a resident name and title (up to 100 characters each), "
            "a unit (up to 30), and a description (up to 2,000)."
        )
    elif len(resident_phone) > 30:
        error = "Keep the optional phone number to 30 characters or fewer."
    elif resident_email and (
        len(resident_email) > 254
        or re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", resident_email) is None
    ):
        error = "Enter a valid email address or leave it blank."

    image_filename = None
    image_data = None

    if error is None:
        try:
            image_filename, image_data = prepare_image(
                request.files.get("image"),
                app.config["MAX_IMAGE_SIZE"],
        )
        except ValueError as exc:
            error = str(exc)

    if error:
        return render_template(
            "index.html",
            error=error,
            resident_name=resident_name,
            resident_phone=resident_phone,
            resident_email=resident_email,
            title=title,
            unit=unit,
            description=description,
        ), 400

    tracking_token = secrets.token_urlsafe(32)
    database = Path(app.config["DATABASE"])
    database.parent.mkdir(parents=True, exist_ok=True)

    image_path = None

    try:
        if image_filename and image_data:
            upload_folder = Path(app.config["UPLOAD_FOLDER"])
            upload_folder.mkdir(parents=True, exist_ok=True)

            image_path = upload_folder / image_filename
            image_path.write_bytes(image_data)

        with closing(sqlite3.connect(database)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            ensure_work_orders_schema(connection)

            cursor = connection.execute(
                """
                INSERT INTO work_orders (
                    resident_name,
                    resident_phone,
                    resident_email,
                    title,
                    unit,
                    description,
                    image_filename,
                    tracking_token
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    resident_name,
                    resident_phone,
                    resident_email,
                    title,
                    unit,
                    description,
                    image_filename,
                    tracking_token,
                ),
            )
            request_id = cursor.lastrowid

    except (OSError, sqlite3.Error):
        if image_path is not None:
            image_path.unlink(missing_ok=True)

        app.logger.exception("Failed to save maintenance request.")
        abort(500, description="Unable to save maintenance request.")

    session["submitted_request"] = {
        "id": request_id,
        "token": tracking_token,
    }

    return redirect(url_for("home", submitted=request_id), code=303)


@app.get("/track/<token>")
def resident_tracking(token):
    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection:
        connection.row_factory = sqlite3.Row

        with connection:
            connection.execute("BEGIN IMMEDIATE")
            ensure_work_orders_schema(connection)

            order = connection.execute(
                """
                SELECT id, title, unit, description, status,
                       appointment_at, created_at, archived_at
                FROM work_orders
                WHERE tracking_token = ?
                """,
                (token,),
            ).fetchone()

        if order is None:
            abort(404)

        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row

            updates = connection.execute(
                """
                SELECT message, created_at
                FROM resident_updates
                WHERE order_id = ?
                ORDER BY id ASC
                """,
                (order["id"],),
            ).fetchall()

        response = app.make_response(
            render_template(
                "resident_tracking.html",
                order=order,
                updates=updates,
                token=token,
            )
        )

    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"

    return response

@app.post("/track/<token>/update")
def submit_resident_update(token):
    message = request.form.get("message", "").strip()

    if not 1 <= len(message) <= 1000:
        abort(400, description="Enter an update between 1 and 1,000 characters.")

    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        order = connection.execute(
            """
            SELECT id, status, archived_at
            FROM work_orders
            WHERE tracking_token = ?
            """,
            (token,),
        ).fetchone()

        if order is None:
            abort(404)

        order_id, status, archived_at = order

        if status == "Completed" or archived_at is not None:
            abort(400, description="This request no longer accepts updates.")

        connection.execute(
            """
            INSERT INTO resident_updates (order_id, message)
            VALUES (?, ?)
            """,
            (order_id, message),
        )

    return redirect(
        url_for("resident_tracking", token=token),
        code=303,
    )

def get_resident_updates(connection):
    updates_by_order = {}

    updates = connection.execute(
        """
        SELECT order_id, message, created_at
        FROM resident_updates
        ORDER BY id ASC
        """
    ).fetchall()

    for update in updates:
        updates_by_order.setdefault(
            update["order_id"], []
        ).append(update)

    return updates_by_order

SORT_OPTIONS = {
    "newest": ("Newest request", "work_orders.id DESC"),
    "oldest": ("Oldest request", "work_orders.id ASC"),
    "priority": ("Highest staff priority", "CASE staff_priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 WHEN 'Low' THEN 3 ELSE 4 END, created_at ASC, work_orders.id ASC"),
    "appointment": ("Earliest appointment", "CASE WHEN appointment_at IS NULL OR appointment_at = '' THEN 1 ELSE 0 END, appointment_at ASC, work_orders.id ASC"),
}
FILTER_OPTIONS = {
    "all": "All requests",
    "review": "Awaiting staff review",
    "unscheduled": "Awaiting scheduling",
    "scheduled": "Scheduled",
}


def dashboard_view():
    sort = request.args.get("sort", "newest")
    filter_by = request.args.get("filter", "all")
    return (sort if sort in SORT_OPTIONS else "newest",
            filter_by if filter_by in FILTER_OPTIONS else "all")


def dashboard_redirect():
    sort, filter_by = dashboard_view()
    return redirect(url_for("maintenance", sort=sort, filter=filter_by), code=303)


def matches_filter(order, filter_by):
    active = order["status"] != "Completed"
    reviewed = order["staff_priority"] in ("High", "Medium", "Low")
    scheduled = bool(order["appointment_at"])

    return {
        "all": True,
        "review": active and not reviewed,
        "unscheduled": active and reviewed and not scheduled,
        "scheduled": active and scheduled,
    }[filter_by]


@app.route("/maintenance", methods=["GET", "POST"])
def maintenance():
    sort, filter_by = dashboard_view()
    database = Path(app.config["DATABASE"])
    orders = []
    updates_by_order = {}

    if database.exists():
        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row

            with connection:
                connection.execute("BEGIN IMMEDIATE")
                ensure_work_orders_schema(connection)
                ensure_triage_suggestions_schema(connection)

            orders = connection.execute(f"""
                SELECT work_orders.id, resident_name, resident_phone,
                    resident_email, title, unit, description, status,
                    staff_priority, appointment_at, assigned_technician,
                    image_filename, category, priority, reason,
                    external_specialist, specialist_type
                FROM work_orders
                LEFT JOIN triage_suggestions ON order_id = work_orders.id
                WHERE work_orders.archived_at IS NULL
                ORDER BY {SORT_OPTIONS[sort][1]}
            """).fetchall()

            updates_by_order = get_resident_updates(connection)

    selected_id = None
    triage_error = None

    if request.method == "POST":
        selected_id = request.form.get("order_id", type=int)
        order = next(
            (order for order in orders if order["id"] == selected_id),
            None,
        )

        if order is None:
            abort(404)

        try:
            # Only the issue description goes to the AI service.
            suggestion = suggest_triage(order["description"])

        except (OpenAIError, KeyError, ValueError):
            triage_error = (
                "AI triage is unavailable. "
                "You can still review this request manually."
            )

        else:
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute("BEGIN IMMEDIATE")

                # Ensure the request has not been archived during AI processing.
                active_order = connection.execute(
                    """
                    SELECT id FROM work_orders
                    WHERE id = ? AND archived_at IS NULL
                    """,
                    (selected_id,),
                ).fetchone()

                if active_order is None:
                    abort(409, description="Request is no longer active.")

                # Save advisory AI results separately from staff decisions.
                connection.execute(
                    """
                    INSERT INTO triage_suggestions (
                        order_id,
                        category,
                        priority,
                        reason,
                        external_specialist,
                        specialist_type
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(order_id) DO UPDATE SET
                        category = excluded.category,
                        priority = excluded.priority,
                        reason = excluded.reason,
                        external_specialist = excluded.external_specialist,
                        specialist_type = excluded.specialist_type
                    """,
                    (
                        selected_id,
                        suggestion["category"],
                        suggestion["priority"],
                        suggestion["reason"],
                        suggestion["external_specialist"],
                        suggestion["specialist_type"],
                    ),
                )

            return dashboard_redirect()

    return render_template(
        "maintenance.html",
        orders=[
            order for order in orders
            if matches_filter(order, filter_by)
        ],
        total_orders=len(orders),
        sort=sort,
        filter_by=filter_by,
        sort_options=SORT_OPTIONS,
        filter_options=FILTER_OPTIONS,
        selected_id=selected_id,
        triage_error=triage_error,
        updates_by_order=updates_by_order,
    )

@app.post("/maintenance/<int:order_id>/coordination")
def update_coordination(order_id):
    status = request.form.get("status")
    priority = request.form.get("priority", "").strip()
    appointment = request.form.get("appointment_at", "").strip()
    assigned_technician = request.form.get(
        "assigned_technician", ""
    ).strip()

    if status not in ("New", "In Progress", "Completed"):
        abort(400, description="Invalid status.")

    if priority not in ("", "Low", "Medium", "High"):
        abort(400, description="Invalid priority.")

    if len(assigned_technician) > 100:
        abort(400, description="Technician name is too long.")

    appointment_at = None

    if appointment:
        try:
            appointment_at = datetime.strptime(
                appointment, "%Y-%m-%dT%H:%M"
            ).isoformat(timespec="minutes")
        except ValueError:
            abort(400, description="Enter a valid appointment date and time.")

    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            """
            UPDATE work_orders
            SET status = ?,
                staff_priority = ?,
                appointment_at = ?,
                assigned_technician = ?
            WHERE id = ? AND archived_at IS NULL
            """,
            (
                status,
                priority or None,
                appointment_at,
                assigned_technician or None,
                order_id,
            ),
        )

        if result.rowcount == 0:
            abort(404)

    return dashboard_redirect()

@app.post("/maintenance/<int:order_id>/status")
def update_status(order_id):
    status = request.form.get("status")

    if status not in {"New", "In Progress", "Completed"}:
        abort(400)

    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            """
            UPDATE work_orders
            SET status = ?
            WHERE id = ? AND archived_at IS NULL
            """,
            (status, order_id),
        )

        if result.rowcount == 0:
            abort(404)

    return dashboard_redirect()


@app.post("/maintenance/<int:order_id>/priority")
def update_priority(order_id):
    priority = request.form.get("priority")
    if priority not in ("Low", "Medium", "High"):
        abort(400)

    database = Path(app.config["DATABASE"])
    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)
        result = connection.execute(
            "UPDATE work_orders SET staff_priority = ? WHERE id = ? AND archived_at IS NULL",
            (priority, order_id),
        )
        if result.rowcount == 0:
            abort(404)

    return dashboard_redirect()


@app.post("/maintenance/<int:order_id>/appointment")
def update_appointment(order_id):
    appointment = request.form.get("appointment_at", "").strip()
    assigned_technician = request.form.get(
        "assigned_technician", ""
    ).strip()

    if len(assigned_technician) > 100:
        abort(400, description="Technician name is too long.")

    try:
        appointment_at = datetime.strptime(
            appointment, "%Y-%m-%dT%H:%M"
        )
    except ValueError:
        abort(400, description="Enter a valid appointment date and time.")

    database = Path(app.config["DATABASE"])
    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            """
            UPDATE work_orders
            SET appointment_at = ?, assigned_technician = ?
            WHERE id = ? AND archived_at IS NULL
            """,
            (
                appointment_at.isoformat(timespec="minutes"),
                assigned_technician or None,
                order_id,
            ),
        )

        if result.rowcount == 0:
            abort(404)

    return dashboard_redirect()

@app.get("/maintenance/<int:order_id>/image")
def view_request_image(order_id):
    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            "SELECT image_filename FROM work_orders WHERE id = ?",
            (order_id,),
        ).fetchone()

    if result is None or not result[0]:
        abort(404)

    response = send_from_directory(
        app.config["UPLOAD_FOLDER"],
        result[0],
        mimetype="image/jpeg",
    )

    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response

@app.post("/maintenance/<int:order_id>/archive")
def archive_request(order_id):
    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            """
            UPDATE work_orders
            SET archived_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND status = 'Completed'
              AND archived_at IS NULL
            """,
            (order_id,),
        )

        if result.rowcount == 0:
            abort(400, description="Only completed, unarchived requests can be archived.")

    return dashboard_redirect()

@app.post("/maintenance/<int:order_id>/restore")
def restore_request(order_id):
    database = Path(app.config["DATABASE"])

    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_work_orders_schema(connection)

        result = connection.execute(
            """
            UPDATE work_orders
            SET archived_at = NULL
            WHERE id = ?
              AND archived_at IS NOT NULL
            """,
            (order_id,),
        )

        if result.rowcount == 0:
            abort(400, description="Request is not archived.")

    return redirect(url_for("archived_requests"), code=303)

@app.get("/maintenance/archived")
def archived_requests():
    database = Path(app.config["DATABASE"])
    orders = []

    if database.exists():
        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row

            with connection:
                connection.execute("BEGIN IMMEDIATE")
                ensure_work_orders_schema(connection)
                ensure_triage_suggestions_schema(connection)

            # Retrieve archived requests and their AI recommendations.
            orders = connection.execute("""
                SELECT work_orders.*, category, priority, reason,
                       external_specialist, specialist_type
                FROM work_orders
                LEFT JOIN triage_suggestions
                    ON order_id = work_orders.id
                WHERE archived_at IS NOT NULL
                ORDER BY archived_at DESC, work_orders.id DESC
            """).fetchall()

    return render_template(
        "archived_requests.html",
        orders=orders,
    )

    return render_template(
        "archived_requests.html",
        orders=orders,
    )

if __name__ == "__main__":
    app.run()

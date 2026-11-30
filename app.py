import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime

from flask import Flask, abort, redirect, render_template, request, url_for
from openai import OpenAIError

from triage import suggest_triage

app = Flask(__name__)
app.config["DATABASE"] = Path(app.instance_path) / "work_orders.sqlite3"


@app.route("/", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        return render_template(
            "index.html",
            request_id=request.args.get("submitted", type=int),
        )

    unit = request.form.get("unit", "").strip()
    description = request.form.get("description", "").strip()

    if not unit or not description or len(unit) > 30 or len(description) > 2000:
        return render_template(
            "index.html",
            error="Enter a unit (up to 30 characters) and a description (up to 2,000 characters).",
            unit=unit,
            description=description,
        ), 400

    database = Path(app.config["DATABASE"])
    database.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS work_orders (
                id INTEGER PRIMARY KEY,
                unit TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'New',
                staff_priority TEXT,
                appointment_at TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cursor = connection.execute(
            "INSERT INTO work_orders (unit, description) VALUES (?, ?)",
            (unit, description),
        )
        request_id = cursor.lastrowid

    return redirect(url_for("home", submitted=request_id), code=303)


@app.route("/maintenance", methods=["GET", "POST"])
def maintenance():
    database = Path(app.config["DATABASE"])
    orders = []

    if database.exists():
        with closing(sqlite3.connect(database)) as connection:
            connection.row_factory = sqlite3.Row

            with connection:
                connection.execute("BEGIN IMMEDIATE")
                columns = {
                    column["name"]
                    for column in connection.execute("PRAGMA table_info(work_orders)")
                }

                if "staff_priority" not in columns:
                    connection.execute(
                        "ALTER TABLE work_orders ADD COLUMN staff_priority TEXT"
                    )

                if "appointment_at" not in columns:
                    connection.execute(
                        "ALTER TABLE work_orders ADD COLUMN appointment_at TEXT"
                    )

                connection.execute("""
                    CREATE TABLE IF NOT EXISTS triage_suggestions (
                        order_id INTEGER PRIMARY KEY REFERENCES work_orders(id),
                        category TEXT NOT NULL,
                        priority TEXT NOT NULL,
                        reason TEXT NOT NULL
                    )
                """)

            orders = connection.execute("""
                SELECT work_orders.id, unit, description, status,
                       work_orders.staff_priority, work_orders.appointment_at,
                       category, priority, reason
                FROM work_orders
                LEFT JOIN triage_suggestions ON order_id = work_orders.id
                ORDER BY work_orders.id DESC
            """).fetchall()

    selected_id = None
    triage_error = None

    if request.method == "POST":
        selected_id = request.form.get("order_id", type=int)
        order = next((order for order in orders if order["id"] == selected_id), None)
        if order is None:
            abort(404)

        try:
            suggestion = suggest_triage(order["description"])
        except (OpenAIError, KeyError, ValueError):
            triage_error = (
                "AI triage is unavailable. You can still review this request manually."
            )
        else:
            with closing(sqlite3.connect(database)) as connection, connection:
                connection.execute(
                    """
                    INSERT INTO triage_suggestions (order_id, category, priority, reason)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(order_id) DO UPDATE SET
                        category = excluded.category,
                        priority = excluded.priority,
                        reason = excluded.reason
                    """,
                    (
                        selected_id,
                        suggestion["category"],
                        suggestion["priority"],
                        suggestion["reason"],
                    ),
                )
            return redirect(url_for("maintenance"), code=303)

    return render_template(
        "maintenance.html",
        orders=orders,
        selected_id=selected_id,
        triage_error=triage_error,
    )


@app.post("/maintenance/<int:order_id>/status")
def update_status(order_id):
    status = request.form.get("status")
    if status not in ("New", "In Progress", "Completed"):
        abort(400)

    database = Path(app.config["DATABASE"])
    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        result = connection.execute(
            "UPDATE work_orders SET status = ? WHERE id = ?",
            (status, order_id),
        )
        if result.rowcount == 0:
            abort(404)

    return redirect(url_for("maintenance"), code=303)

@app.post("/maintenance/<int:order_id>/priority")
def update_priority(order_id):
    priority = request.form.get("priority")
    if priority not in ("Low", "Medium", "High"):
        abort(400)

    database = Path(app.config["DATABASE"])
    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        result = connection.execute(
            "UPDATE work_orders SET staff_priority = ? WHERE id = ?",
            (priority, order_id),
        )
        if result.rowcount == 0:
            abort(404)

    return redirect(url_for("maintenance"), code=303)

@app.post("/maintenance/<int:order_id>/appointment")
def update_appointment(order_id):
    appointment = request.form.get("appointment_at", "").strip()

    try:
        appointment_at = datetime.strptime(appointment, "%Y-%m-%dT%H:%M")
    except ValueError:
        abort(400, description="Enter a valid appointment date and time.")

    database = Path(app.config["DATABASE"])
    if not database.exists():
        abort(404)

    with closing(sqlite3.connect(database)) as connection, connection:
        result = connection.execute(
            "UPDATE work_orders SET appointment_at = ? WHERE id = ?",
            (appointment_at.isoformat(timespec="minutes"), order_id),
        )
        if result.rowcount == 0:
            abort(404)

    return redirect(url_for("maintenance"), code=303)

if __name__ == "__main__":
    app.run()

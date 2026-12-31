"""Event Ticket Booking and QR Check-in System - Flask Application."""

import hmac
import os
import re
import secrets
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps

import mysql.connector
import qrcode
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from db import get_db_connection

app = Flask(__name__)
app.config.from_object(Config)

if not app.config.get("SECRET_KEY"):
    raise RuntimeError(
        "SECRET_KEY is not set. Copy .env.example to .env and configure a random SECRET_KEY."
    )

# Ensure the folder for generated QR PNG images exists.
os.makedirs(app.config["QR_CODE_DIR"], exist_ok=True)

BOOKING_REF_PATTERN = re.compile(r"^EVT-[A-F0-9]{8}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


# ---------------------------------------------------------------------------
# Security & Template Helpers
# ---------------------------------------------------------------------------


def get_csrf_token():
    """Return the session's CSRF token, creating one if it does not exist."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    return session["csrf_token"]


@app.before_request
def protect_from_csrf():
    """Validate CSRF token on every state-changing request."""
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("csrf_token")
        provided = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRF-Token")
            or ""
        )
        if not expected or not provided or not hmac.compare_digest(expected, provided):
            if request.path == "/admin/verify-qr":
                return (
                    jsonify(
                        {
                            "result": "error",
                            "message": "Invalid or missing CSRF token. Refresh the page and try again.",
                        }
                    ),
                    400,
                )
            flash("Your session expired or the form token was invalid. Please try again.", "danger")
            return redirect(request.referrer or url_for("index"))


@app.context_processor
def inject_template_globals():
    """Make shared values available in all Jinja2 templates."""
    return {
        "csrf_token": get_csrf_token,
        "currency": app.config["CURRENCY_SYMBOL"],
        "max_tickets": app.config["MAX_TICKETS_PER_BOOKING"],
    }


@app.template_filter("currency_fmt")
def currency_fmt(value):
    """Format a decimal amount as INR (or 'Free' when zero)."""
    amount = Decimal(str(value))
    if amount == 0:
        return "Free"
    return f"{app.config['CURRENCY_SYMBOL']}{amount:,.2f}"


def login_user_session(user):
    """Reset the session on login (prevents session fixation) and store user info."""
    session.clear()
    session["user_id"] = user["user_id"]
    session["user_name"] = user["name"]
    session["role"] = user["role"]
    session["csrf_token"] = secrets.token_hex(32)


def is_admin():
    """Return True if the current logged-in user is an admin."""
    return session.get("role") == "admin" and "user_id" in session


def login_required(view):
    """Restrict a route to logged-in users."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    """Restrict a route to logged-in admin accounts."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            if request.path == "/admin/verify-qr":
                return (
                    jsonify({"result": "error", "message": "Admin login required."}),
                    401,
                )
            flash("Please log in as an admin to access that page.", "warning")
            return redirect(url_for("admin_login"))
        if session.get("role") != "admin":
            if request.path == "/admin/verify-qr":
                return (
                    jsonify({"result": "error", "message": "Admin access required."}),
                    403,
                )
            flash("Admin access is required to view that page.", "danger")
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapper


def authenticate_user(email, password):
    """Look up a user by email and verify their hashed password."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT user_id, name, email, password_hash, role
            FROM users
            WHERE email = %s
            """,
            (email,),
        )
        user = cursor.fetchone()
        if user and check_password_hash(user["password_hash"], password):
            return user
        return None
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


def is_valid_booking_ref(booking_ref):
    """Validate that a booking reference matches EVT-XXXXXXXX format."""
    return bool(BOOKING_REF_PATTERN.match(booking_ref or ""))


def generate_booking_ref():
    """Generate a random, hard-to-guess booking reference like EVT-3F9A21C8."""
    return f"EVT-{secrets.token_hex(4).upper()}"


def ensure_qr_code(booking_ref):
    """Ensure a QR PNG encoding only the booking_ref exists on disk."""
    if not is_valid_booking_ref(booking_ref):
        raise ValueError("Invalid booking reference format.")

    filename = f"{booking_ref}.png"
    abs_path = os.path.join(app.config["QR_CODE_DIR"], filename)

    if not os.path.exists(abs_path):
        qr = qrcode.QRCode(
            version=1,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=4,
        )
        qr.add_data(booking_ref)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        img.save(abs_path)

    return f"qr_codes/{filename}"


def parse_event_form(form):
    """Validate Add/Edit Event form inputs and return (data, errors)."""
    errors = []

    title = form.get("title", "").strip()
    description = form.get("description", "").strip()
    venue = form.get("venue", "").strip()
    event_date_raw = form.get("event_date", "").strip()
    price_raw = form.get("price", "").strip()
    capacity_raw = form.get("total_capacity", "").strip()

    if not title or len(title) > 150:
        errors.append("Title is required and must be 150 characters or fewer.")
    if not venue or len(venue) > 200:
        errors.append("Venue is required and must be 200 characters or fewer.")

    event_date = None
    try:
        event_date = datetime.strptime(event_date_raw, "%Y-%m-%dT%H:%M")
    except ValueError:
        errors.append("Please enter a valid event date and time.")

    price = None
    try:
        price = Decimal(price_raw).quantize(Decimal("0.01"))
        if price < 0:
            errors.append("Price cannot be negative.")
    except (InvalidOperation, ValueError):
        errors.append("Please enter a valid price (0 for a free event).")

    total_capacity = None
    try:
        total_capacity = int(capacity_raw)
        if total_capacity <= 0:
            errors.append("Total capacity must be greater than zero.")
    except ValueError:
        errors.append("Total capacity must be a whole number.")

    data = {
        "title": title,
        "description": description,
        "venue": venue,
        "event_date": event_date,
        "event_date_raw": event_date_raw,
        "price": price,
        "price_raw": price_raw,
        "total_capacity": total_capacity,
        "capacity_raw": capacity_raw,
    }
    return data, errors


def fetch_booking_details_by_ref(cursor, booking_ref):
    """Fetch combined booking, event, and attendee details for display/check-in."""
    cursor.execute(
        """
        SELECT
            b.booking_id,
            b.booking_ref,
            b.user_id,
            b.event_id,
            b.quantity,
            b.total_amount,
            b.qr_path,
            b.status,
            b.checked_in_at,
            b.created_at,
            u.name AS user_name,
            u.email AS user_email,
            e.title AS event_title,
            e.event_date,
            e.venue,
            e.price AS unit_price
        FROM bookings b
        JOIN users u ON b.user_id = u.user_id
        JOIN events e ON b.event_id = e.event_id
        WHERE b.booking_ref = %s
        """,
        (booking_ref,),
    )
    return cursor.fetchone()


# ---------------------------------------------------------------------------
# Public & Authentication Routes
# ---------------------------------------------------------------------------


@app.route("/")
def index():
    """Browse all events, separating upcoming events from past events."""
    now = datetime.now()
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT event_id, title, description, event_date, venue,
                   price, total_capacity, available_tickets
            FROM events
            ORDER BY event_date ASC
            """
        )
        events = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    upcoming_events = [e for e in events if e["event_date"] >= now]
    past_events = sorted(
        [e for e in events if e["event_date"] < now],
        key=lambda e: e["event_date"],
        reverse=True,
    )
    return render_template(
        "index.html",
        upcoming_events=upcoming_events,
        past_events=past_events,
    )


@app.route("/events/<int:event_id>")
def event_detail(event_id):
    """Display full details for one event and show booking form if eligible."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT event_id, title, description, event_date, venue,
                   price, total_capacity, available_tickets
            FROM events
            WHERE event_id = %s
            """,
            (event_id,),
        )
        event = cursor.fetchone()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    if not event:
        abort(404)

    is_past = event["event_date"] < datetime.now()
    max_bookable = min(event["available_tickets"], app.config["MAX_TICKETS_PER_BOOKING"])
    return render_template(
        "event_detail.html",
        event=event,
        is_past=is_past,
        max_bookable=max_bookable,
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    """Register a new attendee account (always role='user')."""
    if "user_id" in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if not name or len(name) > 100:
            errors.append("Name is required and must be 100 characters or fewer.")
        if not EMAIL_PATTERN.match(email) or len(email) > 150:
            errors.append("Please enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters long.")
        if password != confirm_password:
            errors.append("Passwords do not match.")

        if errors:
            for msg in errors:
                flash(msg, "danger")
            return render_template("register.html", name=name, email=email)

        password_hash = generate_password_hash(password)
        conn = get_db_connection(autocommit=False)
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO users (name, email, password_hash, role)
                VALUES (%s, %s, %s, 'user')
                """,
                (name, email, password_hash),
            )
            conn.commit()
            flash("Registration successful! Please log in.", "success")
            return redirect(url_for("login"))
        except mysql.connector.IntegrityError as exc:
            conn.rollback()
            if exc.errno == 1062:
                flash("An account with that email already exists.", "danger")
            else:
                flash("Could not create your account. Please try again.", "danger")
            return render_template("register.html", name=name, email=email)
        finally:
            if cursor is not None:
                cursor.close()
            conn.close()

    return render_template("register.html", name="", email="")


@app.route("/login", methods=["GET", "POST"])
def login():
    """User login route (reuses shared password verification helper)."""
    if "user_id" in session:
        return redirect(url_for("admin_dashboard") if is_admin() else url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = authenticate_user(email, password)

        if not user:
            flash("Invalid email or password.", "danger")
            return render_template("login.html", email=email)

        login_user_session(user)
        flash(f"Welcome back, {user['name']}!", "success")

        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))

        next_url = request.args.get("next", "")
        # Only redirect to local relative paths (prevents open-redirect attacks)
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("index"))

    return render_template("login.html", email="")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """Dedicated admin login route (requires role='admin')."""
    if "user_id" in session:
        if is_admin():
            return redirect(url_for("admin_dashboard"))
        flash("You are logged in as a regular user, not an admin.", "warning")
        return redirect(url_for("index"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = authenticate_user(email, password)

        if not user or user["role"] != "admin":
            flash("Invalid admin credentials.", "danger")
            return render_template("admin/login.html", email=email)

        login_user_session(user)
        flash(f"Signed in as admin ({user['name']}).", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin/login.html", email="")


@app.route("/logout", methods=["POST"])
def logout():
    """Clear the user's session."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("index"))


# ---------------------------------------------------------------------------
# User Booking Routes
# ---------------------------------------------------------------------------


@app.route("/events/<int:event_id>/book", methods=["POST"])
@login_required
def book_event(event_id):
    """Book 1..MAX_TICKETS_PER_BOOKING tickets using a locked DB transaction."""
    quantity_raw = request.form.get("quantity", "").strip()
    try:
        quantity = int(quantity_raw)
    except ValueError:
        flash("Please enter a valid number of tickets.", "danger")
        return redirect(url_for("event_detail", event_id=event_id))

    max_allowed = app.config["MAX_TICKETS_PER_BOOKING"]
    if quantity < 1 or quantity > max_allowed:
        flash(f"You can book between 1 and {max_allowed} tickets per booking.", "danger")
        return redirect(url_for("event_detail", event_id=event_id))

    conn = get_db_connection(autocommit=False)
    cursor = None
    booking_ref = None
    try:
        cursor = conn.cursor(dictionary=True)

        # Lock this event row until commit/rollback to prevent overbooking
        cursor.execute(
            """
            SELECT event_id, title, event_date, price, available_tickets
            FROM events
            WHERE event_id = %s
            FOR UPDATE
            """,
            (event_id,),
        )
        event = cursor.fetchone()

        if not event:
            conn.rollback()
            abort(404)

        if event["event_date"] < datetime.now():
            conn.rollback()
            flash("This event has already ended and can no longer be booked.", "warning")
            return redirect(url_for("event_detail", event_id=event_id))

        if event["available_tickets"] < quantity:
            conn.rollback()
            flash(
                f"Only {event['available_tickets']} ticket(s) remaining for this event.",
                "danger",
            )
            return redirect(url_for("event_detail", event_id=event_id))

        # Always calculate total_amount on the server using the locked event price
        total_amount = Decimal(str(event["price"])) * quantity

        # Update remaining ticket count
        cursor.execute(
            """
            UPDATE events
            SET available_tickets = available_tickets - %s
            WHERE event_id = %s
            """,
            (quantity, event_id),
        )

        # Retry briefly in the unlikely event of a duplicate booking_ref
        inserted = False
        for _ in range(5):
            candidate_ref = generate_booking_ref()
            qr_rel_path = f"qr_codes/{candidate_ref}.png"
            try:
                cursor.execute(
                    """
                    INSERT INTO bookings
                        (booking_ref, user_id, event_id, quantity, total_amount, qr_path, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'booked')
                    """,
                    (
                        candidate_ref,
                        session["user_id"],
                        event_id,
                        quantity,
                        total_amount,
                        qr_rel_path,
                    ),
                )
                booking_ref = candidate_ref
                inserted = True
                break
            except mysql.connector.IntegrityError as exc:
                if exc.errno != 1062:
                    raise

        if not inserted:
            conn.rollback()
            flash("Could not generate a unique booking reference. Please try again.", "danger")
            return redirect(url_for("event_detail", event_id=event_id))

        conn.commit()
    except mysql.connector.Error:
        conn.rollback()
        flash("Booking failed due to a database error. Please try again.", "danger")
        return redirect(url_for("event_detail", event_id=event_id))
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    # Generate QR PNG after DB commit; /bookings/<ref> will also regenerate if missing
    try:
        ensure_qr_code(booking_ref)
    except OSError:
        flash(
            "Your booking is confirmed, and your QR code will be regenerated when loaded.",
            "warning",
        )

    flash("Booking confirmed! Present this QR code at the event entrance.", "success")
    return redirect(url_for("booking_detail", booking_ref=booking_ref))


@app.route("/bookings")
@login_required
def my_bookings():
    """Show booking history for the currently logged-in user."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT
                b.booking_ref,
                b.quantity,
                b.total_amount,
                b.status,
                b.checked_in_at,
                b.created_at,
                e.event_id,
                e.title AS event_title,
                e.event_date,
                e.venue
            FROM bookings b
            JOIN events e ON b.event_id = e.event_id
            WHERE b.user_id = %s
            ORDER BY b.created_at DESC
            """,
            (session["user_id"],),
        )
        bookings = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return render_template("bookings.html", bookings=bookings)


@app.route("/bookings/<string:booking_ref>")
@login_required
def booking_detail(booking_ref):
    """Show booking confirmation and QR code ticket (owner only)."""
    booking_ref = booking_ref.strip().upper()
    if not is_valid_booking_ref(booking_ref):
        abort(404)

    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        booking = fetch_booking_details_by_ref(cursor, booking_ref)
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    if not booking:
        abort(404)

    # Prevent users from viewing another person's ticket
    if booking["user_id"] != session["user_id"]:
        abort(403)

    qr_rel_path = ensure_qr_code(booking["booking_ref"])
    return render_template("booking_detail.html", booking=booking, qr_rel_path=qr_rel_path)


# ---------------------------------------------------------------------------
# Admin Routes
# ---------------------------------------------------------------------------


@app.route("/admin/dashboard")
@admin_required
def admin_dashboard():
    """Admin overview with key booking statistics and recent bookings."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT COUNT(*) AS total_events FROM events")
        total_events = cursor.fetchone()["total_events"]

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_bookings,
                COALESCE(SUM(quantity), 0) AS total_tickets,
                COALESCE(SUM(CASE WHEN status = 'checked_in' THEN 1 ELSE 0 END), 0) AS checked_in_bookings,
                COALESCE(SUM(CASE WHEN status = 'checked_in' THEN quantity ELSE 0 END), 0) AS checked_in_tickets,
                COALESCE(SUM(total_amount), 0) AS total_amount
            FROM bookings
            """
        )
        stats = cursor.fetchone()
        stats["total_events"] = total_events

        cursor.execute(
            """
            SELECT
                b.booking_ref,
                b.quantity,
                b.total_amount,
                b.status,
                b.created_at,
                u.name AS user_name,
                e.title AS event_title
            FROM bookings b
            JOIN users u ON b.user_id = u.user_id
            JOIN events e ON b.event_id = e.event_id
            ORDER BY b.created_at DESC
            LIMIT 5
            """
        )
        recent_bookings = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        recent_bookings=recent_bookings,
    )


@app.route("/admin/events")
@admin_required
def admin_events():
    """List all events with sold count and booking count for admin management."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT
                e.event_id,
                e.title,
                e.event_date,
                e.venue,
                e.price,
                e.total_capacity,
                e.available_tickets,
                COUNT(b.booking_id) AS booking_count
            FROM events e
            LEFT JOIN bookings b ON e.event_id = b.event_id
            GROUP BY e.event_id
            ORDER BY e.event_date DESC
            """
        )
        events = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return render_template("admin/events.html", events=events, now=datetime.now())


@app.route("/admin/events/new", methods=["GET", "POST"])
@admin_required
def admin_event_new():
    """Create a new event (available_tickets starts equal to total_capacity)."""
    if request.method == "POST":
        data, errors = parse_event_form(request.form)
        if errors:
            for msg in errors:
                flash(msg, "danger")
            return render_template("admin/event_form.html", mode="new", form_data=data, event_id=None)

        conn = get_db_connection(autocommit=False)
        cursor = None
        try:
            cursor = conn.cursor()
            cursor.execute(
                """
                INSERT INTO events
                    (title, description, event_date, venue, price, total_capacity, available_tickets, created_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    data["title"],
                    data["description"],
                    data["event_date"],
                    data["venue"],
                    data["price"],
                    data["total_capacity"],
                    data["total_capacity"],
                    session["user_id"],
                ),
            )
            conn.commit()
            flash("Event created successfully.", "success")
            return redirect(url_for("admin_events"))
        except mysql.connector.Error:
            conn.rollback()
            flash("Could not create the event due to a database error.", "danger")
            return render_template("admin/event_form.html", mode="new", form_data=data, event_id=None)
        finally:
            if cursor is not None:
                cursor.close()
            conn.close()

    return render_template("admin/event_form.html", mode="new", form_data={}, event_id=None)


@app.route("/admin/events/<int:event_id>/edit", methods=["GET", "POST"])
@admin_required
def admin_event_edit(event_id):
    """Edit an existing event while safely recalculating available_tickets."""
    if request.method == "POST":
        data, errors = parse_event_form(request.form)
        if errors:
            for msg in errors:
                flash(msg, "danger")
            return render_template(
                "admin/event_form.html",
                mode="edit",
                form_data=data,
                event_id=event_id,
            )

        conn = get_db_connection(autocommit=False)
        cursor = None
        try:
            cursor = conn.cursor(dictionary=True)
            cursor.execute(
                """
                SELECT total_capacity, available_tickets
                FROM events
                WHERE event_id = %s
                FOR UPDATE
                """,
                (event_id,),
            )
            existing = cursor.fetchone()
            if not existing:
                conn.rollback()
                abort(404)

            already_booked = existing["total_capacity"] - existing["available_tickets"]
            if data["total_capacity"] < already_booked:
                conn.rollback()
                flash(
                    f"Capacity cannot be less than {already_booked} because {already_booked} ticket(s) are already booked.",
                    "danger",
                )
                return render_template(
                    "admin/event_form.html",
                    mode="edit",
                    form_data=data,
                    event_id=event_id,
                    already_booked=already_booked,
                )

            new_available = data["total_capacity"] - already_booked
            cursor.execute(
                """
                UPDATE events
                SET title = %s,
                    description = %s,
                    event_date = %s,
                    venue = %s,
                    price = %s,
                    total_capacity = %s,
                    available_tickets = %s
                WHERE event_id = %s
                """,
                (
                    data["title"],
                    data["description"],
                    data["event_date"],
                    data["venue"],
                    data["price"],
                    data["total_capacity"],
                    new_available,
                    event_id,
                ),
            )
            conn.commit()
            flash("Event updated successfully.", "success")
            return redirect(url_for("admin_events"))
        except mysql.connector.Error:
            conn.rollback()
            flash("Could not update the event due to a database error.", "danger")
            return render_template(
                "admin/event_form.html",
                mode="edit",
                form_data=data,
                event_id=event_id,
            )
        finally:
            if cursor is not None:
                cursor.close()
            conn.close()

    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT event_id, title, description, event_date, venue,
                   price, total_capacity, available_tickets
            FROM events
            WHERE event_id = %s
            """,
            (event_id,),
        )
        event = cursor.fetchone()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    if not event:
        abort(404)

    already_booked = event["total_capacity"] - event["available_tickets"]
    form_data = {
        "title": event["title"],
        "description": event["description"] or "",
        "venue": event["venue"],
        "event_date_raw": event["event_date"].strftime("%Y-%m-%dT%H:%M"),
        "price_raw": f"{event['price']:.2f}",
        "capacity_raw": str(event["total_capacity"]),
    }
    return render_template(
        "admin/event_form.html",
        mode="edit",
        form_data=form_data,
        event_id=event_id,
        already_booked=already_booked,
    )


@app.route("/admin/events/<int:event_id>/delete", methods=["POST"])
@admin_required
def admin_event_delete(event_id):
    """Delete an event only if it has no bookings (ON DELETE RESTRICT)."""
    conn = get_db_connection(autocommit=False)
    cursor = None
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM events WHERE event_id = %s", (event_id,))
        if cursor.rowcount == 0:
            conn.rollback()
            flash("Event not found.", "warning")
        else:
            conn.commit()
            flash("Event deleted successfully.", "success")
    except mysql.connector.IntegrityError as exc:
        conn.rollback()
        if exc.errno == 1451:
            flash(
                "Cannot delete this event because bookings already exist for it.",
                "danger",
            )
        else:
            flash("Could not delete event due to a database constraint.", "danger")
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return redirect(url_for("admin_events"))


@app.route("/admin/bookings")
@admin_required
def admin_bookings():
    """View all bookings with optional filtering by event and check-in status."""
    event_filter = request.args.get("event_id", "").strip()
    status_filter = request.args.get("status", "").strip()

    query = """
        SELECT
            b.booking_ref,
            b.quantity,
            b.total_amount,
            b.status,
            b.checked_in_at,
            b.created_at,
            u.name AS user_name,
            u.email AS user_email,
            e.event_id,
            e.title AS event_title,
            e.event_date
        FROM bookings b
        JOIN users u ON b.user_id = u.user_id
        JOIN events e ON b.event_id = e.event_id
        WHERE 1=1
    """
    params = []

    if event_filter.isdigit():
        query += " AND e.event_id = %s"
        params.append(int(event_filter))
    if status_filter in ("booked", "checked_in"):
        query += " AND b.status = %s"
        params.append(status_filter)

    query += " ORDER BY b.created_at DESC"

    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT event_id, title FROM events ORDER BY event_date DESC")
        events = cursor.fetchall()

        cursor.execute(query, tuple(params))
        bookings = cursor.fetchall()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return render_template(
        "admin/bookings.html",
        bookings=bookings,
        events=events,
        event_filter=event_filter,
        status_filter=status_filter,
    )


@app.route("/admin/scan")
@admin_required
def admin_scan():
    """Render general browser-based QR scanner page (all events)."""
    return render_template("admin/scan.html", event=None, event_stats=None)


@app.route("/admin/events/<int:event_id>/scan")
@admin_required
def admin_event_scan(event_id):
    """Render browser-based QR scanner scoped to a single event."""
    conn = get_db_connection()
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT event_id, title, event_date, venue, total_capacity, available_tickets
            FROM events
            WHERE event_id = %s
            """,
            (event_id,),
        )
        event = cursor.fetchone()
        if not event:
            abort(404)

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_bookings,
                COALESCE(SUM(quantity), 0) AS total_tickets,
                COALESCE(SUM(CASE WHEN status = 'checked_in' THEN 1 ELSE 0 END), 0) AS checked_in_bookings,
                COALESCE(SUM(CASE WHEN status = 'checked_in' THEN quantity ELSE 0 END), 0) AS checked_in_tickets
            FROM bookings
            WHERE event_id = %s
            """,
            (event_id,),
        )
        event_stats = cursor.fetchone()
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()

    return render_template("admin/scan.html", event=event, event_stats=event_stats)


@app.route("/admin/verify-qr", methods=["POST"])
@admin_required
def admin_verify_qr():
    """Validate a scanned booking reference and atomically mark it checked in.

    If event_id is supplied (per-event check-in page), tickets belonging to
    other events are rejected without updating their status.
    """
    payload = request.get_json(silent=True) or {}
    booking_ref = str(payload.get("booking_ref", "")).strip().upper()
    raw_event_id = payload.get("event_id")

    event_id = None
    if raw_event_id is not None and str(raw_event_id).strip() != "":
        try:
            event_id = int(raw_event_id)
            if event_id <= 0:
                raise ValueError
        except (TypeError, ValueError):
            return (
                jsonify(
                    {
                        "result": "invalid",
                        "message": "Invalid event ID.",
                    }
                ),
                400,
            )

    if not is_valid_booking_ref(booking_ref):
        return (
            jsonify(
                {
                    "result": "invalid",
                    "message": "Invalid booking reference format.",
                }
            ),
            400,
        )

    conn = get_db_connection(autocommit=False)
    cursor = None
    try:
        cursor = conn.cursor(dictionary=True)

        # Atomic conditional update prevents duplicate check-ins even under concurrent scans
        if event_id is not None:
            cursor.execute(
                """
                UPDATE bookings
                SET status = 'checked_in',
                    checked_in_at = NOW(),
                    checked_in_by = %s
                WHERE booking_ref = %s AND event_id = %s AND status = 'booked'
                """,
                (session["user_id"], booking_ref, event_id),
            )
        else:
            cursor.execute(
                """
                UPDATE bookings
                SET status = 'checked_in',
                    checked_in_at = NOW(),
                    checked_in_by = %s
                WHERE booking_ref = %s AND status = 'booked'
                """,
                (session["user_id"], booking_ref),
            )

        if cursor.rowcount == 1:
            conn.commit()
            booking = fetch_booking_details_by_ref(cursor, booking_ref)

            event_stats = None
            if event_id is not None:
                cursor.execute(
                    """
                    SELECT
                        COUNT(*) AS total_bookings,
                        COALESCE(SUM(quantity), 0) AS total_tickets,
                        COALESCE(SUM(CASE WHEN status = 'checked_in' THEN 1 ELSE 0 END), 0) AS checked_in_bookings,
                        COALESCE(SUM(CASE WHEN status = 'checked_in' THEN quantity ELSE 0 END), 0) AS checked_in_tickets
                    FROM bookings
                    WHERE event_id = %s
                    """,
                    (event_id,),
                )
                row = cursor.fetchone()
                event_stats = {
                    "total_bookings": int(row["total_bookings"]),
                    "total_tickets": int(row["total_tickets"]),
                    "checked_in_bookings": int(row["checked_in_bookings"]),
                    "checked_in_tickets": int(row["checked_in_tickets"]),
                }

            return (
                jsonify(
                    {
                        "result": "success",
                        "message": f"Check-in successful! Admit {booking['quantity']} ticket(s).",
                        "event_stats": event_stats,
                        "booking": {
                            "booking_ref": booking["booking_ref"],
                            "user_name": booking["user_name"],
                            "event_title": booking["event_title"],
                            "quantity": booking["quantity"],
                            "status": booking["status"],
                            "checked_in_at": booking["checked_in_at"].strftime("%d %b %Y, %I:%M %p")
                            if booking["checked_in_at"]
                            else None,
                        },
                    }
                ),
                200,
            )

        # Nothing updated: missing booking, wrong event, or already checked in
        conn.rollback()
        existing = fetch_booking_details_by_ref(cursor, booking_ref)
        if not existing:
            return (
                jsonify(
                    {
                        "result": "invalid",
                        "message": f"No booking found for reference '{booking_ref}'.",
                    }
                ),
                404,
            )

        if event_id is not None and existing["event_id"] != event_id:
            return (
                jsonify(
                    {
                        "result": "wrong_event",
                        "message": f"Wrong event! This booking is for '{existing['event_title']}', not the selected event.",
                        "booking": {
                            "booking_ref": existing["booking_ref"],
                            "user_name": existing["user_name"],
                            "event_title": existing["event_title"],
                            "quantity": existing["quantity"],
                            "status": existing["status"],
                            "checked_in_at": existing["checked_in_at"].strftime("%d %b %Y, %I:%M %p")
                            if existing["checked_in_at"]
                            else None,
                        },
                    }
                ),
                400,
            )

        checked_in_str = (
            existing["checked_in_at"].strftime("%d %b %Y, %I:%M %p")
            if existing["checked_in_at"]
            else "an earlier time"
        )
        return (
            jsonify(
                {
                    "result": "already_used",
                    "message": f"This QR code was already checked in at {checked_in_str}.",
                    "booking": {
                        "booking_ref": existing["booking_ref"],
                        "user_name": existing["user_name"],
                        "event_title": existing["event_title"],
                        "quantity": existing["quantity"],
                        "status": existing["status"],
                        "checked_in_at": checked_in_str,
                    },
                }
            ),
            409,
        )
    except mysql.connector.Error:
        conn.rollback()
        return (
            jsonify(
                {
                    "result": "error",
                    "message": "Database error while verifying the QR code.",
                }
            ),
            500,
        )
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


# ---------------------------------------------------------------------------
# Error Handlers
# ---------------------------------------------------------------------------


@app.errorhandler(403)
def forbidden(_error):
    return (
        render_template(
            "error.html",
            code=403,
            title="Access Denied",
            message="You do not have permission to view this page.",
        ),
        403,
    )


@app.errorhandler(404)
def not_found(_error):
    return (
        render_template(
            "error.html",
            code=404,
            title="Page Not Found",
            message="The page or ticket you requested could not be found.",
        ),
        404,
    )


@app.errorhandler(500)
def server_error(_error):
    return (
        render_template(
            "error.html",
            code=500,
            title="Server Error",
            message="Something went wrong on the server. Please try again.",
        ),
        500,
    )


if __name__ == "__main__":
    app.run(debug=True)

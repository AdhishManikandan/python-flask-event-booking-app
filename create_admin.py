"""One-time interactive CLI script to create an admin account safely.

Run from the project root after setting up .env and schema.sql:
    python3 create_admin.py
"""

import getpass

import mysql.connector
from werkzeug.security import generate_password_hash

from db import get_db_connection


def prompt_admin_details():
    """Collect and validate admin details without echoing the password."""
    name = input("Admin full name: ").strip()
    if not name:
        raise ValueError("Name cannot be empty.")

    email = input("Admin email: ").strip().lower()
    if not email or "@" not in email or "." not in email:
        raise ValueError("Please enter a valid email address.")

    password = getpass.getpass("Admin password (min 8 chars): ")
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")

    confirm_password = getpass.getpass("Confirm password: ")
    if password != confirm_password:
        raise ValueError("Passwords do not match.")

    return name, email, password


def create_admin(name, email, password):
    """Hash the password and insert a new admin user into MySQL."""
    password_hash = generate_password_hash(password)
    conn = get_db_connection(autocommit=False)
    cursor = None
    try:
        cursor = conn.cursor()
        cursor.execute(
            "SELECT user_id, role FROM users WHERE email = %s",
            (email,),
        )
        existing = cursor.fetchone()
        if existing:
            raise ValueError(
                f"An account with email '{email}' already exists (role: {existing[1]})."
            )

        cursor.execute(
            """
            INSERT INTO users (name, email, password_hash, role)
            VALUES (%s, %s, %s, 'admin')
            """,
            (name, email, password_hash),
        )
        conn.commit()
        return cursor.lastrowid
    except Exception:
        conn.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        conn.close()


def main():
    try:
        name, email, password = prompt_admin_details()
        admin_id = create_admin(name, email, password)
        print(f"Admin account created successfully (user_id={admin_id}, email={email}).")
    except ValueError as exc:
        print(f"Validation error: {exc}")
        raise SystemExit(1)
    except mysql.connector.Error as exc:
        print(f"Database error: {exc}")
        raise SystemExit(1)
    except Exception as exc:
        print(f"Error: {exc}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

"""MySQL database connection helper using mysql-connector-python."""

import mysql.connector

from config import Config


def get_db_connection(autocommit=True):
    """Open and return a MySQL connection using values from Config.

    Use autocommit=False when running multi-step operations (such as
    booking tickets or checking in a QR code) so you can commit all
    changes together or rollback on error.
    """
    if not Config.DB_USER:
        raise RuntimeError(
            "DB_USER is not set. Copy .env.example to .env and fill in your MySQL credentials."
        )

    return mysql.connector.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD if Config.DB_PASSWORD is not None else "",
        database=Config.DB_NAME,
        autocommit=autocommit,
    )


def test_connection():
    """Verify that Python can connect to the configured MySQL database."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT DATABASE(), VERSION()")
        db_name, version = cursor.fetchone()
        cursor.close()
        return db_name, version
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        db_name, version = test_connection()
        print(f"Connected successfully to '{db_name}' (MySQL {version}).")
    except Exception as exc:
        print(f"Database connection failed: {exc}")
        raise SystemExit(1)

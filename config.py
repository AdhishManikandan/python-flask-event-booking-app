"""Application configuration loaded from environment variables."""

import os

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Loads key=value pairs from .env into os.environ (if .env exists)
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Central settings for Flask, MySQL, and booking rules."""

    # Flask session signing key (must be set in .env before running the web app)
    SECRET_KEY = os.environ.get("SECRET_KEY")

    # Cookie hardening defaults
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # MySQL connection settings
    DB_HOST = os.environ.get("DB_HOST", "localhost")
    DB_PORT = int(os.environ.get("DB_PORT", "3306"))
    DB_USER = os.environ.get("DB_USER")
    DB_PASSWORD = os.environ.get("DB_PASSWORD")
    DB_NAME = os.environ.get("DB_NAME", "event_ticket_system")

    # Project business rules
    MAX_TICKETS_PER_BOOKING = 5
    CURRENCY_SYMBOL = "₹"

    # Folder where generated QR ticket PNGs are saved
    QR_CODE_DIR = os.path.join(BASE_DIR, "static", "qr_codes")

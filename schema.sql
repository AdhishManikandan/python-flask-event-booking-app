-- Event Ticket Booking and QR Check-in System
-- Run this script once in MySQL to create the database and tables:
--   mysql -u <your_user> -p < schema.sql

CREATE DATABASE IF NOT EXISTS event_ticket_system
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE event_ticket_system;

-- 1. Users table (stores both regular attendees and admins via the role column)
CREATE TABLE IF NOT EXISTS users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Events table (tracks total capacity and remaining available tickets)
CREATE TABLE IF NOT EXISTS events (
    event_id INT AUTO_INCREMENT PRIMARY KEY,
    title VARCHAR(150) NOT NULL,
    description TEXT,
    event_date DATETIME NOT NULL,
    venue VARCHAR(200) NOT NULL,
    price DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    total_capacity INT NOT NULL,
    available_tickets INT NOT NULL,
    created_by INT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_events_price CHECK (price >= 0),
    CONSTRAINT chk_events_total_capacity CHECK (total_capacity > 0),
    CONSTRAINT chk_events_available_tickets
        CHECK (available_tickets >= 0 AND available_tickets <= total_capacity),
    CONSTRAINT fk_events_created_by
        FOREIGN KEY (created_by) REFERENCES users(user_id)
        ON DELETE SET NULL
) ENGINE=InnoDB;

-- 3. Bookings table (one QR code / booking_ref represents the entire booking)
CREATE TABLE IF NOT EXISTS bookings (
    booking_id INT AUTO_INCREMENT PRIMARY KEY,
    booking_ref VARCHAR(32) NOT NULL UNIQUE,
    user_id INT NOT NULL,
    event_id INT NOT NULL,
    quantity INT NOT NULL,
    total_amount DECIMAL(10, 2) NOT NULL,
    qr_path VARCHAR(255) NULL,
    status ENUM('booked', 'checked_in') NOT NULL DEFAULT 'booked',
    checked_in_at DATETIME NULL,
    checked_in_by INT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_bookings_quantity CHECK (quantity > 0),
    CONSTRAINT chk_bookings_total_amount CHECK (total_amount >= 0),
    CONSTRAINT fk_bookings_user
        FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_bookings_event
        FOREIGN KEY (event_id) REFERENCES events(event_id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_bookings_checked_in_by
        FOREIGN KEY (checked_in_by) REFERENCES users(user_id)
        ON DELETE SET NULL
) ENGINE=InnoDB;

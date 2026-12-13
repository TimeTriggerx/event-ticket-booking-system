"""
Seed demo data so the app has events to browse immediately.

Run from the backend/ folder:  python seed.py
Creates an admin (admin@example.com / admin123), a user
(user@example.com / user123), and a few upcoming events.
Safe to re-run: existing accounts and event codes are skipped.
"""

from datetime import datetime, timedelta, timezone

import app as booking_app


def iso(days_from_now, hour=19):
    dt = datetime.now(timezone.utc) + timedelta(days=days_from_now)
    return dt.replace(hour=hour, minute=0, second=0, microsecond=0).isoformat()


def ensure_user(conn, email, password, role):
    row = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)",
            (email, booking_app.hash_password(password), role),
        )
        print(f"created {role}: {email} / {password}")


def ensure_event(conn, code, name, venue, category, starts_at, price, seats):
    row = conn.execute(
        "SELECT id FROM events WHERE event_code = ?", (code,)
    ).fetchone()
    if row is None:
        conn.execute(
            """INSERT INTO events
               (event_code, name, venue, category, starts_at, price, seats_available)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (code, name, venue, category, starts_at, price, seats),
        )
        print(f"created event: {name}")


def main():
    booking_app.init_db()
    conn = booking_app.get_db()
    ensure_user(conn, "admin@example.com", "admin123", "admin")
    ensure_user(conn, "user@example.com", "user123", "user")
    ensure_event(conn, "ROCK-NIGHT-01", "Rock Night Live", "City Arena",
                 "concert", iso(7), 999, 200)
    ensure_event(conn, "JAZZ-EVE-02", "Jazz Evening", "Blue Note Hall",
                 "concert", iso(10), 599, 80)
    ensure_event(conn, "TECH-SUMMIT-03", "Tech Summit 2027", "Innovation Centre",
                 "conference", iso(14, hour=9), 2999, 500)
    ensure_event(conn, "DERBY-04", "City Derby Final", "National Stadium",
                 "sports", iso(5, hour=17), 1499, 1000)
    ensure_event(conn, "HAMLET-05", "Hamlet - Live Theatre", "Grand Theatre",
                 "theatre", iso(12), 799, 150)
    ensure_event(conn, "SOLD-OUT-06", "Indie Fest (Sold Out)", "Open Grounds",
                 "concert", iso(3), 499, 0)
    conn.commit()
    conn.close()
    print("Seed complete.")


if __name__ == "__main__":
    main()

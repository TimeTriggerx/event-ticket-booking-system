"""
Event Ticket Booking System - backend API (FastAPI + SQLite).

Implements the Incubyte TDD kata requirements:
- JWT-based register/login
- Events CRUD (admin-only writes) + search/filter
- Bookings with seat accounting, cancellation rules
- Business rules: unique event code, valid ticket counts, no booking
  past events, booking records with total price, owner-only cancellation
  before the event starts, no double cancellation.

Only the Python standard library is used for password hashing
(PBKDF2-HMAC-SHA256) and JWT signing (HS256), so the only third-party
dependencies are FastAPI and Uvicorn.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

DB_PATH = os.environ.get("DATABASE_PATH", "events.db")
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret-change-me")
TOKEN_TTL_SECONDS = 24 * 60 * 60

app = FastAPI(title="Event Ticket Booking System")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------------------------------
# Database helpers
# --------------------------------------------------------------------------

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db() -> None:
    conn = get_db()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user'
        );
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            venue TEXT NOT NULL,
            category TEXT NOT NULL,
            starts_at TEXT NOT NULL,
            price REAL NOT NULL,
            seats_available INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id),
            event_id INTEGER NOT NULL REFERENCES events(id),
            tickets INTEGER NOT NULL,
            total_price REAL NOT NULL,
            booked_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed'
        );
        """
    )
    conn.commit()
    conn.close()


init_db()


# --------------------------------------------------------------------------
# Password hashing and JWT (standard library only)
# --------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 100_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    salt, _, expected = stored.partition("$")
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), 100_000
    ).hex()
    return hmac.compare_digest(digest, expected)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def create_token(user: sqlite3.Row) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(
        json.dumps(
            {
                "sub": user["id"],
                "email": user["email"],
                "role": user["role"],
                "exp": int(time.time()) + TOKEN_TTL_SECONDS,
            }
        ).encode()
    )
    signature = _b64url(
        hmac.new(
            JWT_SECRET.encode(),
            f"{header}.{payload}".encode(),
            hashlib.sha256,
        ).digest()
    )
    return f"{header}.{payload}.{signature}"


def decode_token(token: str) -> dict:
    try:
        header, payload, signature = token.split(".")
    except ValueError:
        raise HTTPException(401, "Invalid token")
    expected = _b64url(
        hmac.new(
            JWT_SECRET.encode(),
            f"{header}.{payload}".encode(),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(signature, expected):
        raise HTTPException(401, "Invalid token signature")
    padded = payload + "=" * (-len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(padded))
    if data.get("exp", 0) < int(time.time()):
        raise HTTPException(401, "Token expired")
    return data


def current_user(authorization: str = Header(default="")) -> sqlite3.Row:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing or invalid Authorization header")
    data = decode_token(authorization.removeprefix("Bearer ").strip())
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?", (data["sub"],)
    ).fetchone()
    conn.close()
    if user is None:
        raise HTTPException(401, "User no longer exists")
    return user


def require_admin(user: sqlite3.Row = Depends(current_user)) -> sqlite3.Row:
    if user["role"] != "admin":
        raise HTTPException(403, "Admin access required")
    return user


# --------------------------------------------------------------------------
# Request models
# --------------------------------------------------------------------------

class RegisterIn(BaseModel):
    email: str
    password: str
    # Role is selectable at registration so the kata's admin flows can be
    # demoed without a seed script. In production this would be assigned
    # by an existing admin, never self-selected.
    role: str = "user"


class LoginIn(BaseModel):
    email: str
    password: str


class EventIn(BaseModel):
    event_code: str
    name: str
    venue: str
    category: str
    starts_at: str  # ISO 8601, e.g. 2027-01-15T19:00:00+05:30
    price: float = Field(ge=0)
    seats_available: int = Field(ge=0)


class BookIn(BaseModel):
    tickets: int


class AddSeatsIn(BaseModel):
    seats: int


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def parse_datetime(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise HTTPException(422, f"Invalid date/time: {value!r}")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def event_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "event_code": row["event_code"],
        "name": row["name"],
        "venue": row["venue"],
        "category": row["category"],
        "starts_at": row["starts_at"],
        "price": row["price"],
        "seats_available": row["seats_available"],
    }


def get_event_or_404(conn: sqlite3.Connection, event_id: int) -> sqlite3.Row:
    event = conn.execute(
        "SELECT * FROM events WHERE id = ?", (event_id,)
    ).fetchone()
    if event is None:
        raise HTTPException(404, "Event not found")
    return event


# --------------------------------------------------------------------------
# Auth endpoints
# --------------------------------------------------------------------------

@app.post("/api/auth/register", status_code=201)
def register(body: RegisterIn):
    if body.role not in ("user", "admin"):
        raise HTTPException(422, "Role must be 'user' or 'admin'")
    if len(body.password) < 6:
        raise HTTPException(422, "Password must be at least 6 characters")
    conn = get_db()
    existing = conn.execute(
        "SELECT id FROM users WHERE email = ?", (body.email,)
    ).fetchone()
    if existing:
        conn.close()
        raise HTTPException(409, "An account with this email already exists")
    cur = conn.execute(
        "INSERT INTO users (email, password_hash, role) VALUES (?, ?, ?)",
        (body.email, hash_password(body.password), body.role),
    )
    conn.commit()
    user = conn.execute(
        "SELECT * FROM users WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    conn.close()
    return {
        "token": create_token(user),
        "user": {"id": user["id"], "email": user["email"], "role": user["role"]},
    }


@app.post("/api/auth/login")
def login(body: LoginIn):
    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE email = ?", (body.email,)
    ).fetchone()
    conn.close()
    if user is None or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid email or password")
    return {
        "token": create_token(user),
        "user": {"id": user["id"], "email": user["email"], "role": user["role"]},
    }


# --------------------------------------------------------------------------
# Event endpoints
# --------------------------------------------------------------------------

@app.post("/api/events", status_code=201)
def create_event(body: EventIn, admin: sqlite3.Row = Depends(require_admin)):
    parse_datetime(body.starts_at)  # validate format early
    conn = get_db()
    clash = conn.execute(
        "SELECT id FROM events WHERE event_code = ?", (body.event_code,)
    ).fetchone()
    if clash:
        conn.close()
        raise HTTPException(
            409, f"Event code '{body.event_code}' is already in use"
        )
    cur = conn.execute(
        """INSERT INTO events
           (event_code, name, venue, category, starts_at, price, seats_available)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (
            body.event_code,
            body.name,
            body.venue,
            body.category,
            body.starts_at,
            body.price,
            body.seats_available,
        ),
    )
    conn.commit()
    event = get_event_or_404(conn, cur.lastrowid)
    conn.close()
    return event_to_dict(event)


@app.get("/api/events")
def list_events(user: sqlite3.Row = Depends(current_user)):
    """All upcoming events, soonest first."""
    now = datetime.now(timezone.utc)
    conn = get_db()
    rows = conn.execute("SELECT * FROM events ORDER BY starts_at").fetchall()
    conn.close()
    return [
        event_to_dict(r) for r in rows if parse_datetime(r["starts_at"]) > now
    ]


@app.get("/api/events/search")
def search_events(
    user: sqlite3.Row = Depends(current_user),
    name: str | None = Query(default=None),
    venue: str | None = Query(default=None),
    category: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    min_price: float | None = Query(default=None),
    max_price: float | None = Query(default=None),
):
    conn = get_db()
    rows = conn.execute("SELECT * FROM events ORDER BY starts_at").fetchall()
    conn.close()

    def matches(row: sqlite3.Row) -> bool:
        if name and name.lower() not in row["name"].lower():
            return False
        if venue and venue.lower() not in row["venue"].lower():
            return False
        if category and category.lower() != row["category"].lower():
            return False
        starts = parse_datetime(row["starts_at"])
        if date_from and starts < parse_datetime(date_from):
            return False
        if date_to and starts > parse_datetime(date_to):
            return False
        if min_price is not None and row["price"] < min_price:
            return False
        if max_price is not None and row["price"] > max_price:
            return False
        return True

    return [event_to_dict(r) for r in rows if matches(r)]


@app.put("/api/events/{event_id}")
def update_event(
    event_id: int, body: EventIn, admin: sqlite3.Row = Depends(require_admin)
):
    parse_datetime(body.starts_at)
    conn = get_db()
    get_event_or_404(conn, event_id)
    clash = conn.execute(
        "SELECT id FROM events WHERE event_code = ? AND id != ?",
        (body.event_code, event_id),
    ).fetchone()
    if clash:
        conn.close()
        raise HTTPException(
            409, f"Event code '{body.event_code}' is already in use"
        )
    conn.execute(
        """UPDATE events SET event_code = ?, name = ?, venue = ?,
           category = ?, starts_at = ?, price = ?, seats_available = ?
           WHERE id = ?""",
        (
            body.event_code,
            body.name,
            body.venue,
            body.category,
            body.starts_at,
            body.price,
            body.seats_available,
            event_id,
        ),
    )
    conn.commit()
    event = get_event_or_404(conn, event_id)
    conn.close()
    return event_to_dict(event)


@app.delete("/api/events/{event_id}")
def delete_event(event_id: int, admin: sqlite3.Row = Depends(require_admin)):
    conn = get_db()
    get_event_or_404(conn, event_id)
    conn.execute("DELETE FROM bookings WHERE event_id = ?", (event_id,))
    conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
    conn.commit()
    conn.close()
    return {"deleted": event_id}


# --------------------------------------------------------------------------
# Booking endpoints
# --------------------------------------------------------------------------

@app.post("/api/events/{event_id}/book", status_code=201)
def book_tickets(
    event_id: int, body: BookIn, user: sqlite3.Row = Depends(current_user)
):
    if body.tickets < 1:
        raise HTTPException(
            422, "Number of tickets must be a whole number of at least 1"
        )
    conn = get_db()
    event = get_event_or_404(conn, event_id)
    if parse_datetime(event["starts_at"]) <= datetime.now(timezone.utc):
        conn.close()
        raise HTTPException(422, "This event has already started or passed")
    if body.tickets > event["seats_available"]:
        conn.close()
        raise HTTPException(
            422,
            f"Only {event['seats_available']} seat(s) available, "
            f"cannot book {body.tickets}",
        )
    total_price = event["price"] * body.tickets
    booked_at = datetime.now(timezone.utc).isoformat()
    conn.execute(
        "UPDATE events SET seats_available = seats_available - ? WHERE id = ?",
        (body.tickets, event_id),
    )
    cur = conn.execute(
        """INSERT INTO bookings
           (user_id, event_id, tickets, total_price, booked_at, status)
           VALUES (?, ?, ?, ?, ?, 'confirmed')""",
        (user["id"], event_id, body.tickets, total_price, booked_at),
    )
    conn.commit()
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = ?", (cur.lastrowid,)
    ).fetchone()
    conn.close()
    return dict(booking)


@app.post("/api/events/{event_id}/add-seats")
def add_seats(
    event_id: int, body: AddSeatsIn, admin: sqlite3.Row = Depends(require_admin)
):
    if body.seats < 1:
        raise HTTPException(422, "Seats to add must be at least 1")
    conn = get_db()
    get_event_or_404(conn, event_id)
    conn.execute(
        "UPDATE events SET seats_available = seats_available + ? WHERE id = ?",
        (body.seats, event_id),
    )
    conn.commit()
    event = get_event_or_404(conn, event_id)
    conn.close()
    return event_to_dict(event)


@app.get("/api/bookings/me")
def my_bookings(user: sqlite3.Row = Depends(current_user)):
    conn = get_db()
    rows = conn.execute(
        """SELECT b.*, e.name AS event_name, e.venue, e.starts_at
           FROM bookings b JOIN events e ON e.id = b.event_id
           WHERE b.user_id = ? ORDER BY b.booked_at DESC""",
        (user["id"],),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


@app.post("/api/bookings/{booking_id}/cancel")
def cancel_booking(
    booking_id: int, user: sqlite3.Row = Depends(current_user)
):
    conn = get_db()
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()
    if booking is None:
        conn.close()
        raise HTTPException(404, "Booking not found")
    if booking["user_id"] != user["id"]:
        conn.close()
        raise HTTPException(403, "You can only cancel your own bookings")
    if booking["status"] == "cancelled":
        conn.close()
        raise HTTPException(422, "This booking has already been cancelled")
    event = get_event_or_404(conn, booking["event_id"])
    if parse_datetime(event["starts_at"]) <= datetime.now(timezone.utc):
        conn.close()
        raise HTTPException(
            422, "Bookings cannot be cancelled after the event has started"
        )
    conn.execute(
        "UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,)
    )
    conn.execute(
        "UPDATE events SET seats_available = seats_available + ? WHERE id = ?",
        (booking["tickets"], booking["event_id"]),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()
    conn.close()
    return dict(updated)


# Serve the frontend SPA from the same process when present, so a single
# `uvicorn app:app` runs the whole application.
_frontend = Path(__file__).resolve().parent.parent / "frontend"
if _frontend.is_dir():
    app.mount("/", StaticFiles(directory=str(_frontend), html=True), name="ui")

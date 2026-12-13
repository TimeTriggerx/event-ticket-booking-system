"""
API tests for the Event Ticket Booking System.

Written test-first (red-green-refactor): these tests pin down the kata's
business rules - unique event codes, ticket-count validation, no booking
past events, seat accounting, owner-only cancellation before the event
starts, and no double cancellation.

Run from the backend/ folder:  python -m pytest tests/ -v
"""

import os
import tempfile
from datetime import datetime, timedelta, timezone

# Point the app at a throwaway database before importing it.
os.environ["DATABASE_PATH"] = os.path.join(
    tempfile.mkdtemp(prefix="booking-tests-"), "test.db"
)

import pytest
from fastapi.testclient import TestClient

import app as booking_app

client = TestClient(booking_app.app)


def future(days=7):
    return (datetime.now(timezone.utc) + timedelta(days=days)).isoformat()


def past(days=1):
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


_counter = 0


def unique(prefix):
    global _counter
    _counter += 1
    return f"{prefix}{_counter}"


def register(role="user"):
    email = f"{unique('user')}@example.com"
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secret123", "role": role},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def make_event(admin_token, **overrides):
    body = {
        "event_code": unique("EVT-"),
        "name": "Rock Night Live",
        "venue": "City Arena",
        "category": "concert",
        "starts_at": future(),
        "price": 500,
        "seats_available": 100,
    }
    body.update(overrides)
    resp = client.post("/api/events", json=body, headers=auth(admin_token))
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture(scope="module")
def admin_token():
    return register(role="admin")


@pytest.fixture(scope="module")
def user_token():
    return register(role="user")


# ---------------------------------------------------------------- auth

def test_register_and_login():
    email = f"{unique('login')}@example.com"
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "password": "secret123"},
    )
    assert resp.status_code == 201
    assert resp.json()["token"]

    resp = client.post(
        "/api/auth/login", json={"email": email, "password": "secret123"}
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == email


def test_register_duplicate_email_rejected():
    email = f"{unique('dup')}@example.com"
    client.post(
        "/api/auth/register", json={"email": email, "password": "secret123"}
    )
    resp = client.post(
        "/api/auth/register", json={"email": email, "password": "secret123"}
    )
    assert resp.status_code == 409


def test_login_wrong_password_rejected():
    email = f"{unique('wrong')}@example.com"
    client.post(
        "/api/auth/register", json={"email": email, "password": "secret123"}
    )
    resp = client.post(
        "/api/auth/login", json={"email": email, "password": "nope-nope"}
    )
    assert resp.status_code == 401


def test_protected_endpoint_requires_token():
    assert client.get("/api/events").status_code == 401
    assert client.get("/api/bookings/me").status_code == 401


# ---------------------------------------------------------------- events

def test_admin_can_create_event(admin_token):
    event = make_event(admin_token)
    assert event["id"]
    assert event["seats_available"] == 100


def test_non_admin_cannot_create_event(user_token):
    resp = client.post(
        "/api/events",
        json={
            "event_code": unique("EVT-"),
            "name": "Nope",
            "venue": "Nowhere",
            "category": "concert",
            "starts_at": future(),
            "price": 100,
            "seats_available": 10,
        },
        headers=auth(user_token),
    )
    assert resp.status_code == 403


def test_duplicate_event_code_rejected(admin_token):
    event = make_event(admin_token)
    resp = client.post(
        "/api/events",
        json={
            "event_code": event["event_code"],
            "name": "Copycat",
            "venue": "City Arena",
            "category": "concert",
            "starts_at": future(),
            "price": 100,
            "seats_available": 10,
        },
        headers=auth(admin_token),
    )
    assert resp.status_code == 409


def test_list_events_shows_only_upcoming(admin_token, user_token):
    upcoming = make_event(admin_token, name="Upcoming Gala")
    make_event(admin_token, name="Yesterday Show", starts_at=past())
    resp = client.get("/api/events", headers=auth(user_token))
    assert resp.status_code == 200
    names = [e["name"] for e in resp.json()]
    assert "Upcoming Gala" in names
    assert "Yesterday Show" not in names
    assert any(e["id"] == upcoming["id"] for e in resp.json())


def test_search_events_by_name_category_and_price(admin_token, user_token):
    make_event(
        admin_token, name="Jazz Evening", category="concert", price=300
    )
    make_event(
        admin_token, name="Tech Summit", category="conference", price=5000
    )

    resp = client.get(
        "/api/events/search", params={"name": "jazz"}, headers=auth(user_token)
    )
    assert [e["name"] for e in resp.json()] == ["Jazz Evening"]

    resp = client.get(
        "/api/events/search",
        params={"category": "conference"},
        headers=auth(user_token),
    )
    assert all(e["category"] == "conference" for e in resp.json())
    assert any(e["name"] == "Tech Summit" for e in resp.json())

    resp = client.get(
        "/api/events/search",
        params={"min_price": 1000, "max_price": 6000},
        headers=auth(user_token),
    )
    assert all(1000 <= e["price"] <= 6000 for e in resp.json())


def test_admin_can_update_and_delete_event(admin_token, user_token):
    event = make_event(admin_token)
    updated = dict(event, name="Renamed Show", price=750)
    resp = client.put(
        f"/api/events/{event['id']}", json=updated, headers=auth(admin_token)
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Renamed Show"
    assert resp.json()["price"] == 750

    # Non-admin update is forbidden.
    resp = client.put(
        f"/api/events/{event['id']}", json=updated, headers=auth(user_token)
    )
    assert resp.status_code == 403

    resp = client.delete(
        f"/api/events/{event['id']}", headers=auth(admin_token)
    )
    assert resp.status_code == 200
    resp = client.get("/api/events", headers=auth(user_token))
    assert all(e["id"] != event["id"] for e in resp.json())


def test_update_to_existing_event_code_rejected(admin_token):
    first = make_event(admin_token)
    second = make_event(admin_token)
    clash = dict(second, event_code=first["event_code"])
    resp = client.put(
        f"/api/events/{second['id']}", json=clash, headers=auth(admin_token)
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------- bookings

def test_booking_reduces_seats_and_records_total(admin_token, user_token):
    event = make_event(admin_token, price=400, seats_available=50)
    resp = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 3},
        headers=auth(user_token),
    )
    assert resp.status_code == 201, resp.text
    booking = resp.json()
    assert booking["tickets"] == 3
    assert booking["total_price"] == 1200
    assert booking["status"] == "confirmed"
    assert booking["booked_at"]

    resp = client.get("/api/events", headers=auth(user_token))
    refreshed = next(e for e in resp.json() if e["id"] == event["id"])
    assert refreshed["seats_available"] == 47


def test_booking_more_than_available_rejected_seats_unchanged(
    admin_token, user_token
):
    event = make_event(admin_token, seats_available=5)
    resp = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 6},
        headers=auth(user_token),
    )
    assert resp.status_code == 422
    resp = client.get("/api/events", headers=auth(user_token))
    refreshed = next(e for e in resp.json() if e["id"] == event["id"])
    assert refreshed["seats_available"] == 5


@pytest.mark.parametrize("tickets", [0, -2])
def test_booking_non_positive_tickets_rejected(
    admin_token, user_token, tickets
):
    event = make_event(admin_token)
    resp = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": tickets},
        headers=auth(user_token),
    )
    assert resp.status_code == 422


def test_booking_past_event_rejected(admin_token, user_token):
    event = make_event(admin_token, starts_at=past())
    resp = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 1},
        headers=auth(user_token),
    )
    assert resp.status_code == 422


def test_admin_can_add_seats(admin_token, user_token):
    event = make_event(admin_token, seats_available=10)
    resp = client.post(
        f"/api/events/{event['id']}/add-seats",
        json={"seats": 50},
        headers=auth(admin_token),
    )
    assert resp.status_code == 200
    assert resp.json()["seats_available"] == 60

    resp = client.post(
        f"/api/events/{event['id']}/add-seats",
        json={"seats": 50},
        headers=auth(user_token),
    )
    assert resp.status_code == 403


def test_my_bookings_lists_only_own(admin_token):
    token_a = register()
    token_b = register()
    event = make_event(admin_token)
    client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 2},
        headers=auth(token_a),
    )
    resp = client.get("/api/bookings/me", headers=auth(token_a))
    assert len(resp.json()) == 1
    assert resp.json()[0]["event_name"] == event["name"]

    resp = client.get("/api/bookings/me", headers=auth(token_b))
    assert resp.json() == []


def test_cancel_returns_seats(admin_token):
    token = register()
    event = make_event(admin_token, seats_available=20)
    booking = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 4},
        headers=auth(token),
    ).json()

    resp = client.post(
        f"/api/bookings/{booking['id']}/cancel", headers=auth(token)
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    resp = client.get("/api/events", headers=auth(token))
    refreshed = next(e for e in resp.json() if e["id"] == event["id"])
    assert refreshed["seats_available"] == 20


def test_double_cancellation_rejected(admin_token):
    token = register()
    event = make_event(admin_token)
    booking = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 1},
        headers=auth(token),
    ).json()
    client.post(f"/api/bookings/{booking['id']}/cancel", headers=auth(token))
    resp = client.post(
        f"/api/bookings/{booking['id']}/cancel", headers=auth(token)
    )
    assert resp.status_code == 422


def test_cannot_cancel_someone_elses_booking(admin_token):
    owner = register()
    stranger = register()
    event = make_event(admin_token)
    booking = client.post(
        f"/api/events/{event['id']}/book",
        json={"tickets": 1},
        headers=auth(owner),
    ).json()
    resp = client.post(
        f"/api/bookings/{booking['id']}/cancel", headers=auth(stranger)
    )
    assert resp.status_code == 403

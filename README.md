# Event Ticket Booking System

A full-stack Event Ticket Booking System built for the Incubyte TDD kata.
Admins create and manage events; users browse and search upcoming events,
book tickets, view their bookings, and cancel bookings before the event
starts. Seat counts are kept consistent through every booking and
cancellation.

## Tech stack

- **Backend:** Python + FastAPI (REST API), SQLite database
- **Auth:** JWT (HS256) bearer tokens; passwords hashed with PBKDF2-HMAC-SHA256
- **Frontend:** React 18 + Tailwind CSS single-page application
  (`frontend/index.html`), served by the backend process
- **Tests:** pytest with FastAPI's TestClient

## How to run

### Backend (also serves the frontend)

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python seed.py          # optional: demo admin/user accounts + sample events
uvicorn app:app --reload --port 8000
```

Then open <http://localhost:8000> in the browser. The SQLite database
file (`events.db`) is created automatically on first run.

Demo accounts created by `seed.py`: admin `admin@example.com` /
`admin123`, user `user@example.com` / `user123`.

Alternatively, open `frontend/index.html` directly in a browser while the
backend is running on port 8000; the page detects this and calls
`http://localhost:8000` for the API.

### Trying it out

1. Register an account with role **Admin**, log in, and add an event
   (the event code must be unique).
2. Log out, register a normal **User** account, and book tickets.
3. Open **My Bookings** to see the booking and cancel it; the seats go
   back to the event.

> Note: the role is selectable at registration only so the admin flows
> can be demoed in this kata. In a production system, admin rights would
> be granted by an existing admin, never self-selected.

## API

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/api/auth/register` | – | Register (`email`, `password`, `role`) |
| POST | `/api/auth/login` | – | Log in, returns a JWT |
| POST | `/api/events` | Admin | Add an event |
| GET | `/api/events` | User | List upcoming events |
| GET | `/api/events/search` | User | Search by `name`, `venue`, `category`, `date_from`, `date_to`, `min_price`, `max_price` |
| PUT | `/api/events/:id` | Admin | Update an event |
| DELETE | `/api/events/:id` | Admin | Delete an event |
| POST | `/api/events/:id/book` | User | Book tickets, body `{ "tickets": 2 }` |
| POST | `/api/events/:id/add-seats` | Admin | Add seats, body `{ "seats": 50 }` |
| GET | `/api/bookings/me` | User | The logged-in user's bookings |
| POST | `/api/bookings/:id/cancel` | User | Cancel own booking |

Each event has a unique `id` and `event_code`, `name`, `venue`,
`category` (concert, conference, sports, theatre), `starts_at`
(date and time), `price`, and `seats_available`.

### Business rules enforced

- **Unique event code:** creating or updating an event with a code that
  already exists is rejected with `409`.
- **Ticket count:** must be a whole number of at least 1 and no more
  than the seats available; invalid requests are rejected with `422`
  and seats do not change.
- **No past events:** an event that has already started cannot be booked.
- **Booking record:** every booking stores the user, event, number of
  tickets, total price (ticket price at booking time × tickets), booking
  date/time, and a status (`confirmed` or `cancelled`).
- **Cancellation:** only the booking's owner can cancel, only before the
  event starts; cancelling returns the tickets to `seats_available`.
  A booking cannot be cancelled twice.

## Tests

Tests were written test-first against the business rules above
(red-green-refactor), covering auth, admin-only writes, duplicate event
codes, upcoming-only listing, search filters, seat accounting on booking
and cancellation, and every rejection rule.

```bash
cd backend
python -m pytest tests/ -v
```

### Test report

```
============================= test session starts ==============================
platform linux -- Python 3.12.3, pytest-9.2.0, pluggy-1.7.0
collected 21 items

tests/test_api.py::test_register_and_login PASSED
tests/test_api.py::test_register_duplicate_email_rejected PASSED
tests/test_api.py::test_login_wrong_password_rejected PASSED
tests/test_api.py::test_protected_endpoint_requires_token PASSED
tests/test_api.py::test_admin_can_create_event PASSED
tests/test_api.py::test_non_admin_cannot_create_event PASSED
tests/test_api.py::test_duplicate_event_code_rejected PASSED
tests/test_api.py::test_list_events_shows_only_upcoming PASSED
tests/test_api.py::test_search_events_by_name_category_and_price PASSED
tests/test_api.py::test_admin_can_update_and_delete_event PASSED
tests/test_api.py::test_update_to_existing_event_code_rejected PASSED
tests/test_api.py::test_booking_reduces_seats_and_records_total PASSED
tests/test_api.py::test_booking_more_than_available_rejected_seats_unchanged PASSED
tests/test_api.py::test_booking_non_positive_tickets_rejected[0] PASSED
tests/test_api.py::test_booking_non_positive_tickets_rejected[-2] PASSED
tests/test_api.py::test_booking_past_event_rejected PASSED
tests/test_api.py::test_admin_can_add_seats PASSED
tests/test_api.py::test_my_bookings_lists_only_own PASSED
tests/test_api.py::test_cancel_returns_seats PASSED
tests/test_api.py::test_double_cancellation_rejected PASSED
tests/test_api.py::test_cannot_cancel_someone_elses_booking PASSED

======================== 21 passed in 1.39s =========================
```

## Screenshots

### Login

![Login page](docs/screenshots/login.png)

### Events dashboard

![Events dashboard](docs/screenshots/events.png)

### My Bookings

![My Bookings page](docs/screenshots/my-bookings.png)

### Admin view (add / update / delete events, add seats)

![Admin view](docs/screenshots/admin.png)

## My AI Usage

**Tool used:** Muse (Meta AI), my personal AI assistant. I did not use
any other AI tool for this kata.

**How I used it:**

- I shared the assessment PDF with Muse on the evening of the
  deadline and asked it to help me complete the kata. It read the
  requirements and proposed the stack - Python + FastAPI + SQLite
  backend and a React + Tailwind frontend - based on the languages I
  already know.
- Muse generated the code: the FastAPI backend (JWT auth, events CRUD
  and search, bookings with seat accounting), the pytest test suite
  covering the business rules, the React single-page frontend, a seed
  script with demo data, and the first draft of this README.
- Muse ran the test suite (21 tests, all passing) and a live smoke
  test of the API, and reported the results to me before I accepted
  the code.
- I created the GitHub repository myself and granted Muse access to
  it. Muse pushed the work in staged commits (tests first, then
  backend, then frontend, then docs) with my approval on each push,
  took the application screenshots, and uploaded them through my
  browser.
- When Muse first drafted this AI-usage section for me, I asked it to
  remove the draft so I could write it personally; in the end, due to
  the deadline, I asked it to write the full section and I reviewed it
  before submitting.
- The complete, unedited chat history of the session is in the
  `prompts/` folder.

**Reflection:** Using an AI assistant let me build a full-stack
application in one evening and spend my time on decisions and
verification instead of boilerplate. The biggest risk I noticed is
submitting code I cannot explain, so before the interview I am reading
through the backend - especially the JWT auth flow, the
seat-accounting logic on booking and cancellation, and how each
business rule is enforced and tested. AI sped up the mechanical parts;
understanding the code and standing behind it is still my
responsibility.

# CodeAlpha M1 — Task 2: Event Registration System

A small, production-ready backend for event listing and user registrations.  
Built for **CodeAlpha Backend Development Internship (M1) — Task 2**.

## What it does (meets task requirements)
- ✅ Backend server (Flask primary) with **stdlib zero-dependency fallback** (runs even without installing packages).
- ✅ Models in a persistent DB (`data/db.json`): **events** + **user registrations** (linked by `event_id` + user email).
- ✅ API endpoints:
  - `GET /api/events` — list events
  - `GET /api/events/<id>` — event details (capacity/remaining seats)
  - `POST /api/events/<id>/register` — submit registration form `{name,email}`
  - `GET /api/registrations?email=...` — view a user's registrations
  - `DELETE /api/registrations/<reg_id>?email=...` — cancel a registration (owner-verified)
- ✅ Registrations linked to users (email) and events; users can view/cancel their registrations.
- ✅ Bonus: `GET /api/health`, basic frontend (`/`), async non-blocking logging, capacity & duplicate checks.

## Tech (simple & verified)
- Python 3.11+ (stdlib). Optional: **Flask >= 3.1.3, < 4** (PyPI stable, verified 2026-12-08).
- Storage: JSON document DB (persistent, atomic). Swappable to PostgreSQL/MongoDB if needed.
- No deprecated dependencies.

## Project structure
```text
task2_event_registration/
├── app.py                 # API + server (Flask primary, stdlib fallback)
├── templates/index.html   # minimal frontend (list/register/manage)
├── tests/test_api.py      # stdlib unittest (no extra deps)
├── data/                  # runtime db/log (gitignored)
├── requirements.txt
└── README.md
```

## Run locally
```bash
cd task2_event_registration
# optional: pip install -r requirements.txt
python app.py
```
Open: http://127.0.0.1:5001

> If Flask is not installed, the app automatically runs the built-in stdlib server (same API/behavior).

## API examples
```bash
# list events
curl http://127.0.0.1:5001/api/events

# register
curl -X POST http://127.0.0.1:5001/api/events/evt_1001/register \
  -H "Content-Type: application/json" \
  -d '{"name":"Alice","email":"alice@example.com"}'

# view my registrations
curl "http://127.0.0.1:5001/api/registrations?email=alice@example.com"

# cancel (use reg_id from previous response)
curl -X DELETE "http://127.0.0.1:5001/api/registrations/<reg_id>?email=alice@example.com"
```

## Tests
```bash
python -m unittest discover -s tests -p "test_*.py" -v
```

## Notes
- Demo events are seeded on first run so the app is immediately usable.
- Optional (not required): add auth/admin panel for organizers.

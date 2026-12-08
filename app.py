"""
CodeAlpha M1 - Task 2: Event Registration System

Primary mode: Flask (if installed)  -> python app.py
Fallback:     stdlib HTTP server (zero deps) -> runs automatically if Flask is not installed.

Run:
  pip install -r requirements.txt
  python app.py

Env:
  HOST (default 127.0.0.1)
  PORT (default 5001)
  BASE_URL (optional)
  DATA_DIR (optional)
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "5001"))
BASE_URL = os.environ.get("BASE_URL", "").rstrip("/")
DATA_DIR = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent / "data"))
DB_PATH = DATA_DIR / "db.json"
LOG_PATH = DATA_DIR / "app.log"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_NAME = 100
MAX_EMAIL = 200

DATA_DIR.mkdir(parents=True, exist_ok=True)


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("eventreg")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return logger
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s", "%Y-%m-%dT%H:%M:%S%z")
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setLevel(logging.INFO)
    fh.setFormatter(fmt)
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)
    import queue
    from logging.handlers import QueueHandler, QueueListener
    q: "queue.Queue[logging.LogRecord]" = queue.Queue(maxsize=1000)
    logger.addHandler(QueueHandler(q))
    listener = QueueListener(q, fh, ch, respect_handler_level=True)
    listener.daemon = True
    listener.start()
    logger._listener = listener  # type: ignore[attr-defined]
    return logger


log = setup_logging()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


class Store:
    """JSON document DB: events + registrations. Thread-safe, atomic persist."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._data: dict = {"events": {}, "registrations": {}}
        self._load()
        self._ensure_seed()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data["events"] = raw.get("events", {}) or {}
                self._data["registrations"] = raw.get("registrations", {}) or {}
        except Exception as e:
            log.error("store_load_failed error=%s", e)
            backup = self.path.with_suffix(".corrupt.json")
            try:
                self.path.replace(backup)
            except Exception:
                pass

    def _persist(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _ensure_seed(self) -> None:
        with self._lock:
            if self._data["events"]:
                return
            # seed demo events so app is usable immediately
            samples = [
                {
                    "id": "evt_1001",
                    "title": "CodeAlpha Tech Talk: Backend Basics",
                    "description": "Intro to building REST APIs, databases, and clean backend structure.",
                    "date": "2026-12-20T16:00:00+00:00",
                    "location": "Online (Zoom)",
                    "capacity": 100,
                    "created_at": now_iso(),
                },
                {
                    "id": "evt_1002",
                    "title": "Career Workshop: Internship to Job",
                    "description": "Resume tips, project showcasing, and interview prep for developers.",
                    "date": "2026-12-22T15:00:00+00:00",
                    "location": "Online (Google Meet)",
                    "capacity": 50,
                    "created_at": now_iso(),
                },
                {
                    "id": "evt_1003",
                    "title": "Hands-on: Build & Deploy a REST API",
                    "description": "Live coding session: build a small API and deploy it.",
                    "date": "2026-12-28T14:00:00+00:00",
                    "location": "Online",
                    "capacity": 75,
                    "created_at": now_iso(),
                },
            ]
            for ev in samples:
                self._data["events"][ev["id"]] = ev
            self._persist()
            log.info("seeded_events count=%s", len(samples))

    # --- events ---
    def list_events(self) -> list[dict]:
        with self._lock:
            events = []
            for ev in self._data["events"].values():
                events.append(self._event_public(ev))
            events.sort(key=lambda x: x.get("date") or "")
            return events

    def get_event(self, event_id: str) -> dict | None:
        with self._lock:
            ev = self._data["events"].get(event_id)
            return self._event_public(ev) if ev else None

    def _event_public(self, ev: dict) -> dict:
        # compute remaining seats
        regs = [r for r in self._data["registrations"].values() if r.get("event_id") == ev["id"] and r.get("status") == "registered"]
        remaining = max(0, int(ev.get("capacity", 0)) - len(regs))
        return {
            "id": ev["id"],
            "title": ev.get("title"),
            "description": ev.get("description"),
            "date": ev.get("date"),
            "location": ev.get("location"),
            "capacity": ev.get("capacity"),
            "registered_count": len(regs),
            "remaining_seats": remaining,
        }

    # --- registrations ---
    def list_registrations(self, email: str) -> list[dict]:
        email_n = email.strip().lower()
        with self._lock:
            out = []
            for r in self._data["registrations"].values():
                if r.get("email", "").lower() == email_n:
                    ev = self._data["events"].get(r.get("event_id"), {})
                    out.append(self._reg_public(r, ev))
            out.sort(key=lambda x: x.get("created_at") or "", reverse=True)
            return out

    def get_registration(self, reg_id: str) -> dict | None:
        with self._lock:
            r = self._data["registrations"].get(reg_id)
            if not r:
                return None
            ev = self._data["events"].get(r.get("event_id"), {})
            return self._reg_public(r, ev)

    def _reg_public(self, r: dict, ev: dict) -> dict:
        return {
            "id": r["id"],
            "event_id": r.get("event_id"),
            "event_title": ev.get("title"),
            "name": r.get("name"),
            "email": r.get("email"),
            "status": r.get("status"),
            "created_at": r.get("created_at"),
            "cancelled_at": r.get("cancelled_at"),
        }

    def create_registration(self, event_id: str, name: str, email: str) -> tuple[dict | None, str | None]:
        name = (name or "").strip()
        email = (email or "").strip().lower()
        with self._lock:
            ev = self._data["events"].get(event_id)
            if not ev:
                return None, "event_not_found"
            # prevent duplicate active registration for same event+email
            for r in self._data["registrations"].values():
                if r.get("event_id") == event_id and r.get("email", "").lower() == email and r.get("status") == "registered":
                    return self._reg_public(r, ev), "already_registered"
            # capacity check
            active = [r for r in self._data["registrations"].values() if r.get("event_id") == event_id and r.get("status") == "registered"]
            if len(active) >= int(ev.get("capacity", 0)):
                return None, "event_full"
            rec = {
                "id": new_id("reg"),
                "event_id": event_id,
                "name": name,
                "email": email,
                "status": "registered",
                "created_at": now_iso(),
                "cancelled_at": None,
            }
            self._data["registrations"][rec["id"]] = rec
            self._persist()
            return self._reg_public(rec, ev), None

    def cancel_registration(self, reg_id: str, email: str) -> tuple[dict | None, str | None]:
        email_n = (email or "").strip().lower()
        with self._lock:
            r = self._data["registrations"].get(reg_id)
            if not r:
                return None, "not_found"
            if r.get("email", "").lower() != email_n:
                return None, "forbidden"
            if r.get("status") == "cancelled":
                ev = self._data["events"].get(r.get("event_id"), {})
                return self._reg_public(r, ev), "already_cancelled"
            r["status"] = "cancelled"
            r["cancelled_at"] = now_iso()
            self._persist()
            ev = self._data["events"].get(r.get("event_id"), {})
            return self._reg_public(r, ev), None


store = Store(DB_PATH)


def validate_registration_payload(data: dict) -> tuple[str, str, str | None]:
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip()
    if not name:
        return name, email, "Field 'name' is required."
    if len(name) > MAX_NAME:
        return name, email, "Field 'name' is too long."
    if not email:
        return name, email, "Field 'email' is required."
    if len(email) > MAX_EMAIL or not EMAIL_RE.match(email):
        return name, email, "Field 'email' must be a valid email address."
    return name, email, None


# -------------------- Flask app (primary) --------------------
def create_flask_app():
    from flask import Flask, jsonify, render_template, request

    app = Flask(__name__)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "events": len(store.list_events())})

    @app.get("/api/events")
    def events_list():
        return jsonify({"events": store.list_events()})

    @app.get("/api/events/<event_id>")
    def event_detail(event_id: str):
        ev = store.get_event(event_id)
        if not ev:
            return jsonify({"error": "not_found", "message": "Event not found."}), 404
        return jsonify(ev)

    @app.post("/api/events/<event_id>/register")
    def register(event_id: str):
        data = request.get_json(silent=True)
        if data is None or not isinstance(data, dict):
            return jsonify({"error": "invalid_json", "message": "Request body must be a JSON object."}), 400
        name, email, err = validate_registration_payload(data)
        if err:
            return jsonify({"error": "validation_error", "message": err}), 400
        rec, code = store.create_registration(event_id, name, email)
        if code == "event_not_found":
            return jsonify({"error": "not_found", "message": "Event not found."}), 404
        if code == "event_full":
            return jsonify({"error": "event_full", "message": "This event is full."}), 409
        if code == "already_registered":
            return jsonify({"error": "already_registered", "message": "This email is already registered for this event.", "registration": rec}), 409
        log.info("registration_created event_id=%s reg_id=%s", event_id, rec["id"])
        return jsonify({"message": "Registration successful.", "registration": rec}), 201

    @app.get("/api/registrations")
    def my_registrations():
        email = (request.args.get("email") or "").strip()
        if not email or not EMAIL_RE.match(email):
            return jsonify({"error": "validation_error", "message": "Query param 'email' is required and must be valid."}), 400
        return jsonify({"email": email.lower(), "registrations": store.list_registrations(email)})

    @app.delete("/api/registrations/<reg_id>")
    def cancel_registration(reg_id: str):
        # accept email via query or json body
        email = (request.args.get("email") or "").strip()
        if not email:
            data = request.get_json(silent=True) or {}
            if isinstance(data, dict):
                email = (data.get("email") or "").strip()
        if not email or not EMAIL_RE.match(email):
            return jsonify({"error": "validation_error", "message": "A valid 'email' is required (query param or JSON body)."}), 400
        rec, code = store.cancel_registration(reg_id, email)
        if code == "not_found":
            return jsonify({"error": "not_found", "message": "Registration not found."}), 404
        if code == "forbidden":
            return jsonify({"error": "forbidden", "message": "Email does not match this registration."}), 403
        if code == "already_cancelled":
            return jsonify({"message": "Registration was already cancelled.", "registration": rec}), 200
        log.info("registration_cancelled reg_id=%s", reg_id)
        return jsonify({"message": "Registration cancelled.", "registration": rec}), 200

    @app.errorhandler(404)
    def not_found(_e):
        return jsonify({"error": "not_found", "message": "Not found."}), 404

    @app.errorhandler(405)
    def method_not_allowed(_e):
        return jsonify({"error": "method_not_allowed", "message": "Method not allowed."}), 405

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify({"error": "internal_error", "message": "Internal server error."}), 500

    return app


# -------------------- Stdlib fallback (zero deps) --------------------
def run_stdlib():
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        server_version = "CodeAlphaEventReg/1.0"

        def log_message(self, fmt: str, *args) -> None:
            log.info("http %s", fmt % args)

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, status: int, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length < 0 or length > 1024 * 64:
                return None
            raw = self.rfile.read(length) if length else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                return None
            return data if isinstance(data, dict) else None

        def _parts(self):
            u = urlsplit(self.path)
            return u.path, parse_qs(u.query)

        def do_GET(self):  # noqa: N802
            path, qs = self._parts()
            if path in ("/", "/index.html"):
                idx = Path(__file__).resolve().parent / "templates" / "index.html"
                if idx.exists():
                    return self._send_html(200, idx.read_text(encoding="utf-8"))
                return self._send_json(200, {"message": "Event Registration API"})
            if path == "/api/health":
                return self._send_json(200, {"status": "ok", "events": len(store.list_events())})
            if path == "/api/events":
                return self._send_json(200, {"events": store.list_events()})
            if path.startswith("/api/events/"):
                event_id = path[len("/api/events/"):]
                ev = store.get_event(event_id)
                if not ev:
                    return self._send_json(404, {"error": "not_found", "message": "Event not found."})
                return self._send_json(200, ev)
            if path == "/api/registrations":
                email = (qs.get("email", [""])[0]).strip()
                if not email or not EMAIL_RE.match(email):
                    return self._send_json(400, {"error": "validation_error", "message": "Query param 'email' is required and must be valid."})
                return self._send_json(200, {"email": email.lower(), "registrations": store.list_registrations(email)})
            return self._send_json(404, {"error": "not_found", "message": "Not found."})

        def do_POST(self):  # noqa: N802
            path, _ = self._parts()
            # /api/events/<id>/register
            m = re.fullmatch(r"/api/events/([A-Za-z0-9_\-]+)/register", path)
            if not m:
                return self._send_json(404, {"error": "not_found", "message": "Endpoint not found."})
            event_id = m.group(1)
            data = self._read_json()
            if data is None:
                return self._send_json(400, {"error": "invalid_json", "message": "Request body must be a JSON object."})
            name, email, err = validate_registration_payload(data)
            if err:
                return self._send_json(400, {"error": "validation_error", "message": err})
            rec, code = store.create_registration(event_id, name, email)
            if code == "event_not_found":
                return self._send_json(404, {"error": "not_found", "message": "Event not found."})
            if code == "event_full":
                return self._send_json(409, {"error": "event_full", "message": "This event is full."})
            if code == "already_registered":
                return self._send_json(409, {"error": "already_registered", "message": "This email is already registered for this event.", "registration": rec})
            log.info("registration_created event_id=%s reg_id=%s", event_id, rec["id"])
            return self._send_json(201, {"message": "Registration successful.", "registration": rec})

        def do_DELETE(self):  # noqa: N802
            path, qs = self._parts()
            m = re.fullmatch(r"/api/registrations/([A-Za-z0-9_\-]+)", path)
            if not m:
                return self._send_json(404, {"error": "not_found", "message": "Not found."})
            reg_id = m.group(1)
            email = (qs.get("email", [""])[0]).strip()
            if not email:
                data = self._read_json() or {}
                if isinstance(data, dict):
                    email = (data.get("email") or "").strip()
            if not email or not EMAIL_RE.match(email):
                return self._send_json(400, {"error": "validation_error", "message": "A valid 'email' is required (query param or JSON body)."})
            rec, code = store.cancel_registration(reg_id, email)
            if code == "not_found":
                return self._send_json(404, {"error": "not_found", "message": "Registration not found."})
            if code == "forbidden":
                return self._send_json(403, {"error": "forbidden", "message": "Email does not match this registration."})
            if code == "already_cancelled":
                return self._send_json(200, {"message": "Registration was already cancelled.", "registration": rec})
            log.info("registration_cancelled reg_id=%s", reg_id)
            return self._send_json(200, {"message": "Registration cancelled.", "registration": rec})

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    log.info("server_start mode=stdlib host=%s port=%s db=%s", HOST, PORT, DB_PATH)
    print(f"Event Registration (stdlib fallback) running on http://{HOST}:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        log.info("server_stop")


def run() -> None:
    try:
        import flask  # noqa: F401
        app = create_flask_app()
        log.info("server_start mode=flask host=%s port=%s db=%s", HOST, PORT, DB_PATH)
        print(f"Event Registration (Flask) running on http://{HOST}:{PORT}")
        app.run(host=HOST, port=PORT, debug=False, threaded=True)
    except ImportError:
        log.warning("flask_not_installed falling_back_to_stdlib")
        run_stdlib()


if __name__ == "__main__":
    run()

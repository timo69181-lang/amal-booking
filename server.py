import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import uuid
from datetime import date, datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


BASE_DIR = Path(__file__).resolve().parent
HTML_PATH = BASE_DIR / "مركز_الأمل_نسخة_اختبار_المزامنة_والتنبيهات.html"
if not HTML_PATH.is_file():
    html_files = list(BASE_DIR.glob("*.html"))
    if len(html_files) == 1:
        HTML_PATH = html_files[0]
DB_PATH = Path(os.environ.get("DATABASE_PATH", str(BASE_DIR / "amal_bookings.sqlite3")))
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8765"))
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "").lower() == "true"
PASSWORD_ITERATIONS = 310_000
SESSION_COOKIE = "amal_admin_session"
SESSION_TOKENS = set()
PITCHES = ("الملعب الأول", "الملعب الثاني", "الملعب الثالث")
TIMES = ("16:00", "17:00", "18:00", "19:00", "20:00", "21:00", "22:00")
PHONE_PATTERN = re.compile(r"01\d{9}\Z")


class AppError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def connect_db():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def initialize_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect_db() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS admin (
                username TEXT PRIMARY KEY,
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id TEXT PRIMARY KEY,
                uid TEXT NOT NULL,
                pitch TEXT NOT NULL,
                date TEXT NOT NULL,
                time TEXT NOT NULL,
                name TEXT NOT NULL,
                phone TEXT NOT NULL,
                status TEXT NOT NULL,
                price REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT
            );
            CREATE INDEX IF NOT EXISTS bookings_uid_created
                ON bookings(uid, created_at DESC);
            CREATE INDEX IF NOT EXISTS bookings_slot
                ON bookings(date, pitch, time, status);
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                prices TEXT NOT NULL,
                insta TEXT NOT NULL
            );
            INSERT OR IGNORE INTO settings(id, prices, insta)
                VALUES(1, '[0,0,0]', '');
            """
        )
        admin_password = os.environ.get("ADMIN_PASSWORD")
        if admin_password and len(admin_password) < 12:
            raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters.")
        if admin_password and not connection.execute(
            "SELECT 1 FROM admin WHERE username = 'admin'"
        ).fetchone():
            salt = secrets.token_bytes(16)
            password_hash = hashlib.pbkdf2_hmac(
                "sha256", admin_password.encode("utf-8"), salt, PASSWORD_ITERATIONS
            )
            connection.execute(
                "INSERT INTO admin(username, salt, password_hash) VALUES(?, ?, ?)",
                ("admin", salt, password_hash),
            )


class Handler(BaseHTTPRequestHandler):
    server_version = "AmalLocal/1.0"

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def _send_json(self, status, payload, headers=None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self):
        if not HTML_PATH.is_file():
            self._send_json(500, {"error": "The booking HTML file is missing."})
            return
        body = HTML_PATH.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 1_000_000:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            return data
        except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise AppError(400, "Invalid request data.") from error

    def _check_origin(self):
        origin = self.headers.get("Origin")
        if origin:
            parsed_origin = urlsplit(origin)
            if (
                parsed_origin.scheme not in ("http", "https")
                or parsed_origin.netloc != self.headers.get("Host")
            ):
                raise AppError(403, "Request origin not allowed.")

    def _session_token(self):
        cookie = SimpleCookie()
        cookie.load(self.headers.get("Cookie", ""))
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else None

    def _is_admin(self):
        token = self._session_token()
        return bool(token and token in SESSION_TOKENS)

    def _require_admin(self):
        if not self._is_admin():
            raise AppError(401, "يلزم تسجيل الدخول")

    def _set_session_cookie(self, token):
        secure = "; Secure" if COOKIE_SECURE else ""
        return {
            "Set-Cookie": (
                "%s=%s; HttpOnly; SameSite=Strict; Path=/%s"
                % (SESSION_COOKIE, token, secure)
            )
        }

    def _clear_session_cookie(self):
        token = self._session_token()
        if token:
            SESSION_TOKENS.discard(token)
        return {
            "Set-Cookie": (
                "%s=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"
                % SESSION_COOKIE
            )
        }

    def _body(self):
        return urlsplit(self.path)

    def do_GET(self):
        route = self._body()
        try:
            if route.path in ("/", "/index.html"):
                self._send_html()
                return
            if route.path == "/api/session":
                with connect_db() as connection:
                    has_admin = connection.execute(
                        "SELECT 1 FROM admin WHERE username = 'admin'"
                    ).fetchone() is not None
                self._send_json(
                    200,
                    {"adminConfigured": has_admin, "authenticated": self._is_admin()},
                )
                return
            if route.path == "/api/bookings":
                with connect_db() as connection:
                    if self._is_admin():
                        rows = connection.execute(
                            "SELECT * FROM bookings ORDER BY created_at DESC"
                        ).fetchall()
                    else:
                        query = parse_qs(route.query)
                        uid = query.get("uid", [""])[0]
                        if not uid or len(uid) > 100:
                            raise AppError(400, "A booking session is required.")
                        rows = connection.execute(
                            "SELECT * FROM bookings WHERE uid = ? ORDER BY created_at DESC",
                            (uid,),
                        ).fetchall()
                self._send_json(200, {"bookings": [dict(row) for row in rows]})
                return
            if route.path == "/api/settings":
                with connect_db() as connection:
                    row = connection.execute(
                        "SELECT prices, insta FROM settings WHERE id = 1"
                    ).fetchone()
                self._send_json(
                    200,
                    {"prices": json.loads(row["prices"]), "insta": row["insta"]},
                )
                return
            self._send_json(404, {"error": "Not found."})
        except AppError as error:
            self._send_json(error.status, {"error": error.message})
        except sqlite3.Error as error:
            print("Database error:", error)
            self._send_json(500, {"error": "Unable to read saved data."})

    def do_POST(self):
        route = self._body()
        try:
            self._check_origin()
            data = self._read_json()
            if route.path == "/api/admin/setup":
                self._create_admin(data)
                return
            if route.path == "/api/admin/login":
                self._login(data)
                return
            if route.path == "/api/admin/logout":
                self._send_json(200, {"ok": True}, self._clear_session_cookie())
                return
            if route.path == "/api/bookings":
                self._create_booking(data)
                return
            self._send_json(404, {"error": "Not found."})
        except AppError as error:
            self._send_json(error.status, {"error": error.message})
        except sqlite3.Error as error:
            print("Database error:", error)
            self._send_json(500, {"error": "Unable to save data."})

    def do_PATCH(self):
        try:
            self._check_origin()
            self._require_admin()
            route = self._body()
            booking_id = unquote(route.path.removeprefix("/api/bookings/"))
            data = self._read_json()
            status = data.get("status")
            if not booking_id or status not in ("مؤكد", "مرفوض"):
                raise AppError(400, "Invalid booking update.")
            with connect_db() as connection:
                cursor = connection.execute(
                    "UPDATE bookings SET status = ?, updated_at = ? WHERE id = ?",
                    (status, self._now(), booking_id),
                )
                if cursor.rowcount == 0:
                    raise AppError(404, "Booking not found.")
            self._send_json(200, {"ok": True})
        except AppError as error:
            self._send_json(error.status, {"error": error.message})
        except sqlite3.Error as error:
            print("Database error:", error)
            self._send_json(500, {"error": "Unable to update booking."})

    def do_PUT(self):
        try:
            self._check_origin()
            self._require_admin()
            if self._body().path != "/api/settings":
                self._send_json(404, {"error": "Not found."})
                return
            data = self._read_json()
            prices = data.get("prices")
            insta = data.get("insta", "")
            if (
                not isinstance(prices, list)
                or len(prices) != 3
                or any(not isinstance(value, (int, float)) or value < 0 for value in prices)
                or not isinstance(insta, str)
                or len(insta) > 100
            ):
                raise AppError(400, "Invalid settings.")
            with connect_db() as connection:
                connection.execute(
                    "UPDATE settings SET prices = ?, insta = ? WHERE id = 1",
                    (json.dumps(prices), insta),
                )
            self._send_json(200, {"ok": True})
        except AppError as error:
            self._send_json(error.status, {"error": error.message})
        except sqlite3.Error as error:
            print("Database error:", error)
            self._send_json(500, {"error": "Unable to save settings."})

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat()

    def _create_admin(self, data):
        username = data.get("username", "")
        password = data.get("password", "")
        if username != "admin" or not isinstance(password, str) or len(password) < 8:
            raise AppError(400, "Use username admin and a password of at least 8 characters.")
        salt = secrets.token_bytes(16)
        password_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
        )
        with connect_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            exists = connection.execute(
                "SELECT 1 FROM admin WHERE username = 'admin'"
            ).fetchone()
            if exists:
                raise AppError(409, "Admin account is already set up. Please log in.")
            connection.execute(
                "INSERT INTO admin(username, salt, password_hash) VALUES(?, ?, ?)",
                (username, salt, password_hash),
            )
        token = secrets.token_urlsafe(32)
        SESSION_TOKENS.add(token)
        self._send_json(
            200,
            {"ok": True},
            self._set_session_cookie(token),
        )

    def _login(self, data):
        username = data.get("username", "")
        password = data.get("password", "")
        if not isinstance(username, str) or not isinstance(password, str):
            raise AppError(400, "Invalid username or password.")
        with connect_db() as connection:
            row = connection.execute(
                "SELECT salt, password_hash FROM admin WHERE username = ?",
                (username,),
            ).fetchone()
        if not row:
            raise AppError(401, "اسم المستخدم أو كلمة المرور غير صحيحة.")
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), row["salt"], PASSWORD_ITERATIONS
        )
        if not hmac.compare_digest(candidate, row["password_hash"]):
            raise AppError(401, "اسم المستخدم أو كلمة المرور غير صحيحة.")
        token = secrets.token_urlsafe(32)
        SESSION_TOKENS.add(token)
        self._send_json(200, {"ok": True}, self._set_session_cookie(token))

    def _create_booking(self, data):
        uid = data.get("uid", "")
        pitch = data.get("pitch", "")
        booking_date = data.get("date", "")
        booking_time = data.get("time", "")
        name = data.get("name", "").strip() if isinstance(data.get("name"), str) else ""
        phone = data.get("phone", "")
        if (
            not isinstance(uid, str)
            or not uid
            or len(uid) > 100
            or pitch not in PITCHES
            or not isinstance(booking_date, str)
            or not isinstance(booking_time, str)
            or booking_time not in TIMES
            or not name
            or len(name) > 80
            or not isinstance(phone, str)
            or not PHONE_PATTERN.fullmatch(phone)
        ):
            raise AppError(400, "Check the booking details and try again.")
        try:
            parsed_date = date.fromisoformat(booking_date)
        except ValueError as error:
            raise AppError(400, "Invalid booking date.") from error
        if parsed_date < date.today():
            raise AppError(400, "Choose today or a future date.")
        with connect_db() as connection:
            connection.execute("BEGIN IMMEDIATE")
            occupied = connection.execute(
                """
                SELECT 1 FROM bookings
                WHERE date = ? AND pitch = ? AND time = ? AND status != 'مرفوض'
                LIMIT 1
                """,
                (booking_date, pitch, booking_time),
            ).fetchone()
            if occupied:
                raise AppError(409, "هذا الموعد محجوز بالفعل. اختر وقتًا آخر.")
            settings = connection.execute(
                "SELECT prices FROM settings WHERE id = 1"
            ).fetchone()
            prices = json.loads(settings["prices"])
            price = prices[PITCHES.index(pitch)]
            connection.execute(
                """
                INSERT INTO bookings(
                    id, uid, pitch, date, time, name, phone, status, price, created_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uuid.uuid4().hex,
                    uid,
                    pitch,
                    booking_date,
                    booking_time,
                    name,
                    phone,
                    "قيد المراجعة",
                    price,
                    self._now(),
                ),
            )
        self._send_json(201, {"ok": True})


if __name__ == "__main__":
    initialize_db()
    print("Booking app listening on %s:%s" % (HOST, PORT))
    print("Saved bookings database: %s" % DB_PATH)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()

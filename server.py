import hashlib
import hmac
import json
import os
import secrets
import socket
import sqlite3
import struct
import threading
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


BASE_DIR = Path(__file__).resolve().parent


def load_env_file():
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        env_file = BASE_DIR.parent / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env_file()
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.getenv("WHITELIST_DB", BASE_DIR / "whitelist.db"))
ADMIN_PASSWORD = os.getenv("WHITELIST_ADMIN_PASSWORD") or os.getenv("ADMIN_PASSWORD")
BOT_API_URL = (
    os.getenv("WHITELIST_BOT_API_URL")
    or os.getenv("DASHBOARD_API_URL")
    or os.getenv("BOT_API_URL")
    or ""
).rstrip("/")
BOT_API_SECRET = (
    os.getenv("WHITELIST_BOT_API_SECRET")
    or os.getenv("DASHBOARD_API_SECRET")
    or os.getenv("BOT_API_SECRET")
    or ""
)
MINECRAFT_HOST = os.getenv("MINECRAFT_HOST", "mc.example.com")
MINECRAFT_PORT = int(os.getenv("MINECRAFT_PORT", "25565"))
RCON_HOST = os.getenv("RCON_HOST", MINECRAFT_HOST)
RCON_PORT = int(os.getenv("RCON_PORT", "25575"))
RCON_PASSWORD = os.getenv("RCON_PASSWORD", "")

sessions = {}
sessions_lock = threading.Lock()


def load_admin_password():
    global ADMIN_PASSWORD
    if ADMIN_PASSWORD:
        return
    password_file = BASE_DIR / ".admin_password"
    if password_file.exists():
        ADMIN_PASSWORD = password_file.read_text(encoding="utf-8").strip()


def password_hash(password):
    salt = "stabcity-whitelist-admin"
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def init_db():
    with db() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                minecraft_name TEXT NOT NULL,
                discord_name TEXT NOT NULL,
                reason TEXT NOT NULL,
                playstyle TEXT,
                rules_accepted INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TEXT,
                admin_note TEXT
            )
            """
        )


load_admin_password()
init_db()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")


def valid_minecraft_name(name):
    return 3 <= len(name) <= 16 and all(c.isascii() and (c.isalnum() or c == "_") for c in name)


def minecraft_status():
    try:
        with socket.create_connection((MINECRAFT_HOST, MINECRAFT_PORT), timeout=2):
            return {"online": True, "host": MINECRAFT_HOST, "port": MINECRAFT_PORT}
    except OSError:
        return {"online": False, "host": MINECRAFT_HOST, "port": MINECRAFT_PORT}


def bot_request(path, method="GET", payload=None, admin_password=None):
    if not BOT_API_URL:
        raise RuntimeError("BOT_API_URL ist nicht konfiguriert.")
    body = json.dumps(payload or {}).encode("utf-8") if method != "GET" else None
    headers = {"Accept": "application/json"}
    if BOT_API_SECRET:
        headers["X-Dashboard-Secret"] = BOT_API_SECRET
    if admin_password:
        headers["X-Whitelist-Admin-Password"] = admin_password
    request = urllib.request.Request(
        BOT_API_URL + path,
        data=body,
        headers=headers,
        method=method,
    )
    if body is not None:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def rcon_packet(packet_id, packet_type, payload):
    encoded = payload.encode("utf-8") + b"\x00\x00"
    body = struct.pack("<ii", packet_id, packet_type) + encoded
    return struct.pack("<i", len(body)) + body


def rcon_command(command):
    if not RCON_PASSWORD:
        return False, "RCON_PASSWORD ist nicht konfiguriert."
    try:
        with socket.create_connection((RCON_HOST, RCON_PORT), timeout=4) as sock:
            sock.sendall(rcon_packet(1, 3, RCON_PASSWORD))
            size = struct.unpack("<i", sock.recv(4))[0]
            sock.recv(size)
            sock.sendall(rcon_packet(2, 2, command))
            size = struct.unpack("<i", sock.recv(4))[0]
            response = sock.recv(size)
            return True, "Whitelist-Befehl wurde gesendet."
    except (OSError, struct.error) as error:
        return False, f"RCON-Verbindung fehlgeschlagen: {error}"


class Handler(BaseHTTPRequestHandler):
    server_version = "ProjectStabcityWhitelist/1.0"

    def log_message(self, format_, *args):
        print("%s - %s" % (self.address_string(), format_ % args))

    def send_json(self, status, value, headers=None):
        body = json_bytes(value)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if headers:
            for key, value_ in headers.items():
                self.send_header(key, value_)
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, content_type):
        try:
            data = path.read_bytes()
        except OSError:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
            return None

    def cookie_token(self):
        cookie = self.headers.get("Cookie", "")
        for item in cookie.split(";"):
            key, _, value = item.strip().partition("=")
            if key == "sc_admin":
                return value
        return None

    def admin_session(self):
        token = self.cookie_token()
        if not token:
            return None
        with sessions_lock:
            return sessions.get(token)

    def require_admin(self):
        session = self.admin_session()
        if not session:
            return None
        return session

    def require_csrf(self, data):
        if not isinstance(data, dict):
            return False
        session = self.admin_session()
        return bool(session and hmac.compare_digest(str(data.get("csrf", "")), session["csrf"]))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/" or path == "/admin":
            self.send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
        elif path == "/styles.css":
            self.send_file(STATIC_DIR / "styles.css", "text/css; charset=utf-8")
        elif path == "/app.js":
            self.send_file(STATIC_DIR / "app.js", "application/javascript; charset=utf-8")
        elif path == "/admin.js":
            self.send_file(STATIC_DIR / "admin.js", "application/javascript; charset=utf-8")
        elif path in ("/profile.png", "/profile-stabcity.png"):
            self.send_file(STATIC_DIR / "project-stabcity-profile.png", "image/png")
        elif path == "/api/status":
            self.send_json(200, minecraft_status())
        elif path == "/api/admin/me":
            session = self.require_admin()
            self.send_json(200, {
                "authenticated": bool(session),
                "csrf": session["csrf"] if session else None,
                "setupRequired": not bool(ADMIN_PASSWORD),
            })
        elif path == "/api/admin/connection":
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            if not BOT_API_URL:
                self.send_json(200, {"configured": False, "target": None})
                return
            try:
                request = urllib.request.Request(
                    BOT_API_URL + "/health",
                    headers={"Accept": "application/json"},
                )
                with urllib.request.urlopen(request, timeout=15) as response:
                    health_status = response.status
            except urllib.error.HTTPError as error:
                health_status = error.code
            except (OSError, urllib.error.URLError):
                health_status = None
            self.send_json(200, {
                "configured": True,
                "target": BOT_API_URL,
                "health_status": health_status,
            })
        elif path == "/api/admin/applications":
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            try:
                try:
                    result = bot_request(
                        "/whitelist/admin/applications",
                        admin_password=ADMIN_PASSWORD,
                    )
                except urllib.error.HTTPError as error:
                    if error.code != 404:
                        raise
                    dashboard = bot_request("/dashboard/state")
                    result = {
                        "applications": dashboard.get("whitelist_applications", [])
                    }
                self.send_json(200, result["applications"])
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError, urllib.error.HTTPError) as error:
                self.send_json(502, {"error": f"Bot-Verbindung fehlgeschlagen: {error}"})
        elif path == "/api/admin/dashboard":
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            try:
                self.send_json(200, bot_request("/dashboard/state"))
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError) as error:
                self.send_json(502, {"error": f"Bot-Dashboard konnte nicht geladen werden: {error}"})
        elif path == "/api/admin/settings":
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            try:
                self.send_json(200, bot_request("/dashboard/settings", admin_password=ADMIN_PASSWORD))
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError) as error:
                self.send_json(502, {"error": f"Einstellungen konnten nicht geladen werden: {error}"})
        elif path == "/api/admin/server-status":
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            try:
                self.send_json(200, bot_request("/dashboard/server/status", admin_password=ADMIN_PASSWORD))
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError) as error:
                self.send_json(502, {"error": f"Serverstatus konnte nicht geladen werden: {error}"})
        else:
            self.send_error(404)

    def do_POST(self):
        global ADMIN_PASSWORD
        path = urlparse(self.path).path
        data = self.read_json()
        if data is None:
            self.send_json(400, {"error": "Ungültige JSON-Daten."})
            return
        if path == "/api/applications":
            minecraft_name = str(data.get("minecraftName", "")).strip()
            discord_name = str(data.get("discordName", "")).strip()
            reason = str(data.get("reason", "")).strip()
            if not valid_minecraft_name(minecraft_name):
                self.send_json(400, {"error": "Minecraft-Name ist ungültig (3-16 Zeichen, nur Buchstaben, Zahlen und _)."})
                return
            if not discord_name or len(reason) < 20:
                self.send_json(400, {"error": "Discord-Name und eine ausführliche Begründung werden benötigt."})
                return
            if not data.get("rulesAccepted"):
                self.send_json(400, {"error": "Bitte bestätige die Serverregeln."})
                return
            if BOT_API_URL:
                try:
                    bot_request(
                        "/whitelist/applications",
                        method="POST",
                        payload={
                            "minecraft_name": minecraft_name,
                            "discord_name": discord_name,
                            "reason": reason,
                            "playstyle": str(data.get("playstyle", "")).strip(),
                            "rules_accepted": True,
                        },
                    )
                except (OSError, urllib.error.URLError, RuntimeError) as error:
                    self.send_json(502, {"error": f"Die Bewerbung konnte nicht an den Discord-Bot übertragen werden: {error}"})
                    return
            else:
                with db() as con:
                    con.execute(
                        "INSERT INTO applications (minecraft_name, discord_name, reason, playstyle, rules_accepted) VALUES (?, ?, ?, ?, 1)",
                        (minecraft_name, discord_name, reason, str(data.get("playstyle", "")).strip()),
                    )
            self.send_json(201, {"ok": True, "message": "Bewerbung eingereicht. Wir melden uns über Discord."})
            return
        if path == "/api/admin/settings":
            if not self.require_admin() or not self.require_csrf(data):
                self.send_json(403, {"error": "Nicht angemeldet oder ungültiges CSRF-Token."})
                return
            try:
                result = bot_request(
                    "/dashboard/settings",
                    method="POST",
                    payload={key: value for key, value in data.items() if key != "csrf"},
                    admin_password=ADMIN_PASSWORD,
                )
                self.send_json(200, result)
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError) as error:
                self.send_json(502, {"error": f"Einstellungen konnten nicht gespeichert werden: {error}"})
            return
        if path == "/api/admin/server-status":
            if not self.require_admin() or not self.require_csrf(data):
                self.send_json(403, {"error": "Nicht angemeldet oder ungültiges CSRF-Token."})
                return
            try:
                result = bot_request(
                    "/dashboard/server/status",
                    method="POST",
                    payload={"status": data.get("status")},
                    admin_password=ADMIN_PASSWORD,
                )
                self.send_json(200, result)
            except urllib.error.HTTPError as error:
                try:
                    body = json.loads(error.read().decode("utf-8"))
                    message = body.get("message", str(error))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    message = str(error)
                self.send_json(error.code, {"error": message})
            except (OSError, urllib.error.URLError, RuntimeError, json.JSONDecodeError) as error:
                self.send_json(502, {"error": f"Serverstatus konnte nicht geändert werden: {error}"})
            return
        if path == "/api/admin/setup":
            if ADMIN_PASSWORD:
                self.send_json(403, {"error": "Das Admin-Passwort ist bereits eingerichtet."})
                return
            password = str(data.get("password", "")).strip()
            confirmation = str(data.get("confirmation", "")).strip()
            if len(password) < 12:
                self.send_json(400, {"error": "Das Passwort muss mindestens 12 Zeichen lang sein."})
                return
            if not hmac.compare_digest(password, confirmation):
                self.send_json(400, {"error": "Die Passwörter stimmen nicht überein."})
                return
            password_file = BASE_DIR / ".admin_password"
            password_file.write_text(password + "\n", encoding="utf-8")
            ADMIN_PASSWORD = password
            self.send_json(201, {"ok": True, "message": "Admin-Passwort eingerichtet."})
            return
        if path == "/api/admin/login":
            if not ADMIN_PASSWORD:
                self.send_json(503, {"error": "Zuerst muss ein Admin-Passwort eingerichtet werden."})
                return
            password = str(data.get("password", "")).strip()
            if not hmac.compare_digest(password_hash(password), password_hash(ADMIN_PASSWORD)):
                self.send_json(401, {"error": "Falsches Passwort."})
                return
            token = secrets.token_urlsafe(32)
            csrf = secrets.token_urlsafe(24)
            with sessions_lock:
                sessions[token] = {"csrf": csrf}
            secure = "; Secure" if os.getenv("WHITELIST_SECURE_COOKIE") == "1" else ""
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", f"sc_admin={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800{secure}")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(json_bytes({"ok": True, "csrf": csrf}))
            return
        if path in ("/api/admin/approve", "/api/admin/reject"):
            if not self.require_admin():
                self.send_json(401, {"error": "Nicht angemeldet."})
                return
            if not self.require_csrf(data):
                self.send_json(403, {"error": "Ungültiges CSRF-Token."})
                return
            try:
                application_id = int(data.get("id"))
            except (TypeError, ValueError):
                self.send_json(400, {"error": "Ungültige Bewerbungs-ID."})
                return
            with db() as con:
                row = con.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()
                if not row:
                    self.send_json(404, {"error": "Bewerbung nicht gefunden."})
                    return
                status = "approved" if path.endswith("/approve") else "rejected"
                con.execute(
                    "UPDATE applications SET status = ?, reviewed_at = CURRENT_TIMESTAMP, admin_note = ? WHERE id = ?",
                    (status, str(data.get("note", "")).strip(), application_id),
                )
            rcon_message = ""
            if status == "approved" and RCON_PASSWORD:
                ok, rcon_message = rcon_command(f"whitelist add {row['minecraft_name']}")
                if not ok:
                    rcon_message = rcon_message
            self.send_json(200, {"ok": True, "rcon": rcon_message})
            return
        self.send_error(404)


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    print(f"Project Stabcity Whitelist läuft auf http://127.0.0.1:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()

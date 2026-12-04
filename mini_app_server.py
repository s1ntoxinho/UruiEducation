"""Serve the Telegram Mini App and authorize its calls to the assistant."""

import hmac
import json
import mimetypes
import os
import sqlite3
import time
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urlsplit

from assistant_server import DB_PATH, StudyChatHandler
from bot.calendar_link import calendar_grant
from bot.clients import (
    GigaChat, MAX_VOICE_BYTES, configured_chat_client, configured_chat_model, configured_gigachat_model,
    configured_lesson_model,
)
from bot.dialogue import SCHEMA as DIALOGUE_SCHEMA, ChatMemory
from bot.speech import SpeechRecognition


DEFAULT_WEB_ROOT = Path(__file__).resolve().parent / ".urui" / "mini-app-web"
TELEGRAM_SDK = b'<script src="https://telegram.org/js/telegram-web-app.js"></script>'
ASSISTANT_READS = ("/api/weather", "/api/school-calendar", "/api/act-status", "/health")
ASSISTANT_WRITES = ("/api/study-chat", "/api/voice", "/api/calendar", "/api/quiz")
INIT_DATA_MAX_AGE = 6 * 3600


def telegram_user_id(init_data, secret_key, now):
    try:
        if not init_data or len(init_data) > 8192:
            raise ValueError()
        pairs = parse_qsl(init_data, strict_parsing=True, keep_blank_values=True, max_num_fields=24)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError()
        signature = fields.pop("hash")
        check_string = "\n".join(f"{name}={value}" for name, value in sorted(fields.items()))
        expected = hmac.digest(secret_key, check_string.encode("utf-8"), "sha256").hex()
        if not hmac.compare_digest(signature.encode("utf-8"), expected.encode("ascii")):
            raise ValueError()
        if not -30 <= now - int(fields["auth_date"]) <= INIT_DATA_MAX_AGE:
            raise ValueError()
        user = json.loads(fields["user"])
        user_id = user["id"]
        if type(user_id) is not int or not 0 < user_id < 2**52 or user.get("is_bot"):
            raise ValueError()
        return user_id
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        raise PermissionError() from exc


class MiniAppHandler(StudyChatHandler):
    def end_headers(self):
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Strict-Transport-Security", "max-age=86400")
        super().end_headers()

    def database_path(self):
        return self.server.db_path

    def reject_post(self, status, error):
        # Consume a bounded body before closing so the client receives the error response.
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
            if 0 < remaining <= MAX_VOICE_BYTES and not self.headers.get("Expect"):
                self.connection.settimeout(2)
                while remaining:
                    chunk = self.rfile.read(min(remaining, 65536))
                    if not chunk:
                        break
                    remaining -= len(chunk)
        except (OSError, ValueError):
            pass
        self.send_json(status, {"error": error})
        return False

    def verify_route(self):
        if self.path not in ASSISTANT_WRITES:
            return self.reject_post(404, "not_found")
        try:
            user_id = telegram_user_id(
                self.headers.get("X-Telegram-Init-Data"), self.server.telegram_secret, time.time()
            )
        except PermissionError:
            return self.reject_post(401, "telegram_login_required")
        try:
            with closing(sqlite3.connect(self.server.db_uri, uri=True)) as db:
                if not db.execute("SELECT 1 FROM profiles WHERE chat_id=?", (user_id,)).fetchone():
                    return self.reject_post(403, "telegram_registration_required")
                if self.path in ("/api/calendar", "/api/quiz"):
                    authorization = self.headers.get("Authorization")
                    if authorization is not None:
                        if not authorization.startswith("Bearer ") or calendar_grant(db, authorization[7:])[0] != user_id:
                            raise PermissionError()
        except PermissionError:
            return self.reject_post(403, "grant_expired")
        except sqlite3.Error:
            return self.reject_post(503, "telegram_profile_unavailable")
        self.telegram_user = user_id
        return True

    def send_study_reply(self, messages, calendar=()):
        try:
            with closing(sqlite3.connect(self.server.db_write_uri, uri=True)) as db, db:
                db.execute("PRAGMA foreign_keys = ON")
                profile = db.execute("SELECT role, grade FROM profiles WHERE chat_id=?", (self.telegram_user,)).fetchone()
                if profile is None:
                    self.send_json(403, {"error": "telegram_registration_required"})
                    return
                reply = self.study_reply(messages, ChatMemory(db, self.telegram_user),
                                         role=profile[0], grade=profile[1], calendar=calendar)
        except sqlite3.Error:
            self.send_json(503, {"error": "telegram_profile_unavailable"})
            return
        self.send_json(*reply)

    def do_OPTIONS(self):
        self.send_json(405, {"error": "method_not_allowed"})

    def do_GET(self):
        if urlsplit(self.path).path in ASSISTANT_READS:
            super().do_GET()
        else:
            self.serve_web_asset()

    def do_HEAD(self):
        self.serve_web_asset(head_only=True)

    def serve_web_asset(self, head_only=False):
        path = unquote(urlsplit(self.path).path).lstrip("/")
        root = self.server.web_root
        if any(part.startswith(".") for part in path.split("/")) or any(char in path for char in ("\\", ":", "\x00")):
            self.send_error(404)
            return
        try:
            asset = (root / (path or "index.html")).resolve()
            if not asset.is_relative_to(root) or not asset.is_file():
                self.send_error(404)
                return
            content = asset.read_bytes()
        except (OSError, RuntimeError, ValueError):
            self.send_error(404)
            return
        if asset == root / "index.html":
            content = content.replace(b"<head>", b"<head>" + TELEGRAM_SDK, 1)
        mime = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store" if asset.suffix == ".html" else "public, max-age=3600")
        self.end_headers()
        if not head_only:
            self.wfile.write(content)


def make_server(address, token, web_root, db_path, model, *, quiz_model=None, speech=None):
    db_path = db_path.resolve()
    write_uri = db_path.as_uri() + "?mode=rw"
    with closing(sqlite3.connect(write_uri, uri=True)) as db:
        db.executescript(DIALOGUE_SCHEMA)

    server = ThreadingHTTPServer(address, MiniAppHandler)
    server.telegram_secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    server.web_root = web_root.resolve()
    server.db_path = db_path
    server.db_uri = db_path.as_uri() + "?mode=ro"
    server.db_write_uri = write_uri
    server.model = model
    server.quiz_model = quiz_model if quiz_model is not None else model
    server.speech = speech if speech is not None else SpeechRecognition(model, retry_empty=True)
    return server


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Задайте TELEGRAM_BOT_TOKEN.")
    secret = (os.environ.get("TEAM_KEY") or os.environ.get("GIGACHAT_API_KEY") or "").strip()
    web_root = Path(os.environ.get("URUI_MINI_APP_ROOT") or DEFAULT_WEB_ROOT)
    db_path = Path(os.environ.get("URUI_DB") or DB_PATH)
    if not (web_root / "index.html").is_file():
        raise SystemExit("Соберите веб-версию или задайте URUI_MINI_APP_ROOT.")
    if not db_path.is_file():
        raise SystemExit("Запустите бота с той же базой URUI_DB.")
    model_name = configured_chat_model()
    model = configured_chat_client(secret) if secret else None
    quiz_model = GigaChat(secret, configured_lesson_model()) if secret else None
    port = int(os.environ.get("URUI_MINI_APP_PORT", "8791"))
    speech = SpeechRecognition(
        GigaChat(secret, configured_gigachat_model()) if secret else None, retry_empty=True
    )
    with make_server(("127.0.0.1", port), token, web_root, db_path, model,
                     quiz_model=quiz_model, speech=speech) as server:
        print(f"Уруй Mini App · http://127.0.0.1:{port} · {model_name if model else 'GigaChat не настроен'}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

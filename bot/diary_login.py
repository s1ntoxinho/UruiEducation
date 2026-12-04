import argparse
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .diary import SGO_HOST
from .onboarding import bot_handle, start_link


SGO_LOGIN_URL = f"https://{SGO_HOST}/"
PAGE_PATH = "/connect-diary"
REDIRECT_PATH = PAGE_PATH + "/open"


def diary_login_url():
    url = os.environ.get("URUI_DIARY_LOGIN_URL", "").strip()
    if url:
        try:
            parsed = urlsplit(url)
            if (parsed.scheme == "https" and parsed.hostname and parsed.username is None
                    and not parsed.query and not parsed.fragment and not any(c.isspace() for c in url)):
                return url
        except ValueError:
            pass
        logging.warning("Неверный HTTPS-адрес страницы дневника. Использую официальный адрес СГО.")
    return SGO_LOGIN_URL


def render_page(bot_username=""):
    handle = bot_handle(bot_username)
    if bot_username.strip() and not handle:
        raise ValueError("Укажи имя Telegram-бота без ссылки.")
    back = f'<a class="back" href="{start_link(handle, "diary_return")}">Вернуться в Уруй</a>' if handle else ""
    return f"""<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Вход в школьный дневник · Уруй</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: #edf5ff; color: #122b42; font: 1rem/1.55 system-ui, sans-serif; }}
    main {{ min-height: 100vh; display: grid; place-items: center; padding: 24px; }}
    article {{ width: 100%; max-width: 500px; padding: clamp(22px, 6vw, 42px);
              border: 1px solid #caddec; border-radius: 24px; background: #fff;
              box-shadow: 0 16px 48px #17365414; }}
    .brand {{ margin: 0 0 10px; color: #235988; font-weight: 700; }}
    h1 {{ margin: 0; font-size: clamp(1.65rem, 6vw, 2.15rem); line-height: 1.15; letter-spacing: -.02em; }}
    p {{ margin: 14px 0 0; }}
    .actions {{ margin: 24px 0 0; display: grid; gap: 12px; }}
    .primary, .back {{ padding: 12px 16px; border-radius: 12px; text-align: center; font-weight: 650; }}
    .primary {{ background: #124f77; color: white; text-decoration: none; }}
    .primary:hover {{ background: #0b3e60; }}
    .back {{ color: #124f77; border: 1px solid #b9d0e2; }}
    a:focus-visible {{ outline: 3px solid #136da0; outline-offset: 3px; }}
    .note {{ color: #425a70; font-size: .9rem; }}
  </style>
</head>
<body>
  <main>
    <article aria-labelledby="title">
      <p class="brand">Уруй</p>
      <h1 id="title">Вход в школьный дневник</h1>
      <p>На официальном сайте «Сетевого города» Якутии выберите вход через Госуслуги, затем «Вход для родителей».</p>
      <div class="actions">
        <a class="primary" href="{REDIRECT_PATH}">Открыть «Сетевой город»</a>
        {back}
      </div>
      <p class="note">После входа вернитесь к Урую, чтобы пригласить ребёнка. Доступ Уруя к данным дневника настраивается отдельно.</p>
    </article>
  </main>
</body>
</html>
""".encode("utf-8")


class LoginPageHandler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        return

    def respond(self, head=False):
        path = self.path.split("?", 1)[0]
        if path == REDIRECT_PATH:
            self.send_response(303)
            self.send_header("Location", SGO_LOGIN_URL)
            body = b""
        elif path == PAGE_PATH:
            self.send_response(200)
            body = self.server.page
        else:
            self.send_error(404)
            return

        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        self.end_headers()
        if not head and body:
            self.wfile.write(body)

    def do_GET(self):
        self.respond()

    def do_HEAD(self):
        self.respond(head=True)


def main():
    parser = argparse.ArgumentParser(description="Страница перехода в школьный дневник Уруя")
    parser.add_argument("--port", type=int, default=8766, help="Локальный HTTP-порт")
    args = parser.parse_args()
    try:
        page = render_page(os.environ.get("URUI_TELEGRAM_BOT_USERNAME", ""))
    except ValueError as error:
        parser.error(str(error))

    with ThreadingHTTPServer(("127.0.0.1", args.port), LoginPageHandler) as server:
        server.page = page
        print(f"Откройте http://127.0.0.1:{server.server_port}{PAGE_PATH}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

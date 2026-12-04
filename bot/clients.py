import json
import os
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


MAX_VOICE_BYTES = 8 * 1024 * 1024
CONTEST_API_BASE = "https://contest.ctai.dev/v1"
CONTEST_GIGACHAT_MODEL = "ai-sage/GigaChat3-10B-A1.8B"
CONTEST_LESSON_MODEL = "GigaChat/GigaChat-4-708B-A41"
CONTEST_CHAT_MODEL = "GigaChat/GigaChat-4-37B-A3"


def configured_gigachat_model():
    return os.environ.get("GIGACHAT_MODEL", "").strip() or CONTEST_GIGACHAT_MODEL


def configured_lesson_model():
    return os.environ.get("GIGACHAT_LESSON_MODEL", "").strip() or CONTEST_LESSON_MODEL


def configured_chat_model():
    return os.environ.get("GIGACHAT_CHAT_MODEL", "").strip() or CONTEST_CHAT_MODEL


def configured_chat_client(key):
    primary = configured_chat_model()
    reserve = CONTEST_GIGACHAT_MODEL if primary != CONTEST_GIGACHAT_MODEL else CONTEST_CHAT_MODEL
    return GigaChat(key, primary, fallback_model=reserve)


class ApiError(Exception):
    def __init__(self, service, status=None, retry_after=0, *, reason=None):
        self.service = service
        self.status = status
        self.retry_after = retry_after
        self.reason = reason
        super().__init__(f"{service}: HTTP {status}" if status else f"{service}: недоступен")


def request(url, service, *, payload=None, data=None, headers=None, timeout=30, binary=False):
    headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"

    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=timeout) as response:
            if binary:
                content = response.read(MAX_VOICE_BYTES + 1)
                if len(content) > MAX_VOICE_BYTES:
                    raise ApiError(service, 413)
                return content
            return json.load(response)
    except HTTPError as error:
        with error:
            body = error.read(8192)
        try:
            delay = error.headers.get("Retry-After") or json.loads(body)["parameters"]["retry_after"]
            retry_after = int(delay)
        except (ValueError, KeyError, TypeError):
            retry_after = 0
        raise ApiError(service, error.code, retry_after) from None
    except (OSError, ValueError) as error:
        cause = error.reason if isinstance(error, URLError) else error
        reason = "timeout" if isinstance(cause, TimeoutError) else "invalid_json" if isinstance(error, ValueError) else "connection"
        raise ApiError(service, reason=reason) from None


class Telegram:
    def __init__(self, token):
        self.token = token

    def call(self, method, payload):
        result = request(f"https://api.telegram.org/bot{self.token}/{method}", "Telegram", payload=payload)
        return self._result(result)

    @staticmethod
    def _result(result):
        if not isinstance(result, dict) or result.get("ok") is not True:
            status = result.get("error_code") if isinstance(result, dict) else None
            raise ApiError("Telegram", status)
        return result["result"]

    def updates(self, offset, timeout=20):
        return self.call("getUpdates", {
            "offset": offset,
            "timeout": timeout,
            "allowed_updates": ["message", "callback_query"],
        })

    def send(self, chat_id, text, *, reply_markup=None):
        payload = {"chat_id": chat_id, "text": text}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        self.call("sendMessage", payload)

    def username(self):
        return self.call("getMe", {})["username"]

    def send_video(self, chat_id, video_path, caption):
        boundary = secrets.token_hex(16)
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat_id}\r\n',
            f'--{boundary}\r\nContent-Disposition: form-data; name="caption"\r\n\r\n{caption}\r\n',
            f'--{boundary}\r\nContent-Disposition: form-data; name="supports_streaming"\r\n\r\ntrue\r\n',
            f'--{boundary}\r\nContent-Disposition: form-data; name="video"; filename="family-guide.mp4"\r\n'
            'Content-Type: video/mp4\r\n\r\n',
        ]
        data = "".join(parts).encode("utf-8") + video_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("ascii")
        result = request(f"https://api.telegram.org/bot{self.token}/sendVideo", "Telegram", data=data,
                         headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, timeout=45)
        return self._result(result)

    def answer_callback(self, callback_id):
        self.call("answerCallbackQuery", {"callback_query_id": callback_id})

    def edit_message(self, chat_id, message_id, text, reply_markup):
        self.call("editMessageText", {
            "chat_id": chat_id, "message_id": message_id, "text": text, "reply_markup": reply_markup,
        })

    def voice(self, file_id):
        file_path = self.call("getFile", {"file_id": file_id})["file_path"]
        encoded_path = quote(file_path, safe="/")
        return request(
            f"https://api.telegram.org/file/bot{self.token}/{encoded_path}",
            "Telegram", binary=True,
        )


class GigaChat:
    def __init__(self, team_key, model, base_url=CONTEST_API_BASE, *, fallback_model=None):
        self.headers = {"Authorization": f"Bearer {team_key}"}
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.fallback_model = fallback_model

    def complete(self, prompt, context):
        messages = [{"role": "user", "content": json.dumps(context, ensure_ascii=False)}]
        return self.complete_messages(prompt, messages)

    def complete_messages(self, prompt, messages, *, max_tokens=1500, temperature=0, validate=None):
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": prompt}, *messages],
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if self.model == CONTEST_GIGACHAT_MODEL or self.fallback_model:
            payload["response_format"] = {"type": "json_object"}
        endpoint = f"{self.base_url}/chat/completions"
        if self.fallback_model:
            try:
                response = request(endpoint, "GigaChat", headers=self.headers, payload=payload, timeout=10)
                return self._completion_object(response, validate)
            except ApiError as error:
                if error.status not in (None, 404, 408, 500, 502, 503, 504) or error.retry_after:
                    raise
            reserve = {**payload, "model": self.fallback_model}
            response = request(endpoint, "GigaChat", headers=self.headers, payload=reserve, timeout=18)
            return self._completion_object(response, validate)

        deadline = time.monotonic() + 40
        try:
            response = request(endpoint, "GigaChat", headers=self.headers, payload=payload, timeout=40)
        except ApiError as error:
            remaining = deadline - time.monotonic()
            if error.status not in (None, 502, 503, 504) or error.retry_after or remaining < 5:
                raise
            response = request(endpoint, "GigaChat", headers=self.headers, payload=payload, timeout=remaining)
        return self._completion_object(response, validate)

    @staticmethod
    def _completion_object(response, validate):
        try:
            content = response["choices"][0]["message"]["content"].strip()
            if content.startswith("```") and content.endswith("```"):
                content = content.partition("\n")[2][:-3].strip()
            value, end = json.JSONDecoder().raw_decode(content)
            # The contest model occasionally appends a closing delimiter after a complete object.
            if not isinstance(value, dict) or content[end:].strip() not in ("", "]", "}"):
                raise ValueError("Unexpected model response")
            if validate is not None and not validate(value):
                raise ValueError("Model response lacks the expected fields")
            return value
        except (AttributeError, IndexError, KeyError, TypeError, ValueError):
            raise ApiError("GigaChat", reason="invalid_reply") from None

    def transcribe(self, audio):
        boundary = secrets.token_hex(16)
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="model"\r\n\r\n'
            'GigaChat/GigaASR\r\n',
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="voice.ogg"\r\n'
            'Content-Type: audio/ogg\r\n\r\n',
        ]
        data = "".join(parts).encode("ascii") + audio + f"\r\n--{boundary}--\r\n".encode("ascii")
        response = request(f"{self.base_url}/audio/transcriptions", "GigaASR", data=data, headers={
            **self.headers,
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }, timeout=40)
        if not isinstance(response, dict) or not isinstance(response.get("text"), str):
            raise ApiError("GigaASR")
        return response["text"].strip()

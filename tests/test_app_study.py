import json
import os
import tempfile
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from assistant_server import StudyChatHandler
from bot.__main__ import Bot
from bot.calendar_link import SCHEMA as CALENDAR_SCHEMA, issue
from bot.clients import ApiError
from bot.store import Store


def model_questions():
    return {"questions": [
        {"topicIndex": index, "prompt": f"Вопрос {index}", "choices": ["А", "Б", "В", "Г"],
         "correct": index, "hint": "Вспомни правило", "explanation": "Применяем правило",
         "retry": {"prompt": f"Похожий вопрос {index}", "choices": ["Д", "Е", "Ж", "З"], "correct": 2},
         "retryHint": "Применяй правило по шагам", "retryExplanation": "Проверь результат"}
        for index in range(3)
    ]}


class AppStudyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "family.sqlite"
        env = patch.dict(os.environ, {"URUI_DB": str(self.path), "SGO_API_TOKEN": ""})
        env.start()
        self.addCleanup(env.stop)
        self.store = Store(self.path)
        self.addCleanup(self.store.db.close)
        self.store.db.executescript(CALENDAR_SCHEMA)
        self.model = Mock()
        self.speech = Mock()
        server = ThreadingHTTPServer(("127.0.0.1", 0), StudyChatHandler)
        server.model, server.speech = self.model, self.speech
        server.quiz_model = Mock()
        self.quiz_model = server.quiz_model
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]

    def post(self, path, data=b"{}", content_type="application/json", token=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=3)
        headers = {"Content-Type": content_type}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            connection.request("POST", path, data, headers)
            response = connection.getresponse()
            return response.status, json.load(response)
        finally:
            connection.close()

    def test_generated_quiz_uses_linked_grade_and_demo_history(self):
        with self.store.db:
            self.store.create_parent(1, "Родитель")
            self.store.link_child(2, "Школьник", self.store.invite(1), 6)
            token = issue(self.store.db, 2, 2)
        self.quiz_model.complete_messages.return_value = model_questions()
        status, quiz = self.post("/api/quiz", token=token)
        self.assertEqual(status, 200)
        self.assertEqual((quiz["grade"], quiz["source"], quiz["scope"]), (6, "gigachat", "demo"))
        context = json.loads(self.quiz_model.complete_messages.call_args.args[1][0]["content"])
        self.model.complete_messages.assert_not_called()
        self.assertEqual(context["grade"], 6)
        self.assertEqual(quiz["questions"][0]["topic"], context["coveredTopics"][0]["topic"])
        self.assertEqual(len(quiz["questions"][0]["choices"]), 4)
        invalid = model_questions()
        invalid["questions"][0]["choices"] = ["А", "Б", "а", "Г"]
        self.quiz_model.complete_messages.return_value = invalid
        self.assertEqual(self.post("/api/quiz", token=token)[0], 502)
        self.assertEqual(self.post("/api/quiz", token="a" * 32)[0], 403)

    def test_name_round_trip_in_demo_context_without_forwarding_it_to_model(self):
        def ask(messages):
            body = json.dumps({"messages": [{"role": role, "text": text} for role, text in messages]})
            return self.post("/api/study-chat", body.encode())

        name = ("user", "Меня зовут Вася")
        status, intro = ask([name])
        self.assertEqual((status, intro["source"]), (200, "identity"))
        history = [name, ("assistant", intro["answer"])]
        status, response = ask([*history, ("user", "Как меня зовут?")])
        self.assertEqual((status, response["answer"]), (200, "Тебя зовут Вася."))
        self.model.complete_messages.assert_not_called()
        self.model.complete_messages.return_value = {"answer": "Знаменатель показывает число долей."}
        self.assertEqual(ask([*history, ("user", "Что такое знаменатель?")])[0], 200)
        self.assertEqual(self.model.complete_messages.call_args.args[1],
                         [{"role": "user", "content": "Что такое знаменатель?"}])

    def test_voice_bridge_forwards_audio_only_in_supported_formats(self):
        self.speech.transcribe.return_value = "Объясни дроби"
        self.assertEqual(self.post("/api/voice", b"recording", "audio/webm"), (200, {"text": "Объясни дроби"}))
        self.speech.transcribe.assert_called_once_with(b"recording", "audio/webm")
        self.assertEqual(self.post("/api/voice", b"text", "text/plain")[0], 415)
        self.speech.transcribe.side_effect = ApiError("FFmpeg", 503)
        self.assertEqual(self.post("/api/voice", b"recording", "audio/webm"),
                         (503, {"error": "audio_converter_unavailable"}))


class TelegramVoiceTests(unittest.TestCase):
    def test_voice_transcript_passes_to_the_same_chat_dispatch(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        with store.db:
            store.create_parent(10, "Родитель")
            store.link_child(20, "Школьник", store.invite(10), 5)
        telegram = Mock()
        telegram.voice.return_value = b"telegram-recording"
        transcribe = Mock(return_value="Объясни дроби")
        bot = Bot(telegram, Mock(), store, transcriber=transcribe)
        with patch("bot.__main__.dispatch") as dispatch:
            bot.process_update({"update_id": 1, "message": {
                "chat": {"type": "private", "id": 20}, "from": {"id": 20},
                "voice": {"file_id": "telegram-id", "duration": 6, "mime_type": "audio/ogg"},
            }})
        telegram.voice.assert_called_once_with("telegram-id")
        transcribe.assert_called_once_with(b"telegram-recording", "audio/ogg")
        self.assertEqual(dispatch.call_args.args[2], "Объясни дроби")

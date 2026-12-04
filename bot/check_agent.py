"""Replay a complete Telegram request locally against the real contest model."""
import argparse
import getpass
from pathlib import Path
import os

from .__main__ import Bot
from .clients import GigaChat, configured_chat_model, configured_gigachat_model, configured_lesson_model
from .store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice-file", type=Path, help="Синтетическое OGG с вопросом «Что купить в магазине?»")
    parser.add_argument("--lesson", action="store_true", help="Пройти учебную проверку через конкурсную модель")
    args = parser.parse_args()
    key = os.getenv("TEAM_KEY") or os.getenv("GIGACHAT_API_KEY") or getpass.getpass("Ключ команды: ")
    model = GigaChat(key.strip(), configured_gigachat_model())
    print(f"Проверяемая модель — {model.model}.")
    store = Store(":memory:")
    bot = Bot(None, model, store, lesson_model=GigaChat(key.strip(), configured_lesson_model()),
              chat_model=GigaChat(key.strip(), configured_chat_model()))
    with store.db:
        store.create_parent(100, "Демо")
        store.link_child(101, "Ученик", store.invite(100), 5)
    for index, (user, query) in enumerate(((100, "Добавь гречку в наш список покупок"), (101, "Что нам купить в магазине?")), 1):
        bot.process_update({"update_id":index, "message":{"chat":{"type":"private","id":user},
                            "from":{"id":user}, "text":query}})
        row = store.db.execute("SELECT text FROM outbox WHERE chat_id=? ORDER BY id DESC LIMIT 1",(user,)).fetchone()
        print(f"Шаг {index}: {row[0] if row else 'нет ответа'}")
        if not row or "греч" not in row[0].lower():
            raise SystemExit("Рабочий сценарий не подтверждён.")
    assert store.db.execute("SELECT count(*) FROM groceries").fetchone()[0] == 1
    print("OK: GigaChat → инструмент → SQLite → ответ второй роли.")
    def message(index, body):
        bot.process_update({"update_id":index,"message":{"chat":{"type":"private","id":101},"from":{"id":101}, **body}})
    if args.voice_file:
        content = args.voice_file.read_bytes()
        if not content.startswith(b"OggS") or len(content) > 500000:
            raise SystemExit("Ожидалась короткая запись OGG.")
        class VoiceFixture:
            def voice(self, file_id):
                return content
        bot.telegram = VoiceFixture()
        before = store.db.execute("SELECT max(id) FROM outbox").fetchone()[0]
        message(3,{"voice":{"file_id":"synthetic","duration":4}})
        reply = store.db.execute("SELECT text FROM outbox WHERE chat_id=101 AND id>? ORDER BY id DESC LIMIT 1",(before,)).fetchone()
        if not reply or "греч" not in reply[0].lower():
            raise SystemExit("Голосовой маршрут не подтверждён: " + (reply[0] if reply else "нет ответа"))
        print("OK: синтетический OGG → GigaASR → GigaChat → семейный список.")
    if args.lesson:
        message(4,{"text":"/homework Сложение натуральных чисел"})
        for i in range(3):
            lesson = store.lesson(101)
            if not lesson:
                raise SystemExit("Модель не подготовила урок.")
            message(5+i,{"text":lesson["questions"][i]["expected"]})
        if store.lesson(101) or not store.reports(100):
            raise SystemExit("Отчёт ещё не сформирован.")
        print("OK: учебное объяснение → три ответа → сохранённый отчёт родителю.")
    store.db.close()


if __name__ == "__main__":
    main()


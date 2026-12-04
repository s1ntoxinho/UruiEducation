import argparse
import getpass
import json
import logging
import os
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path

from .clients import (
    ApiError, GigaChat, MAX_VOICE_BYTES, Telegram, configured_chat_client, configured_chat_model, configured_gigachat_model,
    configured_lesson_model,
)
from .dialogue import ChatMemory
from .speech import MAX_VOICE_SECONDS, SpeechRecognition
from .diary import DemoDiary, DiaryError, SCHOOL_TZ, configured_diary, monday
from .diary_commands import DIARY_COMMANDS, diary_intent, diary_messages, diary_text
from .diary_login import diary_login_url
from .curriculum import subject_catalog
from .family import FAMILY_COMMANDS, GIFT_ACTION, GIFT_DRAFT_ACTION, FamilyWorkflow, completion_subject, positive_id
from .onboarding import (
    GRADE_TEXT, GUIDE_KEYS, GUIDE_TEXT, GUIDE_VIDEO, INVITE_CODE, READY_KEYS, RETURN_KEYS, WELCOME, WELCOME_KEYS,
    bot_handle, keyboard, share_link, start_link,
)
from .reward_card import REWARD_ACTION
from .school import SchoolWorkflow
from .store import Store
from .tutor import Tutor
from .planner import EVENT_DECISION, Planner, TOOLS
from .intent import dispatch, handle_memory


CHILD_HELP = (
    "Напиши или скажи «Объясни дроби». Я объясню тему и задам три вопроса. "
    "В личном чате можно отправить голосовое до двух минут. Когда закончишь проверку, родитель получит отчёт.\n\n"
    "/homework тема — начать разбор (3 вопроса)\n"
    "/homework тема | 4 — выбрать от 2 до 5 вопросов\n"
    "/retry_check — повторить проверку сохранённых ответов\n"
    "/hint — подсказка в тренировке\n"
    "/guide — видеогайд\n"
    "/cancel — отменить текущую проверку\n\n"
    "/diary — дневник\n/assignments — домашние задания\n/grades — оценки\n/schedule — расписание\n\n"
    "/subjects — предметы класса\n/subjects diary — предметы из расписания\n"
    "/day — план дня\n/tests — проверки по расписанию\n/tasks — поручения\n/progress — цель и приз\n"
    "/gifts — выбрать подарок из списка родителя\n"
    "/calendar — каникулы и праздники\n/akt — актировка по классу"
)
PARENT_HELP = (
    "Можно написать вопрос или отправить голосовое до двух минут.\n\n"
    "/guide — видеогайд\n"
    "/invite — получить новый код для школьника\n"
    "/reports — последние результаты\n/reports notifications — журнал уведомлений\n"
    "/comment_task номер текст — ответить ребёнку на выполнение поручения\n"
    "/child_alarm 07:00 — поставить ребёнку будильник\n"
    "/gifts — предложить ребёнку варианты подарков\n"
    "/reports номер — открыть полный отчёт\n\n"
    "/family — план дня, проверки, поручения и поощрения\n/calendar — школьный календарь\n"
    "/connect_diary — открыть вход в «Сетевой город»\n"
    "/subjects 7 — предметы класса\n/subjects diary — предметы из расписания\n"
    "/diary — дневник\n/assignments — домашние задания\n/grades — оценки\n/schedule — расписание"
)


def report_time(timestamp):
    return datetime.fromtimestamp(timestamp, SCHOOL_TZ).strftime("%d.%m.%Y %H:%M (UTC%z)")


def learning_metrics(entries):
    points = sum(max(25, 100 - 25 * (entry["hints"] + entry["follow_ups"]))
                 for entry in entries if entry["correct"])
    return {
        "independence": (points * 2 + len(entries)) // (2 * len(entries)),
        "hints": sum(entry["hints"] for entry in entries),
        "follow_ups": sum(entry["follow_ups"] for entry in entries),
    }


def control_answers(lesson):
    if "entries" in lesson:
        return [entry["answer"] for entry in lesson["entries"]]
    return lesson["answers"]


def metrics_text(metrics):
    return (f"Самостоятельность в тренировке: {metrics['independence']}%. "
            f"Подсказок: {metrics['hints']}. Повторных заданий: {metrics['follow_ups']}.")


def report_text(report, child_name, report_id, created_at):
    lines = [
        f"Отчёт №{report_id} · {child_name}",
        f"{report['topic']} · {report['score']}/{len(report['entries'])}",
        report_time(created_at),
    ]
    if report.get("subject"):
        lines.append(f"{report['subject']} · {report['grade']} класс")
    if report.get("first_score") is not None:
        lines.append(f"С первой попытки: {report['first_score']}/{len(report['entries'])}.")
    if metrics := report.get("metrics"):
        lines.append(metrics_text(metrics))
    for index, entry in enumerate(report["entries"], start=1):
        mark = "Первый ответ с ошибкой" if entry.get("follow_ups") else "Верно" if entry["correct"] else "Ошибка"
        lines.append(
            f"{index}. {entry['question']}\n"
            f"Ответ: {entry['answer']}\n"
            f"{mark}. {entry['feedback']}"
        )
        if entry.get("follow_ups"):
            outcome = "Исправлено" if entry["correct"] else "Стоит повторить"
            lines.append(f"Повтор: {entry['repeat_question']}\nОтвет: {entry['repeat_answer']}\n"
                         f"{outcome}. {entry['repeat_feedback']}")
    lines.append(f"Что повторить: {report['recommendation']}")
    return "\n\n".join(lines)


def failure_message(error):
    if error.status == 413:
        return "Голосовое слишком большое. Запиши короче или отправь текст."
    if error.status == 429:
        return f"{error.service} временно ограничивает запросы. Попробуй ещё раз позже."
    if error.service == "GigaChat":
        return "Не удалось получить ответ от GigaChat. Повтори сообщение чуть позже."
    if error.service == "Геокодер":
        return "Сервис поиска города недоступен. Город профиля сохранён прежним."
    if error.service == "Telegram":
        return "Telegram не подтвердил доставку. Повтори запрос чуть позже."
    return "Не удалось распознать голос. Попробуй ещё раз или отправь текст."


class Bot:
    def __init__(self, telegram, model, store, diary=None, username=None, transcriber=None, *, lesson_model=None, chat_model=None):
        self.telegram = telegram
        self.username = bot_handle(username)
        self.model = model
        self.transcriber = transcriber
        self.tutor = Tutor(lesson_model or model)
        self.chat_model = chat_model or lesson_model or model
        self.store = store
        self.diary = diary if diary is not None else DemoDiary()
        if self.diary.live:
            self.store.prepare_diary_binding()
        self.family = FamilyWorkflow(store, self.diary, self.authorize_diary, self.deliver_diary, self.start_family_check)
        self.school = SchoolWorkflow(store)
        self.planner = Planner(self)

    def process_update(self, update):
        update_id = update["update_id"]
        if update_id < self.store.offset():
            return
        edit = None
        with self.store.db:
            if callback := update.get("callback_query"):
                edit = self.handle_callback(callback)
            elif message := update.get("message"):
                chat = message.get("chat", {})
                sender = message.get("from", {})
                if chat.get("type") == "private" and sender.get("id") == chat.get("id") and not sender.get("is_bot"):
                    try:
                        self.handle_message(chat["id"], (sender.get("first_name") or "Школьник")[:64], message)
                    except ApiError as error:
                        logging.warning("Не удалось обработать сообщение (%s)", error)
                        self.store.enqueue(chat["id"], failure_message(error))
            self.store.advance(update_id)
        if edit:
            chat_id, message_id, text, markup = edit
            try:
                self.telegram.edit_message(chat_id, message_id, text, markup)
            except ApiError as error:
                logging.warning("Не удалось обновить сообщение с кнопками (%s)", error)
                with self.store.db:
                    self.store.enqueue(chat_id, text, reply_markup=markup)

    def handle_callback(self, callback):
        try:
            self.telegram.answer_callback(callback["id"])
        except ApiError as error:
            logging.warning("Не удалось подтвердить нажатие кнопки (%s)", error)
        action = callback.get("data", "")
        message = callback.get("message", {})
        chat = message.get("chat", {})
        sender = callback["from"]
        chat_id = chat.get("id")
        if chat.get("type") != "private" or chat_id != sender["id"] or sender.get("is_bot"):
            return None
        profile = self.store.profile(chat_id)
        if action.startswith("onboard:"):
            self.onboarding_callback(action.removeprefix("onboard:"), chat_id, (sender.get("first_name") or "Ученик")[:64], profile)
            return None
        if event_match := EVENT_DECISION.fullmatch(action):
            if profile is None:
                return None
            decision, request_id = event_match.groups()
            try:
                result = self.planner.approve(profile, request_id + (" нет" if decision == "decline" else ""))
            except ValueError as error:
                self.store.enqueue(chat_id, str(error))
                return None
            previous = message.get("text", "")
            return chat_id, message["message_id"], f"{previous}\n\n{result}".strip(), {"inline_keyboard": []}
        if draft_match := GIFT_DRAFT_ACTION.fullmatch(action):
            if profile is None:
                return None
            operation, target, revision = draft_match.groups()
            try:
                child_id = positive_id(target, "/gifts")
                card = self.family.gift_draft_action(profile, operation, child_id, int(revision))
            except ValueError as error:
                self.store.enqueue(chat_id, str(error))
                return None
            return (chat_id, message["message_id"], *card) if card else None
        if gift_match := GIFT_ACTION.fullmatch(action):
            if profile is None:
                return None
            try:
                offer_id = positive_id(gift_match[1], "/gifts")
                result = self.family.apply_gift(profile, offer_id, int(gift_match[2]))
            except ValueError as error:
                self.store.enqueue(chat_id, str(error))
                return None
            return chat_id, message["message_id"], result, {"inline_keyboard": []}
        match = REWARD_ACTION.fullmatch(action)
        if not match or profile is None:
            return None
        action, goal_id, index = match.groups()
        try:
            if int(goal_id) > 2**63 - 1:
                raise ValueError("Эта шкала недоступна. Открой /progress.")
            card = self.family.reward_action(profile, action, int(goal_id), int(index))
        except ValueError as error:
            self.store.enqueue(chat_id, str(error))
        except ApiError as error:
            logging.warning("Не удалось выполнить действие в карточке цели (%s)", error)
            self.store.enqueue(chat_id, failure_message(error))
        else:
            if card and card != (message.get("text"), message.get("reply_markup")):
                return chat_id, message["message_id"], *card
        return None

    def handle_message(self, chat_id, first_name, message):
        profile = self.store.profile(chat_id)
        text = message.get("text", "").strip()
        voice = message.get("voice")
        if voice and not text:
            if profile is None:
                self.store.enqueue(chat_id, WELCOME, reply_markup=WELCOME_KEYS)
                return
            if voice.get("duration", 0) > MAX_VOICE_SECONDS or voice.get("file_size", 0) > MAX_VOICE_BYTES:
                self.store.enqueue(chat_id, "Запиши голосовое до двух минут или отправь текст.")
                return
            audio = self.telegram.voice(voice["file_id"])
            if self.transcriber is None:
                text = self.model.transcribe(audio)
            else:
                text = self.transcriber(audio, voice.get("mime_type") or "audio/ogg")
            if not text:
                self.store.enqueue(chat_id, "Речь не удалось разобрать. Попробуй ещё раз или отправь текст.")
                return
        if not text:
            self.store.enqueue(chat_id, "Отправь текст или голосовое сообщение.")
            return

        # Only explicitly typed Telegram commands can create or link accounts.
        if not voice and text.startswith("/"):
            token, *parts = text.split(maxsplit=1)
            command = token.partition("@")[0].lower()
            stop_gift_entry = profile and profile["role"] == "parent" and self.store.family.stop_gift_entry(chat_id)
            if stop_gift_entry and command == "/cancel":
                self.store.enqueue(chat_id, "Ввод отменён. Откройте /gifts, чтобы продолжить список.")
                return
            if profile and self.planner.discard_move(chat_id) and command == "/cancel":
                self.store.enqueue(chat_id, "Перенос отменён. Событие осталось в календаре.")
                return
            self.command(chat_id, first_name, profile, command, parts[0] if parts else "")
        elif profile is None:
            if not voice and INVITE_CODE.fullmatch(text):
                self.begin_child(chat_id, profile, text)
            elif not voice and (code := self.store.pending_child_invite(chat_id)):
                if grade := GRADE_TEXT.fullmatch(text):
                    self.register_child(chat_id, first_name, f"{code} {grade[1]}")
                else:
                    self.store.enqueue(chat_id, "Введи класс числом от 1 до 11. Например, 5.")
            else:
                self.store.enqueue(chat_id, WELCOME, reply_markup=WELCOME_KEYS)
        elif handle_memory(self, profile, text):
            return
        elif self.family.receive_gift_entry(profile, text):
            return
        elif self.planner.continue_move(profile, text):
            return
        elif profile["role"] == "child" and (task := completion_subject(text)):
            self.command(chat_id, first_name, profile, "/done", task)
        elif text.casefold().rstrip(".?!") == "разгрузи день":
            self.family.handle(profile, "/day", "")
        elif re.fullmatch(r"(?i)(задачи на сегодня|покажи задачи|какие( у меня)? поручения)[.!?]?", text):
            self.family.handle(profile, "/tasks", "")
        elif profile["role"] == "child" and self.store.lesson(chat_id):
            self.study(profile, text)
        elif (view := diary_intent(text)) in ("homework","grades"):
            self.show_diary(chat_id, view, text)
        else:
            dispatch(self, profile, text)

    def command(self, chat_id, first_name, profile, command, argument):
        if command == "/guide":
            self.send_guide(chat_id)
            return
        if command == "/start" and argument.startswith("join_"):
            self.begin_child(chat_id, profile, argument.removeprefix("join_"))
            return
        if command == "/start" and argument == "diary_return" and profile is not None and profile["role"] == "parent":
            self.continue_parent(chat_id)
            return
        if command in ("/start", "/help"):
            help_text = WELCOME if profile is None else PARENT_HELP if profile["role"] == "parent" else CHILD_HELP
            if profile:
                help_text += "\nПамять чата: «Запомни: показывай на примерах», «Что ты запомнил?», «Очисти память»."
                help_text += "\n/today · /weather · /city · /events · /shopping · /purchase_confirm · /alarm · /morning 07:00\n/event · /move · /remove_event · /approve · /deadline · /repeat · /series · /link_calendar"
                self.store.db.execute("DELETE FROM planner_clarification WHERE sender=?", (chat_id,))
            self.store.enqueue(chat_id, help_text, reply_markup=WELCOME_KEYS if profile is None else GUIDE_KEYS)
            if profile is not None and profile["role"] == "child" and (lesson := self.store.lesson(chat_id)):
                self.ask_question(chat_id, lesson)
            return
        if command == "/parent" and profile is None:
            self.store.create_parent(chat_id, first_name)
            self.open_diary_login(chat_id)
            return
        if command == "/child" and profile is None:
            if INVITE_CODE.fullmatch(argument):
                self.begin_child(chat_id, profile, argument)
            else:
                self.register_child(chat_id, first_name, argument)
            return
        if profile is None:
            self.store.enqueue(chat_id, WELCOME, reply_markup=WELCOME_KEYS)
            return
        if command[1:] in TOOLS or command in ("/approve","/deadline","/link_calendar","/purchase_confirm"):
            self.planner.run(profile,command[1:],argument)
            return
        if command == "/schedule" and (not argument or any(word in {"сегодня", "завтра", "неделя", "семья", "школа"} for word in argument.lower().split())):
            self.planner.run(profile, "events", argument or "неделя")
            return
        if command == "/connect_diary":
            if profile["role"] == "parent":
                self.open_diary_login(chat_id)
            else:
                self.store.enqueue(chat_id, "Попроси родителя открыть /connect_diary в своём чате с Уруем.")
            return
        if command in ("/calendar", "/breaks"):
            self.school.show_calendar(profile)
            return
        if command == "/akt" and profile["role"] == "child":
            self.school.show_act(profile, argument)
            return
        if command == "/subjects":
            self.show_subjects(profile, argument)
            return
        if command in DIARY_COMMANDS:
            self.show_diary(chat_id, DIARY_COMMANDS[command], argument)
            return
        if command in FAMILY_COMMANDS:
            if command == "/done" and profile["role"] == "child":
                self.planner.materialize(self.family.now().date())
            self.family.handle(profile, command, argument)
            return
        if profile["role"] == "parent":
            if command in ("/parent", "/invite"):
                self.send_invite(chat_id)
            elif command == "/reports":
                self.send_reports(chat_id, argument)
            else:
                self.store.enqueue(chat_id, PARENT_HELP)
            return

        if command == "/cancel":
            self.store.clear_lesson(chat_id)
            self.store.enqueue(chat_id, "Проверка отменена. Можешь написать новую тему.")
        elif command == "/hint":
            self.send_hint(profile)
        elif command == "/retry_check":
            lesson = self.store.lesson(chat_id)
            if lesson and len(control_answers(lesson)) == len(lesson["questions"]):
                self.complete_lesson(profile, lesson)
            else:
                self.store.enqueue(chat_id, "Сохранённой проверки пока нет. Сначала ответь на все контрольные вопросы.")
        elif command == "/homework":
            topic, separator, count = argument.partition("|")
            topic, count = topic.strip(), count.strip()
            if not topic:
                self.store.enqueue(chat_id, "Укажи тему, например /homework обыкновенные дроби.")
            elif separator and count not in {"2", "3", "4", "5"}:
                self.store.enqueue(chat_id, "Выбери от 2 до 5 вопросов. Например: /homework дроби | 4")
            else:
                self.study(profile, topic, explicit=True, count=int(count) if separator else 3)
        else:
            self.store.enqueue(chat_id, CHILD_HELP)

    def onboarding_callback(self, action, chat_id, first_name, profile):
        if action == "guide":
            self.send_guide(chat_id)
        elif action == "child" and profile is None:
            self.store.enqueue(chat_id, "Вставь код из приглашения родителя. Можно также открыть присланную ссылку.")
        elif action == "parent" and profile is None:
            self.command(chat_id, first_name, profile, "/parent", "")
        elif profile is not None and profile["role"] == "parent":
            if action in ("diary_return", "diary_demo"):
                self.continue_parent(chat_id, skipped=action == "diary_demo")
            elif action == "invite":
                self.send_invite(chat_id)

    def send_guide(self, chat_id):
        try:
            self.telegram.send_video(chat_id, GUIDE_VIDEO, "Уруй в Telegram · гид для семьи")
        except (ApiError, OSError) as error:
            logging.warning("Не удалось отправить видеогайд (%s)", error)
        self.store.enqueue(chat_id, GUIDE_TEXT)

    def continue_parent(self, chat_id, skipped=False):
        if skipped:
            text = "Пригласите ребёнка. К школьному дневнику можно вернуться командой /connect_diary."
        else:
            text = (
                "Теперь пригласите ребёнка из его аккаунта Telegram. "
                "Доступ Уруя к данным дневника проверяется отдельно через разрешённое подключение СГО."
            )
        self.store.enqueue(chat_id, text, reply_markup=READY_KEYS)

    def begin_child(self, chat_id, profile, code):
        if profile is not None:
            message = "Ты уже подключён к семье. Видеогайд можно открыть через /guide." if profile["role"] == "child" else (
                "Это приглашение предназначено для отдельного аккаунта ребёнка. Перешлите его ребёнку."
            )
        elif INVITE_CODE.fullmatch(code) and self.store.start_child_invite(chat_id, code.upper()):
            message = "Приглашение принято. Напиши свой класс числом от 1 до 11. Например, 5."
        else:
            message = "Приглашение недействительно. Попроси родителя отправить новое через /invite."
        self.store.enqueue(chat_id, message)

    def open_diary_login(self, chat_id):
        url = diary_login_url()
        text = ("Откройте «Сетевой город» Якутии, выберите «Вход через Госуслуги» и роль родителя. "
                "После входа вернитесь к Урую, чтобы пригласить ребёнка.")
        options = keyboard([{"text": "Открыть школьный дневник", "url": url}], *RETURN_KEYS["inline_keyboard"])
        try:
            self.telegram.send(chat_id, text, reply_markup=options)
        except ApiError as error:
            logging.warning("Не удалось доставить кнопку дневника (%s)", error)
            self.store.enqueue(chat_id, f"{text}\n\n{url}", reply_markup=RETURN_KEYS)

    def show_subjects(self, profile, argument):
        chat_id = profile["chat_id"]
        mode, _, value = argument.partition(" ")
        if mode.casefold() in {"diary", "дневник"}:
            value = value.strip()
            if value and not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                self.store.enqueue(chat_id, "Для другой недели укажи дату, например /subjects diary 2025-01-13.")
                return
            self.show_diary(chat_id, "subjects", value)
            return
        try:
            if not argument or mode.startswith("#"):
                child, argument = self.family.child(profile, argument)
                grade = child["grade"]
            else:
                grade = None
            if argument:
                if not re.fullmatch(r"[1-9]|10|11", argument):
                    raise ValueError("Укажи класс, например /subjects 7.")
                grade = int(argument)
            heading = f"Предметы и курсы · {grade}-й класс"
            catalog = subject_catalog(grade)
            self.store.enqueue(chat_id, heading + "\n\n" + catalog)
        except (ValueError, DiaryError) as error:
            self.store.enqueue(chat_id, str(error))

    def show_diary(self, chat_id, view, argument):
        try:
            self.authorize_diary(chat_id)
            heading, lines = diary_text(self.diary, view, argument)
        except DiaryError as error:
            self.store.enqueue(chat_id, str(error))
            return
        except (OverflowError, ValueError):
            self.store.enqueue(chat_id, "Укажи дату в формате ГГГГ-ММ-ДД, например /diary 2025-01-13.")
            return

        self.deliver_diary(chat_id, diary_messages(heading, lines))

    def authorize_diary(self, chat_id):
        if not self.diary.live:
            return
        binding = self.store.diary_binding(chat_id)
        if not binding:
            raise DiaryError("Дневник «Сетевого города» доступен только привязанной семье.")
        student_id = self.diary.student_id
        if not self.store.bind_diary_student(student_id):
            raise DiaryError("Этот токен относится к другому ученику. Проверь подключение дневника.")

    def deliver_diary(self, chat_id, messages):
        for message in messages:
            if self.diary.live:
                # Personal diary contents must not enter the persistent Telegram outbox.
                try:
                    self.telegram.send(chat_id, message)
                except ApiError as error:
                    logging.warning("Не удалось доставить дневник (%s)", error)
                    self.store.enqueue(chat_id, "Не удалось отправить весь дневник. Повтори запрос, когда Telegram будет доступен.")
                    return False
            else:
                self.store.enqueue(chat_id, message)
        return True

    def send_invite(self, chat_id):
        code = self.store.invite(chat_id)
        link = start_link(self.username, "join_" + code)
        lines = [f"Код семьи: {code}", "Код действует 24 часа и используется один раз.",
                 f"Из аккаунта ребёнка откройте бота и введите /child {code} 5, указав свой класс."]
        if link:
            lines.insert(0, "Перешлите ребёнку ссылку. После открытия он укажет свой класс.\n" + link)
        markup = keyboard([{"text": "Поделиться приглашением", "url": share_link(link)}], *GUIDE_KEYS["inline_keyboard"]) if link else GUIDE_KEYS
        self.store.enqueue(chat_id, "\n\n".join(lines), reply_markup=markup)

    def register_child(self, chat_id, first_name, argument):
        match = re.fullmatch(r"([0-9A-Fa-f]{12})\s+([1-9]|10|11)", argument)
        if not match:
            self.store.enqueue(chat_id, "Введи /child КОД КЛАСС. Класс — число от 1 до 11.")
            return
        code, grade = match.groups()
        parent_id = self.store.link_child(chat_id, first_name, code.upper(), int(grade))
        if parent_id is None:
            self.store.enqueue(chat_id, "Код недействителен. Попроси родителя получить новый через /invite.")
            return
        self.planner.seed_demo_week(chat_id, parent_id)
        self.store.enqueue(chat_id, "Аккаунт связан с родителем. Начни с «Объясни дроби» или открой задачи через /tasks.", reply_markup=GUIDE_KEYS)
        self.store.enqueue(parent_id, f"{first_name} теперь в семье. Откройте /family для плана и поручений, а /reports для отчётов.", reply_markup=GUIDE_KEYS)

    def study(self, profile, text, explicit=False, *, count=3):
        chat_id = profile["chat_id"]
        if len(text) > 260:
            self.store.enqueue(chat_id, "Сократи тему или ответ до 260 символов.")
            return
        current = self.store.lesson(chat_id)
        if current and not explicit:
            if re.fullmatch(r"(?i)(ещ[её] )?подсказк[ау][.!?]?", text):
                self.send_hint(profile)
            else:
                self.answer(profile, current, text)
            return
        if current:
            self.store.enqueue(chat_id, "Сначала закончи текущую проверку или отправь /cancel.")
            self.ask_question(chat_id, current)
            return

        memory = ChatMemory(self.store.db, chat_id)
        lesson = self.tutor.start(text, profile["grade"], explicit, count=count)
        if lesson is None:
            self.store.enqueue(chat_id, "Сейчас я помогу с учебной темой. Напиши, например, «Объясни дроби».")
            return
        self.store.save_lesson(chat_id, lesson)
        memory.record(text, lesson["explanation"])
        self.store.enqueue(chat_id, lesson["explanation"])
        self.ask_question(chat_id, lesson)

    def start_family_check(self, profile, topic, appointment_id, diagnostic, *, reward_goal_id=None, subject=None):
        chat_id = profile["chat_id"]
        if current := self.store.lesson(chat_id):
            self.store.enqueue(chat_id, "Сначала закончи текущую проверку или отправь /cancel.")
            self.ask_question(chat_id, current)
            return
        if diagnostic:
            lesson = self.tutor.school_check(topic, profile["grade"])
        else:
            lesson = self.tutor.start(topic, profile["grade"], explicit=True, subject=subject)
        if not lesson:
            self.store.enqueue(chat_id, "Не получилось подобрать упражнение. Уточни тему командой /homework.")
            return
        lesson.update(topic=topic, school_topic=topic, appointment_id=appointment_id)
        if reward_goal_id is not None:
            lesson["reward_goal_id"] = reward_goal_id
        self.store.save_lesson(chat_id, lesson)
        if diagnostic:
            self.store.enqueue(chat_id, f"Проверка по теме «{topic}». Три вопроса помогут понять, что уже получается и что повторить.")
        else:
            self.store.enqueue(chat_id, lesson["explanation"])
        self.ask_question(chat_id, lesson)

    def answer(self, profile, lesson, answer):
        if len(control_answers(lesson)) == len(lesson["questions"]):
            self.complete_lesson(profile, lesson)
            return
        if "entries" in lesson:
            self.answer_training(profile, lesson, answer)
            return

        chat_id = profile["chat_id"]
        lesson["answers"].append(answer)
        self.store.save_lesson(chat_id, lesson)
        if len(lesson["answers"]) < len(lesson["questions"]):
            self.ask_question(chat_id, lesson)
        else:
            self.complete_lesson(profile, lesson)

    def answer_training(self, profile, lesson, answer):
        chat_id = profile["chat_id"]
        entries = lesson["entries"]
        question = lesson["questions"][len(entries)]
        pending = lesson.get("practice")
        result = self.tutor.review(lesson["topic"], profile["grade"], pending["question"] if pending else question, answer)
        hints = lesson.pop("hints", [])
        if pending:
            entry = pending["entry"]
            entry.update(correct=result["correct"], follow_ups=1, hints=entry["hints"] + len(hints),
                         repeat_answer=answer, repeat_feedback=result["feedback"])
            lesson.pop("practice")
        else:
            entry = {**question, "answer": answer, "correct": result["correct"], "first_correct": result["correct"],
                     "feedback": result["feedback"], "follow_ups": 0, "hints": len(hints)}
            if not result["correct"]:
                retry = self.tutor.practice_question(result, question)
                entry["hints"] += 1
                entry["repeat_question"] = retry["question"]
                lesson["practice"] = {"question": retry, "entry": entry}
                self.store.save_lesson(chat_id, lesson)
                self.store.enqueue(chat_id, "Разберём ошибку. " + result["feedback"])
                self.ask_question(chat_id, lesson)
                return
        entries.append(entry)
        lesson["answers"] = control_answers(lesson)
        self.store.save_lesson(chat_id, lesson)
        self.store.enqueue(chat_id, result["feedback"])
        if len(entries) < len(lesson["questions"]):
            self.ask_question(chat_id, lesson)
        else:
            self.complete_lesson(profile, lesson)

    def send_hint(self, profile):
        chat_id = profile["chat_id"]
        lesson = self.store.lesson(chat_id)
        if not lesson:
            self.store.enqueue(chat_id, "Начни тренировку командой /homework тема.")
            return
        if len(control_answers(lesson)) == len(lesson["questions"]):
            self.ask_question(chat_id, lesson)
            return
        if "entries" not in lesson:
            self.store.enqueue(chat_id, "Подсказки доступны в тренировке /homework. Разбор этой проверки появится в конце.")
            return
        hints = lesson.setdefault("hints", [])
        if len(hints) >= 3:
            self.store.enqueue(chat_id, "Попробуй ответить с последней подсказкой или начни заново через /cancel.")
            return
        question = lesson["practice"]["question"] if lesson.get("practice") else lesson["questions"][len(lesson["entries"])]
        hints.append(self.tutor.hint(lesson["topic"], profile["grade"], question, hints))
        self.store.save_lesson(chat_id, lesson)
        self.store.enqueue(chat_id, f"Подсказка {len(hints)}/3. {hints[-1]}")

    def evaluate_control_answers(self, session_id, answers):
        session = self.store.homework_session(session_id)
        if not session or session["status"] != "active":
            raise ValueError("Учебная сессия уже закрыта.")
        lesson = self.store.homework_content(session)
        if answers != control_answers(lesson) or len(answers) != len(lesson["questions"]):
            raise ValueError("Для проверки нужны сохранённые ответы на все контрольные вопросы.")
        if "entries" not in lesson:
            return self.tutor.check(lesson, session["grade"])

        entries = lesson["entries"]
        score = sum(item["correct"] for item in entries)
        recommendation = self.tutor.training_recommendation(lesson, session["grade"])
        return {
            "topic": session["topic"], "score": score, "first_score": sum(item["first_correct"] for item in entries),
            "entries": entries, "recommendation": recommendation, "metrics": learning_metrics(entries),
        }

    def complete_lesson(self, profile, lesson):
        try:
            report = self.evaluate_control_answers(lesson["session_id"], control_answers(lesson))
        except ApiError as error:
            logging.warning("Итог учебной сессии временно недоступен (%s)", error)
            self.store.enqueue(profile["chat_id"], "Все ответы сохранены. Когда будешь готов, нажми /retry_check, чтобы получить итог.")
            return
        self.finish_lesson(profile, lesson, report)

    def finish_lesson(self, profile, lesson, report):
        chat_id = profile["chat_id"]
        if school_topic := lesson.get("school_topic"):
            report["school_topic"] = school_topic
        session_id = lesson["session_id"]
        report.update(subject=lesson.get("subject"), grade=lesson["grade"], session_id=session_id)
        report_id = self.store.save_report(chat_id, session_id, report)
        lines = [f"Результат по теме «{report['topic']}»: {report['score']}/{len(report['entries'])}."]
        if metrics := report.get("metrics"):
            lines.append(metrics_text(metrics))
        for index, entry in enumerate(report["entries"], start=1):
            if entry.get("follow_ups"):
                mark = "Исправлено" if entry["correct"] else "Стоит повторить"
                feedback = entry["repeat_feedback"]
            else:
                mark = "Верно" if entry["correct"] else "Ошибка"
                feedback = entry["feedback"]
            lines.append(f"{index}. {mark}. {feedback}")
        lines.append(f"Что повторить: {report['recommendation']}")
        self.store.enqueue(chat_id, "\n\n".join(lines))
        self.send_homework_report_to_parent(session_id)
        self.family.record_result(profile, lesson, report, report_id)

    def send_homework_report_to_parent(self, session_id):
        row = self.store.report_for_delivery(session_id)
        if row is None or not self.store.reserve_report_delivery(session_id):
            return False
        report = json.loads(row["content"])
        text = report_text(report, row["first_name"], row["id"], row["created_at"])
        self.store.enqueue(row["parent_id"], "Проверка завершена.\n\n" + text)
        return True

    def ask_question(self, chat_id, lesson):
        if pending := lesson.get("practice"):
            self.store.enqueue(chat_id, f"Похожее задание\n{pending['question']['question']}")
            return
        index = len(control_answers(lesson))
        if index >= len(lesson["questions"]):
            self.store.enqueue(chat_id, "Все ответы сохранены. Нажми /retry_check, чтобы получить итог.")
            return
        self.store.enqueue(chat_id, f"Вопрос {index + 1}/{len(lesson['questions'])}\n{lesson['questions'][index]['question']}")

    def send_reports(self, parent_id, argument):
        mode, _, value = argument.partition(" ")
        if mode.casefold() in {"notifications", "уведомления"}:
            self.show_family_notifications(parent_id, value.strip())
            return
        if argument:
            if not re.fullmatch(r"[0-9]{1,18}", argument):
                self.store.enqueue(parent_id, "Отправь /reports, /reports номер или /reports notifications.")
                return
            row = self.store.report(parent_id, int(argument))
            if row:
                text = report_text(json.loads(row["content"]), row["first_name"], row["id"], row["created_at"])
            else:
                text = "Отчёт не найден."
            self.store.enqueue(parent_id, text)
            return
        tasks = self.store.db.execute("""SELECT t.* FROM family_tasks t JOIN profiles p ON p.chat_id=t.child_id
            WHERE p.parent_id=? AND t.completed_at IS NOT NULL ORDER BY t.completed_at DESC LIMIT 20""",(parent_id,)).fetchall()
        if tasks:
            self.store.enqueue(parent_id, "Выполнение поручений\n" + "\n".join(
                f"№{r['id']} {r['title']} · {r['completed_at']} · " +
                (f"ответ родителя {report_time(r['reviewed_at'])}" if r["reviewed_at"] else "выполнено") +
                (f" · {r['comment']}" if r['comment'] else "") for r in tasks))
        purchases = self.store.db.execute("""SELECT * FROM purchase_history WHERE family=?
            ORDER BY bought_at DESC LIMIT 20""",(parent_id,)).fetchall()
        if purchases:
            self.store.enqueue(parent_id,"Покупки\n" + "\n".join(
                f"№{r['item']} {r['title']} · {r['bought_at']}" +
                (f" · подтверждено {r['reviewed_at']} · {r['comment']}" if r["reviewed_at"] else "") for r in purchases))
        if tasks or purchases:
            self.store.enqueue(parent_id, "История отправки — /reports notifications.")
        reports = self.store.reports(parent_id)
        if not reports:
            self.store.enqueue(parent_id, "Завершённых проверок пока нет.")
            return
        lines = ["Последние проверки"]
        for row in reports:
            report = json.loads(row["content"])
            lines.append(
                f"№{row['id']} · {row['first_name']} · {report['topic']} · "
                f"{report['score']}/{len(report['entries'])}\n{report_time(row['created_at'])}"
            )
        lines.append("Для деталей отправь /reports номер.")
        self.store.enqueue(parent_id, "\n\n".join(lines))

    def show_family_notifications(self, parent_id, value):
        if value and not re.fullmatch(r"[1-9][0-9]{0,8}", value):
            self.store.enqueue(parent_id, "Укажи номер страницы, например /reports notifications 2.")
            return
        page = int(value or "1")
        size = 10
        rows = self.store.family_notices(parent_id, size + 1, (page - 1) * size)
        if not rows:
            self.store.enqueue(parent_id, "На этой странице уведомлений нет.")
            return
        lines = [f"История уведомлений · страница {page}"]
        for row in rows[:size]:
            recipient = "родителю" if row["recipient_role"] == "parent" else "ребёнку"
            if row["sent_at"] is not None:
                status = f"отправлено {report_time(row['sent_at'])}"
            elif row["failed_at"] is not None:
                status = f"не доставлено {report_time(row['failed_at'])}"
            else:
                status = f"в очереди с {report_time(row['queued_at'])}"
            lines.append(f"{recipient.capitalize()} · {status}\n{row['text']}")
        if len(rows) > size:
            lines.append(f"Далее — /reports notifications {page + 1}")
        self.store.enqueue(parent_id, "\n\n".join(lines))

    def flush(self):
        while delivery := self.store.next_delivery():
            with self.store.db:
                try:
                    if delivery["reply_markup"]:
                        self.telegram.send(
                            delivery["chat_id"], delivery["text"], reply_markup=json.loads(delivery["reply_markup"]),
                        )
                    else:
                        self.telegram.send(delivery["chat_id"], delivery["text"])
                except ApiError as error:
                    logging.warning("Сбой доставки сообщения №%s (%s)", delivery["id"], error)
                    if error.status in (400, 403, 404):
                        self.store.fail_delivery(delivery["id"])
                    else:
                        delay = max(error.retry_after, min(2 ** min(delivery["attempts"] + 1, 9), 300))
                        self.store.deliver_after(delivery["id"], delay)
                        if error.status == 429:
                            return
                else:
                    self.store.delete_delivery(delivery["id"])

    def run(self):
        check_calendar_at = 0
        while True:
            self.family.tick()
            self.planner.tick()
            if time.monotonic() >= check_calendar_at:
                self.school.tick()
                check_calendar_at = time.monotonic() + 60
            self.flush()
            try:
                updates = self.telegram.updates(self.store.offset())
            except ApiError as error:
                if error.status in (401, 404, 409):
                    raise SystemExit(f"Остановлено: проверьте токен Telegram и единственный процесс бота ({error}).")
                logging.warning("Не удалось получить сообщения (%s)", error)
                time.sleep(max(error.retry_after, 3))
                continue
            for update in updates:
                self.process_update(update)
                self.flush()


def main():
    parser = argparse.ArgumentParser(description="Уруй и школьный дневник")
    parser.add_argument("--connect-sgo", action="store_true", help="Ввести токен «Сетевого города» скрыто")
    parser.add_argument("--connect-telegram", action="store_true", help="Ввести недостающие ключи Telegram и GigaChat скрыто")
    parser.add_argument("--check-diary", action="store_true", help="Проверить источник без запуска Telegram")
    parser.add_argument("--diary-date", type=date.fromisoformat, help="Дата проверки дневника, ГГГГ-ММ-ДД")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.connect_sgo:
        if not sys.stdin.isatty():
            parser.error("Для скрытого ввода открой терминал или задай SGO_API_TOKEN в окружении сервера.")
        sgo_token = getpass.getpass("Токен доступа «Сетевого города»: ").strip()
        if not sgo_token:
            parser.error("Токен «Сетевого города» не введён.")
        os.environ["SGO_API_TOKEN"] = sgo_token
    try:
        diary = configured_diary()
        if args.check_diary:
            start = monday(args.diary_date) if args.diary_date else diary.default_week()
            lessons = diary.week(start)
            print(f"{diary.label} · неделя с {start:%d.%m.%Y}")
            if lessons is None:
                print("За этот период данных нет.")
            else:
                assignments = sum(item.homework for lesson in lessons for item in lesson.assignments)
                grades = sum(item.grade is not None for lesson in lessons for item in lesson.assignments)
                print(f"Уроков: {len(lessons)}. Домашних заданий: {assignments}. Оценок: {grades}.")
            return
    except DiaryError as error:
        parser.exit(1, f"{error}\n")

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    team_key = os.environ.get("TEAM_KEY", "").strip() or os.environ.get("GIGACHAT_API_KEY", "").strip()
    if args.connect_telegram and (not token or not team_key):
        if not sys.stdin.isatty():
            parser.error("Откройте терминал для скрытого ввода или задайте TELEGRAM_BOT_TOKEN и TEAM_KEY.")
        token = token or getpass.getpass("Токен Telegram: ").strip()
        team_key = team_key or getpass.getpass("Ключ GigaChat: ").strip()
    if not token or not team_key:
        raise SystemExit("Запустите python -m bot --connect-telegram или задайте TELEGRAM_BOT_TOKEN и TEAM_KEY в окружении.")
    model = configured_gigachat_model()
    lesson_model = configured_lesson_model()
    default_path = Path(__file__).resolve().parent.parent / ".urui" / "bot.sqlite3"
    store = Store(os.environ.get("URUI_DB", default_path))
    chat_model = configured_chat_model()
    logging.info("Уруй стартует. Диспетчер: %s. Чат: %s. Учебные проверки: %s. Дневник: %s.",
                 model, chat_model, lesson_model, diary.label)
    try:
        telegram = Telegram(token)
        username = bot_handle(os.environ.get("URUI_TELEGRAM_BOT_USERNAME", ""))
        if not username:
            try:
                username = bot_handle(telegram.username())
            except ApiError as error:
                logging.warning("Не удалось узнать имя Telegram-бота (%s). Доступны коды приглашения.", error)
        gigachat = GigaChat(team_key, model)
        speech = SpeechRecognition(gigachat)
        Bot(telegram, gigachat, store, diary=diary, username=username, transcriber=speech.transcribe,
            lesson_model=GigaChat(team_key, lesson_model), chat_model=configured_chat_client(team_key)).run()
    except KeyboardInterrupt:
        logging.info("Бот остановлен.")
    finally:
        store.db.close()


if __name__ == "__main__":
    main()

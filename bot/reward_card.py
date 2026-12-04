import re


PAGE_SIZE = 5
REWARD_ACTION = re.compile(r"reward:(page|topic|start|open|prize|grant):([1-9][0-9]{0,18}):([0-9]{1,2})")
STATUS = {
    "active": "Два верных ответа из трёх заполняют сегмент темы.",
    "ready": "Все темы засчитаны! Приз ждёт вручения.",
    "granted": "🎉 Приз вручён.",
    "cancelled": "Цель закрыта.",
}


def progress_text(goal, topics):
    segments = ["🟩" if topic["passed_report_id"] is not None else "⬜" for topic in topics]
    earned = segments.count("🟩")
    total = len(topics)
    unit = "темы" if total == 1 else "тем"
    return f"🎁 Цель · {goal['prize']}\n{''.join(segments)}\nЗасчитано {earned} из {total} {unit}\n\n{STATUS[goal['status']]}"


def button(label, action, goal, index=0):
    return {"text": label, "callback_data": f"reward:{action}:{goal['id']}:{index}"}


def topic_state(topic):
    if topic["passed_report_id"] is not None:
        return "✅", "Засчитано"
    if topic["school_ready"]:
        return "▶️", "Можно пройти проверку"
    return "🔒", "Ждёт урока"


def scale_card(goal, topics, parent, page=0):
    start = page * PAGE_SIZE
    rows = [
        [button(f"{topic_state(topic)[0]} {topic['position']}. {topic['topic'][:64]}", "topic", goal, topic["position"])]
        for topic in topics[start:start + PAGE_SIZE]
    ]
    pages = (len(topics) + PAGE_SIZE - 1) // PAGE_SIZE
    text = progress_text(goal, topics)
    if pages > 1:
        text += f"\nСтраница {page + 1} из {pages}"
        navigation = []
        if page:
            navigation.append(button("← Предыдущие темы", "page", goal, page - 1))
        if page + 1 < pages:
            navigation.append(button("Следующие темы →", "page", goal, page + 1))
        rows.append(navigation)
    if parent and goal["status"] == "ready":
        rows.append([button("🎁 Отметить вручение", "prize", goal)])
    elif goal["status"] in {"active", "ready"}:
        rows.append([button("↻ Обновить шкалу", "page", goal, page)])
    return text, {"inline_keyboard": rows}


def topic_card(goal, topic, parent):
    position = topic["position"]
    icon, status = topic_state(topic)
    if goal["status"] == "cancelled" and topic["passed_report_id"] is None:
        icon, status = "○", "Цель закрыта"
    rows = []
    if goal["status"] == "active" and topic["passed_report_id"] is None:
        if parent and not topic["school_ready"]:
            rows.append([button("Открыть после урока", "open", goal, position)])
        elif not parent and topic["school_ready"]:
            rows.append([button("Начать проверку", "start", goal, position)])
    rows.append([button("← К шкале", "page", goal, (position - 1) // PAGE_SIZE)])
    text = f"{icon} {topic['topic']}\n{status}\n\n🎁 {goal['prize']}"
    if goal["status"] == "active" and not topic["school_ready"]:
        text += "\nПосле урока проверку может открыть родитель."
    return text, {"inline_keyboard": rows}


def prize_card(goal):
    return (
        f"🎁 {goal['prize']}\n\nВсе темы засчитаны. Отметьте вручение, когда ребёнок получит приз.",
        {"inline_keyboard": [[button("Подтвердить вручение", "grant", goal)], [button("← К шкале", "page", goal)]]},
    )

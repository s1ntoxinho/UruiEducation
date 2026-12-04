from datetime import date, datetime, timedelta

from school_calendar import YAKUTSK_TIME, act_status, calendar_for_grade, school_today


class SchoolWorkflow:
    def __init__(self, store, today=school_today):
        self.store = store
        self.today = today

    def show_calendar(self, profile):
        grade = profile["grade"]
        if grade is None:
            children = self.store.family.children(profile["chat_id"])
            if len(children) != 1:
                self.store.enqueue(profile["chat_id"], "Календарь доступен школьнику и родителю с одним связанным ребёнком.")
                return
            grade = children[0]["grade"]
        today = self.today().isoformat()
        data = calendar_for_grade(grade)
        lines = [f"Учебный календарь · {grade} класс"]
        for periods in (data["vacations"], data["holidays"]):
            for period in [item for item in periods if item["end"] >= today][:3]:
                start, end = period["start"], period["end"]
                dates = start if start == end else f"{start} — {end}"
                lines.append(f"{period['title']} · {dates}\n{period['sourceLabel']}: {period['source']}")
        if len(lines) == 1:
            lines.append("Ближайших дат в календаре пока нет.")
        self.store.enqueue(profile["chat_id"], "\n\n".join(lines))

    def show_act(self, profile, argument):
        day = self.today() + timedelta(days=argument.casefold().strip() == "завтра")
        status = act_status(profile["grade"], day)
        self.store.enqueue(profile["chat_id"], status["message"] + "\n" + status["source"])

    def break_text(self, profile, period):
        start = date.fromisoformat(period["start"])
        term_start = date.fromisoformat(period["quarterStart"]) if period.get("quarterStart") else start - timedelta(days=95)
        since = datetime.combine(term_start, datetime.min.time(), YAKUTSK_TIME)
        end = datetime.combine(start, datetime.min.time(), YAKUTSK_TIME)
        reports = self.store.recent_study_reports(profile["chat_id"], int(since.timestamp()), int(end.timestamp()))
        lines = ["Молодец, четверть закончилась!" if period.get("quarter") else "Хороших каникул!"]
        if reports:
            correct = sum(row["score"] for row in reports)
            total = sum(len(row["entries"]) for row in reports)
            lines.append(f"В тренировках Уруя получилось {correct} из {total}. Ты прошёл {len(reports)} проверок!")
            unfinished = next((row for row in reports if row["score"] < len(row["entries"])), None)
            if unfinished:
                lines.append(f"Когда захочешь повторить, попробуй один пример по теме «{unfinished['topic']}».")
        else:
            lines.append("Сначала отдохни. Когда захочешь, выбери одну тему и проверь, что о ней помнишь.")
        if profile["grade"] == 5:
            lines.append("Для знакомства с 6 классом можем посмотреть делимость чисел или сравнение дробей.")
        elif profile["grade"] < 11:
            lines.append(f"Хочешь заглянуть в {profile['grade'] + 1} класс? Напиши /homework и название темы.")
        lines.append(period["source"])
        return "\n\n".join(lines)

    def tick(self):
        today = self.today().isoformat()
        with self.store.db:
            by_grade = {}
            for profile in self.store.child_profiles():
                grade = profile["grade"]
                if grade not in by_grade:
                    periods = calendar_for_grade(grade)["vacations"]
                    by_grade[grade] = [period for period in periods
                                       if period["confirmed"] and period["start"] <= today <= period["end"]]
                for period in by_grade[grade]:
                    chat_id = profile["chat_id"]
                    if self.store.reserve_school_notice(chat_id, period["start"]):
                        self.store.enqueue(chat_id, self.break_text(profile, period))

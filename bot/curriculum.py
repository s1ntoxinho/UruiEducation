"""Read the federal subject catalog built by knowledge/build_catalog.py."""
from contextlib import closing
from pathlib import Path
import sqlite3

from .diary import DiaryError


CATALOG = Path(__file__).resolve().parent.parent / "knowledge" / "urui_knowledge.sqlite3"
CATEGORY_LABELS = {
    "subject": "Предметы",
    "course": "Учебные курсы",
    "module": "Модули",
    "option": "По учебному плану школы",
}


def subject_catalog(grade):
    try:
        with closing(sqlite3.connect(CATALOG.as_uri() + "?mode=ro", uri=True)) as db:
            rows = db.execute("""
                SELECT id, name, category, parent_name, note FROM curriculum_by_grade
                WHERE grade=? ORDER BY name COLLATE BINARY
            """, (grade,)).fetchall()
    except sqlite3.Error:
        raise DiaryError("Справочник недоступен. Соберите его командой python -m knowledge.build_catalog.") from None

    groups = {category: [] for category in CATEGORY_LABELS}
    for subject_id, name, category, parent, note in rows:
        if parent:
            name += f" ({parent})"
        if subject_id in {"foreign", "dnkr-5", "dnkr-6-7", "project"}:
            name += " · " + note
        groups[category].append(name)
    return "\n\n".join(f"{CATEGORY_LABELS[category]}\n" + "\n".join(f"• {name}" for name in names)
                       for category, names in groups.items() if names)


"""Build the public, read-only study catalog from catalog.sql."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "catalog.sql"
CATALOG = ROOT / "urui_knowledge.sqlite3"


def build_catalog(output: Path = CATALOG) -> None:
    seed = SOURCE.read_text(encoding="utf-8")

    with tempfile.TemporaryDirectory(prefix=".urui-catalog-", dir=output.parent) as directory:
        staged = Path(directory) / output.name
        with closing(sqlite3.connect(staged)) as db:
            db.executescript(seed)
            if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise RuntimeError("Проверка целостности каталога не пройдена.")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("В каталоге есть ссылки на отсутствующие записи.")
            db.commit()

        staged.replace(output)


if __name__ == "__main__":
    build_catalog()
    print(f"Каталог собран: {CATALOG}")

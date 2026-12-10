"""SQLite queue, chapter checkpoints and translation memory."""

import json
import os
import sqlite3
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .context import preserved_names



def job_settings(**overrides):
    defaults = {"source": "auto", "direction": "rtl", "translate_sfx": False,
                "series": None, "chapter": None, "ollama_model": None,
                "ollama_url": "http://127.0.0.1:11434", "tesseract": None,
                "node": None, "glossary": [], "context": []}
    return {**defaults, **overrides}

def default_queue():
    local = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_DATA_HOME")
    directory = Path(local) if local else Path.home() / ".local" / "share"
    return directory / "UniversalMangaTranslator" / "queue.sqlite3"


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


@contextmanager
def worker_lock(path):
    """Allow one processing worker per queue. The OS releases the lock on exit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(path.suffix + ".lock").open("a+b") as handle:
        if handle.seek(0, os.SEEK_END) == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError("Diese Warteschlange wird bereits verarbeitet.") from error
        yield


class Queue:
    def __init__(self, path):
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY,
                token TEXT NOT NULL UNIQUE,
                source TEXT NOT NULL,
                output TEXT NOT NULL UNIQUE,
                settings TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                fingerprint TEXT,
                error TEXT
            );
            CREATE TABLE IF NOT EXISTS pages (
                job INTEGER NOT NULL REFERENCES jobs(id),
                number INTEGER NOT NULL,
                name TEXT NOT NULL,
                analysis TEXT,
                result TEXT,
                error TEXT,
                PRIMARY KEY (job, number)
            );
            CREATE TABLE IF NOT EXISTS memory (
                series TEXT NOT NULL,
                chapter INTEGER NOT NULL,
                language TEXT NOT NULL,
                source TEXT NOT NULL,
                german TEXT NOT NULL,
                PRIMARY KEY (series, chapter, language, source)
            );
            CREATE TABLE IF NOT EXISTS activity (
                job INTEGER PRIMARY KEY REFERENCES jobs(id),
                phase TEXT NOT NULL,
                done INTEGER NOT NULL,
                total INTEGER NOT NULL,
                detail TEXT NOT NULL,
                since INTEGER NOT NULL,
                baseline INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS glossary (
                series TEXT NOT NULL,
                chapter INTEGER NOT NULL,
                language TEXT NOT NULL,
                source TEXT NOT NULL,
                german TEXT NOT NULL,
                PRIMARY KEY (series, chapter, language, source)
            );
        """)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def add(self, source, output, settings, reuse=False):
        data = encode(settings)
        with self.db:
            current = self.db.execute("SELECT * FROM jobs WHERE output=?", (str(output),)).fetchone()
            if current is not None:
                if reuse and current["status"] in {"queued", "running", "paused", "failed"} and (
                        current["source"] == str(source) and current["settings"] == data):
                    return current["id"]
                raise ValueError(f"Ziel bereits reserviert (Auftrag {current['id']}, {current['status']}): {output}")
            if output.exists():
                raise ValueError(f"Das Ausgabeverzeichnis existiert bereits: {output}")
            cursor = self.db.execute(
                "INSERT INTO jobs(token, source, output, settings) VALUES(?, ?, ?, ?)",
                (uuid4().hex, str(source), str(output), data),
            )
        return cursor.lastrowid

    def get(self, job):
        item = self.db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        if item is None:
            raise ValueError(f"Auftrag {job} existiert nicht.")
        return item

    def list(self):
        return self.db.execute("SELECT * FROM jobs ORDER BY id").fetchall()

    def progress(self, job):
        return self.db.execute("""
            SELECT COUNT(*) AS pages, COUNT(analysis) AS recognized, COUNT(result) AS rendered,
                   COUNT(error) AS errors FROM pages WHERE job=?
        """, (job,)).fetchone()

    def activity(self, job):
        return self.db.execute("SELECT * FROM activity WHERE job=?", (job,)).fetchone()

    def update_activity(self, job, phase, done, total, detail=""):
        with self.db:
            self.db.execute("""
                INSERT INTO activity VALUES (?, ?, ?, ?, ?, unixepoch(), ?)
                ON CONFLICT(job) DO UPDATE SET phase=excluded.phase, done=excluded.done,
                    total=excluded.total, detail=excluded.detail,
                    since=CASE WHEN activity.phase=excluded.phase AND excluded.done>activity.done
                               THEN activity.since ELSE excluded.since END,
                    baseline=CASE WHEN activity.phase=excluded.phase AND excluded.done>activity.done
                                  THEN activity.baseline ELSE excluded.baseline END
            """, (job, phase, done, total, detail, done))

    def next(self, job=None):
        if job is not None:
            item = self.get(job)
            if item["status"] not in {"queued", "running"}:
                raise ValueError(f"Auftrag {job} ist {item['status']}.")
            return item
        return self.db.execute(
            "SELECT * FROM jobs WHERE status IN ('queued', 'running') ORDER BY id LIMIT 1"
        ).fetchone()

    def move(self, job, status, allowed, error=None):
        placeholders = ",".join("?" for _ in allowed)
        with self.db:
            result = self.db.execute(
                f"UPDATE jobs SET status=?, error=? WHERE id=? AND status IN ({placeholders})",
                (status, error, job, *allowed),
            )
        return result.rowcount == 1

    def prepare(self, job, fingerprint, names):
        with self.db:
            latest = self.get(job)
            if latest["fingerprint"] is not None and latest["fingerprint"] != fingerprint:
                raise ValueError("Das Eingabekapitel wurde geändert. Bitte mit neuem Ausgabeziel einreihen.")
            self.db.execute("UPDATE jobs SET fingerprint=? WHERE id=?", (fingerprint, job))
            self.db.executemany("INSERT OR IGNORE INTO pages(job, number, name) VALUES(?, ?, ?)",
                                ((job, i, name) for i, name in enumerate(names, 1)))

    def pages(self, job):
        return self.db.execute("SELECT * FROM pages WHERE job=? ORDER BY number", (job,)).fetchall()

    def store_analysis(self, job, number, result):
        with self.db:
            self.db.execute("UPDATE pages SET analysis=?, error=NULL WHERE job=? AND number=?",
                            (encode(result), job, number))

    def store_result(self, job, number, result):
        with self.db:
            self.db.execute("UPDATE pages SET result=?, error=NULL WHERE job=? AND number=?",
                            (encode(result), job, number))

    def page_error(self, job, number, message):
        with self.db:
            self.db.execute("UPDATE pages SET error=?, result=NULL WHERE job=? AND number=?", (message, job, number))

    def memories(self, series, chapter):
        if not series:
            return []
        return self.db.execute("""
            SELECT language, source, german FROM (
                SELECT language, source, german, chapter, rowid FROM memory
                WHERE series=? AND chapter<? ORDER BY chapter DESC, rowid DESC LIMIT 12000
            ) ORDER BY chapter, rowid
        """, (series, chapter)).fetchall()

    def glossary(self, series, chapter):
        if not series:
            return []
        return self.db.execute("""
            SELECT language, source, german FROM (
                SELECT language, source, german, chapter, rowid FROM glossary
                WHERE series=? AND chapter<? ORDER BY chapter DESC, rowid DESC LIMIT 3000
            ) ORDER BY chapter, rowid
        """, (series, chapter)).fetchall()

    def publish(self, job, work, output, report, settings):
        series, chapter = settings["series"], settings["chapter"]
        records = report["pages"]
        # Serialize publication against pause/cancel and recover a rename after an interrupted commit.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.get(job)["status"] != "running":
                return False
            if work is not None:
                if output.exists():
                    raise ValueError(f"Das Ausgabeverzeichnis existiert bereits: {output}")
                work.rename(output)
            if series:
                pairs = [(record["language"], region["original"], region["german"])
                         for record in records for region in record["regions"]
                         if region["status"] == "übersetzt" and not region.get("sound_effect")]
                self.db.executemany("""
                    INSERT INTO memory VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(series, chapter, language, source) DO UPDATE SET german=excluded.german
                """, ((series, chapter, language, original, german) for language, original, german in pairs))
                names = Counter((language, name) for language, original, german in pairs
                                for name in preserved_names(original, german))
                terms = {(language, name): name for (language, name), count in names.items() if count >= 2}
                terms.update({(entry.get("language") or "*", entry["source"]): entry["target"]
                              for entry in settings["glossary"]})
                self.db.executemany("""
                    INSERT INTO glossary VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(series, chapter, language, source) DO UPDATE SET german=excluded.german
                """, ((series, chapter, language, source, target) for (language, source), target in terms.items()))
            self.db.execute("UPDATE jobs SET status=?, error=NULL WHERE id=?", (report["status"], job))
        return True

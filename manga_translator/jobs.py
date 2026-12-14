"""SQLite queue, chapter checkpoints and translation memory."""

import json
import os
import sqlite3
from time import time_ns
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .context import preserved_names
from .exports import published_pdf
from .workflow import STAGES, first_stage, output_reserved, replay_next_stage, replay_scope, workspace_for



def local_series(title):
    return f"local:{' '.join(title.casefold().split())}"


def profile_key(settings):
    """Unnumbered chapters have a profile but no ordered series memory."""
    catalog = settings.get("catalog") or {}
    if catalog.get("provider") == "local" and catalog.get("manga"):
        return settings.get("series") or local_series(catalog["manga"])
    return catalog.get("manga_id") or settings.get("series")


def job_settings(**overrides):
    defaults = {"source": "auto", "direction": "rtl", "translate_sfx": False,
                "series": None, "chapter": None, "ollama_model": None, "chatgpt_model": None,
                "ollama_url": "http://127.0.0.1:11434", "tesseract": None,
                "node": None, "glossary": [], "context": [], "keep_pages": False,
                "ocr_revision": 2, "ocr_exhaustive": False, "comic_detector": False,
                "koharu_detector": False, "ocr_use_gpu": True, "force_text_at_edge": False}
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


def media_lock(path):
    """Serialize replay snapshots with interactive deletion, without locking all replay operations to a worker."""
    return worker_lock(path.with_name(path.name + ".media"))


def effective_status(job):
    if (job["status"] in {"completed", "completed_with_warnings"}
            and published_pdf(Path(job["output"])) is None):
        return "missing"
    return job["status"]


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
            CREATE TABLE IF NOT EXISTS queue_dispatch (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                paused INTEGER NOT NULL CHECK(paused IN (0, 1)),
                resume_job INTEGER
            );
            CREATE TABLE IF NOT EXISTS workflow (
                job INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                stage TEXT NOT NULL,
                mode TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS translated_pages (
                job INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                number INTEGER NOT NULL,
                draft TEXT NOT NULL,
                PRIMARY KEY (job, number)
            );
            CREATE TABLE IF NOT EXISTS job_runs (
                job INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                started_ns INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS archived_history (
                job INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE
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
            CREATE TABLE IF NOT EXISTS series_profiles (
                series TEXT PRIMARY KEY,
                settings TEXT NOT NULL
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
            CREATE TABLE IF NOT EXISTS activity_backend (
                job INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
                backend TEXT NOT NULL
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

    def add(self, source, output, settings, reuse=False, stage_mode=None):
        data = encode(settings)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute("SELECT * FROM jobs WHERE output=?", (str(output),)).fetchone()
            if current is not None and not output_reserved(current):
                for table in ("activity", "pages"):
                    self.db.execute(f"DELETE FROM {table} WHERE job=?", (current["id"],))
                self.db.execute("DELETE FROM jobs WHERE id=?", (current["id"],))
                current = None
            if current is not None:
                previous = json.loads(current["settings"])
                comparable = dict(settings)
                previous.pop("baberu_reader", None)
                # Previously queued work used the legacy export layout and retains its persisted layout.
                for key in ("keep_pages", "ocr_revision"):
                    if key not in previous:
                        comparable.pop(key, None)
                for key in ("comic_detector", "koharu_detector", "ocr_exhaustive", "force_text_at_edge"):
                    if key not in previous and not comparable.get(key):
                        comparable.pop(key, None)
                if "ocr_use_gpu" not in previous and comparable.get("ocr_use_gpu", True):
                    comparable.pop("ocr_use_gpu", None)
                if (reuse and current["status"] in {"queued", "running", "paused", "failed"}
                        and current["source"] == str(source) and previous == comparable):
                    return current["id"]
                raise ValueError(f"Ziel bereits reserviert (Auftrag {current['id']}, {current['status']}): {output}")
            if output.exists() or output.is_symlink() or workspace_for(output).exists() or workspace_for(output).is_symlink():
                raise ValueError(f"Das Ausgabe- oder Arbeitsverzeichnis existiert bereits: {output}")
            cursor = self.db.execute(
                "INSERT INTO jobs(token, source, output, settings) VALUES(?, ?, ?, ?)",
                (uuid4().hex, str(source), str(output), data),
            )
            if stage_mode:
                self.db.execute("INSERT INTO workflow VALUES (?, ?, ?)",
                                (cursor.lastrowid, first_stage(settings), stage_mode))
        return cursor.lastrowid

    def get(self, job):
        item = self.db.execute("SELECT * FROM jobs WHERE id=?", (job,)).fetchone()
        if item is None:
            raise ValueError(f"Auftrag {job} existiert nicht.")
        return item

    def list(self):
        return self.db.execute("""
            SELECT jobs.*, archived_history.job IS NOT NULL AS archived, workflow.stage, workflow.mode,
                   job_runs.started_ns
            FROM jobs LEFT JOIN archived_history ON archived_history.job=jobs.id
            LEFT JOIN workflow ON workflow.job=jobs.id
            LEFT JOIN job_runs ON job_runs.job=jobs.id ORDER BY jobs.id
        """).fetchall()

    def workflow(self, job):
        return self.db.execute("SELECT stage, mode FROM workflow WHERE job=?", (job,)).fetchone()

    def schedule_stage(self, identifiers, action, *, force_text_at_edge=None):
        """Schedule one chosen stage, each chapter's next stage, or the full remaining workflow."""
        if action not in (*STAGES, "next", "continue", "full"):
            raise ValueError("Unbekannter Verarbeitungsschritt.")
        accepted, skipped = [], []
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for identifier in dict.fromkeys(identifiers):
                job = self.get(identifier)
                if self.archived(identifier) or job["status"] not in {"waiting", "queued", "paused", "failed"}:
                    skipped.append(identifier)
                    continue
                settings = json.loads(job["settings"])
                plan = self.workflow(identifier)
                stage = (replay_next_stage(self, job, settings) if replay_scope(settings) else
                         plan["stage"] if plan else first_stage(settings))
                if action not in ("next", "continue", "full", stage):
                    skipped.append(identifier)
                    continue
                mode = action if action in {"full", "continue"} else "manual"
                self.db.execute("""INSERT INTO workflow VALUES (?, ?, ?)
                    ON CONFLICT(job) DO UPDATE SET stage=excluded.stage, mode=excluded.mode""", (identifier, stage, mode))
                if (stage == "render" and force_text_at_edge is not None
                        and settings.get("force_text_at_edge", False) != force_text_at_edge):
                    settings["force_text_at_edge"] = force_text_at_edge
                    self.db.execute("UPDATE jobs SET settings=? WHERE id=?", (encode(settings), identifier))
                    # An interrupted render may have saved some pages under the old setting.
                    # Retain analyses and drafts and invalidate only the pages to be rendered.
                    selection = replay_scope(settings)
                    if selection:
                        self.db.executemany("UPDATE pages SET result=NULL WHERE job=? AND number=?",
                                            ((identifier, number) for number in selection))
                    else:
                        self.db.execute("UPDATE pages SET result=NULL WHERE job=?", (identifier,))
                self.db.execute("UPDATE jobs SET status='queued', error=NULL WHERE id=?", (identifier,))
                self.db.execute("DELETE FROM archived_history WHERE job=?", (identifier,))
                accepted.append(identifier)
        return accepted, skipped

    def add_replay(self, source, output, settings, token, fingerprint, checkpoints, drafts, step):
        """Publish the complete test snapshot to the worker in one transaction."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if output.exists() or self.db.execute("SELECT id FROM jobs WHERE output=?", (str(output),)).fetchone():
                raise ValueError("Das Testziel ist bereits belegt. Starte die Testkopie erneut.")
            cursor = self.db.execute(
                "INSERT INTO jobs(token, source, output, settings, fingerprint) VALUES(?, ?, ?, ?, ?)",
                (token, str(source), str(output), encode(settings), fingerprint),
            )
            identifier = cursor.lastrowid
            self.db.executemany("INSERT INTO pages(job, number, name, analysis, result) VALUES(?, ?, ?, ?, ?)",
                                ((identifier, *item) for item in checkpoints))
            self.db.executemany("INSERT INTO translated_pages VALUES (?, ?, ?)",
                                ((identifier, number, encode(draft)) for number, draft in drafts.items()))
            self.db.execute("INSERT INTO workflow VALUES (?, ?, 'replay')", (identifier, step))
        return identifier

    def advance_stage(self, identifier, mode, new_stage, waiting):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.get(identifier)["status"] != "running":
                return False
            self.db.execute("""INSERT INTO workflow VALUES (?, ?, ?)
                ON CONFLICT(job) DO UPDATE SET stage=excluded.stage, mode=excluded.mode""",
                            (identifier, new_stage, mode))
            if waiting:
                self.db.execute("UPDATE jobs SET status='waiting' WHERE id=?", (identifier,))
            return True

    def draft_numbers(self, job):
        return {row["number"] for row in self.db.execute(
            "SELECT number FROM translated_pages WHERE job=?", (job,))}

    def drafts(self, job):
        return {row["number"]: json.loads(row["draft"]) for row in self.db.execute(
            "SELECT number, draft FROM translated_pages WHERE job=?", (job,))}

    def store_draft(self, job, number, draft):
        with self.db:
            self.db.execute("""INSERT INTO translated_pages VALUES (?, ?, ?)
                ON CONFLICT(job, number) DO UPDATE SET draft=excluded.draft""", (job, number, encode(draft)))
            self.db.execute("UPDATE pages SET error=NULL WHERE job=? AND number=?", (job, number))

    def archived(self, job):
        return self.db.execute("SELECT 1 FROM archived_history WHERE job=?", (job,)).fetchone() is not None

    def archive_history(self, identifiers, archive):
        """Hide or restore finished history without touching work files or series memory."""
        identifiers = tuple(dict.fromkeys(identifiers))
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = [self.get(identifier) for identifier in identifiers]
            if archive and any(row["status"] in {"queued", "running", "paused", "waiting"} for row in rows):
                raise ValueError("Aktive oder pausierte Aufträge können nicht ausgeblendet werden.")
            query = ("INSERT OR IGNORE INTO archived_history VALUES (?)" if archive else
                     "DELETE FROM archived_history WHERE job=?")
            self.db.executemany(query, ((identifier,) for identifier in identifiers))

    def remove_from_queue(self, identifiers, *, pause_active=False):
        """Hide selected jobs without deleting files or checkpoints; confirm active work first."""
        chosen = tuple(dict.fromkeys(identifiers))
        if not chosen:
            return [], []
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = [self.get(identifier) for identifier in chosen if not self.archived(identifier)]
            active = [row["id"] for row in rows if row["status"] in {"running", "queued"}]
            if active and not pause_active:
                return [], active
            if active:
                # The worker exits between checkpoints as it does on Pause/Cancel.
                # When restored, a paused chapter can be resumed on purpose.
                self.db.executemany("UPDATE jobs SET status='paused' WHERE id=?",
                                    ((identifier,) for identifier in active))
            removed = [row["id"] for row in rows]
            self.db.executemany("INSERT INTO archived_history VALUES (?)",
                                ((identifier,) for identifier in removed))
            return removed, []

    def progress(self, job):
        return self.db.execute("""
            SELECT COUNT(*) AS pages, COUNT(analysis) AS recognized, COUNT(result) AS rendered,
                   COUNT(error) AS errors FROM pages WHERE job=?
        """, (job,)).fetchone()

    def activity(self, job):
        return self.db.execute("""SELECT activity.*, activity_backend.backend FROM activity
            LEFT JOIN activity_backend USING (job) WHERE activity.job=?""", (job,)).fetchone()

    def update_activity(self, job, phase, done, total, detail="", *, backend=None):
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
            if backend and phase == "ocr":
                self.db.execute("""INSERT INTO activity_backend VALUES (?,?)
                    ON CONFLICT(job) DO UPDATE SET backend=excluded.backend""", (job, backend))
            else:
                self.db.execute("DELETE FROM activity_backend WHERE job=?", (job,))

    def queue_paused(self):
        row = self.db.execute("SELECT paused FROM queue_dispatch WHERE singleton=1").fetchone()
        return row is not None and bool(row["paused"])

    def queue_pause_reason(self):
        row = self.db.execute("""SELECT jobs.error FROM queue_dispatch
            JOIN jobs ON jobs.id=queue_dispatch.resume_job
            WHERE queue_dispatch.paused=1""").fetchone()
        return row["error"] if row is not None else None

    def set_queue_paused(self, paused, *, interrupted=None):
        """Stop dispatch at the current checkpoint without touching individually paused jobs."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if paused:
                if interrupted is not None:
                    identifier, reason = interrupted
                    if not self.db.execute("UPDATE jobs SET error=? WHERE id=? AND status='running'",
                                           (reason, identifier)).rowcount:
                        # An explicit pause/cancel may have arrived in the meantime.
                        return False
                self.db.execute("""
                    INSERT INTO queue_dispatch VALUES (1, 1, (
                        SELECT jobs.id FROM jobs LEFT JOIN job_runs ON job_runs.job=jobs.id
                        WHERE jobs.status='running' ORDER BY job_runs.started_ns DESC, jobs.id LIMIT 1))
                    ON CONFLICT(singleton) DO UPDATE SET paused=1,
                        resume_job=COALESCE(excluded.resume_job, queue_dispatch.resume_job)
                """)
                # The worker already checks for this status change before each
                # checkpoint. Preserve cached pages, the plan, and run metadata.
                self.db.execute("UPDATE jobs SET status='queued' WHERE status='running'")
            else:
                self.db.execute("UPDATE queue_dispatch SET paused=0 WHERE singleton=1")
        return True

    def next(self, job=None):
        if self.queue_paused():
            return None
        if job is not None:
            item = self.get(job)
            if item["status"] not in {"queued", "running"}:
                raise ValueError(f"Auftrag {job} ist {item['status']}.")
            return item
        return self.db.execute("""
            SELECT * FROM jobs WHERE status IN ('queued', 'running')
            ORDER BY CASE WHEN id=(SELECT resume_job FROM queue_dispatch WHERE singleton=1)
                     THEN 0 ELSE 1 END, id LIMIT 1
        """).fetchone()

    def move(self, job, status, allowed, error=None):
        placeholders = ",".join("?" for _ in allowed)
        gate = (" AND NOT EXISTS (SELECT 1 FROM queue_dispatch WHERE paused=1)"
                if status == "running" else "")
        with self.db:
            result = self.db.execute(
                f"UPDATE jobs SET status=?, error=? WHERE id=? AND status IN ({placeholders}){gate}",
                (status, error, job, *allowed),
            )
            if result.rowcount and status == "running":
                self.db.execute("UPDATE queue_dispatch SET resume_job=NULL WHERE resume_job=?", (job,))
                self.db.execute("""INSERT INTO job_runs VALUES (?, ?)
                    ON CONFLICT(job) DO UPDATE SET started_ns=excluded.started_ns""", (job, time_ns()))
            if result.rowcount and status in {"queued", "running", "paused"}:
                self.db.execute("DELETE FROM archived_history WHERE job=?", (job,))
        return result.rowcount == 1

    def change_selection(self, action, job=None):
        """Apply one queue action atomically, including no-selection bulk actions."""
        target, allowed = {
            "pause": ("paused", ("running", "queued")),
            "resume": ("queued", ("paused", "failed")),
            "cancel": ("cancelled", ("queued", "running", "paused", "failed", "waiting")),
        }[action]
        placeholders = ",".join("?" for _ in allowed)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            query = f"""SELECT jobs.id FROM jobs LEFT JOIN activity ON activity.job=jobs.id
                LEFT JOIN job_runs ON job_runs.job=jobs.id
                WHERE jobs.status IN ({placeholders}) AND
                    NOT EXISTS (SELECT 1 FROM archived_history WHERE job=jobs.id)"""
            args = allowed
            if job is not None:
                chosen = (job,) if isinstance(job, int) else tuple(job)
                query += " AND jobs.id IN (" + ",".join("?" for _ in chosen) + ")"
                args += chosen
            elif action == "resume":
                query += (" ORDER BY COALESCE(job_runs.started_ns, activity.since * 1000000000) DESC,"
                          " jobs.id DESC LIMIT 1")
            identifiers = [row["id"] for row in self.db.execute(query, args)]
            self.db.executemany("UPDATE jobs SET status=?, error=NULL WHERE id=?",
                                ((target, identifier) for identifier in identifiers))
        return identifiers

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

    def checkpoints(self, job):
        return self.db.execute("""SELECT number, name, analysis IS NOT NULL AS analysis,
                                  result IS NOT NULL AS result, error FROM pages
                                  WHERE job=? ORDER BY number""", (job,)).fetchall()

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

    def series_profile(self, series):
        row = self.db.execute("SELECT settings FROM series_profiles WHERE series=?", (series,)).fetchone()
        return json.loads(row["settings"]) if row else {"glossary": [], "context": []}

    def refresh_profile(self, identifier, settings, stage):
        if not (key := profile_key(settings)) or not settings.get("catalog"):
            return
        row = self.db.execute("SELECT settings FROM series_profiles WHERE series=?", (key,)).fetchone()
        if not row:
            return
        profile = json.loads(row["settings"])
        fields = ("context", "glossary") if stage == "translate" else ("font_directory",)
        changes = {k: profile[k] for k in fields if k in profile and settings.get(k) != profile[k]}
        if changes:
            with self.db:
                self.db.execute("UPDATE jobs SET settings=? WHERE id=?", (encode({**settings, **changes}), identifier))
            settings.update(changes)

    def save_series_profile(self, series, settings):
        with self.db:
            self.db.execute("""
                INSERT INTO series_profiles VALUES (?, ?)
                ON CONFLICT(series) DO UPDATE SET settings=excluded.settings
            """, (series, encode(settings)))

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
            if series and not settings.get("replay_step"):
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

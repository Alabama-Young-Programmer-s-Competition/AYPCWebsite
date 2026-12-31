"""Create a local-only SQLite fixture. Never overwrite an existing database."""
import os
import sqlite3
from pathlib import Path

from app.db import now
from app.schemas import Settings

ROOT = Path(__file__).resolve().parents[1]/"supabase"


def initialize(path, live=True):
    Path(path).touch(exist_ok=False)
    db = sqlite3.connect(path)
    db.execute("pragma foreign_keys=on")
    for migration in sorted((ROOT/"migrations").glob("*.sql")):
        portable, marker, _ = migration.read_text().partition("-- PostgreSQL only")
        db.executescript(portable + ("\ncommit;" if marker else ""))
    db.executescript((ROOT/"seed.sql").read_text())
    for name in ["admin", "judge", "student", "rival", "partner"]:
        db.execute("insert into profiles(id,email,admin) values (?,?,?)", (name, name + "@example.test", int(name == "admin")))
    db.execute("insert into competition_staff values ('invitational','judge')")
    db.execute("insert into team_members values ('red','invitational','student'),('blue','invitational','rival')")
    stamp = now()
    cfg = Settings.model_validate_json(db.execute("select config from competition_settings").fetchone()[0])
    cfg.opens, cfg.closes, cfg.start = stamp-60000, stamp + 3600000, stamp + 7200000
    db.execute("update competition_settings set config=?", (cfg.model_dump_json(),))
    if live:
        db.execute("update competitions set state='live',started=?,ends=?", (stamp, stamp + cfg.duration*60000))
    db.commit()
    db.close()


if __name__ == "__main__":
    initialize(os.getenv("DEMO_DB", "demo.sqlite"))

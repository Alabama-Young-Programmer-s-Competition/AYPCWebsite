"""Shared parameterized queries. All writes for one event lock its competition row."""
import os
import sqlite3
import time
from contextlib import contextmanager
from uuid import uuid4


def uid():
    return str(uuid4())


def now():
    return time.time_ns() // 1_000_000


def local():
    return os.getenv("LOCAL_DEMO") == "1" and not os.getenv("VERCEL") and os.getenv("APP_ENV") == "development"


class Error(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status
        super().__init__(message)


def require(condition, message="Access denied", status=403):
    if not condition:
        raise Error(message, status)


class Database:
    def __init__(self, connection, sqlite):
        self.conn = connection
        self.sqlite = sqlite

    def execute(self, sql, args=()):
        return self.conn.execute(sql if self.sqlite else sql.replace("?", "%s"), args)

    def batch(self, sql, rows):
        cursor = self.conn.cursor()
        try:
            cursor.executemany(sql if self.sqlite else sql.replace("?", "%s"), rows)
        finally:
            cursor.close()

    def rows(self, sql, *args):
        return [dict(r) for r in self.execute(sql, args).fetchall()]

    def get(self, sql, *args):
        row = self.execute(sql, args).fetchone()
        return dict(row) if row else None

    def need(self, sql, *args):
        row = self.get(sql, *args)
        require(row, "Record not found", 404)
        return row

    def insert(self, table, **values):
        # Identifiers are internal constants, never client input.
        fields = ",".join(values)
        params = ",".join("?" for _ in values)
        self.execute(f"insert into {table} ({fields}) values ({params})", tuple(values.values()))

    def lock(self, sql, *args):
        return self.get(sql if self.sqlite else sql + " for update", *args)


@contextmanager
def transaction():
    demo = local()
    if demo:
        connection = sqlite3.connect(os.getenv("DEMO_DB", "demo.sqlite"), timeout=10, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("pragma foreign_keys=on")
        connection.execute("begin immediate")
        conflict = sqlite3.IntegrityError
    else:
        import psycopg
        from psycopg.rows import dict_row
        connection = psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row,
                                     prepare_threshold=None, connect_timeout=5, sslmode="require")
        conflict = psycopg.IntegrityError
    try:
        yield Database(connection, demo)
        connection.commit()
    except conflict as exc:
        raise Error("Duplicate or referenced record", 409) from exc
    finally:
        connection.close()


def limit(db, key, maximum=12):
    stamp = now()
    db.execute("delete from rate_limits where expires<=?", (stamp,))
    row = db.need("""insert into rate_limits(bucket,hits,expires) values (?,1,?)
        on conflict(bucket) do update set hits=rate_limits.hits+1 returning hits""", key, stamp + 60000)
    require(row["hits"] <= maximum, "Rate limit reached. Try again in a minute.", 429)

import json
import re
import sqlite3
from datetime import datetime, timezone

from backend.core.config import DATABASE_PATH, DATABASE_URL


class ClosingConnection(sqlite3.Connection):
    def __exit__(self, exception_type, exception, traceback):
        try:
            return super().__exit__(exception_type, exception, traceback)
        finally:
            self.close()


def connect() -> sqlite3.Connection:
    if DATABASE_URL:
        import psycopg

        raw_connection = psycopg.connect(
            DATABASE_URL,
            connect_timeout=10,
            row_factory=compatibility_row_factory,
        )
        return PostgresConnection(raw_connection)

    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=15,
        check_same_thread=False,
        factory=ClosingConnection,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


class CompatibilityRow(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


def compatibility_row_factory(cursor):
    if cursor.description is None:
        return lambda _values: CompatibilityRow()
    column_names = [column.name for column in cursor.description]
    return lambda values: CompatibilityRow(zip(column_names, values))


class PostgresConnection:
    def __init__(self, connection):
        self._connection = connection

    def execute(self, query, parameters=()):
        translated = re.sub(r"\?", "%s", query)
        translated = translated.replace("BEGIN IMMEDIATE", "BEGIN")
        try:
            return self._connection.execute(translated, parameters)
        except Exception as error:
            import psycopg

            if isinstance(error, psycopg.IntegrityError):
                raise sqlite3.IntegrityError(str(error)) from error
            raise

    def executemany(self, query, parameters):
        translated = re.sub(r"\?", "%s", query)
        return self._connection.executemany(translated, parameters)

    def __enter__(self):
        return self

    def __exit__(self, exception_type, exception, traceback):
        try:
            if exception_type is None:
                self._connection.commit()
            else:
                self._connection.rollback()
        finally:
            self._connection.close()

    def close(self):
        self._connection.close()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def record_event(
    connection: sqlite3.Connection,
    user_id: int,
    event_type: str,
    metadata: dict | None = None,
) -> None:
    connection.execute(
        "INSERT INTO audit_events (user_id, event_type, metadata_json, created_at) VALUES (?, ?, ?, ?)",
        (user_id, event_type, json.dumps(metadata or {}, separators=(",", ":")), utc_now()),
    )


def initialize_database() -> None:
    if DATABASE_URL:
        initialize_postgres_database()
        return

    with connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                google_sub TEXT,
                role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            )
            """
        )
        user_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if "google_sub" not in user_columns:
            connection.execute("ALTER TABLE users ADD COLUMN google_sub TEXT")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title TEXT NOT NULL,
                budget REAL CHECK (budget IS NULL OR budget > 0),
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS user_seen_announcements (
                user_id INTEGER NOT NULL REFERENCES users(id),
                announcement_id TEXT NOT NULL,
                seen_at TEXT NOT NULL,
                PRIMARY KEY (user_id, announcement_id)
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                type TEXT NOT NULL CHECK (type IN ('income', 'expense', 'reimbursement')),
                amount REAL NOT NULL CHECK (amount > 0),
                category TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                entry_date TEXT NOT NULL,
                friend_name TEXT,
                related_id INTEGER REFERENCES entries(id),
                user_id INTEGER REFERENCES users(id),
                trip_id INTEGER REFERENCES trips(id),
                is_voided INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        entry_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(entries)").fetchall()
        }
        if "user_id" not in entry_columns:
            connection.execute("ALTER TABLE entries ADD COLUMN user_id INTEGER REFERENCES users(id)")
        if "is_voided" not in entry_columns:
            connection.execute("ALTER TABLE entries ADD COLUMN is_voided INTEGER NOT NULL DEFAULT 0")
        if "trip_id" not in entry_columns:
            connection.execute("ALTER TABLE entries ADD COLUMN trip_id INTEGER REFERENCES trips(id)")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id),
                event_type TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                model TEXT NOT NULL,
                input_tokens INTEGER NOT NULL DEFAULT 0,
                output_tokens INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS action_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                entry_id INTEGER NOT NULL REFERENCES entries(id),
                action_type TEXT NOT NULL,
                is_undone INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                target_type TEXT NOT NULL DEFAULT 'entry',
                target_id INTEGER,
                previous_json TEXT,
                next_json TEXT
            )
            """
        )
        action_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(action_history)").fetchall()
        }
        for column_name, declaration in (
            ("target_type", "TEXT NOT NULL DEFAULT 'entry'"),
            ("target_id", "INTEGER"),
            ("previous_json", "TEXT"),
            ("next_json", "TEXT"),
        ):
            if column_name not in action_columns:
                connection.execute(f"ALTER TABLE action_history ADD COLUMN {column_name} {declaration}")
        connection.execute("UPDATE action_history SET target_id = entry_id WHERE target_id IS NULL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS shared_expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                entry_id INTEGER NOT NULL UNIQUE REFERENCES entries(id),
                total_amount REAL NOT NULL CHECK (total_amount > 0),
                member_count INTEGER NOT NULL CHECK (member_count >= 2),
                category TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                entry_date TEXT NOT NULL,
                is_voided INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """
        )
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS shared_members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                shared_expense_id INTEGER NOT NULL REFERENCES shared_expenses(id),
                member_number INTEGER NOT NULL,
                share_amount REAL NOT NULL CHECK (share_amount > 0),
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'paid', 'covered')),
                repayment_entry_id INTEGER REFERENCES entries(id),
                UNIQUE(shared_expense_id, member_number)
            )
            """
        )
        connection.execute("CREATE INDEX IF NOT EXISTS idx_entries_user_date ON entries(user_id, entry_date)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_entries_trip ON entries(user_id, trip_id, entry_date)")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_trips_one_active_per_user ON trips(user_id) WHERE status = 'active'")
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL"
        )
        connection.execute("CREATE INDEX IF NOT EXISTS idx_entries_related ON entries(user_id, related_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_audit_user_date ON audit_events(user_id, created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_audit_date ON audit_events(created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date ON ai_usage(user_id, created_at)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_actions_user_state ON action_history(user_id, is_undone, id)")


def initialize_postgres_database() -> None:
    statements = (
        """
        CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            google_sub TEXT,
            role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        )
        """,
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL",
        """
        CREATE TABLE IF NOT EXISTS trips (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL,
            budget DOUBLE PRECISION CHECK (budget IS NULL OR budget > 0),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_seen_announcements (
            user_id BIGINT NOT NULL REFERENCES users(id),
            announcement_id TEXT NOT NULL,
            seen_at TEXT NOT NULL,
            PRIMARY KEY (user_id, announcement_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS entries (
            id BIGSERIAL PRIMARY KEY,
            type TEXT NOT NULL CHECK (type IN ('income', 'expense', 'reimbursement')),
            amount DOUBLE PRECISION NOT NULL CHECK (amount > 0),
            category TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            entry_date TEXT NOT NULL,
            friend_name TEXT,
            related_id BIGINT REFERENCES entries(id),
            user_id BIGINT REFERENCES users(id),
            trip_id BIGINT REFERENCES trips(id),
            is_voided INTEGER NOT NULL DEFAULT 0
        )
        """,
        "ALTER TABLE entries ADD COLUMN IF NOT EXISTS trip_id BIGINT REFERENCES trips(id)",
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT REFERENCES users(id),
            event_type TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS ai_usage (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id),
            model TEXT NOT NULL,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS action_history (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id),
            entry_id BIGINT NOT NULL REFERENCES entries(id),
            action_type TEXT NOT NULL,
            is_undone INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            target_type TEXT NOT NULL DEFAULT 'entry',
            target_id BIGINT,
            previous_json TEXT,
            next_json TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS shared_expenses (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL REFERENCES users(id),
            entry_id BIGINT NOT NULL UNIQUE REFERENCES entries(id),
            total_amount DOUBLE PRECISION NOT NULL CHECK (total_amount > 0),
            member_count INTEGER NOT NULL CHECK (member_count >= 2),
            category TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            entry_date TEXT NOT NULL,
            is_voided INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS shared_members (
            id BIGSERIAL PRIMARY KEY,
            shared_expense_id BIGINT NOT NULL REFERENCES shared_expenses(id),
            member_number INTEGER NOT NULL,
            share_amount DOUBLE PRECISION NOT NULL CHECK (share_amount > 0),
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'paid', 'covered')),
            repayment_entry_id BIGINT REFERENCES entries(id),
            UNIQUE(shared_expense_id, member_number)
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_entries_user_date ON entries(user_id, entry_date)",
        "CREATE INDEX IF NOT EXISTS idx_entries_trip ON entries(user_id, trip_id, entry_date)",
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_trips_one_active_per_user ON trips(user_id) WHERE status = 'active'",
        "CREATE INDEX IF NOT EXISTS idx_entries_related ON entries(user_id, related_id)",
        "CREATE INDEX IF NOT EXISTS idx_audit_user_date ON audit_events(user_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_audit_date ON audit_events(created_at)",
        "CREATE INDEX IF NOT EXISTS idx_ai_usage_user_date ON ai_usage(user_id, created_at)",
        "CREATE INDEX IF NOT EXISTS idx_actions_user_state ON action_history(user_id, is_undone, id)",
    )
    with connect() as connection:
        for statement in statements:
            connection.execute(statement)

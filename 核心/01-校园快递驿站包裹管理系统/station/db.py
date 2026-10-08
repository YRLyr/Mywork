from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import os
import re

from dotenv import load_dotenv
from django.conf import settings


load_dotenv(Path(settings.BASE_DIR) / ".env")


class AppDatabaseError(RuntimeError):
    """Raised when the MySQL business database is unavailable or rejects SQL."""


def db_config(include_database: bool = True) -> dict:
    config = {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "3306")),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "charset": "utf8mb4",
        "autocommit": True,
    }
    if include_database:
        config["database"] = os.getenv("DB_NAME", "courierservice")
    return config


def driver():
    try:
        import pymysql
        from pymysql.cursors import DictCursor
    except ImportError as exc:
        raise AppDatabaseError("缺少 PyMySQL，请先执行：pip install -r requirements.txt") from exc
    return pymysql, DictCursor


@contextmanager
def connection(include_database: bool = True):
    pymysql, dict_cursor = driver()
    try:
        conn = pymysql.connect(cursorclass=dict_cursor, **db_config(include_database))
    except Exception as exc:
        raise AppDatabaseError(f"MySQL 连接失败：{exc}") from exc
    try:
        yield conn
    finally:
        conn.close()


def fetch_all(sql: str, params: tuple | list | None = None) -> list[dict]:
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params or ())
            return list(cur.fetchall())
    except AppDatabaseError:
        raise
    except Exception as exc:
        raise AppDatabaseError(str(exc)) from exc


def fetch_one(sql: str, params: tuple | list | None = None) -> dict | None:
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple | list | None = None) -> int:
    try:
        with connection() as conn, conn.cursor() as cur:
            return cur.execute(sql, params or ())
    except AppDatabaseError:
        raise
    except Exception as exc:
        raise AppDatabaseError(str(exc)) from exc


def insert_and_get_id(sql: str, params: tuple | list | None = None) -> int:
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.execute(sql, params or ())
            return int(cur.lastrowid)
    except AppDatabaseError:
        raise
    except Exception as exc:
        raise AppDatabaseError(str(exc)) from exc


@contextmanager
def transaction():
    """Provide one atomic connection for multi-step business state changes."""
    with connection() as conn:
        try:
            conn.begin()
            yield conn
            conn.commit()
        except Exception as exc:
            conn.rollback()
            if isinstance(exc, AppDatabaseError):
                raise
            raise AppDatabaseError(str(exc)) from exc


def call_proc(name: str, args: tuple | list | None = None) -> list[list[dict]]:
    try:
        with connection() as conn, conn.cursor() as cur:
            cur.callproc(name, args or ())
            result_sets: list[list[dict]] = []
            if cur.description:
                result_sets.append(list(cur.fetchall()))
            while cur.nextset():
                if cur.description:
                    result_sets.append(list(cur.fetchall()))
            return result_sets
    except AppDatabaseError:
        raise
    except Exception as exc:
        raise AppDatabaseError(str(exc)) from exc


def current_settings() -> dict:
    config = db_config()
    config["password"] = "已设置" if config.get("password") else "空"
    return config


def split_sql_script(text: str) -> list[str]:
    # Keep quoted SQL values intact while removing SQL comments. Otherwise a
    # semicolon inside the bundled header comment becomes an incomplete SQL.
    tokens = re.compile(r"('(?:''|\\.|[^'\\])*'|\"(?:\"\"|\\.|[^\"\\])*\"|`(?:``|[^`])*`)|(/\*.*?\*/|--[ \t][^\r\n]*)", re.S)
    text = tokens.sub(lambda match: match.group(1) or '\n' * match.group(0).count('\n'), text)
    delimiter = ";"
    buffer: list[str] = []
    statements: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            buffer.append(line)
            continue
        if stripped.upper().startswith("DELIMITER "):
            candidate = stripped.split(None, 1)[1]
            delimiter = candidate
            continue
        buffer.append(line)
        if stripped.endswith(delimiter):
            statement = "\n".join(buffer).rstrip()
            statement = statement[: -len(delimiter)].strip()
            if statement:
                statements.append(statement)
            buffer = []
    tail = "\n".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def apply_sql_file(path: Path) -> int:
    text = path.read_text(encoding="utf-8-sig")
    database_name = db_config()['database']
    if not re.fullmatch(r'[A-Za-z0-9_]+', database_name):
        raise AppDatabaseError('数据库名称只能包含字母、数字和下划线。')
    text = text.replace('courierservice', database_name)
    statements = split_sql_script(text)
    count = 0
    try:
        with connection(include_database=False) as conn, conn.cursor() as cur:
            for statement in statements:
                if statement.strip():
                    cur.execute(statement)
                    count += 1
    except AppDatabaseError:
        raise
    except Exception as exc:
        raise AppDatabaseError(f"{path.name} 执行失败：{exc}") from exc
    return count

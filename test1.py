"""Mywork 实验1 — 最小可运行的 Python 项目

功能:
    1. 读取环境变量 MYWORK_ENV 决定运行模式(dev/prod)
    2. 调用 SQLAlchemy 直连 MySQL 8.1,执行一次最小连接探针
    3. 启动 Flask 微型应用并把示例接口注册进来
    4. 输出 Python、Flask、SQLAlchemy 的实际版本,便于在 2.2 的报告中确认依赖版本

运行:
    python test1.py                 # 仅打印版本与依赖
    set FLASK_RUN_PORT=5000 && python -c "from test1 import create_app; create_app().run()"
"""
from __future__ import annotations

import os
import sys
from datetime import datetime

# 标准库版本
PYTHON_VERSION = sys.version.split()[0]

try:
    from flask import Flask, jsonify  # 第三方
    from sqlalchemy import __version__ as SA_VERSION, create_engine, text  # 第三方
except ImportError as exc:  # pragma: no cover - 实验环境兜底
    print(f"[WARN] 缺少依赖:{exc.name},请先执行 pip install -r requirements.txt")
    Flask = None
    jsonify = lambda *a, **kw: None  # type: ignore
    SA_VERSION = "未安装"

FLASK_VERSION = getattr(__import__("flask"), "__version__", "未安装")


def build_mysql_dsn() -> str:
    """从环境变量拼装 DSN;若未配置则返回本地默认 DSN。"""
    user = os.getenv("MYSQL_USER", "root")
    password = os.getenv("MYSQL_PASSWORD", "")
    host = os.getenv("MYSQL_HOST", "127.0.0.1")
    port = os.getenv("MYSQL_PORT", "3306")
    db = os.getenv("MYSQL_DB", "mywork")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db}?charset=utf8mb4"


def probe_mysql(dsn: str) -> str:
    """极简连接探针;失败不抛出,返回字符串说明。"""
    if "create_engine" not in globals():
        return "未安装 SQLAlchemy,跳过"
    try:
        engine = create_engine(dsn, pool_pre_ping=True)
        with engine.connect() as conn:
            row = conn.execute(text("SELECT VERSION()")).fetchone()
        return f"OK · MySQL {row[0]}"
    except Exception as exc:  # pylint: disable=broad-except
        return f"FAIL · {exc.__class__.__name__}: {exc}"


def create_app() -> "Flask":
    if Flask is None:
        raise RuntimeError("Flask 未安装,无法 create_app")
    app = Flask(__name__)

    @app.route("/")
    def index():
        return jsonify({
            "project": "mywork",
            "python": PYTHON_VERSION,
            "env": os.getenv("MYWORK_ENV", "dev"),
            "now": datetime.now().isoformat(timespec="seconds"),
        })

    @app.route("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    return app


def self_check() -> None:
    print("=" * 60)
    print("Mywork 实验1 — 自检报告")
    print(f"Python          : {PYTHON_VERSION}")
    print(f"Flask           : {FLASK_VERSION}")
    print(f"SQLAlchemy      : {SA_VERSION}")
    print(f"MySQL DSN       : {build_mysql_dsn()}")
    print(f"MySQL 探针      : {probe_mysql(build_mysql_dsn())}")
    print(f"MYWORK_ENV      : {os.getenv('MYWORK_ENV', 'dev')}")
    print(f"运行时间        : {datetime.now().isoformat(timespec='seconds')}")
    print("=" * 60)
    print("提示:Flask 启动:python -c \"from test1 import create_app; create_app().run(port=5000)\"")


if __name__ == "__main__":
    self_check()

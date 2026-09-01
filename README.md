# Mywork

> 个人软件仓库主目录 — 校园快递驿站包裹管理系统(开发中)

## 项目背景

本仓库用于存放与课程设计、个人软件相关的代码与文档。当前主线产品是
「校园快递驿站包裹管理系统」(B/S 架构,后续会拆分为前后端仓库)。

## 当前内容

- `test1.py` — 实验1 的最小可运行 Python 示例,包含:
  - `self_check()`:打印 Python / Flask / SQLAlchemy 实际版本,并尝试对 MySQL 8.1
    做一次最小连接探针。
  - `create_app()`:暴露 `/`(JSON 元信息)与 `/healthz`(健康检查)。
  - `probe_mysql()`:通过 SQLAlchemy + pymysql 异步探针,失败仅打印不抛异常。
- `requirements.txt` — 锁定 `flask==3.0.3`、`sqlalchemy==2.0.36`、`pymysql==1.1.1`、
  `python-dotenv==1.0.1`,便于在新的 venv 中一次安装。
- `.gitignore` — 忽略 `.idea/`、`__pycache__/`、`.env`、密钥、临时文件等。

## 快速开始

```powershell
# 1. 创建并激活 venv(本实验直接复用 WorkBuddy venv,跳过)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 自检 + MySQL 探针
python test1.py

# 4. 启动 Flask(默认 127.0.0.1:5000)
python -c "from test1 import create_app; create_app().run(port=5000)"
```

## 后续计划

- 拆分前后端仓库:前端 `mywork-frontend`(Vue 3 + uni-app),后端 `mywork-backend`(Flask)。
- 对接阿里云 RDS MySQL 与对象存储 OSS,把图片(取件码海报)从本地迁到云端。
- 接入 AI 工具:WorkBuddy 用作会话内规划,DeepSeek Harness 用作终端内代码补全。

## AI 协作

- 主用:WorkBuddy — 用于规划任务、撰写文档、代码审查。
- 备用:DeepSeek Harness — 用于终端内即时补全、读文件、跑 diff。

更多说明见 `CONVENTIONS.md` 与实验报告。

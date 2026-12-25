# 校园快递驿站包裹管理系统

## 问题件辅助能力

在「问题件」页面输入脱敏描述，生成分类候选并核对，再确认登记。「问题件助手」通过本地规则库检索和模型生成提供带出处的说明。实验 6 的工具调用演示通过独立命令行运行，使用合成问题件样例。

模型配置与实验结果见 [实验 5 运行说明](docs/实验5-接入准备与待填项.md)、[实验 6 工具调用](docs/实验6-运行说明.md)、[实验 9 回归](experiments/exp9/README.md) 和 [实验 10 安全检查](experiments/exp10/README.md)。

## 运行环境

- Python 3.12
- MySQL 8.x。本机演示使用独立数据库，例如 `courier_final_demo`
- 数据库脚本目录：`sql`

## 配置

在 PowerShell 中进入项目目录，创建虚拟环境并安装依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

按本机 MySQL 连接填写 `.env`，DB_PASSWORD 填本机授权账号的密码。初始化账号需要创建库、表、视图、触发器和存储程序的权限。使用以下命令生成 Django 签名密钥，填入本机 `.env` 的 DJANGO_SECRET_KEY。

```powershell
.\.venv\Scripts\python.exe -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

```ini
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=courierservice
DB_USER=root
DB_PASSWORD=
```

## 初始化数据库

```powershell
.\.venv\Scripts\python.exe manage.py init_db
```

`init_db` 会按顺序执行：

1. `sql/01_schema.sql`
2. `sql/02_programmability.sql`
3. `sql/03_seed_and_verification.sql`

## 启动

首次启动前初始化工作人员账号与会话库：

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py create_staff station_operator
```

密码由本人通过隐藏输入设置，不在仓库中保存。已有业务数据库升级到实验4修订版时执行 `python manage.py upgrade_exp4`；该命令备份旧约束与过程定义，更新手机号核验约束及两个核心过程，保留包裹和取件记录。

```powershell
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --insecure
```

浏览器访问：`http://127.0.0.1:8000/`

Windows 也可运行 `run_server.bat`。它会安装依赖、初始化账号和会话表，并在普通入口的账号库中创建 LRY。第一次创建时，按提示输入两次现场约定的演示密码。随后在 `http://127.0.0.1:8000/` 用 LRY 登录。普通入口使用 `.env` 中设置的业务库。

### 使用独立的演示入口

完成依赖安装和本机 MySQL 配置后，运行源码自带的 `run_demo.bat`。该脚本会初始化独立的 `courier_final_demo` 业务库和 `local_demo.sqlite3` 账号库、创建工作人员账号 `LRY` 并启动服务。首次创建时，按提示输入两次现场约定的演示密码。也可以逐条运行下方命令。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py manage.py init_db --settings courier_web.demo_settings
& $py manage.py migrate --settings courier_web.demo_settings
& $py manage.py create_staff LRY --local-demo --settings courier_web.demo_settings
& $py manage.py runserver 127.0.0.1:8016 --insecure --settings courier_web.demo_settings
```

在本机打开 `http://127.0.0.1:8016/` 登录。两套账号库分别保存 LRY，首次设置时输入同一个演示密码，即可用同一组账号和密码分别登录。需要调整密码时，可在对应的创建命令加 `--reset-password`。8000 使用 `courier_web.local_settings`，8016 使用 `courier_web.demo_settings`。

本机演示通过 `--insecure` 提供静态样式和脚本，同时保持 `DJANGO_DEBUG=0`。该启动命令仅用于本机开发与验收。

需要演示真实模型时，复制 `.env.exp5.example` 为 `.env.exp5`，使用本人获授权的服务地址与密钥，设置 `EXP5_LIVE_ENABLED=1`、`EXP5_MAX_CALLS=12`，保持 `EXP5_RETRIEVAL=keyword` 即可从本地规则开始。调整后重启服务。若改用向量检索，应先配置 Embedding 模型并运行 `manage.py exp5 index --live` 生成对应索引。

样例描述「外箱开裂，杯身有裂纹」。登录后进入「问题件」，生成建议，核对「破损件」，填表并确认登记，随后在问题件列表看到新记录。模型未配置或失败时，页面提示继续人工登记。

系统会先进入工作人员登录页面。管理页面和概览接口要求工作人员账号；退出会撤销数据库会话。业务数据使用MySQL，Django账号与会话默认使用本地SQLite，可用 `AUTH_DB_PATH` 指定位置。

取件规则为有效取件码定位包裹，PHONE方式要求取件人手机号与包裹收件人匹配，再由工作人员现场核对并确认。系统保存确认标记与登录账号，不进行自动身份识别。日志位于 `logs/business.log`，记录操作、包裹ID、账号、结果和错误码，不记录手机号、证件号、取件码或密码。

## 样例数据与恢复

SQL脚本提供7个快递品牌、12个库位、4个校园用户及4个演示包裹。完整初始化执行 `python manage.py init_db`。重复运行会维护基础数据，不能替代清空恢复。需要重复验收时应设置独立的 `courier_exp4_` 前缀测试库；执行 `python manage.py reset_demo_data --confirm-database <DB_NAME>` 可以清空该测试库并恢复样例，命令拒绝其他库名。日常业务库使用备份恢复。

## 测试修订版结构

- `templates/` 与 `static/`：页面结构、视觉样式和浏览器交互
- `station/views.py`：路由请求、基础输入编排与页面响应
- `station/services.py`：工作台查询模型及需要事务保证的业务操作
- `station/db.py`：参数化 SQL、存储过程和数据库事务
- `GET /api/dashboard/overview/`：供工作台前端更新概览数据的 JSON 接口

当前采用轻量的前后端职责分离方式，保留 Django 服务端渲染以降低个人项目复杂度；页面交互通过独立静态脚本完成。列表中的手机号、运单号和取件码默认遮蔽，退回与交接操作需要人工二次确认。

## 功能页面

- 工作台：库存、货架占用、待取件和通知概览
- 包裹入库：调用入库存储过程，生成库位、取件码和通知
- 取件出库：支持本人取件、代取和身份核验
- 滞留退回：扫描超过 7 天未取包裹并生成退回处理
- 问题件：登记破损、错分、无头件并跟踪处理状态
- 寄件交接：寄件下单、称重计费、面单打印和快递员交接
- 数据统计：按指定日期统计入库、出库、滞留率和小时高峰
- SQL 对象：查看表、视图、过程、函数、触发器和索引

# 校园快递驿站包裹管理系统

## 实验5接入准备

已实现独立的知识问答与RAG模块，入口为工作人员登录后的 `/assistant/`。实验5已完成5个简短问题的真实云端对照及2个问题的定向复测，记录位于 `docs/实验5证据/`。本地配置为 `.env.exp5`，它与数据库使用的 `.env` 分开，密钥和向量索引不提交仓库。网页启用云端前仍需按自己的额度设置配置。

待填项、模块说明、补入后执行的命令及实际模型名称解释见 [实验5-接入准备与待填项](docs/实验5-接入准备与待填项.md)。问题件助手只提供候选建议和出处，正式业务处理仍由工作人员确认。

## 运行环境

- Python 3.12
- MySQL 本地数据库：`courierservice`
- 数据库脚本目录：`sql`

## 配置

复制或修改 `.env`：

```ini
DB_HOST=127.0.0.1
DB_PORT=3306
DB_NAME=courierservice
DB_USER=root
DB_PASSWORD=
```

## 初始化数据库

```bash
pip install -r requirements.txt
python manage.py init_db
```

`init_db` 会按顺序执行：

1. `sql/01_schema.sql`
2. `sql/02_programmability.sql`
3. `sql/03_seed_and_verification.sql`

## 启动

首次启动前初始化工作人员账号与会话库：

```bash
python manage.py migrate
python manage.py create_staff station_operator
```

密码由本人通过隐藏输入设置，不在仓库中保存。已有业务数据库升级到实验4修订版时执行 `python manage.py upgrade_exp4`；该命令备份旧约束与过程定义，更新手机号核验约束及两个核心过程，保留包裹和取件记录。

```bash
python manage.py runserver 127.0.0.1:8000
```

浏览器访问：`http://127.0.0.1:8000/`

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

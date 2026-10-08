# 校园快递驿站包裹管理系统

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

```bash
python manage.py runserver 127.0.0.1:8000
```

浏览器访问：`http://127.0.0.1:8000/`

## 功能页面

- 工作台：库存、货架占用、待取件和通知概览
- 包裹入库：调用入库存储过程，生成库位、取件码和通知
- 取件出库：支持本人取件、代取和身份核验
- 滞留退回：扫描超过 7 天未取包裹并生成退回处理
- 问题件：登记破损、错分、无头件并跟踪处理状态
- 寄件交接：寄件下单、称重计费、面单打印和快递员交接
- 数据统计：按指定日期统计入库、出库、滞留率和小时高峰
- SQL 对象：查看表、视图、过程、函数、触发器和索引

/*
  题目15：校园快递驿站包裹管理系统
  脚本作用：创建 courierservice 数据库核心表、主键、外键、字段约束和索引。
  执行位置：DataGrip 查询控制台，连接 courierservice@localhost 后执行。

  评分细则对应：
  1. 数据库、表、视图等的设计与实现：本脚本负责数据库和表。
  2. 表中 PK、FK 设计合理：每个业务实体均设置主键，跨实体关系均设置外键。
  3. 根据字段增加约束：手机号、身份证、取件码、状态、数量、金额等字段均有 CHECK/UNIQUE 约束。
*/

SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS courierservice
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;
USE courierservice;

-- 快递公司基础信息：覆盖顺丰、中通、圆通、韵达、申通、京东、EMS 等合作品牌。
CREATE TABLE IF NOT EXISTS courier_company (
  company_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '快递公司主键',
  company_code VARCHAR(20) NOT NULL COMMENT '快递公司编码，如 SF/ZTO/YTO',
  company_name VARCHAR(40) NOT NULL COMMENT '快递公司名称，如顺丰、中通、圆通',
  service_phone VARCHAR(20) NULL COMMENT '客服电话或驿站对接电话',
  enabled TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否启用：1启用，0停用',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (company_id),
  UNIQUE KEY uk_courier_company_code (company_code),
  UNIQUE KEY uk_courier_company_name (company_name),
  CONSTRAINT chk_courier_company_enabled CHECK (enabled IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='快递公司';

-- 运单号前缀识别规则：用于入库时根据扫描到的快递单号自动识别快递公司。
CREATE TABLE IF NOT EXISTS company_tracking_rule (
  rule_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '识别规则主键',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '所属快递公司',
  tracking_prefix VARCHAR(20) NOT NULL COMMENT '运单号前缀，如 SF、ZTO、JD',
  priority INT NOT NULL DEFAULT 100 COMMENT '识别优先级，数字越小越优先',
  remark VARCHAR(200) NULL COMMENT '规则说明',
  PRIMARY KEY (rule_id),
  UNIQUE KEY uk_tracking_rule_prefix (tracking_prefix),
  KEY idx_tracking_rule_company (company_id),
  CONSTRAINT fk_tracking_rule_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_tracking_rule_priority CHECK (priority >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='运单号识别规则';

-- 快递员信息：用于问题件联系、滞留退回通知和揽收交接。
CREATE TABLE IF NOT EXISTS courier_staff (
  courier_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '快递员主键',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '所属快递公司',
  staff_no VARCHAR(30) NOT NULL COMMENT '快递员工号',
  staff_name VARCHAR(50) NOT NULL COMMENT '快递员姓名',
  phone VARCHAR(20) NOT NULL COMMENT '快递员手机号',
  id_card_no VARCHAR(18) NULL COMMENT '身份证号，用于交接核验',
  enabled TINYINT(1) NOT NULL DEFAULT 1 COMMENT '是否在职或可用',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (courier_id),
  UNIQUE KEY uk_courier_staff_company_no (company_id, staff_no),
  UNIQUE KEY uk_courier_staff_phone (phone),
  KEY idx_courier_staff_company (company_id),
  CONSTRAINT fk_courier_staff_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_courier_staff_phone CHECK (phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_courier_staff_id_card CHECK (id_card_no IS NULL OR id_card_no REGEXP '^[0-9]{17}[0-9Xx]$'),
  CONSTRAINT chk_courier_staff_enabled CHECK (enabled IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='快递员';

-- 校园用户：包裹收件人和寄件人均可记录在此表。
CREATE TABLE IF NOT EXISTS station_user (
  user_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '用户主键',
  campus_no VARCHAR(30) NULL COMMENT '学号/工号/校园卡号',
  user_name VARCHAR(50) NOT NULL COMMENT '用户姓名',
  phone VARCHAR(20) NOT NULL COMMENT '用户手机号',
  id_card_no VARCHAR(18) NULL COMMENT '身份证号，用于取件或代取核验',
  user_type VARCHAR(20) NOT NULL DEFAULT 'STUDENT' COMMENT '用户类型：学生/教职工/其他',
  wechat_openid VARCHAR(80) NULL COMMENT '微信通知标识',
  status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' COMMENT '用户状态',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (user_id),
  UNIQUE KEY uk_station_user_phone (phone),
  UNIQUE KEY uk_station_user_campus_no (campus_no),
  CONSTRAINT chk_station_user_phone CHECK (phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_station_user_id_card CHECK (id_card_no IS NULL OR id_card_no REGEXP '^[0-9]{17}[0-9Xx]$'),
  CONSTRAINT chk_station_user_type CHECK (user_type IN ('STUDENT', 'TEACHER', 'STAFF', 'OTHER')),
  CONSTRAINT chk_station_user_status CHECK (status IN ('ACTIVE', 'DISABLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='校园用户';

-- 货架库位：以 A-01-02 表示 A区01架02层，current_quantity 用于实时库存。
CREATE TABLE IF NOT EXISTS shelf_location (
  shelf_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '货架库位主键',
  area_code CHAR(1) NOT NULL COMMENT '区域编码，如 A/B/C',
  shelf_no INT UNSIGNED NOT NULL COMMENT '货架编号，如 01',
  level_no INT UNSIGNED NOT NULL COMMENT '层号，如 02',
  shelf_code VARCHAR(20)
    GENERATED ALWAYS AS (CONCAT(area_code, '-', LPAD(shelf_no, 2, '0'), '-', LPAD(level_no, 2, '0'))) STORED
    COMMENT '库位编码，如 A-01-02',
  capacity INT UNSIGNED NOT NULL DEFAULT 80 COMMENT '库位容量',
  current_quantity INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '当前在库数量',
  status VARCHAR(20) NOT NULL DEFAULT 'AVAILABLE' COMMENT '库位状态',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (shelf_id),
  UNIQUE KEY uk_shelf_location_position (area_code, shelf_no, level_no),
  UNIQUE KEY uk_shelf_location_code (shelf_code),
  KEY idx_shelf_location_area (area_code),
  CONSTRAINT chk_shelf_location_area CHECK (area_code REGEXP '^[A-Z]$'),
  CONSTRAINT chk_shelf_location_no CHECK (shelf_no BETWEEN 1 AND 99),
  CONSTRAINT chk_shelf_location_level CHECK (level_no BETWEEN 1 AND 99),
  CONSTRAINT chk_shelf_location_capacity CHECK (capacity > 0),
  CONSTRAINT chk_shelf_location_quantity CHECK (current_quantity <= capacity),
  CONSTRAINT chk_shelf_location_status CHECK (status IN ('AVAILABLE', 'FULL', 'DISABLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='货架库位';

-- 每个库位独立维护四位流水号，用于生成 A-01-02-0156 形式的取件码。
CREATE TABLE IF NOT EXISTS pickup_code_sequence (
  shelf_id BIGINT UNSIGNED NOT NULL COMMENT '货架库位',
  next_no INT UNSIGNED NOT NULL DEFAULT 1 COMMENT '下一个四位流水号',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (shelf_id),
  CONSTRAINT fk_pickup_code_sequence_shelf
    FOREIGN KEY (shelf_id) REFERENCES shelf_location (shelf_id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT chk_pickup_code_sequence_next CHECK (next_no BETWEEN 1 AND 10000)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='取件码流水';

-- 包裹主表：记录入库、取件码、货架、出库时效、滞留状态等核心信息。
CREATE TABLE IF NOT EXISTS packages (
  package_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '包裹主键',
  tracking_no VARCHAR(64) NOT NULL COMMENT '快递单号',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '快递公司',
  recipient_user_id BIGINT UNSIGNED NOT NULL COMMENT '收件用户',
  shelf_id BIGINT UNSIGNED NOT NULL COMMENT '当前货架库位',
  recipient_name VARCHAR(50) NOT NULL COMMENT '收件人姓名快照',
  recipient_phone VARCHAR(20) NOT NULL COMMENT '收件人手机号快照',
  sender_name VARCHAR(50) NULL COMMENT '发件人姓名',
  sender_phone VARCHAR(20) NULL COMMENT '发件人手机号',
  pickup_code VARCHAR(32) NOT NULL COMMENT '唯一取件码，如 A-01-02-0156',
  status VARCHAR(20) NOT NULL DEFAULT 'IN_STOCK' COMMENT '包裹状态',
  issue_flag TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否问题件',
  inbound_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '入库时间',
  outbound_time DATETIME NULL COMMENT '出库时间',
  pickup_duration_minutes INT UNSIGNED NULL COMMENT '取件时效：入库到出库的分钟差',
  reminder_sent_at DATETIME NULL COMMENT '3天未取二次提醒时间',
  stale_marked_at DATETIME NULL COMMENT '滞留标记时间',
  return_notice_generated_at DATETIME NULL COMMENT '退回通知生成时间',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (package_id),
  UNIQUE KEY uk_packages_tracking_no (tracking_no),
  UNIQUE KEY uk_packages_pickup_code (pickup_code),
  KEY idx_packages_inbound_time (inbound_time),
  KEY idx_packages_company_inbound (company_id, inbound_time),
  KEY idx_packages_company_outbound (company_id, outbound_time),
  KEY idx_packages_status_inbound (status, inbound_time),
  KEY idx_packages_user_status (recipient_user_id, status),
  KEY idx_packages_shelf_status (shelf_id, status),
  CONSTRAINT fk_packages_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_packages_recipient_user
    FOREIGN KEY (recipient_user_id) REFERENCES station_user (user_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_packages_shelf
    FOREIGN KEY (shelf_id) REFERENCES shelf_location (shelf_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_packages_recipient_phone CHECK (recipient_phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_packages_sender_phone CHECK (sender_phone IS NULL OR sender_phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_packages_pickup_code CHECK (pickup_code REGEXP '^[A-Z]-[0-9]{2}-[0-9]{2}-[0-9]{4}$'),
  CONSTRAINT chk_packages_status CHECK (status IN ('IN_STOCK', 'PICKED_UP', 'STALE', 'RETURN_PENDING', 'RETURNED', 'PROBLEM', 'LOST')),
  CONSTRAINT chk_packages_issue_flag CHECK (issue_flag IN (0, 1)),
  CONSTRAINT chk_packages_outbound_time CHECK (outbound_time IS NULL OR outbound_time >= inbound_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='包裹';

-- 库存变动日志：触发器自动写入，便于核对货架库存变化。
CREATE TABLE IF NOT EXISTS inventory_log (
  inventory_log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '库存日志主键',
  package_id BIGINT UNSIGNED NOT NULL COMMENT '关联包裹',
  shelf_id BIGINT UNSIGNED NOT NULL COMMENT '关联库位',
  operation_type VARCHAR(30) NOT NULL COMMENT '库存操作类型',
  quantity_change INT NOT NULL COMMENT '数量变化，入库为正，出库为负',
  before_quantity INT UNSIGNED NOT NULL COMMENT '操作前数量',
  after_quantity INT UNSIGNED NOT NULL COMMENT '操作后数量',
  operation_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
  remark VARCHAR(200) NULL COMMENT '备注',
  PRIMARY KEY (inventory_log_id),
  KEY idx_inventory_log_package (package_id),
  KEY idx_inventory_log_shelf_time (shelf_id, operation_time),
  CONSTRAINT fk_inventory_log_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_inventory_log_shelf
    FOREIGN KEY (shelf_id) REFERENCES shelf_location (shelf_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_inventory_log_operation CHECK (operation_type IN ('INBOUND', 'OUTBOUND_PICKUP', 'RETURN_OUT', 'MOVE_OUT', 'MOVE_IN', 'ADJUST')),
  CONSTRAINT chk_inventory_log_quantity CHECK (after_quantity >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='库存变动日志';

-- 取件登记：支持本人取件和代取，代取必须记录并校验双方身份信息。
CREATE TABLE IF NOT EXISTS pickup_record (
  pickup_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '取件登记主键',
  package_id BIGINT UNSIGNED NOT NULL COMMENT '关联包裹',
  actual_pickup_user_id BIGINT UNSIGNED NULL COMMENT '实际取件用户，代取时可为空',
  pickup_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '取件时间',
  verification_type VARCHAR(20) NOT NULL COMMENT '核验方式：取件码/扫码/身份证/手机号',
  is_proxy TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否代取',
  proxy_name VARCHAR(50) NULL COMMENT '代取人姓名',
  proxy_phone VARCHAR(20) NULL COMMENT '代取人手机号',
  proxy_id_card_no VARCHAR(18) NULL COMMENT '代取人身份证号',
  verified_recipient_identity TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已核验收件人身份',
  verified_proxy_identity TINYINT(1) NOT NULL DEFAULT 0 COMMENT '是否已核验代取人身份',
  operator_name VARCHAR(50) NOT NULL COMMENT '驿站操作员',
  remark VARCHAR(200) NULL COMMENT '备注',
  PRIMARY KEY (pickup_id),
  UNIQUE KEY uk_pickup_record_package (package_id),
  KEY idx_pickup_record_time (pickup_time),
  KEY idx_pickup_record_actual_user (actual_pickup_user_id),
  CONSTRAINT fk_pickup_record_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_pickup_record_actual_user
    FOREIGN KEY (actual_pickup_user_id) REFERENCES station_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_pickup_record_verification CHECK (verification_type IN ('PICKUP_CODE', 'SCAN_CODE', 'ID_CARD', 'PHONE')),
  CONSTRAINT chk_pickup_record_proxy CHECK (is_proxy IN (0, 1)),
  CONSTRAINT chk_pickup_record_proxy_phone CHECK (proxy_phone IS NULL OR proxy_phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_pickup_record_proxy_id CHECK (proxy_id_card_no IS NULL OR proxy_id_card_no REGEXP '^[0-9]{17}[0-9Xx]$'),
  CONSTRAINT chk_pickup_record_verified CHECK (verified_recipient_identity IN (0, 1) AND verified_proxy_identity IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='取件登记';

-- 通知表：用于入库取件通知、3天未取二次提醒、退回通知、问题件通知。
CREATE TABLE IF NOT EXISTS notification (
  notification_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '通知主键',
  package_id BIGINT UNSIGNED NULL COMMENT '关联包裹',
  user_id BIGINT UNSIGNED NULL COMMENT '接收用户',
  channel VARCHAR(20) NOT NULL COMMENT '通知渠道：短信/微信/系统',
  notification_type VARCHAR(30) NOT NULL COMMENT '通知类型',
  target VARCHAR(100) NOT NULL COMMENT '通知目标，如手机号或微信 openid',
  content VARCHAR(500) NOT NULL COMMENT '通知内容',
  status VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT '发送状态',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  sent_at DATETIME NULL COMMENT '发送时间',
  fail_reason VARCHAR(200) NULL COMMENT '失败原因',
  PRIMARY KEY (notification_id),
  UNIQUE KEY uk_notification_once (package_id, notification_type, channel),
  KEY idx_notification_user_status (user_id, status),
  KEY idx_notification_created_at (created_at),
  CONSTRAINT fk_notification_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_notification_user
    FOREIGN KEY (user_id) REFERENCES station_user (user_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_notification_channel CHECK (channel IN ('SMS', 'WECHAT', 'SYSTEM')),
  CONSTRAINT chk_notification_type CHECK (notification_type IN ('PICKUP_NOTICE', 'SECOND_REMINDER', 'RETURN_NOTICE', 'PROBLEM_NOTICE', 'SHIPMENT_NOTICE')),
  CONSTRAINT chk_notification_status CHECK (status IN ('PENDING', 'SENT', 'FAILED', 'CANCELLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='通知';

-- 退回通知：包裹超过 7 天未取后由触发器自动生成，用于通知快递员退回处理。
CREATE TABLE IF NOT EXISTS return_notice (
  return_notice_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '退回通知主键',
  notice_no VARCHAR(40) NOT NULL COMMENT '退回通知编号',
  package_id BIGINT UNSIGNED NOT NULL COMMENT '关联包裹',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '快递公司',
  courier_id BIGINT UNSIGNED NULL COMMENT '负责快递员',
  reason VARCHAR(200) NOT NULL COMMENT '退回原因',
  notice_status VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT '通知状态',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  confirmed_at DATETIME NULL COMMENT '确认时间',
  PRIMARY KEY (return_notice_id),
  UNIQUE KEY uk_return_notice_no (notice_no),
  UNIQUE KEY uk_return_notice_package (package_id),
  KEY idx_return_notice_company_status (company_id, notice_status),
  CONSTRAINT fk_return_notice_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_return_notice_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_return_notice_courier
    FOREIGN KEY (courier_id) REFERENCES courier_staff (courier_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_return_notice_status CHECK (notice_status IN ('PENDING', 'CONFIRMED', 'HANDED_OVER', 'CANCELLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='滞留退回通知';

-- 问题件登记：覆盖破损件、错分件、无头件等，并跟踪处理结果。
CREATE TABLE IF NOT EXISTS issue_ticket (
  issue_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '问题件主键',
  issue_no VARCHAR(40) NOT NULL COMMENT '问题件编号',
  package_id BIGINT UNSIGNED NULL COMMENT '关联包裹，无头件可暂为空',
  issue_type VARCHAR(30) NOT NULL COMMENT '问题类型',
  reporter_name VARCHAR(50) NOT NULL COMMENT '登记人',
  responsible_courier_id BIGINT UNSIGNED NULL COMMENT '负责处理快递员',
  contact_target VARCHAR(20) NOT NULL COMMENT '联系对象：快递员/发件人/收件人',
  description VARCHAR(500) NOT NULL COMMENT '问题描述',
  process_status VARCHAR(30) NOT NULL DEFAULT 'REGISTERED' COMMENT '处理状态',
  process_result VARCHAR(500) NULL COMMENT '处理结果',
  opened_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '登记时间',
  resolved_at DATETIME NULL COMMENT '解决时间',
  PRIMARY KEY (issue_id),
  UNIQUE KEY uk_issue_ticket_no (issue_no),
  KEY idx_issue_ticket_package (package_id),
  KEY idx_issue_ticket_status (process_status),
  CONSTRAINT fk_issue_ticket_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT fk_issue_ticket_courier
    FOREIGN KEY (responsible_courier_id) REFERENCES courier_staff (courier_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_issue_ticket_type CHECK (issue_type IN ('DAMAGED', 'MIS_SORTED', 'NO_HEAD', 'LOST', 'OTHER')),
  CONSTRAINT chk_issue_ticket_contact CHECK (contact_target IN ('COURIER', 'SENDER', 'RECIPIENT')),
  CONSTRAINT chk_issue_ticket_status CHECK (process_status IN ('REGISTERED', 'CONTACTED', 'PROCESSING', 'RESOLVED', 'CLOSED')),
  CONSTRAINT chk_issue_ticket_resolved_time CHECK (resolved_at IS NULL OR resolved_at >= opened_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='问题件';

-- 寄件服务订单：覆盖用户下单、称重计费、打印面单、快递公司揽收交接。
CREATE TABLE IF NOT EXISTS shipment_order (
  shipment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '寄件订单主键',
  order_no VARCHAR(40) NOT NULL COMMENT '寄件订单号',
  sender_user_id BIGINT UNSIGNED NOT NULL COMMENT '寄件用户',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '承运快递公司',
  sender_name VARCHAR(50) NOT NULL COMMENT '寄件人姓名',
  sender_phone VARCHAR(20) NOT NULL COMMENT '寄件人手机号',
  recipient_name VARCHAR(50) NOT NULL COMMENT '收件人姓名',
  recipient_phone VARCHAR(20) NOT NULL COMMENT '收件人手机号',
  recipient_address VARCHAR(300) NOT NULL COMMENT '收件地址',
  weight_kg DECIMAL(10, 2) NULL COMMENT '称重重量 kg',
  fee_amount DECIMAL(10, 2) NULL COMMENT '计费金额',
  waybill_no VARCHAR(64) NULL COMMENT '打印后的面单号',
  order_status VARCHAR(30) NOT NULL DEFAULT 'CREATED' COMMENT '订单状态',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '下单时间',
  paid_at DATETIME NULL COMMENT '支付时间',
  label_printed_at DATETIME NULL COMMENT '面单打印时间',
  handed_over_at DATETIME NULL COMMENT '快递公司揽收交接时间',
  PRIMARY KEY (shipment_id),
  UNIQUE KEY uk_shipment_order_no (order_no),
  UNIQUE KEY uk_shipment_waybill_no (waybill_no),
  KEY idx_shipment_sender_time (sender_user_id, created_at),
  KEY idx_shipment_company_status (company_id, order_status),
  CONSTRAINT fk_shipment_sender_user
    FOREIGN KEY (sender_user_id) REFERENCES station_user (user_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_shipment_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT chk_shipment_sender_phone CHECK (sender_phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_shipment_recipient_phone CHECK (recipient_phone REGEXP '^1[0-9]{10}$'),
  CONSTRAINT chk_shipment_weight CHECK (weight_kg IS NULL OR weight_kg > 0),
  CONSTRAINT chk_shipment_fee CHECK (fee_amount IS NULL OR fee_amount >= 0),
  CONSTRAINT chk_shipment_status CHECK (order_status IN ('CREATED', 'WEIGHED', 'PAID', 'LABEL_PRINTED', 'HANDED_OVER', 'CANCELLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='寄件订单';

-- 交接批次：记录滞留退回包裹或寄件订单与快递公司的交接。
CREATE TABLE IF NOT EXISTS handover_record (
  handover_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '交接批次主键',
  company_id BIGINT UNSIGNED NOT NULL COMMENT '交接快递公司',
  courier_id BIGINT UNSIGNED NULL COMMENT '交接快递员',
  handover_type VARCHAR(30) NOT NULL COMMENT '交接类型',
  handover_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '交接时间',
  operator_name VARCHAR(50) NOT NULL COMMENT '驿站操作员',
  package_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '退回包裹数量',
  shipment_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '寄件订单数量',
  remark VARCHAR(200) NULL COMMENT '备注',
  PRIMARY KEY (handover_id),
  KEY idx_handover_company_time (company_id, handover_time),
  CONSTRAINT fk_handover_company
    FOREIGN KEY (company_id) REFERENCES courier_company (company_id)
    ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT fk_handover_courier
    FOREIGN KEY (courier_id) REFERENCES courier_staff (courier_id)
    ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT chk_handover_type CHECK (handover_type IN ('RETURN_PACKAGE', 'SHIPMENT_PICKUP', 'MIXED')),
  CONSTRAINT chk_handover_counts CHECK (package_count + shipment_count > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交接批次';

-- 交接明细：一个批次可以包含退回包裹和寄件订单。
CREATE TABLE IF NOT EXISTS handover_item (
  handover_item_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT COMMENT '交接明细主键',
  handover_id BIGINT UNSIGNED NOT NULL COMMENT '交接批次',
  item_type VARCHAR(30) NOT NULL COMMENT '明细类型',
  package_id BIGINT UNSIGNED NULL COMMENT '退回包裹',
  shipment_id BIGINT UNSIGNED NULL COMMENT '寄件订单',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (handover_item_id),
  UNIQUE KEY uk_handover_package (package_id),
  UNIQUE KEY uk_handover_shipment (shipment_id),
  KEY idx_handover_item_batch (handover_id),
  CONSTRAINT fk_handover_item_batch
    FOREIGN KEY (handover_id) REFERENCES handover_record (handover_id)
    ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT fk_handover_item_package
    FOREIGN KEY (package_id) REFERENCES packages (package_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT fk_handover_item_shipment
    FOREIGN KEY (shipment_id) REFERENCES shipment_order (shipment_id)
    ON UPDATE RESTRICT ON DELETE RESTRICT,
  CONSTRAINT chk_handover_item_type CHECK (item_type IN ('PACKAGE_RETURN', 'SHIPMENT')),
  CONSTRAINT chk_handover_item_ref CHECK (
    (item_type = 'PACKAGE_RETURN' AND package_id IS NOT NULL AND shipment_id IS NULL)
    OR
    (item_type = 'SHIPMENT' AND shipment_id IS NOT NULL AND package_id IS NULL)
  )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='交接明细';

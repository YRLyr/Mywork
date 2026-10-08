/*
  题目15：校园快递驿站包裹管理系统
  脚本作用：初始化基础数据，并提供数据库核心实现的验收查询。
  执行顺序：01_schema.sql -> 02_programmability.sql -> 03_seed_and_verification.sql。

  注意：
  1. 本脚本是演示和验收用，不是最终性能测试数据集。
  2. 若后续报告要求“每表不少于30条测试数据”，可以在本脚本基础上继续扩充批量数据。
*/

SET NAMES utf8mb4;
USE courierservice;

-- 1. 合作快递品牌：严格覆盖题目列出的顺丰、中通、圆通、韵达、申通、京东、EMS。
INSERT INTO courier_company (company_code, company_name, service_phone, enabled)
VALUES
  ('SF', '顺丰', '95338', 1),
  ('ZTO', '中通', '95311', 1),
  ('YTO', '圆通', '95554', 1),
  ('YD', '韵达', '95546', 1),
  ('STO', '申通', '95543', 1),
  ('JD', '京东', '950616', 1),
  ('EMS', 'EMS', '11183', 1)
ON DUPLICATE KEY UPDATE
  company_name = VALUES(company_name),
  service_phone = VALUES(service_phone),
  enabled = VALUES(enabled);

-- 2. 运单号识别规则：入库过程会根据这些前缀自动识别快递公司。
INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'SF', 1, '顺丰常用运单前缀' FROM courier_company WHERE company_code = 'SF'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'ZTO', 1, '中通常用运单前缀' FROM courier_company WHERE company_code = 'ZTO'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'YTO', 1, '圆通常用运单前缀' FROM courier_company WHERE company_code = 'YTO'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'YD', 1, '韵达常用运单前缀' FROM courier_company WHERE company_code = 'YD'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'STO', 1, '申通常用运单前缀' FROM courier_company WHERE company_code = 'STO'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'JD', 1, '京东常用运单前缀' FROM courier_company WHERE company_code = 'JD'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

INSERT INTO company_tracking_rule (company_id, tracking_prefix, priority, remark)
SELECT company_id, 'EMS', 1, 'EMS常用运单前缀' FROM courier_company WHERE company_code = 'EMS'
ON DUPLICATE KEY UPDATE company_id = VALUES(company_id), priority = VALUES(priority), remark = VALUES(remark);

-- 3. 快递员：用于问题件联系、滞留退回处理、寄件揽收交接。
INSERT INTO courier_staff (company_id, staff_no, staff_name, phone, id_card_no, enabled)
SELECT company_id, 'SF001', '顺丰快递员A', '13100000001', NULL, 1 FROM courier_company WHERE company_code = 'SF'
ON DUPLICATE KEY UPDATE staff_name = VALUES(staff_name), phone = VALUES(phone), enabled = VALUES(enabled);

INSERT INTO courier_staff (company_id, staff_no, staff_name, phone, id_card_no, enabled)
SELECT company_id, 'ZTO001', '中通快递员A', '13100000002', NULL, 1 FROM courier_company WHERE company_code = 'ZTO'
ON DUPLICATE KEY UPDATE staff_name = VALUES(staff_name), phone = VALUES(phone), enabled = VALUES(enabled);

INSERT INTO courier_staff (company_id, staff_no, staff_name, phone, id_card_no, enabled)
SELECT company_id, 'YTO001', '圆通快递员A', '13100000003', NULL, 1 FROM courier_company WHERE company_code = 'YTO'
ON DUPLICATE KEY UPDATE staff_name = VALUES(staff_name), phone = VALUES(phone), enabled = VALUES(enabled);

-- 4. 货架库位：示例为 A/B 两区，每区 2 架，每架 3 层。
INSERT INTO shelf_location (area_code, shelf_no, level_no, capacity, status)
VALUES
  ('A', 1, 1, 80, 'AVAILABLE'),
  ('A', 1, 2, 80, 'AVAILABLE'),
  ('A', 1, 3, 80, 'AVAILABLE'),
  ('A', 2, 1, 80, 'AVAILABLE'),
  ('A', 2, 2, 80, 'AVAILABLE'),
  ('A', 2, 3, 80, 'AVAILABLE'),
  ('B', 1, 1, 80, 'AVAILABLE'),
  ('B', 1, 2, 80, 'AVAILABLE'),
  ('B', 1, 3, 80, 'AVAILABLE'),
  ('B', 2, 1, 80, 'AVAILABLE'),
  ('B', 2, 2, 80, 'AVAILABLE'),
  ('B', 2, 3, 80, 'AVAILABLE')
ON DUPLICATE KEY UPDATE
  capacity = VALUES(capacity),
  status = VALUES(status);

-- 5. 校园用户：用于收件、取件、寄件。
INSERT INTO station_user (campus_no, user_name, phone, id_card_no, user_type, wechat_openid, status)
VALUES
  ('20260001', '张三', '13800138001', NULL, 'STUDENT', 'wx_zhangsan', 'ACTIVE'),
  ('20260002', '李四', '13800138002', NULL, 'STUDENT', 'wx_lisi', 'ACTIVE'),
  ('T2026001', '王老师', '13800138003', NULL, 'TEACHER', 'wx_wanglaoshi', 'ACTIVE'),
  ('S2026001', '赵管理员', '13800138004', NULL, 'STAFF', 'wx_zhaoguanli', 'ACTIVE')
ON DUPLICATE KEY UPDATE
  user_name = VALUES(user_name),
  user_type = VALUES(user_type),
  wechat_openid = VALUES(wechat_openid),
  status = VALUES(status);

DELIMITER $$

DROP PROCEDURE IF EXISTS sp_seed_demo_packages $$
CREATE PROCEDURE sp_seed_demo_packages()
BEGIN
  /*
    演示数据过程：
    1. 调用正式入库过程生成包裹、取件码、库存日志、通知；
    2. 构造一个超过 7 天未取包裹，验证滞留扫描与退回通知；
    3. 构造一个已取件包裹，验证出库库存与取件时效；
    4. 构造一个问题件，验证问题件登记和通知。
  */
  DECLARE v_pickup_code VARCHAR(32) DEFAULT NULL;
  DECLARE v_package_id BIGINT UNSIGNED DEFAULT NULL;

  IF NOT EXISTS (SELECT 1 FROM packages WHERE tracking_no = 'SF202606130001') THEN
    CALL sp_register_inbound_package('SF202606130001', '张三', '13800138001', '校外发件人A', '13900139001', '测试管理员');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM packages WHERE tracking_no = 'ZTO202606130001') THEN
    CALL sp_register_inbound_package('ZTO202606130001', '李四', '13800138002', '校外发件人B', '13900139002', '测试管理员');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM packages WHERE tracking_no = 'YTO202606130001') THEN
    CALL sp_register_inbound_package('YTO202606130001', '王老师', '13800138003', '校外发件人C', '13900139003', '测试管理员');
  END IF;

  IF NOT EXISTS (SELECT 1 FROM packages WHERE tracking_no = 'JD202606130001') THEN
    CALL sp_register_inbound_package('JD202606130001', '张三', '13800138001', '校外发件人D', '13900139004', '测试管理员');
  END IF;

  -- 将顺丰包裹模拟为 8 天前入库，之后调用滞留扫描，触发退回通知。
  UPDATE packages
  SET inbound_time = NOW() - INTERVAL 8 DAY
  WHERE tracking_no = 'SF202606130001'
    AND status = 'IN_STOCK';

  CALL sp_mark_overdue_packages();

  -- 将中通包裹模拟为正常取件出库。
  SELECT package_id, pickup_code
    INTO v_package_id, v_pickup_code
  FROM packages
  WHERE tracking_no = 'ZTO202606130001'
  LIMIT 1;

  IF v_package_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM pickup_record WHERE package_id = v_package_id) THEN
    CALL sp_confirm_package_pickup(
      v_pickup_code,
      '13800138002',
      'PICKUP_CODE',
      0,
      NULL,
      NULL,
      NULL,
      1,
      0,
      '测试管理员'
    );
  END IF;

  -- 将圆通包裹登记为破损件，验证问题件处理链路。
  SELECT package_id
    INTO v_package_id
  FROM packages
  WHERE tracking_no = 'YTO202606130001'
  LIMIT 1;

  IF v_package_id IS NOT NULL
     AND NOT EXISTS (SELECT 1 FROM issue_ticket WHERE issue_no = 'ISSUE-DEMO-001') THEN
    INSERT INTO issue_ticket (
      issue_no, package_id, issue_type, reporter_name,
      responsible_courier_id, contact_target, description, process_status
    )
    SELECT
      'ISSUE-DEMO-001',
      v_package_id,
      'DAMAGED',
      '测试管理员',
      cs.courier_id,
      'COURIER',
      '演示数据：外包装破损，需联系快递员确认处理方案。',
      'REGISTERED'
    FROM courier_staff cs
    JOIN courier_company c ON c.company_id = cs.company_id
    WHERE c.company_code = 'YTO'
    LIMIT 1;
  END IF;
END $$

DELIMITER ;

CALL sp_seed_demo_packages();
DROP PROCEDURE IF EXISTS sp_seed_demo_packages;

-- 6. 寄件服务演示订单：验证用户寄件下单、称重计费、面单、揽收交接数据结构。
INSERT INTO shipment_order (
  order_no, sender_user_id, company_id,
  sender_name, sender_phone, recipient_name, recipient_phone, recipient_address,
  weight_kg, fee_amount, waybill_no, order_status, paid_at, label_printed_at
)
SELECT
  'SO202606130001',
  u.user_id,
  c.company_id,
  u.user_name,
  u.phone,
  '收件人甲',
  '13700137001',
  '上海市示例路100号',
  1.25,
  12.00,
  'SFOUT202606130001',
  'LABEL_PRINTED',
  NOW(),
  NOW()
FROM station_user u
JOIN courier_company c ON c.company_code = 'SF'
WHERE u.phone = '13800138001'
ON DUPLICATE KEY UPDATE
  weight_kg = VALUES(weight_kg),
  fee_amount = VALUES(fee_amount),
  order_status = VALUES(order_status),
  paid_at = VALUES(paid_at),
  label_printed_at = VALUES(label_printed_at);

-- 7. 验收查询：在 DataGrip 中执行本脚本后查看以下结果集。

-- 验收点 A：基础数据是否完整。
SELECT 'courier_company' AS table_name, COUNT(*) AS row_count FROM courier_company
UNION ALL
SELECT 'company_tracking_rule', COUNT(*) FROM company_tracking_rule
UNION ALL
SELECT 'shelf_location', COUNT(*) FROM shelf_location
UNION ALL
SELECT 'station_user', COUNT(*) FROM station_user
UNION ALL
SELECT 'packages', COUNT(*) FROM packages
UNION ALL
SELECT 'notification', COUNT(*) FROM notification
UNION ALL
SELECT 'inventory_log', COUNT(*) FROM inventory_log;

-- 验收点 B：当前在库包裹实时数量视图。
SELECT * FROM v_current_inventory_count ORDER BY company_id;

-- 验收点 C：货架区域和库位占用率视图。
SELECT * FROM v_shelf_area_occupancy ORDER BY area_code;
SELECT * FROM v_shelf_location_occupancy ORDER BY area_code, shelf_no, level_no;

-- 验收点 D：用户待取包裹清单视图，包含滞留天数和处理状态函数结果。
SELECT * FROM v_user_pending_packages ORDER BY inbound_time;

-- 验收点 E：函数单独验证。
SELECT
  tracking_no,
  pickup_code,
  inbound_time,
  fn_retention_days(inbound_time, NOW()) AS retention_days,
  fn_retention_status(inbound_time, NOW()) AS retention_status,
  status
FROM packages
ORDER BY package_id;

-- 验收点 F：指定日期快递公司统计和高峰时段分析，返回两个结果集。
CALL sp_stat_daily_company(CURRENT_DATE());

-- 验收点 G：取件码唯一索引、入库时间索引已按题目要求创建。
SHOW INDEX FROM packages WHERE Key_name IN ('uk_packages_pickup_code', 'idx_packages_inbound_time');

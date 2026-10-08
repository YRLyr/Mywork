/*
  题目15：校园快递驿站包裹管理系统
  脚本作用：创建函数、存储过程、触发器、视图和定时事件。
  执行顺序：必须先执行 01_schema.sql，再执行本脚本。

  题目要求对应：
  1. 存储过程：统计指定日期各快递公司入库量、出库量、滞留量、滞留率，并分析每小时高峰处理量。
  2. 触发器：取件出库时自动更新货架库存并计算取件时效；包裹滞留超过 7 天时自动生成退回通知。
  3. 视图：当前在库包裹数量、货架区域占用率、用户待取包裹清单。
  4. 函数：根据入库时间和当前时间计算滞留天数，并返回正常/即将滞留/已滞留/需退回状态。

  说明：MySQL 触发器不能仅因时间流逝自动触发，所以本脚本同时创建定时事件；
  定时事件负责周期性更新 3 天提醒和 7 天滞留状态，状态变化再触发退回通知生成。
  若定时事件需要自动运行，请使用有权限的账号执行：SET GLOBAL event_scheduler = ON;
*/

SET NAMES utf8mb4;
USE courierservice;

DELIMITER $$

DROP FUNCTION IF EXISTS fn_retention_days $$
CREATE FUNCTION fn_retention_days(
  p_inbound_time DATETIME,
  p_current_time DATETIME
) RETURNS INT
DETERMINISTIC
NO SQL
BEGIN
  /*
    根据入库时间和当前时间计算完整滞留天数。
    负数场景按 0 处理，避免测试数据时间异常导致统计出错。
  */
  IF p_inbound_time IS NULL OR p_current_time IS NULL THEN
    RETURN NULL;
  END IF;

  RETURN GREATEST(0, TIMESTAMPDIFF(DAY, p_inbound_time, p_current_time));
END $$

DROP FUNCTION IF EXISTS fn_retention_status $$
CREATE FUNCTION fn_retention_status(
  p_inbound_time DATETIME,
  p_current_time DATETIME
) RETURNS VARCHAR(20)
DETERMINISTIC
NO SQL
BEGIN
  /*
    状态规则严格对应题目：
    3 天未取需要二次提醒，所以 3-6 天为“即将滞留”；
    超过 7 天未取需要通知退回，所以大于 7 天为“需退回”。
  */
  DECLARE v_days INT DEFAULT NULL;

  SET v_days = fn_retention_days(p_inbound_time, p_current_time);

  IF v_days IS NULL THEN
    RETURN '未知';
  ELSEIF v_days < 3 THEN
    RETURN '正常';
  ELSEIF v_days < 7 THEN
    RETURN '即将滞留';
  ELSEIF v_days = 7 THEN
    RETURN '已滞留';
  ELSE
    RETURN '需退回';
  END IF;
END $$

DROP PROCEDURE IF EXISTS sp_register_inbound_package $$
CREATE PROCEDURE sp_register_inbound_package(
  IN p_tracking_no VARCHAR(64),
  IN p_recipient_name VARCHAR(50),
  IN p_recipient_phone VARCHAR(20),
  IN p_sender_name VARCHAR(50),
  IN p_sender_phone VARCHAR(20),
  IN p_operator_name VARCHAR(50)
)
BEGIN
  /*
    包裹入库过程：
    1. 根据运单号前缀自动识别快递公司；
    2. 自动创建或复用收件用户；
    3. 自动选择仍有容量的货架库位；
    4. 生成 A-01-02-0156 形式的唯一取件码；
    5. 插入包裹后由触发器自动更新库存并生成短信/微信取件通知。
  */
  DECLARE v_company_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_user_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_shelf_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_area_code CHAR(1) DEFAULT NULL;
  DECLARE v_shelf_no INT UNSIGNED DEFAULT NULL;
  DECLARE v_level_no INT UNSIGNED DEFAULT NULL;
  DECLARE v_next_no INT UNSIGNED DEFAULT NULL;
  DECLARE v_pickup_code VARCHAR(32) DEFAULT NULL;
  DECLARE v_package_id BIGINT UNSIGNED DEFAULT NULL;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;

  IF p_tracking_no IS NULL OR TRIM(p_tracking_no) = ''
     OR p_recipient_name IS NULL OR TRIM(p_recipient_name) = '' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '运单号和收件人姓名不能为空';
  END IF;

  SELECT r.company_id
    INTO v_company_id
  FROM company_tracking_rule r
  JOIN courier_company c ON c.company_id = r.company_id
  WHERE c.enabled = 1
    AND p_tracking_no LIKE CONCAT(r.tracking_prefix, '%')
  ORDER BY r.priority ASC, LENGTH(r.tracking_prefix) DESC
  LIMIT 1;

  IF v_company_id IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '未能根据快递单号识别快递公司，请先维护 company_tracking_rule';
  END IF;

  SELECT user_id
    INTO v_user_id
  FROM station_user
  WHERE phone = p_recipient_phone
  LIMIT 1;

  IF v_user_id IS NULL THEN
    INSERT INTO station_user (user_name, phone, user_type, status)
    VALUES (p_recipient_name, p_recipient_phone, 'STUDENT', 'ACTIVE');
    SET v_user_id = LAST_INSERT_ID();
  END IF;

  SELECT shelf_id, area_code, shelf_no, level_no
    INTO v_shelf_id, v_area_code, v_shelf_no, v_level_no
  FROM shelf_location
  WHERE status = 'AVAILABLE'
    AND current_quantity < capacity
  ORDER BY area_code, shelf_no, level_no
  LIMIT 1
  FOR UPDATE;

  IF v_shelf_id IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '暂无可用货架库位，无法完成入库';
  END IF;

  INSERT INTO pickup_code_sequence (shelf_id, next_no)
  VALUES (v_shelf_id, 1)
  ON DUPLICATE KEY UPDATE next_no = next_no;

  SELECT next_no
    INTO v_next_no
  FROM pickup_code_sequence
  WHERE shelf_id = v_shelf_id
  FOR UPDATE;

  IF v_next_no > 9999 THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '该库位取件码流水号已用尽，请更换库位或归档历史包裹';
  END IF;

  SET v_pickup_code = CONCAT(
    v_area_code, '-',
    LPAD(v_shelf_no, 2, '0'), '-',
    LPAD(v_level_no, 2, '0'), '-',
    LPAD(v_next_no, 4, '0')
  );

  UPDATE pickup_code_sequence
  SET next_no = next_no + 1
  WHERE shelf_id = v_shelf_id;

  INSERT INTO packages (
    tracking_no, company_id, recipient_user_id, shelf_id,
    recipient_name, recipient_phone, sender_name, sender_phone,
    pickup_code, status, inbound_time
  )
  VALUES (
    p_tracking_no, v_company_id, v_user_id, v_shelf_id,
    p_recipient_name, p_recipient_phone, p_sender_name, p_sender_phone,
    v_pickup_code, 'IN_STOCK', NOW()
  );

  SELECT package_id
    INTO v_package_id
  FROM packages
  WHERE tracking_no = p_tracking_no;

  COMMIT;

  SELECT
    p.package_id,
    p.tracking_no,
    c.company_name,
    p.recipient_name,
    p.recipient_phone,
    s.shelf_code,
    p.pickup_code,
    p.inbound_time,
    p.status,
    p_operator_name AS operator_name
  FROM packages p
  JOIN courier_company c ON c.company_id = p.company_id
  JOIN shelf_location s ON s.shelf_id = p.shelf_id
  WHERE p.package_id = v_package_id;
END $$

DROP PROCEDURE IF EXISTS sp_confirm_package_pickup $$
CREATE PROCEDURE sp_confirm_package_pickup(
  IN p_pickup_code VARCHAR(32),
  IN p_actual_user_phone VARCHAR(20),
  IN p_verification_type VARCHAR(20),
  IN p_is_proxy TINYINT,
  IN p_proxy_name VARCHAR(50),
  IN p_proxy_phone VARCHAR(20),
  IN p_proxy_id_card_no VARCHAR(18),
  IN p_verified_recipient_identity TINYINT,
  IN p_verified_proxy_identity TINYINT,
  IN p_operator_name VARCHAR(50)
)
BEGIN
  /*
    取件出库过程：
    1. 用户出示取件码或扫码核验；
    2. 本人取件必须核验收件人身份；
    3. 代取必须核验收件人与代取人双方身份；
    4. 插入取件登记后由触发器自动更新包裹出库、库存和取件时效。
  */
  DECLARE v_package_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_actual_user_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_recipient_user_id BIGINT UNSIGNED DEFAULT NULL;

  SELECT package_id, recipient_user_id
    INTO v_package_id, v_recipient_user_id
  FROM packages
  WHERE pickup_code = p_pickup_code
  LIMIT 1;

  IF v_package_id IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '取件码不存在，无法出库';
  END IF;

  SET v_actual_user_id = v_recipient_user_id;

  IF p_verification_type = 'PHONE' AND (p_actual_user_phone IS NULL OR TRIM(p_actual_user_phone) = '') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '手机号核验必须填写取件人手机号';
  END IF;

  IF p_actual_user_phone IS NOT NULL THEN
    SET v_actual_user_id = NULL;
    SELECT user_id
      INTO v_actual_user_id
    FROM station_user
    WHERE phone = p_actual_user_phone
    LIMIT 1;
  END IF;

  IF p_is_proxy = 0 AND v_actual_user_id IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '本人取件必须匹配已登记用户';
  END IF;

  IF p_is_proxy = 0 AND v_actual_user_id <> v_recipient_user_id THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '取件人手机号与包裹收件人不匹配';
  END IF;

  INSERT INTO pickup_record (
    package_id, actual_pickup_user_id, pickup_time, verification_type,
    is_proxy, proxy_name, proxy_phone, proxy_id_card_no,
    verified_recipient_identity, verified_proxy_identity,
    operator_name
  )
  VALUES (
    v_package_id, v_actual_user_id, NOW(), p_verification_type,
    p_is_proxy, p_proxy_name, p_proxy_phone, p_proxy_id_card_no,
    p_verified_recipient_identity, p_verified_proxy_identity,
    p_operator_name
  );

  SELECT
    p.package_id,
    p.tracking_no,
    p.pickup_code,
    p.status,
    p.outbound_time,
    p.pickup_duration_minutes,
    pr.is_proxy,
    pr.operator_name
  FROM packages p
  JOIN pickup_record pr ON pr.package_id = p.package_id
  WHERE p.package_id = v_package_id;
END $$

DROP PROCEDURE IF EXISTS sp_mark_overdue_packages $$
CREATE PROCEDURE sp_mark_overdue_packages()
BEGIN
  /*
    手动滞留扫描过程：
    超过 7 天仍未取的在库包裹会标记为 STALE。
    状态更新会触发 trg_packages_after_update，自动生成退回通知。
  */
  UPDATE packages
  SET status = 'STALE'
  WHERE status = 'IN_STOCK'
    AND TIMESTAMPDIFF(DAY, inbound_time, NOW()) > 7;

  SELECT ROW_COUNT() AS marked_stale_count;
END $$

DROP PROCEDURE IF EXISTS sp_stat_daily_company $$
CREATE PROCEDURE sp_stat_daily_company(IN p_stat_date DATE)
BEGIN
  /*
    指定日期统计：
    结果集1：各快递公司当日入库量、出库量、截至当日的滞留量、滞留率。
    结果集2：按小时分析入库、出库、问题件、寄件订单等处理量，用于高峰时段分析。
  */
  DECLARE v_start DATETIME;
  DECLARE v_end DATETIME;

  SET v_start = TIMESTAMP(p_stat_date);
  SET v_end = TIMESTAMP(DATE_ADD(p_stat_date, INTERVAL 1 DAY));

  SELECT
    c.company_id,
    c.company_name,
    COALESCE(s.inbound_quantity, 0) AS inbound_quantity,
    COALESCE(s.outbound_quantity, 0) AS outbound_quantity,
    COALESCE(s.pending_quantity, 0) AS pending_quantity,
    COALESCE(s.stale_quantity, 0) AS stale_quantity,
    CONCAT(
      COALESCE(ROUND(s.stale_quantity / NULLIF(s.pending_quantity, 0) * 100, 2), 0),
      '%'
    ) AS stale_rate
  FROM courier_company c
  LEFT JOIN (
    SELECT
      p.company_id,
      SUM(CASE WHEN p.inbound_time >= v_start AND p.inbound_time < v_end THEN 1 ELSE 0 END) AS inbound_quantity,
      SUM(CASE WHEN p.outbound_time >= v_start AND p.outbound_time < v_end THEN 1 ELSE 0 END) AS outbound_quantity,
      SUM(CASE WHEN p.inbound_time < v_end AND p.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM') THEN 1 ELSE 0 END) AS pending_quantity,
      SUM(
        CASE
          WHEN p.inbound_time < v_end
           AND p.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM')
           AND TIMESTAMPDIFF(DAY, p.inbound_time, v_end) > 7
          THEN 1 ELSE 0
        END
      ) AS stale_quantity
    FROM packages p
    GROUP BY p.company_id
  ) s ON s.company_id = c.company_id
  WHERE c.enabled = 1
  ORDER BY c.company_id;

  WITH RECURSIVE hours(hour_no) AS (
    SELECT 0
    UNION ALL
    SELECT hour_no + 1 FROM hours WHERE hour_no < 23
  ),
  event_source AS (
    SELECT HOUR(inbound_time) AS hour_no, 'INBOUND' AS event_type
    FROM packages
    WHERE inbound_time >= v_start AND inbound_time < v_end
    UNION ALL
    SELECT HOUR(outbound_time) AS hour_no, 'OUTBOUND' AS event_type
    FROM packages
    WHERE outbound_time >= v_start AND outbound_time < v_end
    UNION ALL
    SELECT HOUR(opened_at) AS hour_no, 'PROBLEM' AS event_type
    FROM issue_ticket
    WHERE opened_at >= v_start AND opened_at < v_end
    UNION ALL
    SELECT HOUR(created_at) AS hour_no, 'SHIPMENT' AS event_type
    FROM shipment_order
    WHERE created_at >= v_start AND created_at < v_end
  ),
  hourly AS (
    SELECT
      h.hour_no,
      COALESCE(SUM(CASE WHEN e.event_type = 'INBOUND' THEN 1 ELSE 0 END), 0) AS inbound_count,
      COALESCE(SUM(CASE WHEN e.event_type = 'OUTBOUND' THEN 1 ELSE 0 END), 0) AS outbound_count,
      COALESCE(SUM(CASE WHEN e.event_type = 'PROBLEM' THEN 1 ELSE 0 END), 0) AS problem_count,
      COALESCE(SUM(CASE WHEN e.event_type = 'SHIPMENT' THEN 1 ELSE 0 END), 0) AS shipment_count,
      COUNT(e.event_type) AS total_process_count
    FROM hours h
    LEFT JOIN event_source e ON e.hour_no = h.hour_no
    GROUP BY h.hour_no
  )
  SELECT
    hour_no,
    CONCAT(LPAD(hour_no, 2, '0'), ':00-', LPAD(hour_no + 1, 2, '0'), ':00') AS time_slot,
    inbound_count,
    outbound_count,
    problem_count,
    shipment_count,
    total_process_count,
    DENSE_RANK() OVER (ORDER BY total_process_count DESC) AS peak_rank
  FROM hourly
  ORDER BY hour_no;
END $$

DROP TRIGGER IF EXISTS trg_packages_after_insert $$
CREATE TRIGGER trg_packages_after_insert
AFTER INSERT ON packages
FOR EACH ROW
BEGIN
  /*
    入库后自动增加货架实时库存，并生成短信/微信取件通知。
    这支撑“包裹入库、分配货架、自动发送取件短信/微信通知”。
  */
  DECLARE v_after_quantity INT UNSIGNED DEFAULT 0;
  DECLARE v_shelf_code VARCHAR(20) DEFAULT NULL;
  DECLARE v_wechat_openid VARCHAR(80) DEFAULT NULL;

  IF NEW.status = 'IN_STOCK' THEN
    UPDATE shelf_location
    SET current_quantity = current_quantity + 1
    WHERE shelf_id = NEW.shelf_id
      AND current_quantity < capacity;

    IF ROW_COUNT() = 0 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = '货架容量不足，包裹入库失败';
    END IF;

    SELECT current_quantity, shelf_code
      INTO v_after_quantity, v_shelf_code
    FROM shelf_location
    WHERE shelf_id = NEW.shelf_id;

    INSERT INTO inventory_log (
      package_id, shelf_id, operation_type, quantity_change,
      before_quantity, after_quantity, remark
    )
    VALUES (
      NEW.package_id, NEW.shelf_id, 'INBOUND', 1,
      v_after_quantity - 1, v_after_quantity,
      '包裹入库后自动增加货架库存'
    );

    SELECT wechat_openid
      INTO v_wechat_openid
    FROM station_user
    WHERE user_id = NEW.recipient_user_id;

    INSERT INTO notification (
      package_id, user_id, channel, notification_type, target, content
    )
    VALUES (
      NEW.package_id,
      NEW.recipient_user_id,
      'SMS',
      'PICKUP_NOTICE',
      NEW.recipient_phone,
      CONCAT('您的包裹已入库，取件码：', NEW.pickup_code, '，库位：', v_shelf_code, '。')
    );

    INSERT INTO notification (
      package_id, user_id, channel, notification_type, target, content
    )
    VALUES (
      NEW.package_id,
      NEW.recipient_user_id,
      'WECHAT',
      'PICKUP_NOTICE',
      COALESCE(v_wechat_openid, NEW.recipient_phone),
      CONCAT('您的包裹已入库，取件码：', NEW.pickup_code, '，库位：', v_shelf_code, '。')
    );
  END IF;
END $$

DROP TRIGGER IF EXISTS trg_packages_before_update $$
CREATE TRIGGER trg_packages_before_update
BEFORE UPDATE ON packages
FOR EACH ROW
BEGIN
  /*
    取件出库前自动补齐出库时间和取件时效；
    包裹进入滞留/待退回状态时自动记录滞留标记时间和退回通知生成时间。
  */
  IF OLD.status <> 'PICKED_UP' AND NEW.status = 'PICKED_UP' THEN
    IF NEW.outbound_time IS NULL THEN
      SET NEW.outbound_time = NOW();
    END IF;
    SET NEW.pickup_duration_minutes = TIMESTAMPDIFF(MINUTE, OLD.inbound_time, NEW.outbound_time);
  END IF;

  IF OLD.status <> NEW.status AND NEW.status IN ('STALE', 'RETURN_PENDING') THEN
    IF NEW.stale_marked_at IS NULL THEN
      SET NEW.stale_marked_at = NOW();
    END IF;
    IF NEW.return_notice_generated_at IS NULL THEN
      SET NEW.return_notice_generated_at = NOW();
    END IF;
  END IF;
END $$

DROP TRIGGER IF EXISTS trg_packages_after_update $$
CREATE TRIGGER trg_packages_after_update
AFTER UPDATE ON packages
FOR EACH ROW
BEGIN
  /*
    出库或退回后自动减少货架库存；
    包裹被标记为滞留/待退回后自动生成退回通知并通知快递公司。
  */
  DECLARE v_after_quantity INT UNSIGNED DEFAULT 0;
  DECLARE v_company_phone VARCHAR(20) DEFAULT NULL;

  IF OLD.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM')
     AND NEW.status IN ('PICKED_UP', 'RETURNED', 'LOST') THEN
    UPDATE shelf_location
    SET current_quantity = IF(current_quantity > 0, current_quantity - 1, 0)
    WHERE shelf_id = OLD.shelf_id;

    SELECT current_quantity
      INTO v_after_quantity
    FROM shelf_location
    WHERE shelf_id = OLD.shelf_id;

    INSERT INTO inventory_log (
      package_id, shelf_id, operation_type, quantity_change,
      before_quantity, after_quantity, remark
    )
    VALUES (
      NEW.package_id,
      OLD.shelf_id,
      CASE
        WHEN NEW.status = 'PICKED_UP' THEN 'OUTBOUND_PICKUP'
        WHEN NEW.status = 'RETURNED' THEN 'RETURN_OUT'
        ELSE 'ADJUST'
      END,
      -1,
      v_after_quantity + 1,
      v_after_quantity,
      '包裹离开货架后自动减少库存'
    );
  END IF;

  IF OLD.shelf_id <> NEW.shelf_id
     AND OLD.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM')
     AND NEW.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM') THEN
    UPDATE shelf_location
    SET current_quantity = IF(current_quantity > 0, current_quantity - 1, 0)
    WHERE shelf_id = OLD.shelf_id;

    SELECT current_quantity
      INTO v_after_quantity
    FROM shelf_location
    WHERE shelf_id = OLD.shelf_id;

    INSERT INTO inventory_log (
      package_id, shelf_id, operation_type, quantity_change,
      before_quantity, after_quantity, remark
    )
    VALUES (
      NEW.package_id, OLD.shelf_id, 'MOVE_OUT', -1,
      v_after_quantity + 1, v_after_quantity,
      '包裹移出原货架'
    );

    UPDATE shelf_location
    SET current_quantity = current_quantity + 1
    WHERE shelf_id = NEW.shelf_id
      AND current_quantity < capacity;

    IF ROW_COUNT() = 0 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = '目标货架容量不足，无法调整库位';
    END IF;

    SELECT current_quantity
      INTO v_after_quantity
    FROM shelf_location
    WHERE shelf_id = NEW.shelf_id;

    INSERT INTO inventory_log (
      package_id, shelf_id, operation_type, quantity_change,
      before_quantity, after_quantity, remark
    )
    VALUES (
      NEW.package_id, NEW.shelf_id, 'MOVE_IN', 1,
      v_after_quantity - 1, v_after_quantity,
      '包裹移入新货架'
    );
  END IF;

  IF OLD.status <> NEW.status AND NEW.status IN ('STALE', 'RETURN_PENDING') THEN
    SELECT service_phone
      INTO v_company_phone
    FROM courier_company
    WHERE company_id = NEW.company_id;

    INSERT INTO return_notice (
      notice_no, package_id, company_id, reason, notice_status, created_at
    )
    VALUES (
      CONCAT('RN', DATE_FORMAT(NOW(), '%Y%m%d'), LPAD(NEW.package_id, 8, '0')),
      NEW.package_id,
      NEW.company_id,
      '包裹超过7天未取，需通知快递员退回处理',
      'PENDING',
      NOW()
    )
    ON DUPLICATE KEY UPDATE notice_status = notice_status;

    INSERT IGNORE INTO notification (
      package_id, user_id, channel, notification_type, target, content
    )
    VALUES (
      NEW.package_id,
      NULL,
      'SMS',
      'RETURN_NOTICE',
      COALESCE(v_company_phone, 'SYSTEM'),
      CONCAT('包裹 ', NEW.tracking_no, ' 已滞留超过7天，请安排退回处理。')
    );
  END IF;
END $$

DROP TRIGGER IF EXISTS trg_pickup_record_before_insert $$
CREATE TRIGGER trg_pickup_record_before_insert
BEFORE INSERT ON pickup_record
FOR EACH ROW
BEGIN
  /*
    取件登记前校验：
    本人取件必须核验收件人身份；
    代取必须完整记录代取人姓名、手机号、身份证，并核验双方身份。
  */
  DECLARE v_package_status VARCHAR(20) DEFAULT NULL;

  SELECT status
    INTO v_package_status
  FROM packages
  WHERE package_id = NEW.package_id;

  IF v_package_status IS NULL THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '包裹不存在，不能登记取件';
  END IF;

  IF v_package_status NOT IN ('IN_STOCK', 'STALE', 'RETURN_PENDING') THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '包裹当前状态不允许取件出库';
  END IF;

  IF NEW.is_proxy = 1 THEN
    IF NEW.proxy_name IS NULL OR NEW.proxy_phone IS NULL OR NEW.proxy_id_card_no IS NULL THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = '代取必须登记代取人姓名、手机号和身份证号';
    END IF;
    IF NEW.verified_recipient_identity <> 1 OR NEW.verified_proxy_identity <> 1 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = '代取必须核验收件人与代取人双方身份';
    END IF;
  ELSE
    IF NEW.verified_recipient_identity <> 1 THEN
      SIGNAL SQLSTATE '45000'
        SET MESSAGE_TEXT = '本人取件必须核验收件人身份';
    END IF;
  END IF;
END $$

DROP TRIGGER IF EXISTS trg_pickup_record_after_insert $$
CREATE TRIGGER trg_pickup_record_after_insert
AFTER INSERT ON pickup_record
FOR EACH ROW
BEGIN
  /*
    取件登记完成后自动将包裹出库。
    packages 的 BEFORE/AFTER UPDATE 触发器会继续计算取件时效并更新库存。
  */
  UPDATE packages
  SET status = 'PICKED_UP',
      outbound_time = NEW.pickup_time,
      pickup_duration_minutes = TIMESTAMPDIFF(MINUTE, inbound_time, NEW.pickup_time)
  WHERE package_id = NEW.package_id;
END $$

DROP TRIGGER IF EXISTS trg_issue_ticket_after_insert $$
CREATE TRIGGER trg_issue_ticket_after_insert
AFTER INSERT ON issue_ticket
FOR EACH ROW
BEGIN
  /*
    问题件登记后自动标记包裹为 PROBLEM，并生成问题件通知。
  */
  DECLARE v_target VARCHAR(100) DEFAULT NULL;

  IF NEW.package_id IS NOT NULL THEN
    UPDATE packages
    SET issue_flag = 1,
        status = CASE
          WHEN status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING') THEN 'PROBLEM'
          ELSE status
        END
    WHERE package_id = NEW.package_id;

    SELECT recipient_phone
      INTO v_target
    FROM packages
    WHERE package_id = NEW.package_id;

    INSERT IGNORE INTO notification (
      package_id, user_id, channel, notification_type, target, content
    )
    SELECT
      p.package_id,
      p.recipient_user_id,
      'SMS',
      'PROBLEM_NOTICE',
      COALESCE(v_target, 'SYSTEM'),
      CONCAT('包裹 ', p.tracking_no, ' 已登记为问题件，类型：', NEW.issue_type, '，请等待处理结果。')
    FROM packages p
    WHERE p.package_id = NEW.package_id;
  END IF;
END $$

DROP EVENT IF EXISTS ev_second_reminder_packages $$
CREATE EVENT ev_second_reminder_packages
ON SCHEDULE EVERY 1 HOUR
STARTS CURRENT_TIMESTAMP + INTERVAL 1 HOUR
DO
BEGIN
  /*
    3 天未取自动二次提醒。
    使用 INSERT IGNORE 配合唯一索引，避免重复生成同类通知。
  */
  INSERT IGNORE INTO notification (
    package_id, user_id, channel, notification_type, target, content
  )
  SELECT
    p.package_id,
    p.recipient_user_id,
    'SMS',
    'SECOND_REMINDER',
    p.recipient_phone,
    CONCAT('您的包裹取件码 ', p.pickup_code, ' 已超过3天未取，请尽快到驿站领取。')
  FROM packages p
  WHERE p.status = 'IN_STOCK'
    AND TIMESTAMPDIFF(DAY, p.inbound_time, NOW()) >= 3
    AND p.reminder_sent_at IS NULL;

  INSERT IGNORE INTO notification (
    package_id, user_id, channel, notification_type, target, content
  )
  SELECT
    p.package_id,
    p.recipient_user_id,
    'WECHAT',
    'SECOND_REMINDER',
    COALESCE(u.wechat_openid, p.recipient_phone),
    CONCAT('您的包裹取件码 ', p.pickup_code, ' 已超过3天未取，请尽快到驿站领取。')
  FROM packages p
  JOIN station_user u ON u.user_id = p.recipient_user_id
  WHERE p.status = 'IN_STOCK'
    AND TIMESTAMPDIFF(DAY, p.inbound_time, NOW()) >= 3
    AND p.reminder_sent_at IS NULL;

  UPDATE packages
  SET reminder_sent_at = NOW()
  WHERE status = 'IN_STOCK'
    AND TIMESTAMPDIFF(DAY, inbound_time, NOW()) >= 3
    AND reminder_sent_at IS NULL;
END $$

DROP EVENT IF EXISTS ev_mark_stale_packages $$
CREATE EVENT ev_mark_stale_packages
ON SCHEDULE EVERY 1 DAY
STARTS CURRENT_TIMESTAMP + INTERVAL 1 DAY
DO
BEGIN
  /*
    超过 7 天未取自动标记滞留。
    UPDATE 会触发包裹状态变更触发器，自动生成退回通知。
  */
  UPDATE packages
  SET status = 'STALE'
  WHERE status = 'IN_STOCK'
    AND TIMESTAMPDIFF(DAY, inbound_time, NOW()) > 7;
END $$

DELIMITER ;

-- 当前各快递公司在库包裹实时数量。
CREATE OR REPLACE VIEW v_current_inventory_count AS
SELECT
  c.company_id,
  c.company_name,
  COALESCE(SUM(CASE WHEN p.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM') THEN 1 ELSE 0 END), 0) AS current_package_count,
  COALESCE(SUM(CASE WHEN p.status = 'STALE' THEN 1 ELSE 0 END), 0) AS stale_package_count,
  COALESCE(SUM(CASE WHEN p.status = 'PROBLEM' THEN 1 ELSE 0 END), 0) AS problem_package_count
FROM courier_company c
LEFT JOIN packages p ON p.company_id = c.company_id
WHERE c.enabled = 1
GROUP BY c.company_id, c.company_name;

-- 各货架区域存储占用率，满足“各货架区域的存储占用率”查询要求。
CREATE OR REPLACE VIEW v_shelf_area_occupancy AS
SELECT
  area_code,
  SUM(capacity) AS area_capacity,
  SUM(current_quantity) AS area_current_quantity,
  ROUND(SUM(current_quantity) / NULLIF(SUM(capacity), 0) * 100, 2) AS occupancy_rate_percent
FROM shelf_location
WHERE status <> 'DISABLED'
GROUP BY area_code;

-- 细化到每个 A-01-02 库位的占用率，方便核对货架层级库存。
CREATE OR REPLACE VIEW v_shelf_location_occupancy AS
SELECT
  shelf_id,
  area_code,
  shelf_no,
  level_no,
  shelf_code,
  capacity,
  current_quantity,
  ROUND(current_quantity / NULLIF(capacity, 0) * 100, 2) AS occupancy_rate_percent,
  status
FROM shelf_location;

-- 各用户待取包裹清单，包含取件码、库位、滞留天数和处理状态。
CREATE OR REPLACE VIEW v_user_pending_packages AS
SELECT
  u.user_id,
  u.user_name,
  u.phone,
  p.package_id,
  p.tracking_no,
  c.company_name,
  p.pickup_code,
  s.shelf_code,
  p.inbound_time,
  fn_retention_days(p.inbound_time, NOW()) AS retention_days,
  fn_retention_status(p.inbound_time, NOW()) AS retention_status,
  p.status AS package_status
FROM station_user u
JOIN packages p ON p.recipient_user_id = u.user_id
JOIN courier_company c ON c.company_id = p.company_id
JOIN shelf_location s ON s.shelf_id = p.shelf_id
WHERE p.status IN ('IN_STOCK', 'STALE', 'RETURN_PENDING', 'PROBLEM');

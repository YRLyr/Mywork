from __future__ import annotations

import re

from . import db


class InputValidationError(ValueError):
    """A user-correctable validation failure before database changes."""


def validate_inbound(form: dict) -> None:
    for field, label, maximum in [('tracking_no', '运单号', 64), ('recipient_name', '收件人姓名', 50)]:
        value = form.get(field, '').strip()
        if not value or len(value) > maximum:
            raise InputValidationError(f'{label}不能为空，且不得超过{maximum}个字符。')
    for field, label, required in [('recipient_phone', '收件手机号', True), ('sender_phone', '寄件手机号', False)]:
        value = form.get(field, '').strip()
        if (required or value) and not re.fullmatch(r'1[0-9]{10}', value):
            raise InputValidationError(f'{label}必须为1开头的11位数字。')


def validate_pickup(form: dict) -> None:
    if not form.get('pickup_code', '').strip():
        raise InputValidationError('取件码不能为空。')
    if form.get('verification_type', 'PICKUP_CODE') not in {'PICKUP_CODE', 'SCAN_CODE', 'ID_CARD', 'PHONE'}:
        raise InputValidationError('核验方式无效，请重新选择。')
    phone = form.get('actual_user_phone', '').strip()
    if form.get('verification_type') == 'PHONE' and not phone:
        raise InputValidationError('手机号核验必须填写取件人手机号。')
    if phone and not re.fullmatch(r'1[0-9]{10}', phone):
        raise InputValidationError('取件人手机号必须为1开头的11位数字。')


def user_error_message(error: Exception) -> str:
    if isinstance(error, InputValidationError):
        return str(error)
    source = error.__cause__ or error
    code = source.args[0] if source.args else None
    if code == 1644 and len(source.args) > 1:
        return str(source.args[1])
    if code == 1062:
        return '运单号或取件记录已存在，请勿重复操作。'
    if code == 3819:
        return '输入不符合数据约束，请核对手机号、证件号和核验方式。'
    return '暂时无法完成操作，请稍后重试或联系维护人员。'


NOTIFICATION_TYPE_LABELS = {
    "PICKUP_NOTICE": "取件通知",
    "SECOND_REMINDER": "二次提醒",
    "RETURN_NOTICE": "退回通知",
    "PROBLEM_NOTICE": "问题件通知",
    "SHIPMENT_NOTICE": "寄件通知",
}
NOTIFICATION_CHANNEL_LABELS = {
    "SMS": "短信",
    "WECHAT": "微信",
    "SYSTEM": "系统",
}
NOTIFICATION_STATUS_LABELS = {
    "PENDING": "待发送",
    "SENT": "已发送",
    "FAILED": "发送失败",
    "CANCELLED": "已取消",
}


def localize_notifications(rows: list[dict]) -> list[dict]:
    """Add display labels without changing the database values."""
    for row in rows:
        row["notification_type_label"] = NOTIFICATION_TYPE_LABELS.get(
            row.get("notification_type"), row.get("notification_type", "-")
        )
        row["channel_label"] = NOTIFICATION_CHANNEL_LABELS.get(
            row.get("channel"), row.get("channel", "-")
        )
        row["status_label"] = NOTIFICATION_STATUS_LABELS.get(
            row.get("status"), row.get("status", "-")
        )
    return rows


def scalar_metrics() -> dict:
    return db.fetch_one(
        """
        SELECT
          COUNT(*) AS package_total,
          SUM(status IN ('IN_STOCK','STALE','RETURN_PENDING','PROBLEM')) AS in_station,
          SUM(status = 'PICKED_UP') AS picked_up,
          SUM(status = 'STALE') AS stale_count,
          SUM(status = 'PROBLEM') AS problem_count,
          COALESCE(ROUND(AVG(pickup_duration_minutes), 1), 0) AS avg_pickup_minutes
        FROM packages
        """
    ) or {}


def shelf_occupancy() -> list[dict]:
    return db.fetch_all(
        """
        SELECT area_code,
               area_current_quantity AS used_quantity,
               area_capacity AS total_capacity,
               occupancy_rate_percent AS occupancy_rate
        FROM v_shelf_area_occupancy
        ORDER BY area_code
        """
    )


def dashboard_overview() -> dict:
    """Small read model shared by the rendered page and the JSON endpoint."""
    return {
        "metrics": scalar_metrics(),
        "shelf_area": shelf_occupancy(),
    }


def dashboard_data() -> dict:
    data = dashboard_overview()
    data["inventory"] = db.fetch_all(
        """
        SELECT company_id, company_name,
               current_package_count AS in_stock_quantity,
               stale_package_count AS stale_quantity,
               problem_package_count AS problem_quantity
        FROM v_current_inventory_count
        ORDER BY company_id
        """
    )
    data["pending"] = db.fetch_all(
        """
        SELECT * FROM v_user_pending_packages
        ORDER BY retention_days DESC, inbound_time DESC
        LIMIT 8
        """
    )
    data["recent_packages"] = db.fetch_all(
        """
        SELECT p.package_id, p.tracking_no, c.company_name, p.recipient_name,
               p.pickup_code, s.shelf_code, p.status, p.inbound_time
        FROM packages p
        JOIN courier_company c ON c.company_id = p.company_id
        JOIN shelf_location s ON s.shelf_id = p.shelf_id
        ORDER BY p.package_id DESC
        LIMIT 8
        """
    )
    data["notices"] = localize_notifications(
        db.fetch_all(
            """
            SELECT notification_type, channel, target, status, content, created_at
            FROM notification
            ORDER BY notification_id DESC
            LIMIT 8
            """
        )
    )
    return data


def confirm_package_returned(package_id: str | int) -> None:
    """Update package and return-notice state in the same transaction."""
    with db.transaction() as conn, conn.cursor() as cursor:
        affected = cursor.execute(
            """
            UPDATE packages
            SET status='RETURNED'
            WHERE package_id=%s AND status IN ('STALE','RETURN_PENDING')
            """,
            [package_id],
        )
        if affected != 1:
            raise db.AppDatabaseError("包裹不存在或当前状态不允许退回。")
        cursor.execute(
            """
            UPDATE return_notice
            SET notice_status='HANDED_OVER', confirmed_at=NOW()
            WHERE package_id=%s
            """,
            [package_id],
        )


def handover_shipment(shipment_id: str | int, operator_name: str) -> None:
    """Create a handover record and change order state atomically."""
    with db.transaction() as conn, conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT company_id, waybill_no, order_status
            FROM shipment_order
            WHERE shipment_id=%s
            FOR UPDATE
            """,
            [shipment_id],
        )
        order = cursor.fetchone()
        if not order:
            raise db.AppDatabaseError("寄件订单不存在。")
        if not order.get("waybill_no"):
            raise db.AppDatabaseError("请先生成面单，再确认交接。")
        if order.get("order_status") == "HANDED_OVER":
            raise db.AppDatabaseError("该订单已经完成交接。")

        cursor.execute(
            """
            SELECT courier_id
            FROM courier_staff
            WHERE company_id=%s AND enabled=1
            ORDER BY courier_id
            LIMIT 1
            """,
            [order["company_id"]],
        )
        courier = cursor.fetchone()
        cursor.execute(
            """
            INSERT INTO handover_record(
              company_id, courier_id, handover_type, operator_name, shipment_count, remark
            )
            VALUES (%s,%s,'SHIPMENT_PICKUP',%s,1,'前端寄件交接')
            """,
            [order["company_id"], courier["courier_id"] if courier else None, operator_name],
        )
        handover_id = int(cursor.lastrowid)
        cursor.execute(
            """
            INSERT INTO handover_item(handover_id, item_type, shipment_id)
            VALUES (%s,'SHIPMENT',%s)
            """,
            [handover_id, shipment_id],
        )
        cursor.execute(
            """
            UPDATE shipment_order
            SET order_status='HANDED_OVER', handed_over_at=NOW()
            WHERE shipment_id=%s
            """,
            [shipment_id],
        )

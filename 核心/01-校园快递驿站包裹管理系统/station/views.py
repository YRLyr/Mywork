from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import uuid4
import logging

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

from . import db, services
from .auth import operator_name

logger = logging.getLogger('station.business')


def record_failure(operation: str, error: Exception) -> None:
    source = error.__cause__ or error
    code = source.args[0] if source.args and isinstance(source.args[0], int) else 'validation_or_runtime'
    logger.warning('operation=%s outcome=rejected error_type=%s error_code=%s', operation, type(source).__name__, code)


ISSUE_STATUS = ("REGISTERED", "CONTACTED", "PROCESSING", "RESOLVED", "CLOSED")

PAGE_META = {
    "dashboard": ("运营总览", "集中查看包裹、库位与待处理事项。"),
    "inbound": ("核心作业", "登记到站包裹，完成库位分配与取件码生成。"),
    "pickup": ("核心作业", "核验本人或代取信息，安全完成包裹出库。"),
    "stale": ("异常协同", "识别滞留风险，并由工作人员确认退回进度。"),
    "issues": ("异常协同", "集中登记并跟踪问题件处理闭环。"),
    "shipments": ("寄件服务", "管理寄件订单、面单与快递员交接。"),
    "stats": ("运营分析", "查看业务量、取件时效与处理高峰。"),
    "sql_objects": ("系统维护", "查看数据库对象与脚本结构。"),
}


def db_error(request, error: Exception):
    record_failure('read_page', error)
    return render(
        request,
        "station/db_error.html",
        {
            "active": "dashboard",
            "title": "数据库连接异常",
            "error": '数据库暂时不可用，请检查服务状态后重试。',
            "db_settings": db.current_settings(),
        },
        status=503,
    )


def page_context(active: str, title: str, **extra):
    page_kicker, page_description = PAGE_META.get(active, ("驿站管理", "校园快递驿站包裹管理系统"))
    context = {
        "active": active,
        "title": title,
        "page_kicker": page_kicker,
        "page_description": page_description,
    }
    context.update(extra)
    return context


def without_sensitive_values(form: dict, *field_names: str) -> dict:
    safe_form = dict(form)
    for field_name in field_names:
        safe_form[field_name] = ""
    return safe_form


def dashboard(request):
    try:
        data = services.dashboard_data()
    except Exception as exc:
        return db_error(request, exc)

    return render(
        request,
        "station/dashboard.html",
        page_context(
            "dashboard",
            "工作台",
            **data,
        ),
    )


@require_GET
def dashboard_overview_api(request):
    try:
        data = services.dashboard_overview()
    except Exception:
        return JsonResponse(
            {"ok": False, "message": "概览数据暂时无法读取，请稍后重试。"},
            status=503,
        )
    return JsonResponse(
        {
            "ok": True,
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            **data,
        }
    )


def inbound(request):
    result = None
    operator = operator_name(request)
    form = {"operator_name": operator}
    try:
        if request.method == "POST":
            form = request.POST.dict()
            form["operator_name"] = operator
            services.validate_inbound(form)
            result_sets = db.call_proc(
                "sp_register_inbound_package",
                [
                    form.get("tracking_no", "").strip(),
                    form.get("recipient_name", "").strip(),
                    form.get("recipient_phone", "").strip(),
                    form.get("sender_name", "").strip() or None,
                    form.get("sender_phone", "").strip() or None,
                    operator,
                ],
            )
            result = result_sets[0][0] if result_sets and result_sets[0] else None
            logger.info('operation=inbound outcome=success package_id=%s operator=%r', result.get('package_id') if result else None, operator)
            messages.success(request, "包裹入库完成，取件码与通知已生成。")
            form = without_sensitive_values(form, "recipient_phone", "sender_phone")
        recent = db.fetch_all(
            """
            SELECT p.package_id, p.tracking_no, c.company_name, p.recipient_name,
                   p.recipient_phone, s.shelf_code, p.pickup_code, p.status, p.inbound_time
            FROM packages p
            JOIN courier_company c ON c.company_id = p.company_id
            JOIN shelf_location s ON s.shelf_id = p.shelf_id
            ORDER BY p.package_id DESC
            LIMIT 10
            """
        )
    except Exception as exc:
        if request.method == "POST":
            record_failure('inbound', exc)
            messages.error(request, services.user_error_message(exc))
            recent = []
            form = without_sensitive_values(form, "recipient_phone", "sender_phone")
        else:
            return db_error(request, exc)

    return render(
        request,
        "station/inbound.html",
        page_context("inbound", "包裹入库", result=result, recent=recent, form=form),
    )


def pickup(request):
    result = None
    operator = operator_name(request)
    form = {"operator_name": operator}
    try:
        if request.method == "POST":
            form = request.POST.dict()
            form["operator_name"] = operator
            services.validate_pickup(form)
            is_proxy = 1 if form.get("is_proxy") == "1" else 0
            result_sets = db.call_proc(
                "sp_confirm_package_pickup",
                [
                    form.get("pickup_code", "").strip(),
                    form.get("actual_user_phone", "").strip() or None,
                    form.get("verification_type", "PICKUP_CODE"),
                    is_proxy,
                    form.get("proxy_name", "").strip() or None,
                    form.get("proxy_phone", "").strip() or None,
                    form.get("proxy_id_card_no", "").strip() or None,
                    1 if form.get("verified_recipient_identity") == "1" else 0,
                    1 if form.get("verified_proxy_identity") == "1" else 0,
                    operator,
                ],
            )
            result = result_sets[0][0] if result_sets and result_sets[0] else None
            logger.info('operation=pickup outcome=success package_id=%s operator=%r', result.get('package_id') if result else None, operator)
            messages.success(request, "取件出库登记完成，库存和取件时效已由触发器更新。")
            form = without_sensitive_values(
                form,
                "pickup_code",
                "actual_user_phone",
                "proxy_phone",
                "proxy_id_card_no",
                "verified_recipient_identity",
                "verified_proxy_identity",
            )
        pending = db.fetch_all(
            """
            SELECT user_name, phone, tracking_no, company_name, pickup_code,
                   shelf_code, retention_days, retention_status, package_status
            FROM v_user_pending_packages
            ORDER BY inbound_time DESC
            LIMIT 12
            """
        )
    except Exception as exc:
        if request.method == "POST":
            record_failure('pickup', exc)
            messages.error(request, services.user_error_message(exc))
            pending = []
            form = without_sensitive_values(
                form,
                "pickup_code",
                "actual_user_phone",
                "proxy_phone",
                "proxy_id_card_no",
                "verified_recipient_identity",
                "verified_proxy_identity",
            )
        else:
            return db_error(request, exc)

    return render(
        request,
        "station/pickup.html",
        page_context("pickup", "取件出库", result=result, pending=pending, form=form),
    )


def stale(request):
    scan_result = None
    try:
        if request.method == "POST":
            action = request.POST.get("action")
            if action == "scan":
                result_sets = db.call_proc("sp_mark_overdue_packages")
                scan_result = result_sets[0][0] if result_sets and result_sets[0] else None
                logger.info('operation=stale_scan outcome=success operator=%r', operator_name(request))
                messages.success(request, "滞留扫描完成。")
            elif action == "returned":
                package_id = request.POST.get("package_id")
                services.confirm_package_returned(package_id)
                logger.info('operation=return outcome=success package_id=%s operator=%r', package_id, operator_name(request))
                messages.success(request, "退回处理已确认。")
                return redirect("station:stale")
        pending = db.fetch_all(
            """
            SELECT * FROM v_user_pending_packages
            WHERE retention_days >= 3 OR package_status IN ('STALE','RETURN_PENDING')
            ORDER BY retention_days DESC, inbound_time ASC
            """
        )
        notices = db.fetch_all(
            """
            SELECT rn.return_notice_id, rn.notice_no, rn.package_id, c.company_name,
                   p.tracking_no, rn.reason, rn.notice_status, rn.created_at
            FROM return_notice rn
            JOIN packages p ON p.package_id = rn.package_id
            JOIN courier_company c ON c.company_id = rn.company_id
            ORDER BY rn.created_at DESC
            LIMIT 20
            """
        )
    except Exception as exc:
        return db_error(request, exc)

    return render(
        request,
        "station/stale.html",
        page_context("stale", "滞留退回", scan_result=scan_result, pending=pending, notices=notices),
    )


def issues(request):
    try:
        if request.method == "POST":
            action = request.POST.get("action", "create")
            if action == "create":
                issue_no = "IS" + datetime.now().strftime("%Y%m%d%H%M%S") + uuid4().hex[:4].upper()
                package_id = request.POST.get("package_id") or None
                courier_id = request.POST.get("responsible_courier_id") or None
                db.execute(
                    """
                    INSERT INTO issue_ticket (
                      issue_no, package_id, issue_type, reporter_name,
                      responsible_courier_id, contact_target, description
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    """,
                    [
                        issue_no,
                        package_id,
                        request.POST.get("issue_type"),
                        operator_name(request),
                        courier_id,
                        request.POST.get("contact_target"),
                        request.POST.get("description"),
                    ],
                )
                logger.info('operation=issue_create outcome=success issue_no=%s operator=%r', issue_no, operator_name(request))
                messages.success(request, "问题件已登记，关联包裹状态和通知由触发器维护。")
            elif action == "update":
                status = request.POST.get("process_status")
                issue_id = request.POST.get("issue_id")
                result = request.POST.get("process_result") or None
                db.execute(
                    """
                    UPDATE issue_ticket
                    SET process_status=%s,
                        process_result=%s,
                        resolved_at=CASE WHEN %s IN ('RESOLVED','CLOSED') THEN NOW() ELSE resolved_at END
                    WHERE issue_id=%s
                    """,
                    [status, result, status, issue_id],
                )
                logger.info('operation=issue_update outcome=success issue_id=%s operator=%r', issue_id, operator_name(request))
                messages.success(request, "问题件处理进度已更新。")
            return redirect("station:issues")

        packages = db.fetch_all(
            """
            SELECT package_id, tracking_no, pickup_code, recipient_name
            FROM packages
            WHERE status IN ('IN_STOCK','STALE','RETURN_PENDING','PROBLEM')
            ORDER BY package_id DESC
            LIMIT 80
            """
        )
        couriers = db.fetch_all(
            """
            SELECT cs.courier_id, CONCAT(c.company_name, ' - ', cs.staff_name) AS label
            FROM courier_staff cs
            JOIN courier_company c ON c.company_id = cs.company_id
            WHERE cs.enabled=1
            ORDER BY c.company_id, cs.courier_id
            """
        )
        tickets = db.fetch_all(
            """
            SELECT it.issue_id, it.issue_no, it.issue_type, it.process_status,
                   it.description, it.process_result, it.opened_at, it.resolved_at,
                   p.tracking_no, c.staff_name AS courier_name
            FROM issue_ticket it
            LEFT JOIN packages p ON p.package_id = it.package_id
            LEFT JOIN courier_staff c ON c.courier_id = it.responsible_courier_id
            ORDER BY it.issue_id DESC
            LIMIT 20
            """
        )
    except Exception as exc:
        return db_error(request, exc)

    return render(
        request,
        "station/issues.html",
        page_context(
            "issues",
            "问题件",
            packages=packages,
            couriers=couriers,
            tickets=tickets,
            issue_status=ISSUE_STATUS,
        ),
    )


def ensure_user(name: str, phone: str) -> int:
    db.execute(
        """
        INSERT INTO station_user(user_name, phone, user_type, status)
        VALUES (%s,%s,'STUDENT','ACTIVE')
        ON DUPLICATE KEY UPDATE user_name=VALUES(user_name), status='ACTIVE'
        """,
        [name, phone],
    )
    row = db.fetch_one("SELECT user_id FROM station_user WHERE phone=%s", [phone])
    return int(row["user_id"])


def shipment_fee(weight_text: str) -> Decimal | None:
    if not weight_text:
        return None
    weight = Decimal(weight_text)
    extra = max(weight - Decimal("1.00"), Decimal("0.00"))
    return Decimal("8.00") + extra * Decimal("4.00")


def shipments(request):
    try:
        if request.method == "POST":
            action = request.POST.get("action", "create")
            if action == "create":
                sender_user_id = ensure_user(request.POST.get("sender_name"), request.POST.get("sender_phone"))
                weight = request.POST.get("weight_kg") or None
                fee = shipment_fee(weight)
                order_no = "SO" + datetime.now().strftime("%Y%m%d%H%M%S") + uuid4().hex[:4].upper()
                db.execute(
                    """
                    INSERT INTO shipment_order (
                      order_no, sender_user_id, company_id, sender_name, sender_phone,
                      recipient_name, recipient_phone, recipient_address,
                      weight_kg, fee_amount, order_status
                    )
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    [
                        order_no,
                        sender_user_id,
                        request.POST.get("company_id"),
                        request.POST.get("sender_name"),
                        request.POST.get("sender_phone"),
                        request.POST.get("recipient_name"),
                        request.POST.get("recipient_phone"),
                        request.POST.get("recipient_address"),
                        weight,
                        fee,
                        "WEIGHED" if fee is not None else "CREATED",
                    ],
                )
                logger.info('operation=shipment_create outcome=success order_no=%s operator=%r', order_no, operator_name(request))
                messages.success(request, "寄件订单已创建。")
            elif action == "print":
                shipment_id = request.POST.get("shipment_id")
                row = db.fetch_one(
                    """
                    SELECT so.shipment_id, c.company_code
                    FROM shipment_order so
                    JOIN courier_company c ON c.company_id = so.company_id
                    WHERE so.shipment_id=%s
                    """,
                    [shipment_id],
                )
                waybill_no = f"{row['company_code']}{datetime.now():%Y%m%d%H%M%S}{int(shipment_id):04d}"
                db.execute(
                    """
                    UPDATE shipment_order
                    SET waybill_no=%s, order_status='LABEL_PRINTED', label_printed_at=NOW()
                    WHERE shipment_id=%s
                    """,
                    [waybill_no, shipment_id],
                )
                logger.info('operation=shipment_label outcome=success shipment_id=%s operator=%r', shipment_id, operator_name(request))
                messages.success(request, "面单号已生成。")
            elif action == "handover":
                shipment_id = request.POST.get("shipment_id")
                services.handover_shipment(
                    shipment_id,
                    operator_name(request),
                )
                logger.info('operation=shipment_handover outcome=success shipment_id=%s operator=%r', shipment_id, operator_name(request))
                messages.success(request, "寄件订单已交接。")
            return redirect("station:shipments")

        companies = db.fetch_all("SELECT company_id, company_name FROM courier_company WHERE enabled=1 ORDER BY company_id")
        orders = db.fetch_all(
            """
            SELECT so.*, c.company_name
            FROM shipment_order so
            JOIN courier_company c ON c.company_id = so.company_id
            ORDER BY so.shipment_id DESC
            LIMIT 20
            """
        )
        handovers = db.fetch_all(
            """
            SELECT hr.handover_id, c.company_name, hr.handover_type, hr.handover_time,
                   hr.operator_name, hr.package_count, hr.shipment_count
            FROM handover_record hr
            JOIN courier_company c ON c.company_id = hr.company_id
            ORDER BY hr.handover_id DESC
            LIMIT 10
            """
        )
    except Exception as exc:
        return db_error(request, exc)

    return render(
        request,
        "station/shipments.html",
        page_context("shipments", "寄件交接", companies=companies, orders=orders, handovers=handovers),
    )


def stats(request):
    stat_date = request.GET.get("date") or request.POST.get("date") or date.today().isoformat()
    try:
        result_sets = db.call_proc("sp_stat_daily_company", [stat_date])
        company_stats = result_sets[0] if result_sets else []
        hourly_stats = result_sets[1] if len(result_sets) > 1 else []
        avg_pickup = db.fetch_all(
            """
            SELECT c.company_name, COALESCE(ROUND(AVG(p.pickup_duration_minutes), 1), 0) AS avg_minutes
            FROM courier_company c
            LEFT JOIN packages p ON p.company_id=c.company_id AND p.pickup_duration_minutes IS NOT NULL
            WHERE c.enabled=1
            GROUP BY c.company_id, c.company_name
            ORDER BY c.company_id
            """
        )
    except Exception as exc:
        return db_error(request, exc)

    peak_max = max([int(row["total_process_count"]) for row in hourly_stats] or [1])
    for row in hourly_stats:
        row["bar_width"] = int(int(row["total_process_count"]) / peak_max * 100) if peak_max else 0

    return render(
        request,
        "station/stats.html",
        page_context(
            "stats",
            "数据统计",
            stat_date=stat_date,
            company_stats=company_stats,
            hourly_stats=hourly_stats,
            avg_pickup=avg_pickup,
        ),
    )


def sql_objects(request):
    try:
        db_name = db.db_config().get("database")
        raw_tables = db.fetch_all("SHOW FULL TABLES")
        tables = [
            {"table_name": next(iter(row.values())), "table_type": list(row.values())[1] if len(row) > 1 else "BASE TABLE"}
            for row in raw_tables
        ]
        procedures = db.fetch_all("SHOW PROCEDURE STATUS WHERE Db=%s", [db_name])
        functions = db.fetch_all("SHOW FUNCTION STATUS WHERE Db=%s", [db_name])
        triggers = db.fetch_all("SHOW TRIGGERS")
        package_indexes = db.fetch_all("SHOW INDEX FROM packages")
        scripts = [
            {"name": "01_schema.sql", "role": "数据库、表、PK/FK、CHECK、索引"},
            {"name": "02_programmability.sql", "role": "函数、过程、触发器、事件、视图"},
            {"name": "03_seed_and_verification.sql", "role": "基础数据与验证查询"},
        ]
    except Exception as exc:
        return db_error(request, exc)

    return render(
        request,
        "station/sql_objects.html",
        page_context(
            "sql_objects",
            "SQL对象",
            tables=tables,
            procedures=procedures,
            functions=functions,
            triggers=triggers,
            package_indexes=package_indexes,
            scripts=scripts,
        ),
    )

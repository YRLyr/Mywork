"""Validate and save the confirmed issue form."""
from uuid import uuid4

from django.core import signing
from django.core.exceptions import ValidationError

from experiments.exp7.__main__ import TYPES
from . import db

SALT = "station.issue.registration"
UPDATE_SALT = "station.issue.progress"
CONTACTS = {"COURIER", "SENDER", "RECIPIENT"}
STATUSES = ("REGISTERED", "CONTACTED", "PROCESSING", "RESOLVED", "CLOSED")
UPDATE_WINDOW = 600


def new_token(user_id):
    return signing.dumps((user_id, "IS" + uuid4().hex.upper()), salt=SALT)


def progress_token(user_id, row):
    return signing.dumps((user_id, row["issue_id"], row["process_status"], row["process_result"]), salt=UPDATE_SALT)


def update_progress(form, user_id):
    try:
        owner, issue_id, before_status, before_result = signing.loads(
            form.get("progress_token", ""), salt=UPDATE_SALT, max_age=UPDATE_WINDOW)
        if owner != user_id or str(issue_id) != form.get("issue_id"):
            raise signing.BadSignature()
    except (signing.BadSignature, ValueError):
        raise ValidationError("更新确认已失效，请刷新后重新核对。") from None
    status = form.get("process_status")
    result = form.get("process_result", "").strip() or None
    if status not in STATUSES or (result and len(result) > 300):
        raise ValidationError("请选择有效状态，处理结果限 300 字。")
    changed = db.execute(
        """UPDATE issue_ticket
           SET process_status=%s, process_result=%s,
               resolved_at=CASE WHEN %s IN ('RESOLVED','CLOSED') THEN NOW() ELSE resolved_at END
           WHERE issue_id=%s AND process_status=%s AND BINARY process_result <=> BINARY %s""",
        [status, result, status, issue_id, before_status, before_result],
    )
    if not changed:
        raise ValidationError("记录已有变化或内容相同，请刷新后核对。")
    return issue_id


def save_issue(form, user_id, operator):
    try:
        owner, issue_no = signing.loads(form.get("registration_token", ""), salt=SALT, max_age=86400)
        if owner != user_id:
            raise signing.BadSignature()
    except (signing.BadSignature, ValueError):
        raise ValidationError("登记表已过期，请刷新页面后重新填写。") from None
    category = form.get("issue_type")
    contact = form.get("contact_target")
    description = form.get("description", "").strip()
    if category not in TYPES or contact not in CONTACTS or not 1 <= len(description) <= 500:
        raise ValidationError("请填写有效的问题类型、联系对象和问题描述。")
    links = [form.get(name) or None for name in ("package_id", "responsible_courier_id")]
    if any(value is not None and (not value.isascii() or not value.isdecimal()
            or len(value) > 19 or int(value) < 1) for value in links):
        raise ValidationError("关联包裹或快递员编号无效。")
    try:
        db.execute(
            """INSERT INTO issue_ticket
               (issue_no, package_id, issue_type, reporter_name, responsible_courier_id, contact_target, description)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            [issue_no, links[0], category, operator, links[1], contact, description],
        )
    except db.AppDatabaseError as exc:
        # Reconcile an ambiguous commit before allowing a replay with this same token.
        try:
            saved = db.fetch_one("SELECT issue_no FROM issue_ticket WHERE issue_no=%s AND reporter_name=%s",
                                 [issue_no, operator])
        except db.AppDatabaseError:
            raise exc from None
        if not saved:
            raise
        return issue_no, False
    return issue_no, True

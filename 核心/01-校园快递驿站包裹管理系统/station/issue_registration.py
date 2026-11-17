"""Validate and save the confirmed issue form."""
from uuid import uuid4

from django.core import signing
from django.core.exceptions import ValidationError

from experiments.exp7.__main__ import TYPES
from . import db

SALT = "station.issue.registration"
CONTACTS = {"COURIER", "SENDER", "RECIPIENT"}


def new_token(user_id):
    return signing.dumps((user_id, "IS" + uuid4().hex.upper()), salt=SALT)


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

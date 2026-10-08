from __future__ import annotations

from django import template


register = template.Library()


STATUS_LABELS = {
    "IN_STOCK": "在库",
    "PICKED_UP": "已取件",
    "STALE": "滞留",
    "RETURN_PENDING": "待退回",
    "RETURNED": "已退回",
    "PROBLEM": "问题件",
    "NORMAL": "正常",
    "DUE_SOON": "临近滞留",
    "OVERDUE": "已超期",
    "PENDING": "待发送",
    "SENT": "已发送",
    "FAILED": "发送失败",
    "CANCELLED": "已取消",
    "REGISTERED": "已登记",
    "CONTACTED": "已联系",
    "PROCESSING": "处理中",
    "RESOLVED": "已解决",
    "CLOSED": "已关闭",
    "DAMAGED": "破损件",
    "MIS_SORTED": "错分件",
    "NO_HEAD": "无头件",
    "LOST": "遗失件",
    "OTHER": "其他",
    "CREATED": "待称重",
    "WEIGHED": "已计费",
    "LABEL_PRINTED": "已出面单",
    "HANDED_OVER": "已交接",
    "SHIPMENT_PICKUP": "寄件揽收",
}

SUCCESS_VALUES = {"PICKED_UP", "SENT", "RESOLVED", "CLOSED", "HANDED_OVER", "NORMAL", "正常", "已解决", "已关闭", "已发送", "已取件", "已交接"}
WARNING_VALUES = {"STALE", "RETURN_PENDING", "PENDING", "DUE_SOON", "CONTACTED", "PROCESSING", "WEIGHED", "即将滞留", "已滞留", "需退回", "待发送", "处理中", "已联系"}
DANGER_VALUES = {"PROBLEM", "FAILED", "OVERDUE", "DAMAGED", "LOST", "问题件", "发送失败"}
INFO_VALUES = {"IN_STOCK", "REGISTERED", "LABEL_PRINTED", "CREATED"}


@register.filter
def status_label(value):
    if value is None or value == "":
        return "-"
    return STATUS_LABELS.get(str(value), value)


@register.filter
def status_tone(value):
    value = str(value or "")
    if value in SUCCESS_VALUES:
        return "success"
    if value in WARNING_VALUES:
        return "warning"
    if value in DANGER_VALUES:
        return "danger"
    if value in INFO_VALUES:
        return "info"
    return "neutral"


@register.filter
def mask_phone(value):
    text = str(value or "")
    if len(text) >= 7:
        return f"{text[:3]}****{text[-4:]}"
    return text or "-"


@register.filter
def mask_tracking(value):
    text = str(value or "")
    if len(text) <= 6:
        return text or "-"
    return f"{text[:3]}····{text[-4:]}"


@register.filter
def mask_pickup_code(value):
    text = str(value or "")
    if not text:
        return "-"
    if "-" in text:
        parts = text.split("-")
        return "-".join(parts[:-1] + ["••••"])
    if len(text) > 4:
        return f"{text[:2]}••••{text[-2:]}"
    return "••••"


@register.filter
def mask_contact(value):
    text = str(value or "")
    if text.isdigit() and len(text) >= 7:
        return mask_phone(text)
    if "@" in text:
        name, domain = text.split("@", 1)
        return f"{name[:2]}***@{domain}"
    if len(text) > 5:
        return f"{text[:2]}***{text[-2:]}"
    return text or "-"

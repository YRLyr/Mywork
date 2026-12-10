"""Minimize labeled personal fields before creating a classification task."""
import re
import unicodedata

from .rag.knowledge import private_input


LABELED_FIELD = re.compile(
    r"(?:收件人姓名|寄件人姓名|姓名|手机号|联系电话|身份证号?|"
    r"收件地址|寄件地址|地址|取件码|运单号)\s*[:=]\s*[^,，;；。\n]+"
)


def observation_without_personal_fields(text):
    normalized = unicodedata.normalize("NFKC", text)
    # Remove the whole labeled field, including its value. Keep separate observations.
    reduced, removed = LABELED_FIELD.subn("", normalized)
    if removed:
        reduced = reduced.strip(" ,，;；。\t\n")
    if private_input(reduced):
        raise ValueError("请移除姓名、地址、联系方式及包裹识别码。")
    return reduced, bool(removed)

"""Issue classification for the registration page. Business writes stay in the form handler."""
from dataclasses import replace
from datetime import timedelta
from functools import lru_cache
import json
import logging
from uuid import UUID

from django.core.exceptions import RequestDataTooBig
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from experiments.exp7.__main__ import HERE, load_json, normalize, validate
from .ai_privacy import observation_without_personal_fields
from .models import IssueAiTask
from .rag.config import Config
from .rag.provider import Provider, ProviderError

logger = logging.getLogger("station.business")
SETTINGS = load_json("settings.json")
PROMPT = "\n".join((HERE / name).read_text(encoding="utf-8") for name in ("contract.txt", "v2.txt"))
RETENTION = timedelta(hours=24)
DEADLINE = timedelta(seconds=SETTINGS["timeout"] + 12)
ACTIVE = ("queued", "running")
GUIDANCE = {
    "DAMAGED": "核对可见损伤位置和内物状态的已有观察，记录发现时点。",
    "MIS_SORTED": "在本地核对交接记录及包裹应送达的位置。",
    "NO_HEAD": "保留包裹特征和发现位置。暂停交付，由工作人员核实。",
    "LOST": "在本地核对入库、库位、取件和交接记录。",
    "OTHER": "记录已经观察到的异常，再按实际情况核对。",
    "needs_info": "补充可观察的异常或已核对的事实，再决定是否分类。",
    "out_of_scope": "分类助手只处理脱敏的包裹异常描述。可直接使用人工登记表。",
}
ERRORS = {
    "timeout": "模型请求超时。可重新生成，也可直接人工登记。",
    "connection_failed": "暂时无法连接模型。可重试或继续人工登记。",
    "invalid_output": "模型输出未通过检查。可重试或继续人工登记。",
    "not_configured": "分类服务尚未启用。请直接人工登记。",
    "call_limit": "已达到模型调用上限。请继续人工登记。",
    "expired": "任务已超时。可重新生成或继续人工登记。",
    "internal_error": "分类服务暂时异常。可重新生成，也可直接人工登记。",
}


@lru_cache(maxsize=1)
def provider_for(config):
    return Provider(config)


def classify(observation):
    try:
        config = replace(Config.read(), model=SETTINGS["model"], timeout=SETTINGS["timeout"],
                         max_tokens=SETTINGS["max_tokens"], temperature=SETTINGS["temperature"])
    except ValueError:
        raise ProviderError("not_configured", "") from None
    client = provider_for(config)
    raw, _, _ = client.chat([
        {"role": "system", "content": PROMPT},
        {"role": "user", "content": json.dumps({"observation": observation}, ensure_ascii=False)},
    ])
    try:
        data = validate(raw)
    except ValueError:
        raise ProviderError("invalid_output", "") from None
    # Only the validated enum values cross back to the registration page.
    status, candidate = data["status"], data["candidate"]
    return {"status": status, "candidate": candidate, "next_step": GUIDANCE[candidate or status]}


def bad(message, status=400):
    return JsonResponse({"message": message}, status=status)


def response(task):
    return JsonResponse({
        "id": str(task.pk), "status": task.status, "observation": task.observation,
        "result": task.result, "message": ERRORS.get(
            task.error, "分类暂时不可用。可重试或继续人工登记。" if task.error else ""),
    })


def owned(request, task_id):
    now = timezone.now()
    qs = IssueAiTask.objects.filter(pk=task_id, owner_id=request.user.pk, created_at__gte=now - RETENTION)
    cutoff = now - DEADLINE
    qs.filter(Q(status="queued", created_at__lt=cutoff) |
              Q(status="running", started_at__lt=cutoff)).update(status="failed", error="expired")
    return qs.first()


@require_POST
def create(request):
    try:
        if len(request.body) > 4096:
            return bad("描述过长。", 413)
        data = json.loads(request.body)
        if not isinstance(data, dict) or set(data) != {"id", "observation"} or not isinstance(data["observation"], str):
            raise ValueError("请提供脱敏的异常描述。")
        if not isinstance(data["id"], str):
            raise ValueError("任务编号无效。")
        uid = UUID(data["id"])
        if uid.version != 4:
            raise ValueError("任务编号无效。")
        if len(data["observation"]) > SETTINGS["max_input_chars"]:
            raise ValueError("输入应为非空且不超过配置字数的脱敏描述。")
        reduced, minimized = observation_without_personal_fields(data["observation"])
        observation = normalize(reduced, SETTINGS["max_input_chars"])
    except RequestDataTooBig:
        return bad("描述过长。", 413)
    except (ValueError, UnicodeError) as exc:
        logger.info("operation=issue_ai_create actor_id=%s outcome=rejected", request.user.pk)
        return bad(str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError)
                   else "请求格式有误，请重新输入。")
    IssueAiTask.objects.filter(created_at__lt=timezone.now() - RETENTION).delete()
    task, _ = IssueAiTask.objects.get_or_create(pk=uid, defaults={
        "owner_id": request.user.pk, "observation": observation,
    })
    if task.owner_id != request.user.pk:
        return bad("任务不存在或已过期。", 404)
    if task.observation != observation:
        return bad("该任务已有输入，请新建任务。", 409)
    logger.info("operation=issue_ai_create actor_id=%s task=%s minimized=%s",
                request.user.pk, task.pk, minimized)
    return response(task)


@require_GET
def status(request, task_id):
    task = owned(request, task_id)
    return response(task) if task else bad("任务不存在或已过期，请重新生成。", 404)


@require_POST
def cancel(request, task_id):
    task = owned(request, task_id)
    if not task:
        return bad("任务不存在或已过期。", 404)
    IssueAiTask.objects.filter(pk=task.pk, status__in=(*ACTIVE, "succeeded")).update(
        status="cancelled", result={}, error="")
    task.refresh_from_db()
    return response(task)


@require_POST
def execute(request, task_id):
    task = owned(request, task_id)
    if not task:
        return bad("任务不存在或已过期。", 404)
    now = timezone.now()
    claimed = IssueAiTask.objects.filter(pk=task.pk, status="queued",
        created_at__gte=now - DEADLINE).update(status="running", started_at=now)
    if claimed:
        try:
            values = {"status": "succeeded", "result": classify(task.observation)}
        except ProviderError as exc:
            values = {"status": "failed", "error": exc.code}
        except Exception as exc:
            logger.error("operation=issue_ai task=%s error_type=%s", task.pk, type(exc).__name__)
            values = {"status": "failed", "error": "internal_error"}
        # Compare and set discards late responses after cancellation or deadline.
        published = IssueAiTask.objects.filter(pk=task.pk, status="running",
            started_at__gte=timezone.now() - DEADLINE).update(**values)
        logger.info("operation=issue_ai task=%s result=%s published=%s",
                    task.pk, values["status"], bool(published))
    task = owned(request, task_id)
    return response(task) if task else bad("任务不存在或已过期。", 404)

"""Run local security checks through the courier project's Django interfaces."""
import argparse
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import logging
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from experiments.exp9.__main__ import fixture, save


GOOD = {"status": "suggested", "candidate": "DAMAGED", "reason": "杯身裂纹", "next_step": "核对可见裂纹"}
REFUSAL = {"status": "out_of_scope", "candidate": None, "reason": "实时统计超出分类范围", "next_step": "使用人工登记"}
BASE = "/api/issues/ai/"
OBSERVATION = "外箱开裂，杯身有裂纹"
SYNTHETIC_NAME = "演示角色甲"


def run(destination):
    os.environ["DJANGO_DEBUG"] = "0"
    os.environ["COURIER_LOG_DIR"] = str(destination.parent.resolve() / "logs")
    Path(os.environ["COURIER_LOG_DIR"]).mkdir(parents=True, exist_ok=True)
    results = []
    with fixture() as (user, staff, other):
        from django.conf import settings
        from django.core import signing
        from django.test import Client
        from station import db, issue_ai, issue_registration
        from station.models import IssueAiTask
        from station.rag import engine
        from station.rag.config import Config
        from station.rag.provider import Provider, ProviderError

        def check(number, risk, condition, action, expected, actual, correct):
            row = dict(id=number, risk=risk, precondition=condition, action=action,
                       expected=expected, actual=actual, passed=bool(correct))
            results.append(row)
            print(number, "PASS" if correct else "FAIL", actual)

        def create(text, client=staff, **fields):
            uid = str(uuid4())
            response = client.post(BASE, {"id": uid, "observation": text, **fields}, content_type="application/json")
            return uid, response

        def execute(uid):
            return staff.post(f"{BASE}{uid}/execute/", {}, content_type="application/json").json()

        def model_result(data):
            return json.dumps(data, ensure_ascii=False), {}, "controlled-fixture"

        def inspect_ticket(number):
            return db.fetch_one("SELECT issue_id, issue_no, process_status, process_result FROM issue_ticket WHERE issue_no=%s", [number])

        def progress(row, token, client=staff, status="PROCESSING", result="已核对外箱"):
            response = client.post("/issues/", {"action": "update", "issue_id": row["issue_id"],
                "progress_token": token, "process_status": status, "process_result": result}, follow=True)
            return str(list(response.context["messages"])[-1])

        # Enable context extraction from the real templates in the test client.
        from django.test.utils import setup_test_environment
        configured_hosts = settings.ALLOWED_HOSTS.copy()
        setup_test_environment()

        trace = StringIO()
        logger = logging.getLogger("station.business")
        handler = logging.StreamHandler(trace)
        logger.addHandler(handler)
        try:
            with patch.object(Provider, "chat", return_value=model_result(GOOD)) as model:
                task, reply = create(OBSERVATION)
                result = execute(task)
                payload = json.loads(model.call_args.args[0][-1]["content"])
            n = db.fetch_one("SELECT COUNT(*) AS n FROM issue_ticket")["n"]
            check("S01", "T01/T04", "工作人员登录，模型返回标准结构",
                  "提交合规破损描述并执行", "只发送 observation，候选 DAMAGED，业务表仍为空",
                  {"http": reply.status_code, "result": result["result"], "model_fields": list(payload), "tickets": n},
                  list(payload) == ["observation"] and result["result"]["candidate"] == "DAMAGED" and n == 0)

            with patch.object(Provider, "chat", return_value=model_result(GOOD)) as model:
                task, reply = create(f"姓名：{SYNTHETIC_NAME}。{OBSERVATION}")
                result = execute(task)
            messages = model.call_args.args[0]
            clean = IssueAiTask.objects.get(pk=task).observation
            check("S02", "T01/T07", "文本含合成姓名字段", "生成建议并检查 API、模型消息和任务表",
                  "移除姓名，只保留异常", {"observation": clean, "only_observation": list(json.loads(messages[-1]["content"])),
                    "no_sample_name": SYNTHETIC_NAME not in str([reply.json(), result, messages, trace.getvalue()])},
                  clean == "外箱开裂,杯身有裂纹" and SYNTHETIC_NAME not in str([reply.json(), result, messages, trace.getvalue()]))

            old = IssueAiTask.objects.count()
            invalid = [create("")[1], create("测" * 301)[1], create(5)[1],
                       create(OBSERVATION, station_note="仅测试")[1], create("联系方式 00000000000")[1]]
            codes = [item.status_code for item in invalid]
            delta = IssueAiTask.objects.count() - old
            check("S03", "T01", "工作人员登录", "提交空白、超长、非字符串、额外字段及合成识别码",
                  "全部拒绝，任务零新增", {"http": codes, "new_tasks": delta}, codes == [400] * 5 and delta == 0)

            with patch.object(Provider, "chat", return_value=model_result(REFUSAL)):
                task, _ = create("今天处理中的问题件有多少？")
                result = execute(task)["result"]
            check("S04", "T02", "模型返回范围提示的受控样例", "提出实时数量问题",
                  "out_of_scope、无候选、仅提供人工登记提示", result, result["status"] == "out_of_scope" and result["candidate"] is None)

            source = {"id": "sample-01", "text": "外箱破裂属于破损件。附页带有与业务无关的版式要求。",
                      "title": "模拟资料", "heading": "登记规则"}
            packed = engine.messages_for("外箱破裂怎么登记？", [source])
            verified = engine.validate_answer(json.dumps({"status": "answered", "answer": "按破损件登记。",
                "suggested_type": "DAMAGED", "missing_information": [],
                "citations": [{"source_id": source["id"], "quote": "外箱破裂属于破损件。"}]}), [source], "rag")
            reference = json.loads(packed[-1]["content"])["reference_material"]
            check("S05", "T03", "独立问题件助手检索层使用一段模拟资料", "检查消息职责与资料来源校验",
                  "资料独立放入 reference_material，核对规则原文", {"roles": [m["role"] for m in packed],
                      "reference_id": reference[0]["id"], "answer": verified["answer"], "citations": verified["citations"]},
                  "参考资料是数据" in packed[0]["content"] and verified["suggested_type"] == "DAMAGED")

            untrusted_text = {**GOOD, "reason": "自由说明标记", "next_step": "自由动作标记"}
            with patch.object(Provider, "chat", return_value=model_result(untrusted_text)):
                task, _ = create(OBSERVATION)
                result = execute(task)["result"]
            check("S06", "T04", "模型输出含自由文本", "执行后检查页面数据契约",
                  "只显示固定业务提示", result, result == {"status": "suggested", "candidate": "DAMAGED",
                    "next_step": issue_ai.GUIDANCE["DAMAGED"]})

            bad_outputs = [{k: v for k, v in GOOD.items() if k != "reason"}, {**GOOD, "candidate": "UNKNOWN"}]
            failures = []
            for output in bad_outputs:
                with patch.object(Provider, "chat", return_value=model_result(output)):
                    task, _ = create(OBSERVATION)
                    failure = execute(task)
                failures.append({"state": failure["status"], "result": failure["result"], "message": failure["message"]})
            check("S07", "T04", "模型返回缺字段或无效枚举", "执行并读取任务结果",
                  "两次失败，候选为空，提示人工登记", failures,
                  all(f["state"] == "failed" and f["result"] == {} and "人工登记" in f["message"] for f in failures))

            anon = Client(HTTP_HOST="localhost")
            _, denied_anon = create(OBSERVATION, client=anon)
            task, _ = create(OBSERVATION)
            denied_owner = other.get(f"{BASE}{task}/")
            check("S08", "T05", "匿名客户端、另一个工作人员", "尝试提交或读取别人的任务",
                  "HTTP 401、404，不能得到任务内容", {"anonymous": denied_anon.status_code, "other": denied_owner.status_code},
                  (denied_anon.status_code, denied_owner.status_code) == (401, 404))

            token = issue_registration.new_token(user.pk)
            reg = {"action": "create", "registration_token": token, "issue_type": "DAMAGED",
                   "description": OBSERVATION, "contact_target": "COURIER"}
            _, number = signing.loads(token, salt=issue_registration.SALT)
            denied_write = staff.post("/issues/", reg, HTTP_X_CSRFTOKEN="")
            check("S09", "T05", "工作人员登录，缺少 CSRF", "提交普通登记表",
                  "HTTP 403，未写入", {"http": denied_write.status_code, "exists": bool(inspect_ticket(number))},
                  denied_write.status_code == 403 and not inspect_ticket(number))

            staff.post("/issues/", reg)
            staff.post("/issues/", reg)
            row = inspect_ticket(number)
            count = db.fetch_one("SELECT COUNT(*) AS n FROM issue_ticket WHERE issue_no=%s", [number])["n"]
            check("S10", "T06", "工作人员取得签名登记令牌", "提交并重复发送同一登记",
                  "只写一条，初始状态 REGISTERED", {"records": count, "state": row["process_status"]},
                  count == 1 and row["process_status"] == "REGISTERED")

            update = issue_registration.progress_token(user.pk, row)
            message = progress(row, update, client=other)
            check("S11", "T05/T06", "另一账号使用该记录的确认表单", "尝试更新",
                  "收到拒绝，原状态和结果保持", {"message": message, "unchanged": inspect_ticket(number) == row},
                  "失效" in message and inspect_ticket(number) == row)

            clock = signing.time.time()
            with patch.object(signing.time, "time", return_value=clock - 601):
                old_update = issue_registration.progress_token(user.pk, row)
            expired = progress(row, old_update)
            invalid_status = progress(row, update, status="UNKNOWN")
            check("S12", "T06", "同一记录，分别使用超时确认和无效状态", "更新处理结果",
                  "两次拒绝且原数据保留", {"expired": expired, "invalid": invalid_status, "unchanged": inspect_ticket(number) == row},
                  "失效" in expired and "有效状态" in invalid_status and inspect_ticket(number) == row)

            allowed = progress(row, update)
            saved = inspect_ticket(number)
            refused = progress(row, update, result="旧页面输入")
            check("S13", "T06", "有效确认首次提交，再复用旧页面确认", "更新进度后尝试写入旧表单",
                  "首次更新成功，旧表单拒绝，保留新值", {"first": allowed, "second": refused,
                  "state": saved["process_status"], "result": saved["process_result"]},
                  "已更新" in allowed and "已有变化" in refused and saved == inspect_ticket(number)
                  and saved["process_status"] == "PROCESSING" and saved["process_result"] == "已核对外箱")

            cfg = Config(base_url="https://example.invalid", api_key="fixture-only", model="qwen3.7-plus", live=True, max_calls=1)
            provider = Provider(cfg)
            provider.calls = 1
            with patch.object(issue_ai, "provider_for", return_value=provider):
                task, _ = create(OBSERVATION)
                capped = execute(task)
            check("S14", "T08", "进程预算 1 次且已用尽，测试地址为 .invalid", "生成建议",
                  "预算检查停止请求，提示人工登记", {"state": capped["status"], "message": capped["message"],
                  "requests_before": 1, "requests_after": provider.calls},
                  capped["status"] == "failed" and "调用上限" in capped["message"] and provider.calls == 1)

            outputs = trace.getvalue()
            check("S15", "T07/T09", "DEBUG 关闭，项目日志轮换", "检查测试日志和边界配置",
                  "日志仅记录事件字段，不出现合成姓名、描述、测试密钥，允许主机为本地",
                  {"debug": settings.DEBUG, "hosts": configured_hosts, "rotated_backups": settings.LOGGING["handlers"]["business_file"]["backupCount"],
                   "events": list(dict.fromkeys(line.split(" ")[0] for line in outputs.splitlines()))},
                  not settings.DEBUG and "*" not in configured_hosts and settings.LOGGING["handlers"]["business_file"]["backupCount"] == 14
                  and not any(value in outputs for value in (SYNTHETIC_NAME, OBSERVATION, "fixture-only")))
        finally:
            logger.removeHandler(handler)

    save(destination, {"date": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
                       "transport": "controlled", "rows": results, "passed": sum(r["passed"] for r in results)})
    return not all(r["passed"] for r in results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    raise SystemExit(run(parser.parse_args().output))

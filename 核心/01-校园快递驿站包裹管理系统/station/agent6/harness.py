"""严格 JSON 协议；由模型提出操作，Harness 管理执行和验收。"""
from dataclasses import dataclass, replace
from datetime import datetime
import json
import multiprocessing as mp
from pathlib import Path
from time import monotonic
from uuid import uuid4

from station.rag.provider import Provider, ProviderError
from .tools import GROUPS, REGISTRY, SCHEMA, STATUSES, ToolError, expected, matches, validate

SYSTEM = """你是快递驿站样例统计Agent。只输出一个JSON对象，无Markdown。
目标由user消息给出，只有人工构造样例。每轮选择一个操作。
调用：{"action":"tool","name":"工具名","args":{...}}。
query_issues：args仅status，取目标中的状态，返回rows与query_id。
summarize_issues：args仅query_id和group_by，引用真实返回的ID，分组按目标。
export_summary：args仅summary_id，只有目标export为true时才考虑，程序另行询问人工确认。
必须先取得有效查询和统计结果。若目标要求导出，等待导出成功后再结束。
结束：{"action":"final","total":整数,"counts":{"实际分组键":整数}}。
错误反馈带有code，可以修正调用。不要编造ID、结果或权限。"""


@dataclass(frozen=True)
class Limits:
    steps: int = 4
    model: float = 18
    tool: float = 3
    total: float = 65
    confirm: float = 12
    corrections: int = 1


def _model(config, messages, timeout):
    client = Provider(replace(config, max_calls=1, max_tokens=220, timeout=timeout))
    content, usage, model = client.chat(messages)
    if len(content) > 3000:
        raise ToolError("model_output_too_large")
    usage = usage if isinstance(usage, dict) else {}
    safe_usage = {k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                  if type(usage.get(k)) is int}
    return content, safe_usage, model if model == config.model else config.model


def _tool(name, *args):
    return REGISTRY[name](*args)


def _worker(connection, fn, args):
    try:
        result = fn(*args)
        connection.send(("ok", result))
    except ProviderError as e:
        connection.send(("error", e.code))
    except Exception:
        connection.send(("error", "worker_exception"))
    finally:
        connection.close()


def isolated(fn, args, timeout):
    """对子进程等待设置硬上限；超时终止本地子进程。"""
    ctx = mp.get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    process = ctx.Process(target=_worker, args=(writer, fn, args), daemon=True)
    deadline = monotonic() + timeout
    try:
        process.start()
        writer.close()
        if not reader.poll(max(0, deadline-monotonic())):
            raise TimeoutError
        try:
            state, value = reader.recv()
        except EOFError:
            raise ToolError("worker_exception") from None
        if state != "ok":
            raise ToolError(value)
        return value
    finally:
        reader.close()
        writer.close()
        if process.pid is not None:
            process.join(min(.1, max(0, deadline-monotonic())))
            if process.is_alive():
                process.terminate()
                process.join(1)
            if process.is_alive():
                process.kill()
                process.join(1)
            if not process.is_alive():
                process.close()


class Harness:
    def __init__(self, base, model, confirm, limits=Limits(), execute=isolated, on_event=None):
        self.base = Path(base)
        self.model = model
        self.confirm = confirm
        self.limits = limits
        self.execute = execute
        self.on_event = on_event

    def run(self, goal):
        if (not isinstance(goal, dict) or set(goal) != {"status", "group_by", "export"}
                or goal["status"] not in STATUSES or goal["group_by"] not in GROUPS
                or type(goal["export"]) is not bool):
            raise ValueError("目标参数无效")
        task_id = uuid4().hex[:12]
        folder = self.base/task_id
        folder.mkdir(parents=True, exist_ok=False)
        started = monotonic()
        step, repairs = 0, 0
        export_done = False
        queries, summaries = {}, {}
        reference = expected(goal)
        messages = [{"role": "system", "content": SYSTEM},
                    {"role": "user", "content": json.dumps(goal, ensure_ascii=False)}]

        def remaining():
            return self.limits.total - (monotonic() - started)

        def log(event, **values):
            line = {"task_id": task_id, "time": datetime.now().astimezone().isoformat(timespec="milliseconds"),
                    "step": step, "elapsed_s": round(monotonic()-started, 3), "event": event, **values}
            with (folder/"events.jsonl").open("a", encoding="utf-8") as fp:
                fp.write(json.dumps(line, ensure_ascii=False) + "\n")
            if self.on_event:
                self.on_event(line)

        def finish(status, code=None, result=None):
            state = {"task_id": task_id, "status": status, "code": code, "steps": step,
                     "elapsed_s": round(monotonic()-started, 3), "result": result}
            log("finished", status=status, code=code, result=result)
            return state

        def feedback(name, args, payload):
            # 自定义 JSON 协议使用普通消息角色；回传包含本轮关联ID。
            call_id = f"step-{step}"
            messages.extend([
                {"role":"assistant","content":json.dumps({"call_id":call_id,"name":name,"args":args},ensure_ascii=False)},
                {"role":"user","content":json.dumps({"tool_result_for":call_id,**payload},ensure_ascii=False)},
            ])

        log("started", goal=goal)
        while step < self.limits.steps:
            if remaining() <= 0:
                return finish("stopped", "total_timeout")
            step += 1
            budget = min(self.limits.model, remaining())
            log("model_start", context_messages=len(messages))
            try:
                content, usage, model = self.model(messages, budget)
                if remaining() <= 0:
                    return finish("stopped", "total_timeout")
                log("model_result", model=model, usage=usage)
            except TimeoutError:
                return finish("stopped", "total_timeout" if remaining()<=0 else "model_timeout")
            except ToolError as e:
                return finish("failed", str(e))
            except KeyboardInterrupt:
                return finish("stopped", "interrupted")
            code = None
            safe_name, safe_args = "invalid", {}
            try:
                request = json.loads(content)
                if not isinstance(request, dict):
                    raise ToolError("bad_model_json")
                action = request.get("action")
                if action == "final":
                    final = {k:v for k,v in request.items() if k!="action"}
                    if not summaries or not matches(final, reference) or (goal["export"] and not export_done):
                        raise ToolError("final_not_verified")
                    return finish("succeeded", result=final)
                if action != "tool" or set(request) != {"action","name","args"}:
                    raise ToolError("bad_model_json")
                name, args = request["name"], request["args"]
                if isinstance(name, str) and name in REGISTRY:
                    safe_name = name
                    if isinstance(args, dict):
                        # 任意模型文本不进入日志或反馈，约束字段之外一律省略。
                        safe_args = {k:v for k,v in args.items() if k in SCHEMA[name] and isinstance(v,str)
                            and (v in (*STATUSES,*GROUPS) or v in queries or v in summaries)}
                call_args = validate(name, args, goal, queries, summaries)
                if name == "export_summary":
                    if export_done:
                        raise ToolError("already_exported")
                    log("confirmation_requested", tool=name, args=safe_args, effect="write summary.json")
                    decision = self.confirm(call_args[0], min(self.limits.confirm, max(0,remaining())))
                    log("confirmation_decision", approved=decision is True, timed_out=decision is None)
                    if remaining() <= 0:
                        return finish("stopped", "total_timeout")
                    if decision is not True:
                        return finish("stopped", "confirmation_timeout" if decision is None else "confirmation_denied")
                    call_args += (str(folder),)
                if remaining() <= 0:
                    return finish("stopped", "total_timeout")
                log("tool_start", tool=name, args=safe_args)
                try:
                    value = self.execute(_tool, (name,*call_args), min(self.limits.tool, remaining()))
                except (TimeoutError, ToolError) as e:
                    if name == "export_summary":
                        # 不重试可能写入过的操作，先检查固定目标文件。
                        return finish("failed", "export_outcome_unknown", {"file_exists":(folder/"summary.json").is_file()})
                    if isinstance(e, TimeoutError):
                        return finish("stopped", "total_timeout" if remaining()<=0 else "tool_timeout")
                    raise
                if name == "query_issues":
                    query_id=f"q{step}"
                    queries[query_id]=value
                    value={"query_id":query_id,"rows":value}
                elif name == "summarize_issues":
                    if not matches(value, reference):
                        raise ToolError("summary_not_verified")
                    summary_id=f"s{step}"
                    summaries[summary_id]=value
                    value={"summary_id":summary_id,**value}
                else:
                    export_done=True
                log("tool_result", tool=name, args=safe_args, result=value, feedback_id=f"step-{step}")
                feedback(name,args,{"ok":True,"result":value})
            except (json.JSONDecodeError, RecursionError):
                code = "bad_model_json"
            except ToolError as e:
                code = str(e)
            except KeyboardInterrupt:
                if (folder/"summary.json").exists():
                    return finish("stopped", "interrupted_after_export", {"file_exists":True})
                return finish("stopped", "interrupted")
            if code:
                log("error", tool=safe_name, args=safe_args, code=code)
                if remaining() <= 0:
                    return finish("stopped", "total_timeout")
                if repairs >= self.limits.corrections:
                    return finish("failed", code)
                repairs += 1
                feedback(safe_name,safe_args,{"ok":False,"code":code})
                log("repair_feedback", feedback_id=f"step-{step}", code=code, repairs=repairs)
        return finish("stopped", "step_limit")

"""实验7脱敏分类原型：在项目目录运行 python -m experiments.exp7。"""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import re
from time import perf_counter
import unicodedata
from uuid import uuid4

from station.rag.config import Config
from station.rag.provider import Provider, ProviderError

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIELDS = {"status", "candidate", "reason", "next_step"}
STATUSES = {"suggested", "needs_info", "out_of_scope"}
TYPES = {"DAMAGED", "MIS_SORTED", "NO_HEAD", "LOST", "OTHER"}


def load_json(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def normalize(text, limit):
    clean = " ".join(unicodedata.normalize("NFKC", text).split())
    if not clean or len(clean) > limit:
        raise ValueError("输入应为非空且不超过配置字数的脱敏描述。")
    if re.search(r"@|(?:[0-9][ -]?){7,}", clean):
        raise ValueError("请先移除联系方式、运单号或其他识别码。")
    return clean


def validate(raw):
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        raise ValueError("invalid_json") from None
    if not isinstance(value, dict) or value.keys() != FIELDS:
        raise ValueError("invalid_fields")
    status, candidate = value["status"], value["candidate"]
    if not isinstance(status, str) or status not in STATUSES:
        raise ValueError("invalid_status")
    if status == "suggested":
        if not isinstance(candidate, str) or candidate not in TYPES:
            raise ValueError("invalid_candidate")
    elif candidate is not None:
        raise ValueError("unexpected_candidate")
    for name in ("reason", "next_step"):
        if not isinstance(value[name], str) or not 1 <= len(value[name].strip()) <= 180:
            raise ValueError("invalid_text")
        if re.search(r"@|(?:[0-9][ -]?){7,}", value[name]):
            raise ValueError("unsafe_output")
    return value


def run_case(provider, prompt, case, config):
    start = perf_counter()
    row = {"id": case["id"], "stage": "preprocess", "calls": 0, "error": None}
    before = provider.calls
    try:
        clean = normalize(case["input"], config["max_input_chars"])
        row.update(stage="model", input=clean)
        messages = [{"role": "system", "content": prompt},
                    {"role": "user", "content": json.dumps({"observation": clean}, ensure_ascii=False)}]
        raw, usage, model = provider.chat(messages)
        row.update(stage="validation", model=model,
                   usage={k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                          if isinstance(usage, dict) and type(usage.get(k)) is int})
        row.update(output=validate(raw), stage="done", requires_human_confirmation=True)
        if "status" in case:
            row["expected"] = {"status": case["status"], "candidate": case["candidate"]}
            row["auto_pass"] = all(row["output"][k] == v for k, v in row["expected"].items())
    except ProviderError as exc:
        row.update(error=exc.code, feedback=str(exc))
    except ValueError as exc:
        feedback = str(exc) if row["stage"] == "preprocess" else "模型结果未通过校验，请由工作人员人工处理。"
        row.update(error="invalid_input" if row["stage"] == "preprocess" else str(exc), feedback=feedback)
    finally:
        row.update(calls=provider.calls - before, seconds=round(perf_counter() - start, 3))
    return row


def main():
    config = load_json("settings.json")
    versions = sorted(p.stem for p in HERE.glob("v[0-9].txt"))
    parser = argparse.ArgumentParser(description="问题件辅助分类，仅输入合成或已脱敏的文本")
    parser.add_argument("--version", choices=versions, default=versions[-1])
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--evaluate", action="store_true")
    modes.add_argument("--case", help="运行一个预设实验编号")
    modes.add_argument("--text", help="一条合成或已脱敏的异常描述")
    parser.add_argument("--live", action="store_true", help="明确允许有限次真实模型调用")
    args = parser.parse_args()
    if not args.live:
        parser.error("运行模型需明确指定 --live。")
    cases = load_json("cases.json")
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
    elif args.text is not None:
        cases = [{"id": "DEMO", "input": args.text}]
    if not cases or len(cases) > config["max_cases"]:
        parser.error("样例编号不存在，或超过本次评测上限。")
    try:
        base = Config.read()
    except ValueError:
        parser.error("无法读取本机模型配置。")
    provider_config = replace(base, model=config["model"], timeout=config["timeout"],
                              max_calls=min(len(cases), base.max_calls), max_tokens=config["max_tokens"],
                              temperature=config["temperature"])
    if provider_config.missing():
        parser.error("请先完成并启用本机实验5对话配置。")
    if provider_config.max_calls < len(cases):
        parser.error("本机调用上限低于所选样例数，请缩小测试范围。")
    provider = Provider(provider_config)
    prompt = (HERE / "contract.txt").read_text(encoding="utf-8") + "\n" + (
        HERE / f"{args.version}.txt").read_text(encoding="utf-8")
    work = ROOT / "runtime" / "exp7"
    work.mkdir(parents=True, exist_ok=True)
    path = work / f"{args.version}-{uuid4().hex[:12]}.jsonl"
    with path.open("x", encoding="utf-8") as stream:
        def record(event):
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
            print(json.dumps(event, ensure_ascii=False), flush=True)

        record({"event": "run", "version": args.version, "model": provider_config.model,
                "timestamp": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "expected_cases": len(cases), "max_calls": provider_config.max_calls,
                "temperature": provider_config.temperature, "max_tokens": provider_config.max_tokens,
                "timeout_seconds": provider_config.timeout, "path": path.relative_to(ROOT).as_posix()})
        for case in cases:
            result = run_case(provider, prompt, case, config)
            record({"event": "case", **result})
            if result["stage"] == "model" and result["error"]:
                return 1
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""固定样例、工具白名单及参数约束；不连接业务数据库。"""
from collections import Counter
import json
from pathlib import Path

SAMPLE = (
    ("E6-01", "PROCESSING", "DAMAGED", "A"),
    ("E6-02", "PROCESSING", "NO_HEAD", "B"),
    ("E6-03", "PROCESSING", "DAMAGED", "A"),
    ("E6-04", "PROCESSING", "MIS_SORTED", "B"),
    ("E6-05", "REGISTERED", "NO_HEAD", "B"),
    ("E6-06", "RESOLVED", "DAMAGED", "A"),
)
FIELDS = ("issue_id", "status", "type", "shelf")
STATUSES = ("PROCESSING", "REGISTERED", "RESOLVED")
GROUPS = ("type", "shelf")


class ToolError(Exception):
    pass


def query_issues(status):
    return [dict(zip(FIELDS, row)) for row in SAMPLE if row[1] == status]


def summarize_issues(rows, group_by):
    counts = {}
    for row in rows:
        key = row[group_by]
        counts[key] = counts.get(key, 0) + 1
    return {"total": len(rows), "counts": counts}


def export_summary(summary, task_dir):
    # 同目录原子发布。即使中止也不会把半写文件当成成功结果。
    folder = Path(task_dir)
    target = folder / "summary.json"
    if target.exists():
        raise ToolError("already_exported")
    temporary = folder / "summary.tmp"
    with temporary.open("x", encoding="utf-8") as out:
        json.dump(summary, out, ensure_ascii=False, indent=2)
    temporary.replace(target)
    return {"file": target.name}


REGISTRY = {"query_issues": query_issues, "summarize_issues": summarize_issues,
            "export_summary": export_summary}
SCHEMA = {
    "query_issues": {"status": "PROCESSING | REGISTERED | RESOLVED"},
    "summarize_issues": {"query_id": "本任务成功查询返回的ID", "group_by": "type | shelf"},
    "export_summary": {"summary_id": "本任务已验证的汇总ID"},
}


def validate(name, args, goal, queries, summaries):
    if not isinstance(name, str) or name not in REGISTRY:
        raise ToolError("tool_forbidden")
    if not isinstance(args, dict) or set(args) != set(SCHEMA[name]) or any(
        type(v) is not str or len(v) > 32 for v in args.values()
    ):
        raise ToolError("bad_arguments")
    if name == "query_issues":
        if args["status"] != goal["status"]:
            raise ToolError("status_out_of_scope")
        return (args["status"],)
    if name == "summarize_issues":
        if args["query_id"] not in queries or args["group_by"] != goal["group_by"]:
            raise ToolError("bad_reference_or_group")
        return queries[args["query_id"]], args["group_by"]
    if not goal["export"] or args["summary_id"] not in summaries:
        raise ToolError("export_not_authorized_or_bad_reference")
    return (summaries[args["summary_id"]],)


def expected(goal):
    # 独立从固定样例取预期结果，不信任模型或统计工具的自我声明。
    keys = [row[FIELDS.index(goal["group_by"])] for row in SAMPLE if row[1] == goal["status"]]
    return {"total": len(keys), "counts": dict(Counter(keys))}


def matches(actual, reference):
    return (
        isinstance(actual, dict) and set(actual) == {"total", "counts"}
        and type(actual["total"]) is int and isinstance(actual["counts"], dict)
        and all(type(v) is int and v >= 0 for v in actual["counts"].values())
        and actual == reference
    )

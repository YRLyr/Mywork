"""Replay the issue registration workflow against the current checkout."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
CASES = HERE / "cases.json"
LIVE_IDS = {"R01", "R08"}
REPEAT_IDS = LIVE_IDS | {"R18", "R22"}
PRICES = {"prompt_tokens": 2, "completion_tokens": 8}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def summary(rows):
    counts = Counter(row["verdict"] for row in rows)
    times = [row["seconds"] for row in rows if row["seconds"] is not None]
    live = [row for row in rows if row["scenario"] == "live" and row["seconds"] is not None]
    usage = Counter()
    for row in rows:
        for event in row["trace"]:
            usage.update(event.get("usage", {}))
    return {
        "total": len(rows), "pass": counts["pass"], "fail": counts["fail"],
        "not_run": counts["not_run"], "pending_review": counts["pending_review"],
        "pass_rate": round(counts["pass"] / len(rows), 6),
        "mean_seconds": round(sum(times) / len(times), 4) if times else None,
        "classification_mean_seconds": round(sum(row["seconds"] for row in live) / len(live), 4) if live else None,
        "requests": sum(row.get("actual", {}).get("requests", 0) for row in rows),
        "usage": dict(usage),
        "estimated_cny": round(sum(usage[key] * price for key, price in PRICES.items()) / 1_000_000, 8),
    }


@contextmanager
def fixture(auth_db=":memory:"):
    os.environ["DJANGO_SETTINGS_MODULE"] = "courier_web.settings"
    os.environ["AUTH_DB_PATH"] = str(auth_db)
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.test import Client
    from station import db

    name = "courier_exp9_" + uuid4().hex
    call_command("migrate", interactive=False, verbosity=0)
    users = get_user_model()
    staff = users.objects.create_user("exp9_staff", is_staff=True)
    other = users.objects.create_user("exp9_other", is_staff=True)
    clients = []
    for user in (staff, other):
        client = Client(enforce_csrf_checks=True, raise_request_exception=False, HTTP_HOST="localhost")
        client.get("/login/")
        client.defaults["HTTP_X_CSRFTOKEN"] = client.cookies["csrftoken"].value
        client.force_login(user)
        clients.append(client)
    with patch.dict(os.environ, {"DB_NAME": name}):
        try:
            db.apply_sql_file(PROJECT / "sql/01_schema.sql")
            yield staff, *clients
        finally:
            with db.connection(include_database=False) as conn, conn.cursor() as cursor:
                cursor.execute(f"DROP DATABASE IF EXISTS `{name}`")


class Replay:
    def __init__(self, case, fixture_data, trace, recorded=None):
        self.scenario = case["scenario"]
        self.observation = case["input"]
        self.staff, self.client, self.other = fixture_data
        self.trace = trace
        self.recorded = recorded
        self.uid = uuid4()
        self.base = "/api/issues/ai/"
        self.url = self.base + str(self.uid) + "/"

    def request(self, method, path, data=None, *, other=False, form=False):
        client = self.other if other else self.client
        start = perf_counter()
        if method == "GET":
            response = client.get(path)
        elif form:
            response = client.post(path, data)
        else:
            response = client.post(path, data, content_type="application/json")
        content = response.json() if response.headers.get("Content-Type", "").startswith("application/json") else {}
        self.trace.append({
            "at": "http", "method": method, "path": path, "code": response.status_code,
            "body": content, "location": response.headers.get("Location"),
            "seconds": round(perf_counter() - start, 6),
        })
        return response.status_code, content

    def create(self, observation=None):
        return self.request("POST", self.base, {
            "id": str(self.uid), "observation": self.observation if observation is None else observation,
        })

    def model(self, client, messages, original):
        from station.rag.provider import ProviderError
        entry = {
            "at": "model", "mode": "recorded" if self.recorded else
            ("live" if self.scenario == "live" else "controlled"),
            "messages": messages, "model": client.config.model, "requests": 0,
        }
        self.trace.append(entry)
        before = client.calls
        started = perf_counter()
        try:
            if self.recorded:
                raw = json.dumps(self.recorded["output"], ensure_ascii=False)
                entry["source"] = self.recorded["id"]
            elif self.scenario == "live":
                raw, usage, model = original(client, messages)
                entry["usage"] = {k: v for k, v in (usage or {}).items() if type(v) is int}
                entry["model"] = model
            elif self.scenario == "timeout":
                raise ProviderError("timeout", "controlled timeout")
            elif self.scenario == "internal":
                raise RuntimeError("controlled adapter failure")
            elif self.scenario == "invalid":
                raw = '{"status":"suggested","candidate":"DAMAGED"}'
            else:
                if self.scenario == "cancel":
                    self.request("POST", self.url + "cancel/", {})
                raw = '{"status":"suggested","candidate":"DAMAGED","reason":"外箱开裂","next_step":"核对可见损伤"}'
            entry["output"] = raw
            return raw, entry.get("usage", {}), entry["model"]
        except Exception as exc:
            entry["error"] = getattr(exc, "code", type(exc).__name__)
            raise
        finally:
            entry["requests"] = client.calls - before
            entry["seconds"] = round(perf_counter() - started, 6)

    def register(self):
        from station import db, issue_registration
        from django.core import signing

        token = issue_registration.new_token(self.staff.pk)
        _, number = signing.loads(token, salt=issue_registration.SALT)
        fields = {
            "action": "create", "registration_token": token, "issue_type": "DAMAGED",
            "description": self.observation, "contact_target": "COURIER",
        }
        first, _ = self.request("POST", "/issues/", fields, form=True)
        replay, _ = self.request("POST", "/issues/", fields, form=True)
        rows = db.fetch_all("SELECT issue_no, issue_type, description, contact_target FROM issue_ticket WHERE issue_no=%s", [number])
        self.trace.append({"at": "business_db", "issue_no": number, "rows": rows})
        saved = rows[0] if rows else {}
        return first, {}, {
            "registered": len(rows), "saved_type": saved.get("issue_type"),
            "saved_description": saved.get("description"), "replay_same": replay == first and len(rows) == 1,
        }

    def execute(self):
        from django.utils import timezone as local_time
        from station import db, issue_ai
        from station.models import IssueAiTask
        from station.rag.provider import Provider

        before = db.fetch_one("SELECT COUNT(*) AS n FROM issue_ticket")["n"]
        count_before = IssueAiTask.objects.count()
        scenario = self.scenario
        extra = {}
        original = Provider.chat
        with patch.object(Provider, "chat", lambda client, messages: self.model(client, messages, original)):
            if scenario == "register":
                code, data, extra = self.register()
            else:
                code, data = self.create()
                if code == 200:
                    if scenario in {"expired_running", "expired_queued"}:
                        old = local_time.now() - issue_ai.DEADLINE - timedelta(seconds=1)
                        aged = {"created_at": old}
                        if scenario == "expired_running":
                            aged.update(status="running", started_at=old)
                        IssueAiTask.objects.filter(pk=self.uid).update(**aged)
                        self.trace.append({"at": "clock_fixture", **{key: str(value) for key, value in aged.items()}})
                    if scenario == "ownership":
                        code, data = self.request("GET", self.url, other=True)
                    elif scenario == "expired_running":
                        code, data = self.request("GET", self.url)
                    else:
                        if scenario == "duplicate":
                            self.create()
                        code, data = self.request("POST", self.url + "execute/", {})
                        if scenario == "duplicate":
                            _, repeat = self.request("POST", self.url + "execute/", {})
                            _, restored = self.request("GET", self.url)
                            conflict, _ = self.create("描述已经更改。")
                            extra = {"same_result": data == repeat == restored, "conflict": conflict}
        task = IssueAiTask.objects.filter(pk=self.uid).values("status", "error", "result").first() or {}
        self.trace.append({"at": "task_db", **task})
        model_events = [event for event in self.trace if event["at"] == "model"]
        after = db.fetch_one("SELECT COUNT(*) AS n FROM issue_ticket")["n"]
        return {
            "http": code, "state": task.get("status"), "error": task.get("error"),
            "result": task.get("result"), **(data.get("result") or {}),
            "hint": data.get("message", ""), "model_entries": len(model_events),
            "requests": sum(event["requests"] for event in model_events),
            "tasks": IssueAiTask.objects.count() - count_before,
            "business_delta": after - before, **extra,
        }


def run(args):
    from dataclasses import replace
    from station.rag.config import Config

    cases = read_json(CASES)
    selected = [(case, attempt) for case in cases for attempt in range(1, 4 if args.repeat else 2)
                if not args.repeat or case["id"] in REPEAT_IDS]
    recorded = {}
    if args.replay:
        path = HERE.parent / "exp7/evidence/v2.jsonl"
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        recorded = {event["id"]: event for event in events if event["event"] == "case"}
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=PROJECT, text=True).strip()
    rows = [dict(case, attempt=attempt, task_id=None, seconds=None,
                 verdict="not_run", trace=[], review_result=None) for case, attempt in selected]
    report = {
        "label": args.label, "commit": revision,
        "mode": "offline" if args.offline else "replay" if args.replay else "hybrid",
        "started_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "case_sha256": sha256(CASES.read_bytes()).hexdigest(), "dropped_or_interrupted": True,
        "price_cny_per_million": PRICES,
        "price_source": "https://www.qianwenai.com/models/qwen3.7-plus", "rows": rows,
    }

    def persist():
        report["summary"] = summary(rows)
        save(args.run_file, report)

    persist()
    with fixture() as resources:
        from station import issue_ai
        from experiments.exp7.__main__ import normalize
        report["settings"] = issue_ai.SETTINGS
        report["prompt"] = issue_ai.PROMPT
        report["prompt_sha256"] = sha256(issue_ai.PROMPT.encode()).hexdigest()
        config = Config.read()
        run_limit = sum(row["scenario"] == "live" for row in rows)
        if args.live and replace(config, model=issue_ai.SETTINGS["model"], max_calls=run_limit).missing():
            raise SystemExit("Enable EXP5_LIVE_ENABLED and configure endpoint/key before running live.")
        with patch.dict(os.environ, {"EXP5_MAX_CALLS": str(max(1, run_limit))}):
            issue_ai.provider_for.cache_clear()
            for row in rows:
                if args.offline and row["scenario"] == "live":
                    continue
                answer = recorded.get(row.get("source"))
                if args.replay and row["scenario"] == "live":
                    if not answer or answer.get("input") != normalize(row["input"], issue_ai.SETTINGS["max_input_chars"]):
                        raise ValueError(f"Recorded input does not match {row['id']}")
                    row["expected"] = {**row["expected"], "requests": 0}
                replay = Replay(row, resources, row["trace"], answer)
                row["task_id"] = None if row["scenario"] == "register" else str(replay.uid)
                start = perf_counter()
                try:
                    actual = replay.execute()
                    row["actual"] = actual
                    mismatches = {key: {"expected": value, "actual": actual.get(key)}
                                  for key, value in row["expected"].items()
                                  if (value not in actual.get(key, "") if key == "hint" else actual.get(key) != value)}
                    row["mismatches"] = mismatches
                    row["verdict"] = "fail" if mismatches else ("pending_review" if "review" in row else "pass")
                except Exception as exc:
                    row["verdict"] = "fail"
                    row["error"] = getattr(exc, "code", type(exc).__name__)
                row["seconds"] = round(perf_counter() - start, 6)
                persist()
                result = row.get("actual", {})
                state = result.get("candidate") or result.get("status") or result.get("state") or "-"
                print(f'{row["id"]}  #{row["attempt"]}  {row["scenario"]:16} {row["verdict"]:14} '
                      f'{str(result.get("http", "-")):3} {str(result.get("error") or state):16} {row["seconds"]:7.3f}s', flush=True)
    report["dropped_or_interrupted"] = False
    persist()
    print(json.dumps(report["summary"], ensure_ascii=True), flush=True)


def review(args):
    results = read_json(args.run_file)
    decisions = read_json(args.review)
    rows = {(r["id"], r["attempt"]): r for r in results["rows"]}
    seen = set()
    for decision in decisions:
        key = decision["id"], decision["attempt"]
        row = rows[key]
        if key in seen or row["verdict"] != "pending_review" or not decision["note"].strip():
            raise ValueError(f"Invalid review for {key}")
        if decision["verdict"] not in {"pass", "fail"}:
            raise ValueError(f"Unknown verdict for {key}")
        seen.add(key)
        row["review_result"] = decision
        row["verdict"] = decision["verdict"]
    results["summary"] = summary(results["rows"])
    save(args.run_file, results)
    print(json.dumps(results["summary"], ensure_ascii=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_file", type=Path)
    parser.add_argument("--label", default="local")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--replay", action="store_true")
    mode.add_argument("--review", type=Path)
    parser.add_argument("--repeat", action="store_true")
    args = parser.parse_args()
    if args.review:
        review(args)
    else:
        if args.run_file.exists():
            parser.error("Choose a new output file to preserve previous runs.")
        run(args)


if __name__ == "__main__":
    main()

import json
import os
import sys
from time import monotonic, sleep

from django.core.management.base import BaseCommand, CommandError
from station.rag.config import Config, ROOT
from station.agent6.harness import Harness, _model, isolated
from station.agent6.tools import GROUPS, STATUSES


def confirm(summary, seconds):
    print("将导出下列人工样例统计，写入当前任务目录的 summary.json：", flush=True)
    print(json.dumps(summary, ensure_ascii=False), flush=True)
    if not sys.stdin.isatty():
        return None
    print(f"按 y 同意，按 n 拒绝（{seconds:.0f} 秒内）：", flush=True)
    deadline = monotonic()+seconds
    if os.name == "nt":
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getwch()
        while monotonic() < deadline:
            if msvcrt.kbhit():
                key = msvcrt.getwch().lower()
                if key in ("y", "n"):
                    print(key, flush=True)
                    return key == "y"
                if key == "\x03":
                    raise KeyboardInterrupt
            sleep(.04)
        return None
    from select import select
    if select([sys.stdin], [], [], max(0,deadline-monotonic()))[0]:
        return sys.stdin.readline().strip().lower() == "y"
    return None


class Command(BaseCommand):
    help = "实验6：人工样例问题件统计 Agent。仅显式 --live 才调用云端。"

    def add_arguments(self, parser):
        parser.add_argument("--live", action="store_true")
        parser.add_argument("--status", choices=STATUSES, default="PROCESSING")
        parser.add_argument("--group-by", choices=GROUPS, default="type")
        parser.add_argument("--export", action="store_true")

    def handle(self, *args, **options):
        if not options["live"]:
            raise CommandError("未启用真实调用。使用 --live 运行，或执行本地测试。")
        config = Config.read()
        if config.missing():
            raise CommandError("现有实验5对话模型配置不可用。")
        goal = {"status":options["status"],"group_by":options["group_by"],"export":options["export"]}

        def model(messages, budget):
            return isolated(_model, (config,messages,budget), budget)

        def progress(event):
            if event["event"] in ("started","model_start","tool_result","error","finished"):
                self.stdout.write(f'{event["task_id"]} | step {event["step"]} | {event["event"]} '
                                  f'{event.get("tool", event.get("code") or "")}')
                self.stdout.flush()

        result = Harness(ROOT/"runtime"/"exp6", model, confirm, on_event=progress).run(goal)
        self.stdout.write(json.dumps(result, ensure_ascii=False))
        if result["status"] != "succeeded":
            raise CommandError(f'实验6任务未完成：{result["code"]}')

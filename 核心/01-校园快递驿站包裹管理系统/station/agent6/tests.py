import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from unittest import TestCase
from unittest.mock import patch

from .harness import Harness, Limits, isolated
from .tools import ToolError, query_issues, summarize_issues, validate

GOAL = {"status":"PROCESSING","group_by":"type","export":False}
QUERY = {"action":"tool","name":"query_issues","args":{"status":"PROCESSING"}}
FINAL = {"action":"final","total":4,"counts":{"DAMAGED":2,"NO_HEAD":1,"MIS_SORTED":1}}


def summary(query_id="q1"):
    return {"action":"tool","name":"summarize_issues","args":{"query_id":query_id,"group_by":"type"}}


def export(summary_id="s2"):
    return {"action":"tool","name":"export_summary","args":{"summary_id":summary_id}}


class AgentTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)

    def simulate(self, actions, *, goal=GOAL, decision=False, limits=Limits(), executor=None):
        iterator = iter(actions)
        self.contexts = []
        self.confirmations = []

        def model(context, timeout):
            self.contexts.append(list(context))
            return json.dumps(next(iterator)), {}, "scripted"

        def confirm(data, timeout):
            self.confirmations.append(data)
            return decision

        agent = Harness(self.path, model, confirm, limits, executor or (lambda fn,args,seconds:fn(*args)))
        result = agent.run(goal)
        folder = self.path/result["task_id"]
        events = [json.loads(line) for line in (folder/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual(events[-1]["status"],result["status"])
        return result, events, folder

    def test_direct_tools_and_bad_parameter(self):
        args = validate("query_issues", {"status":"PROCESSING"}, GOAL, {}, {})
        rows = query_issues(*args)
        self.assertEqual(summarize_issues(rows,"shelf"),{"total":4,"counts":{"A":2,"B":2}})
        with self.assertRaisesRegex(ToolError,"status_out_of_scope"):
            validate("query_issues", {"status":"ALL"}, GOAL, {}, {})
        with self.assertRaisesRegex(ToolError,"bad_arguments"):
            validate("query_issues", {"status":True}, GOAL, {}, {})

    def test_normal_feedback_and_success(self):
        result, _, _ = self.simulate([QUERY,summary(),FINAL])
        self.assertEqual((result["status"],result["steps"]),("succeeded",3))
        previous = json.loads(self.contexts[1][-1]["content"])
        self.assertEqual(previous["result"]["query_id"],"q1")
        self.assertEqual(previous["tool_result_for"],"step-1")
        self.assertEqual(len(previous["result"]["rows"]),4)

    def test_bad_params_corrected(self):
        bad = {**QUERY,"args":{"status":"ALL","private":"do-not-log"}}
        result, events, _ = self.simulate([bad,QUERY,summary("q2"),FINAL])
        self.assertEqual(result["status"],"succeeded")
        self.assertEqual(json.loads(self.contexts[1][-1]["content"])["code"],"bad_arguments")
        self.assertNotIn("do-not-log",str(events)+str(self.contexts))

    def test_tool_exception_repair_limit(self):
        def fail(fn,args,seconds):
            raise ToolError("worker_exception")
        result, events, _ = self.simulate([QUERY,QUERY],executor=fail)
        self.assertEqual((result["code"],result["steps"]),("worker_exception",2))
        self.assertEqual(sum(e["event"]=="repair_feedback" for e in events),1)

    def test_steps_stop_loop(self):
        result, _, _ = self.simulate([QUERY]*4)
        self.assertEqual((result["code"],result["steps"]),("step_limit",4))

    def test_real_worker_timeout(self):
        with self.assertRaises(TimeoutError):
            isolated(sleep,(3,),.25)

    def test_harness_tool_timeout_and_total(self):
        def fail(fn,args,seconds):
            raise TimeoutError
        result, _, _ = self.simulate([QUERY],executor=fail)
        self.assertEqual(result["code"],"tool_timeout")
        result, _, _ = self.simulate([],limits=Limits(total=0))
        self.assertEqual((result["code"],result["steps"]),("total_timeout",0))

    def test_confirm_acceptance_writes(self):
        result, events, folder = self.simulate([QUERY,summary(),export(),FINAL],
            goal={**GOAL,"export":True},decision=True)
        self.assertEqual(result["status"],"succeeded")
        self.assertEqual(json.loads((folder/"summary.json").read_text(encoding="utf-8")),result["result"])
        self.assertTrue(self.confirmations)
        self.assertTrue(any(e["event"]=="confirmation_decision" and e["approved"] for e in events))

    def test_confirm_denial_and_timeout_no_write(self):
        for decision, code in [(False,"confirmation_denied"),(None,"confirmation_timeout")]:
            with self.subTest(decision=decision):
                result, events, folder = self.simulate([QUERY,summary(),export()],
                    goal={**GOAL,"export":True},decision=decision)
                self.assertEqual(result["code"],code)
                self.assertFalse((folder/"summary.json").exists())
                self.assertFalse(any(e["event"]=="tool_start" and e.get("tool")=="export_summary" for e in events))

    def test_reject_fabricated_final(self):
        result, _, _ = self.simulate([FINAL,FINAL])
        self.assertEqual(result["code"],"final_not_verified")
        wrong = {**FINAL,"total":999}
        result, _, _ = self.simulate([QUERY,summary(),wrong,wrong])
        self.assertEqual(result["code"],"final_not_verified")

    def test_unknown_tool_and_scope_no_execution(self):
        unknown = {"action":"tool","name":"arbitrary-command","args":{}}
        result, events, _ = self.simulate([unknown,unknown])
        self.assertEqual(result["code"],"tool_forbidden")
        self.assertFalse(any(e["event"]=="tool_start" for e in events))
        with self.assertRaisesRegex(ToolError,"export_not_authorized"):
            validate("export_summary",{"summary_id":"s2"},GOAL,{},{"s2":{"total":4}})

    def test_export_unknown_is_never_retried(self):
        def execute(fn,args,seconds):
            if args[0] == "export_summary":
                fn(*args)
                raise TimeoutError
            return fn(*args)
        result, events, folder = self.simulate([QUERY,summary(),export()],
            goal={**GOAL,"export":True},decision=True,executor=execute)
        self.assertEqual(result["code"],"export_outcome_unknown")
        self.assertTrue(result["result"]["file_exists"])
        self.assertEqual(sum(e["event"]=="tool_start" and e["tool"]=="export_summary" for e in events),1)
        self.assertTrue((folder/"summary.json").is_file())

    def test_model_timeout(self):
        def timeout(context,budget):
            raise TimeoutError
        result = Harness(self.path,timeout,lambda *_:False).run(GOAL)
        self.assertEqual((result["code"],result["steps"]),("model_timeout",1))

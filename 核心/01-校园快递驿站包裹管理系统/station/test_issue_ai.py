import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from .models import IssueAiTask
from .rag.provider import ProviderError


class IssueAiIntegrationTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.user = users.objects.create_user("reviewer", is_staff=True)
        self.other = users.objects.create_user("other", is_staff=True)
        self.client.force_login(self.user)
        self.base = "/api/issues/ai/"

    def create(self, observation="外箱破裂，水杯有裂纹", uid=None):
        uid = uid or uuid4()
        response = self.client.post(self.base, {"id": str(uid), "observation": observation},
                                    content_type="application/json")
        return uid, response

    def api(self, uid, action=""):
        return f"{self.base}{uid}/{action + '/' if action else ''}"

    def test_reject_anonymous(self):
        self.client.logout()
        self.assertEqual(self.create()[1].status_code, 401)

    def test_reject_nonstaff(self):
        self.other.is_staff = False
        self.other.save()
        self.client.force_login(self.other)
        self.assertEqual(self.create()[1].status_code, 403)

    def test_invalid_input_is_not_saved(self):
        for value in ("", "外箱破裂，手机号：13800002001", "长" * 301):
            self.assertEqual(self.create(value)[1].status_code, 400)
        self.assertFalse(IssueAiTask.objects.exists())

    def test_owner_cannot_read_or_cancel_other_task(self):
        uid, _ = self.create()
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.api(uid)).status_code, 404)
        self.assertEqual(self.client.post(self.api(uid, "cancel")).status_code, 404)

    @patch("station.issue_ai.classify", return_value={"status":"suggested","candidate":"DAMAGED","next_step":"核对"})
    def test_duplicate_create_execute_and_restore(self, classify):
        uid, first = self.create()
        self.assertEqual(first.json()["status"], "queued")
        self.assertEqual(self.create(uid=uid)[1].json()["id"], str(uid))
        for _ in range(2):
            self.assertEqual(self.client.post(self.api(uid, "execute")).json()["status"], "succeeded")
        classify.assert_called_once()
        self.assertEqual(self.client.get(self.api(uid)).json()["result"]["candidate"], "DAMAGED")
        self.assertEqual(self.create("改过的描述", uid)[1].status_code, 409)

    def test_reverse_execution_keeps_inputs_separate(self):
        first, _ = self.create("外箱破裂")
        second, _ = self.create("送错站点")
        answers = {"外箱破裂":"DAMAGED", "送错站点":"MIS_SORTED"}
        with patch("station.issue_ai.classify", side_effect=lambda obs: {
            "status":"suggested", "candidate":answers[obs], "next_step":"核对"
        }):
            self.client.post(self.api(second, "execute"))
            self.client.post(self.api(first, "execute"))
        for uid, value in ((first, "DAMAGED"),(second, "MIS_SORTED")):
            self.assertEqual(self.client.get(self.api(uid)).json()["result"]["candidate"], value)

    def test_timeout_and_invalid_response_are_actionable(self):
        for code in ("timeout", "invalid_output", "connection_failed"):
            uid, _ = self.create()
            with patch("station.issue_ai.classify", side_effect=ProviderError(code, "内部详情")):
                result = self.client.post(self.api(uid, "execute")).json()
            self.assertEqual(result["status"], "failed")
            self.assertIn("人工登记", result["message"])
            self.assertNotIn("内部详情", result["message"])

    def test_cancelled_task_never_publishes_late_result(self):
        uid, _ = self.create()

        def during_request(observation):
            self.client.post(self.api(uid, "cancel"))
            return {"candidate":"DAMAGED"}

        with patch("station.issue_ai.classify", side_effect=during_request):
            result = self.client.post(self.api(uid, "execute")).json()
        self.assertEqual((result["status"],result["result"]), ("cancelled", {}))

    def test_expired_running_task_is_recoverable_by_new_task(self):
        uid, _ = self.create()
        IssueAiTask.objects.filter(pk=uid).update(
            status="running", started_at=timezone.now()-timedelta(minutes=1))
        result = self.client.get(self.api(uid)).json()
        self.assertEqual(result["status"], "failed")
        self.assertIn("超时", result["message"])
        self.assertNotEqual(self.create()[0],uid)

    @patch("station.issue_ai.classify")
    def test_expired_queued_task_does_not_start(self, classify):
        uid, _ = self.create()
        IssueAiTask.objects.filter(pk=uid).update(created_at=timezone.now() - timedelta(minutes=1))
        result = self.client.post(self.api(uid, "execute")).json()
        self.assertEqual((result["status"], result["result"]), ("failed", {}))
        self.assertIn("重新生成", result["message"])
        self.assertEqual(IssueAiTask.objects.get(pk=uid).error, "expired")
        classify.assert_not_called()

    @patch("station.issue_ai.Config.read")
    @patch("station.issue_ai.provider_for")
    def test_free_text_never_reaches_page(self, provider, read):
        from .rag.config import Config
        read.return_value = Config()
        provider.return_value.chat.return_value = (json.dumps({
            "status":"suggested","candidate":"DAMAGED","reason":"内物有裂纹","next_step":"请自行开箱"
        }), {}, "fake")
        uid, _ = self.create()
        result = self.client.post(self.api(uid, "execute")).json()
        self.assertEqual(result["result"]["candidate"], "DAMAGED")
        self.assertNotIn("开箱", str(result))

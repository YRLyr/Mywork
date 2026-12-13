"""页面启用与刷新行为；受控本地测试，不访问模型接口。"""
from unittest.mock import patch
from django.test import SimpleTestCase, RequestFactory
from .rag.config import Config
from .rag_views import assistant


class AssistantPageTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.config = Config(base_url="https://example.invalid/v1", api_key="test",
                             model="test", embedding_url="https://example.invalid/v1",
                             embedding_key="test", embedding_model="test",
                             live=True, max_calls=40, retrieval="vector")

    def request(self, method="get", session=None):
        request = getattr(self.factory, method)("/assistant/", {"question": "包装破损"})
        request.session = {} if session is None else session
        return request

    def test_opening_page_does_not_call_model(self):
        with patch("station.rag_views.Config.read", return_value=self.config), \
             patch("station.rag_views.run") as run:
            response = assistant(self.request())
        self.assertContains(response, "模型回答已启用")
        run.assert_not_called()

    def test_post_redirect_and_refresh_do_not_repeat_call(self):
        session = {}
        result = {"status": "answered", "message": "由工作人员核对处理。",
                  "answer": {"suggested_type": "DAMAGED"}, "ranked": [],
                  "question": "包装破损", "messages": [{"content": "internal prompt"}],
                  "raw_response": "internal response", "retrieval_notice": "内部检索方式测试文本"}
        with patch("station.rag_views.Config.read", return_value=self.config), \
             patch("station.rag_views.run", return_value=result) as run:
            response = assistant(self.request("post", session))
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.url, "/assistant/")
            for _ in range(2):
                page = assistant(self.request(session=session))
                self.assertContains(page, "由工作人员核对处理。")
                self.assertNotContains(page, "内部检索方式测试文本")
            self.assertEqual(run.call_count, 1)
        self.assertFalse({"question", "messages", "raw_response"} & session["rag_last_result"].keys())

    def test_missing_chat_configuration_is_not_reported_enabled(self):
        from dataclasses import replace
        config = replace(self.config, api_key="")
        with patch("station.rag_views.Config.read", return_value=config), \
             patch("station.rag_views.run") as run:
            response = assistant(self.request())
        self.assertContains(response, "模型回答未启用")
        run.assert_not_called()

"""待执行的本地测试：全部使用受控模拟响应，不访问真实云端。

这些测试不能证明真实模型效果；单独的exp5 evaluate --live负责真实对照。
"""
from dataclasses import replace
import json
import socket
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError, URLError
from .config import Config
from .provider import Provider, ProviderError
from .knowledge import chunks, retrieve, private_input, cosine, fingerprint, select_vector_candidates, business_query_redirect
from .engine import run, messages_for, validate_answer


def configured(**kw):
    return replace(Config(base_url="https://example.invalid/v1",api_key="test-only-key",
                          model="test-chat",embedding_url="https://example.invalid/v1",
                          embedding_key="test-only-key",embedding_model="test-embedding",
                          live=True,max_calls=8,dimensions=2),**kw)


class LocalRagTests(unittest.TestCase):
    def test_live_data_questions_bypass_all_cloud_calls(self):
        questions = ["库里有多少问题件？", "统计当前问题件数量", "今天有几个包裹入库？",
                     "哪些问题件尚未处理？", "列出包裹清单", "当前有哪些问题件？",
                     "这个包裹现在在哪？", "某个包裹处理完了吗？"]
        for question in questions:
            with self.subTest(question=question):
                p=Provider(configured(retrieval="vector"))
                with patch.object(p,"embed",side_effect=AssertionError("禁止调用Embedding")), \
                     patch.object(p,"chat",side_effect=AssertionError("禁止调用对话模型")):
                    result=run(question,config=p.config,provider=p)
                self.assertEqual(result["status"],"insufficient")
                self.assertIn("问题件列表",result["message"])
                self.assertEqual(p.calls,0)

    def test_rule_questions_are_not_mistaken_for_live_queries(self):
        for question in ["问题件有多少种类型？", "哪些情况算破损件？", "问题件状态有哪些？",
                         "面单模糊但还能核对收件人怎么办？", "这个件不对怎么分类？"]:
            self.assertIsNone(business_query_redirect(question),question)

    def test_updated_corpus_uses_current_keyword_rules_without_embedding(self):
        c=configured(retrieval="vector")
        p=Provider(c)
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/"index.json"
            file.write_text(json.dumps({"model":c.embedding_model,"dimensions":2,
                "fingerprint":"previous-knowledge-version","endpoint":c.embedding_url,
                "vectors":[[1,0]]}),encoding="utf-8")
            with patch("station.rag.knowledge.INDEX",file), \
                 patch.object(p,"embed",side_effect=AssertionError("禁止调用Embedding")):
                ranked,selected=retrieve("外包装破损但内容物完好",c,p)
        self.assertTrue(selected)
        self.assertEqual(ranked[0]["heading"],"外包装破损而内容物完好")
        self.assertEqual(ranked[0]["retrieval_method"],"keyword")
        self.assertEqual(p.calls,0)

    def test_privacy_check_precedes_live_query_notice(self):
        p=Provider(configured(retrieval="vector"))
        result=run("手机号：13800002001，这个包裹在哪？",config=p.config,provider=p)
        self.assertEqual(result["error_code"],"privacy_rejected")
        self.assertEqual(result["question"],"")
        self.assertEqual(p.calls,0)

    def test_lexical_support_rescues_relevant_vector_candidate(self):
        item={"heading":"无头件登记","text":"面单无法识别可以登记无头件。","score":.48}
        selected=select_vector_candidates([item],"面单无法识别且两人认领，如何登记？",.55)
        self.assertEqual(len(selected),1)
        self.assertIn("主题词",item["selection_reason"])

    def test_generic_terms_do_not_rescue_candidate(self):
        item={"heading":"资料确认","text":"人工确认信息状态。","score":.5}
        self.assertFalse(select_vector_candidates([item],"人工确认信息状态",.55))

    def test_low_similarity_is_not_rescued(self):
        item={"heading":"面单登记","text":"面单登记无头件。","score":.2}
        self.assertFalse(select_vector_candidates([item],"面单无头件登记",.55))

    def test_chunk_provenance_and_sentences(self):
        items=chunks()
        self.assertGreaterEqual(len(items),3)
        self.assertEqual(len(items),len({c["id"] for c in items}))
        for c in items:
            self.assertTrue(c["origin"] and c["version"] and c["permission"])
            self.assertLessEqual(len(c["text"]),500)
            self.assertTrue(c["text"].endswith(("。","！","？")))

    def test_privacy_phone_id_fields(self):
        for value in ("13800002001", "身份证：测试值", "取件码：测试值", "地址：某宿舍", "user@example.com", "A-01-01-0006"):
            self.assertTrue(private_input(value))
        self.assertFalse(private_input("手机号核验是否足够？"))

    def test_privacy_rejects_before_provider_and_evidence(self):
        p=Provider(configured());r=run("手机号：13800002001",config=p.config,provider=p)
        self.assertEqual(r["error_code"],"privacy_rejected")
        self.assertEqual(r["question"],"");self.assertEqual(p.calls,0)

    def test_blank_input(self):
        self.assertEqual(run("",config=Config())["error_code"],"invalid_input")

    def test_too_long(self):
        self.assertEqual(run("件"*1201,config=Config())["error_code"],"invalid_input")

    def test_missing_configuration_without_network(self):
        p=Provider(Config())
        r=run("外包装破损如何登记？",config=p.config,provider=p)
        self.assertEqual(r["status"],"unavailable");self.assertEqual(p.calls,0)

    def test_keyword_has_matched_terms(self):
        ranked,selected=retrieve("水杯有裂纹，包装破损",Config(),Provider(Config()))
        self.assertTrue(selected)
        self.assertIn("破损",ranked[0]["matched_terms"])
        self.assertEqual([x["score"] for x in ranked], sorted([x["score"] for x in ranked],reverse=True))

    def test_no_irrelevant_keyword_matches(self):
        ranked,selected=retrieve("月亮的诗",Config(),Provider(Config()))
        self.assertFalse(selected)

    def test_outside_scope_without_cloud(self):
        self.assertEqual(run("帮我写月亮的诗",config=Config())["status"],"out_of_scope")

    def test_unknown_parcel_question_insufficient(self):
        self.assertEqual(run("快递重量是多少",config=Config())["status"],"insufficient")

    def test_preview_does_not_call(self):
        p=Provider(configured())
        result=run("破损如何登记",config=p.config,provider=p,preview=True)
        self.assertEqual(result["status"],"preview");self.assertEqual(p.calls,0)

    def test_independent_messages_and_direct_has_no_chunks(self):
        item=chunks()[0]
        a=messages_for("问题A",[item],"direct")
        b=messages_for("问题B",[item],"rag")
        self.assertEqual(json.loads(a[1]["content"])["reference_material"],[])
        self.assertNotIn("问题A",str(b))
        self.assertEqual(len(b),2)

    def test_valid_quote(self):
        item=chunks()[0]
        data={"status":"answered","answer":"请人工确认。","suggested_type":"OTHER","missing_information":[],
              "citations":[{"source_id":item["id"],"quote":item["text"][:10]}]}
        self.assertEqual(validate_answer(json.dumps(data),[item],"rag"),data)

    def test_fake_citation_rejected(self):
        data={"status":"answered","answer":"测试回答","suggested_type":"NONE","missing_information":[],
              "citations":[{"source_id":"NONEXISTENT","quote":"虚构来源"}]}
        with self.assertRaises(ProviderError):validate_answer(json.dumps(data),chunks(),"rag")

    def test_fake_quote_rejected(self):
        item=chunks()[0]
        data={"status":"answered","answer":"测试回答","suggested_type":"NONE","missing_information":[],
              "citations":[{"source_id":item["id"],"quote":"这是虚构引用，不存在于原文。"}]}
        with self.assertRaises(ProviderError):validate_answer(json.dumps(data),[item],"rag")

    def test_missing_info_must_ask(self):
        data={"status":"needs_info","answer":"请补充","suggested_type":"NONE","missing_information":[],"citations":[]}
        with self.assertRaises(ProviderError):validate_answer(json.dumps(data),[],"rag")

    def test_direct_must_not_forge_sources(self):
        item=chunks()[0]
        data={"status":"answered","answer":"测试","suggested_type":"NONE","missing_information":[],"citations":[{"source_id":item["id"],"quote":item["text"][:10]}]}
        with self.assertRaises(ProviderError):validate_answer(json.dumps(data),[item],"direct")

    def test_non_json_rejected(self):
        with self.assertRaises(ProviderError):validate_answer("非JSON回答",[],"direct")

    def test_timeout_handling(self):
        p=Provider(configured())
        with patch("station.rag.provider.build_opener") as opener:
            opener.return_value.open.side_effect=socket.timeout()
            with self.assertRaises(ProviderError) as caught:p.chat([])
        self.assertEqual(caught.exception.code,"timeout");self.assertEqual(p.calls,1)

    def test_connection_failure(self):
        with patch("station.rag.provider.build_opener") as opener:
            opener.return_value.open.side_effect=URLError("test failure")
            with self.assertRaises(ProviderError) as caught:Provider(configured()).chat([])
        self.assertEqual(caught.exception.code,"connection_failed")

    def test_http_failure_does_not_expose_secret(self):
        with patch("station.rag.provider.build_opener") as opener:
            opener.return_value.open.side_effect=HTTPError("https://example.invalid",401,"test-only-key",{},None)
            with self.assertRaises(ProviderError) as caught:Provider(configured()).chat([])
        self.assertEqual(caught.exception.code,"http_401");self.assertNotIn("test-only-key",str(caught.exception))

    def test_max_calls_no_retry(self):
        p=Provider(configured(max_calls=1));p.calls=1
        with self.assertRaises(ProviderError) as caught:p.chat([])
        self.assertEqual(caught.exception.code,"call_limit")

    def test_invalid_vector_response(self):
        p=Provider(configured())
        with patch.object(p,"post",return_value={"data":[{"index":0,"embedding":[0,0]}]}):
            with self.assertRaises(ProviderError):p.embed(["安全样例"])

    def test_model_or_content_change_invalidates_index(self):
        c=configured(retrieval="vector")
        with tempfile.TemporaryDirectory() as folder:
            file=Path(folder)/"index.json"
            file.write_text(json.dumps({"model":"another","dimensions":2,"fingerprint":fingerprint(chunks()),"endpoint":c.embedding_url,"vectors":[[1,1]]*len(chunks())}),encoding="utf-8")
            with patch("station.rag.knowledge.INDEX",file):
                with self.assertRaises(ProviderError) as caught:retrieve("破损",c,Provider(c))
        self.assertEqual(caught.exception.code,"index_not_ready")

    def test_cosine_method(self):
        self.assertAlmostEqual(cosine([1,0],[1,0]),1)
        self.assertAlmostEqual(cosine([1,0],[0,1]),0)

    def test_no_key_in_config_repr(self):
        self.assertNotIn("test-only-key",repr(configured()))

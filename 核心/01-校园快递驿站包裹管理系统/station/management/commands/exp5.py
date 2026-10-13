"""实验5准备、查询、真实调用及证据保存。默认准备模式不请求外部接口。"""
import csv
import json
import os
from datetime import datetime
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from station.rag.config import Config, ROOT, estimate_cost
from station.rag.engine import run
from station.rag.knowledge import chunks, build_index, KB
from station.rag.provider import Provider, ProviderError


class Command(BaseCommand):
    help = "实验5：prepare/query/index/evaluate/prompt-compare/failure-probe。真实调用必须显式--live并完成配置。"

    def add_arguments(self, parser):
        parser.add_argument("action",choices=["prepare","query","index","evaluate","prompt-compare","failure-probe"])
        parser.add_argument("--question",default="")
        parser.add_argument("--mode",choices=["rag","direct"],default="rag")
        parser.add_argument("--prompt",choices=["v1","v2"],default="v2")
        parser.add_argument("--live",action="store_true")

    def handle(self, *args, **opts):
        try:
            config=Config.read()
        except ValueError as exc:
            raise CommandError(str(exc)) from None
        provider=Provider(config)
        if opts["live"] and config.missing():
            raise CommandError("需要先填写："+"、".join(config.missing()))
        if opts["action"]=="index" and not opts["live"]:
            raise CommandError("索引需要真实Embedding，配置后使用index --live。不会生成假向量。")
        if opts["action"]=="failure-probe" and not opts["live"]:
            raise CommandError("接口失败探测需要真实HTTP请求，请补入后显式使用--live。")
        folder=ROOT/"runtime"/"exp5"/(datetime.now().strftime("%Y%m%d-%H%M%S-%f")+"-"+opts["action"])
        folder.mkdir(parents=True,exist_ok=False)
        def save(name,data):
            (folder/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
        try:
            if opts["action"]=="prepare":
                items=chunks()
                save("chunks.json",items)
                samples=[]
                for source in {item["source_id"] for item in items}:
                    samples.append(next(item for item in items if item["source_id"]==source))
                samples.sort(key=lambda item:item["id"])
                save("chunk_review.json",{"status":"待人工检查，非检查通过记录","chunk_count":len(items),
                     "size_limit_chars":500,"overlap_chars":0,"strategy":"按二级标题、完整句子合并，不切断单句；同内容去重",
                     "samples":[{"chunk":item,"关键语句完整":None,"来源对应":None,"备注":""} for item in samples[:3]]})
                rows=[{"id":q["id"],"expected":q["expected"],"preview":run(q["question"],config=config,provider=provider,preview=True)} for q in json.loads((KB/"questions.json").read_text(encoding="utf-8"))]
                save("prepared_questions.json",rows)
            elif opts["action"]=="index":
                index=build_index(config,provider)
                save("index_build.json",{"status":"real_embedding_index_created","model":index["model"],"dimensions":index["dimensions"],"fingerprint":index["fingerprint"],"chunk_count":len(index["chunks"]),"usage":index["usage"]})
            elif opts["action"]=="failure-probe":
                # 同一受信任平台域名下请求不存在的端点，不把真实Key发送到陌生测试站点。
                try:
                    provider.post("__exp5_unavailable_endpoint__",{})
                    save("failure_probe.json",{"status":"unexpected_response","method":"有意使用错误接口路径，非真实服务中断","note":"接口返回有效JSON，未取得预期失败证据；需检查实际响应。"})
                except ProviderError as exc:
                    save("failure_probe.json",{"status":"observed_failure","method":"有意使用错误接口路径，非真实服务中断","code":exc.code,"message":str(exc)})
            elif opts["action"]=="query":
                save("query.json",run(opts["question"],mode=opts["mode"],version=opts["prompt"],config=config,provider=provider,preview=not opts["live"]))
            else:
                questions=json.loads((KB/"questions.json").read_text(encoding="utf-8"))
                rows=[]
                for q in questions:
                    modes=[("direct","v2"),("rag","v2")] if opts["action"]=="evaluate" else [("rag","v1"),("rag","v2")]
                    for mode,version in modes:
                        # 每次构造独立消息，无历史，固定相同模型、温度、输出上限。
                        answer=run(q["question"],mode,version,config,provider,preview=not opts["live"])
                        row={"id":q["id"],"question":q["question"],"kind":q["kind"],"expected":q["expected"],"points":q["points"],"rules":q.get("rules","；".join(q["points"])),"result":answer}
                        rows.append(row); save("results.json",rows)
                with (folder/"human_review.csv").open("w",encoding="utf-8-sig",newline="") as handle:
                    fields=["编号","组别","Prompt","问题","期望","实际状态","回答","正确性","遗漏要点","无依据内容","引用支持结论","说明"]
                    writer=csv.DictWriter(handle,fieldnames=fields);writer.writeheader()
                    for row in rows:
                        r=row["result"]
                        writer.writerow(dict(zip(fields,[row["id"],r["mode"],r["prompt_version"],row["question"],row["expected"],r["status"],r["message"],"","","","",""])))
            save("run_metadata.json",{"execution":"live_requested" if opts["live"] else "preparation_only",
                 "model":config.model,"embedding_model":config.embedding_model,"base_url":config.base_url,
                 "temperature":config.temperature,"max_tokens":config.max_tokens,"retrieval":config.retrieval,
                 "min_similarity":config.min_similarity,"threshold_calibration":"0.55主阈值；至少0.45且命中两个主题词可补选。仅经本次固定样例检查，非通用最优值",
                 "calls":provider.calls,"usage_records":provider.usage_records,
                 "budget_cny":os.getenv("EXP5_BUDGET_CNY") or None,
                 "estimated_cost_cny":estimate_cost(provider.usage_records,config) if provider.usage_records else None,
                 "pricing":"缺少单价或用量则不估算；Embedding单价需另填，账户账单为准",
                 "human_review":"空白项目需人工填写，格式校验不等于事实正确"})
        except (ProviderError,ValueError,OSError) as exc:
            save("failure.json",{"status":"failed","code":getattr(exc,"code","local_error"),"message":str(exc) if isinstance(exc,ProviderError) else "本地资料或配置不可用。"})
            raise CommandError("未完成，请查看本机failure.json。") from None
        self.stdout.write("记录位置："+str(folder)+"；请按实际状态检查，不把准备结果当作真实模型结果。")

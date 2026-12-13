import hashlib
import json
import math
import re
from pathlib import Path
from .config import ROOT

KB = ROOT / "knowledge" / "exp5"
INDEX = ROOT / "runtime" / "exp5" / "index.json"
TERMS = ("破损", "裂纹", "错分", "无头件", "面单", "取件", "手机号", "代取", "身份", "赔付", "责任", "滞留", "寒暑假", "通知", "人工", "确认", "拍照", "登记", "信息", "补充", "丢失", "状态", "分类", "不对", "找不到", "外包装", "内容物", "完好", "磨损", "模糊", "收件人", "遗失", "交接")
ALIASES = {"摔坏": "破损", "水杯碎": "破损", "送错": "错分", "认领": "无头件", "取快递": "取件", "放假": "寒暑假", "短信": "通知"}


def private_input(text):
    # 保守拦截常见识别码和个人字段；无法覆盖全部个人信息，界面同时要求用户只输入脱敏描述。
    return bool(re.search(r"(?<!\d)1[3-9]\d{9}(?!\d)|(?<!\d)\d{17}[\dXx](?!\w)|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|(?:姓名|手机号|身份证|地址|取件码|运单号)\s*[:：=]\s*\S+|\b[A-Z]-\d{2}-\d{2}-\d{4}\b|\b[A-Z]{2}\d{10,}\b", text))


def clean(text):
    text = text.replace("\r\n", "\n").replace("\ufeff", "")
    if "\ufffd" in text:
        raise ValueError("知识库包含乱码，请先修正。")
    return text.strip()


def chunks():
    manifest = json.loads((KB / "manifest.json").read_text(encoding="utf-8"))
    result, seen = [], set()
    for source in manifest:
        path = (KB / source["file"]).resolve()
        if path.parent != KB.resolve():
            raise ValueError("知识库文件路径无效。")
        text = clean(path.read_text(encoding="utf-8"))
        if private_input(text):
            raise ValueError("知识库含疑似敏感内容，请先人工脱敏。")
        title = source["title"]
        part = 0
        for section in re.split(r"(?m)^## ", text):
            if not section.strip() or section.startswith("# "):
                continue
            heading, _, content = section.partition("\n")
            sentences = re.findall(r"[^。！？\n]+[。！？]?", content)
            grouped, current = [], ""
            for sentence in sentences:
                sentence = sentence.strip()
                if len(sentence) > 500:
                    raise ValueError("单句超过500字符，请人工拆分以保留语义。")
                if len(current) + len(sentence) > 500:
                    grouped.append(current); current = ""
                current += sentence
            if current:
                grouped.append(current)
            for body in grouped:
                digest = hashlib.sha256(body.encode()).hexdigest()
                if digest in seen:
                    continue
                seen.add(digest); part += 1
                result.append({"id": f'{source["id"]}-{part:02}', "source_id": source["id"], "title": title,
                               "heading": heading.strip(), "text": body, "file": source["file"],
                               "origin": source["origin"], "version": source["version"], "permission": source["permission"], "hash": digest})
    return result


def fingerprint(items):
    return hashlib.sha256(json.dumps(items, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def keywords(text):
    lowered = text.lower()
    for alias, term in ALIASES.items():
        lowered = lowered.replace(alias, term)
    return set(t for t in TERMS if t in lowered) | set(re.findall(r"[a-z][a-z0-9_]{2,}", lowered))


def cosine(a, b):
    return sum(x*y for x, y in zip(a, b)) / (math.sqrt(sum(x*x for x in a))*math.sqrt(sum(y*y for y in b)))


def select_vector_candidates(ranked, question, threshold):
    query_terms = keywords(question) - {"信息", "人工", "确认", "补充", "状态", "分类"}
    accepted=[]
    for item in ranked:
        matches=query_terms & keywords(item["heading"]+item["text"])
        item["matched_terms"]=sorted(matches)
        item["selection_reason"] = None
        if item["score"] >= threshold:
            item["selection_reason"] = "达到向量相似度阈值"
        elif item["score"] >= .45 and len(matches) >= 2:
            item["selection_reason"] = "相似度至少0.45且命中至少两个非通用主题词"
        if item["selection_reason"]:
            accepted.append(item)
    return accepted


def keyword_retrieve(items, question, top_k, updated=False):
    query_terms = keywords(question)
    for item in items:
        matches = query_terms & keywords(item["heading"] + item["text"])
        item["score"] = len(matches)
        item["matched_terms"] = sorted(matches)
        if updated:
            item["retrieval_method"] = "keyword"
            item["retrieval_notice"] = "知识资料已更新，本次采用本地关键词检索；尚未重新生成向量索引。"
    ranked = sorted(items, key=lambda i: (-i["score"], i["id"]))[:top_k]
    accepted = [i for i in ranked if set(i["matched_terms"]) - {"信息", "人工", "确认", "补充", "状态", "分类"}]
    return ranked, accepted


def business_query_redirect(question):
    """仅拦截明确实时查询；规则、类别数量和登记流程仍可检索。"""
    entity = re.search(r"问题件|包裹|快递|库存|破损件|无头件|错分件", question)
    quantity = re.search(r"多少(?!种)|几[个件条]|总数|数量|总计|统计", question)
    category = re.search(r"多少种|类型|类别|种类|方式", question)
    pending = re.search(r"哪些.*(?:未处理|没有处理|还没处理|待处理|处理中|未解决)|(?:列出|清单).*?(?:问题件|包裹)|(?:库里|目前|当前|今天).*有哪些.*(?:问题件|包裹)", question)
    specific = re.search(r"(?:某个?|这个|这件|我的|指定).{0,8}(?:包裹|快递|问题件).*(?:在哪|位置|状态|进度|到哪|处理完|出库|入库)", question)
    if (entity and quantity and not category) or pending or specific:
        return "助手只检索规则文档，无法查询或统计实时业务数据。请到系统的问题件列表查看数量和处理进度，或到包裹查询、库存页面查看包裹位置与状态；不能依据知识库猜测结果。"
    return None


def retrieve(question, config, provider):
    items = chunks()
    if config.retrieval == "keyword":
        return keyword_retrieve(items, question, config.top_k)
    try:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        if index["model"] != config.embedding_model or index["dimensions"] != config.dimensions or index["endpoint"] != config.embedding_url:
            raise ValueError()
        for vector in index["vectors"]:
            if len(vector) != config.dimensions or not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in vector) or not any(vector):
                raise ValueError()
        if index["fingerprint"] != fingerprint(items):
            # 不自动重建索引、不混用旧向量；新资料先通过无外部请求的关键词检索生效。
            return keyword_retrieve(items, question, config.top_k, updated=True)
        if len(index["vectors"]) != len(items):
            raise ValueError()
    except (OSError, ValueError, KeyError, TypeError):
        from .provider import ProviderError
        raise ProviderError("index_not_ready", "向量索引缺失、已过期或配置变化，请重新构建索引。") from None
    query, _ = provider.embed([question])
    for item, vector in zip(items, index["vectors"]):
        item["score"] = round(cosine(query[0], vector), 6)
    ranked = sorted(items, key=lambda i: (-i["score"], i["id"]))[:config.top_k]
    return ranked, select_vector_candidates(ranked, question, config.min_similarity)


def build_index(config, provider):
    items = chunks(); vectors=[]; usage=[]
    for start in range(0, len(items), 8):
        batch, used = provider.embed([i["text"] for i in items[start:start+8]])
        vectors.extend(batch); usage.append(used)
    data={"model":config.embedding_model,"dimensions":config.dimensions,"endpoint":config.embedding_url,
          "fingerprint":fingerprint(items),"chunks":items,"vectors":vectors,"usage":usage}
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    temporary = INDEX.with_suffix(".tmp")
    temporary.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    temporary.replace(INDEX)
    return data

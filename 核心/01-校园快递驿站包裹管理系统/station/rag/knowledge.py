import hashlib
import json
import math
import re
from pathlib import Path
from .config import ROOT

KB = ROOT / "knowledge" / "exp5"
INDEX = ROOT / "runtime" / "exp5" / "index.json"
TERMS = ("破损", "裂纹", "错分", "无头件", "面单", "取件", "手机号", "代取", "身份", "赔付", "责任", "滞留", "寒暑假", "通知", "人工", "确认", "拍照", "登记", "信息", "补充", "丢失", "状态", "分类", "不对", "找不到")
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


def retrieve(question, config, provider):
    items = chunks()
    if config.retrieval == "keyword":
        query_terms = keywords(question)
        for item in items:
            matches = query_terms & keywords(item["heading"] + item["text"])
            item["score"] = len(matches)
            item["matched_terms"] = sorted(matches)
        ranked = sorted(items, key=lambda i: (-i["score"], i["id"]))[:config.top_k]
        # 通用词“信息/人工/确认”单独命中不视作有用资料。
        accepted = [i for i in ranked if set(i["matched_terms"]) - {"信息", "人工", "确认", "补充", "状态"}]
        return ranked, accepted
    try:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        if index["fingerprint"] != fingerprint(items) or index["model"] != config.embedding_model or index["dimensions"] != config.dimensions or index["endpoint"] != config.embedding_url or len(index["vectors"]) != len(items):
            raise ValueError()
        for vector in index["vectors"]:
            if len(vector) != config.dimensions or not all(isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x) for x in vector) or not any(vector):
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

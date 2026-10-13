"""只使用标准库的OpenAI兼容HTTP客户端，不打印密钥或服务端原始报错。"""
import json
import math
import socket
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen, HTTPRedirectHandler, build_opener


class ProviderError(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Provider:
    def __init__(self, config):
        self.config = config
        self.calls = 0
        self.usage_records = []
        self.lock = Lock()

    def post(self, endpoint, payload, embedding=False):
        c = self.config
        missing = c.missing(embedding)
        if missing:
            raise ProviderError("not_configured", "尚未完成配置：" + "、".join(missing))
        base, key = (c.embedding_url, c.embedding_key) if embedding else (c.base_url, c.api_key)
        parsed = urlparse(base)
        if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ProviderError("invalid_url", "云端服务地址应为不含账号、查询参数的HTTPS基础地址。")
        req = Request(base.rstrip("/") + "/" + endpoint, data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"}, method="POST")
        with self.lock:
            if self.calls >= c.max_calls:
                raise ProviderError("call_limit", "已达到本次进程的模型调用次数上限。")
            self.calls += 1  # 失败请求也计入上限，避免自动重试产生费用。
        try:
            with build_opener(NoRedirect()).open(req, timeout=c.timeout) as response:
                raw = response.read(4_000_001)
            if len(raw) > 4_000_000:
                raise ProviderError("invalid_response", "接口响应过大。")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError()
            self.usage_records.append({"endpoint":endpoint,"usage":result.get("usage"),"model":result.get("model",payload.get("model"))})
            return result
        except HTTPError as exc:
            raise ProviderError("http_" + str(exc.code), "模型接口返回HTTP " + str(exc.code) + "，请检查权限、额度和配置。") from None
        except (TimeoutError, socket.timeout):
            raise ProviderError("timeout", "模型请求超时，请稍后重试。") from None
        except URLError:
            raise ProviderError("connection_failed", "无法连接模型接口，请检查网络及服务地址。") from None
        except OSError:
            raise ProviderError("connection_failed", "模型连接中断或TLS连接失败，请检查网络及服务地址。") from None
        except (ValueError, UnicodeError):
            raise ProviderError("invalid_response", "模型接口没有返回有效JSON。") from None

    def chat(self, messages):
        c = self.config
        payload = {"model": c.model, "messages": messages, "temperature": c.temperature,
                   "max_tokens": c.max_tokens, "response_format": {"type": "json_object"}}
        if c.model.startswith("qwen"):
            payload["enable_thinking"] = False
        raw = self.post("chat/completions", payload)
        try:
            content = raw["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError()
            return content, raw.get("usage", {}), raw.get("model", c.model)
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("invalid_response", "模型回复缺少有效回答字段。") from None

    def embed(self, texts):
        c = self.config
        raw = self.post("embeddings", {"model": c.embedding_model, "input": texts, "dimensions": c.dimensions,
                       "encoding_format": "float"}, embedding=True)
        try:
            data = raw["data"]
            if len(data) != len(texts) or sorted(item["index"] for item in data) != list(range(len(texts))):
                raise ValueError()
            vectors = [item["embedding"] for item in sorted(data, key=lambda item: item["index"])]
            for v in vectors:
                if len(v) != c.dimensions or any(isinstance(x, bool) or not isinstance(x, (float, int)) or not math.isfinite(x) for x in v) or not any(v):
                    raise ValueError()
            return vectors, raw.get("usage", {})
        except (KeyError, TypeError, ValueError):
            raise ProviderError("invalid_embedding", "向量响应条数、索引、维度或数值无效。") from None

from dataclasses import dataclass, field
import os
import math
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Config:
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    model: str = ""
    embedding_url: str = ""
    embedding_key: str = field(default="", repr=False)
    embedding_model: str = ""
    dimensions: int = 1024
    live: bool = False
    max_calls: int = 0
    timeout: float = 25
    max_tokens: int = 800
    temperature: float = 0
    retrieval: str = "keyword"
    min_similarity: float = .55
    top_k: int = 3
    input_price: float | None = None
    output_price: float | None = None
    embedding_price: float | None = None

    @classmethod
    def read(cls):
        load_dotenv(ROOT / ".env.exp5", override=False)
        def price(name):
            value = os.getenv(name, "").strip()
            return float(value) if value else None
        key = os.getenv("EXP5_API_KEY", "").strip()
        url = os.getenv("EXP5_BASE_URL", "").strip()
        obj = cls(
            base_url=url, api_key=key, model=os.getenv("EXP5_LLM_MODEL", "").strip(),
            embedding_url=os.getenv("EXP5_EMBEDDING_BASE_URL", "").strip() or url,
            embedding_key=os.getenv("EXP5_EMBEDDING_API_KEY", "").strip() or key,
            embedding_model=os.getenv("EXP5_EMBEDDING_MODEL", "").strip(),
            dimensions=int(os.getenv("EXP5_DIMENSIONS") or 1024),
            live=os.getenv("EXP5_LIVE_ENABLED", "0") == "1",
            max_calls=int(os.getenv("EXP5_MAX_CALLS") or 0),
            timeout=float(os.getenv("EXP5_TIMEOUT") or 25),
            max_tokens=int(os.getenv("EXP5_MAX_TOKENS") or 800),
            retrieval=os.getenv("EXP5_RETRIEVAL") or "keyword",
            min_similarity=float(os.getenv("EXP5_MIN_SIMILARITY") or .55),
            input_price=price("EXP5_INPUT_PRICE_PER_MILLION"),
            output_price=price("EXP5_OUTPUT_PRICE_PER_MILLION"),
            embedding_price=price("EXP5_EMBEDDING_PRICE_PER_MILLION"),
        )
        if obj.retrieval not in {"keyword", "vector"} or obj.dimensions < 1 or not math.isfinite(obj.timeout) or obj.timeout <= 0 or not 1 <= obj.max_tokens <= 4096 or not math.isfinite(obj.min_similarity) or not -1 <= obj.min_similarity <= 1 or any(v is not None and (not math.isfinite(v) or v<0) for v in (obj.input_price,obj.output_price,obj.embedding_price)):
            raise ValueError("实验5配置值无效，请检查检索方式、维度、超时和输出长度。")
        return obj

    def missing(self, embedding=False):
        values = {"EXP5_BASE_URL": self.base_url, "EXP5_API_KEY": self.api_key, "EXP5_LLM_MODEL": self.model}
        if embedding:
            values = {"Embedding服务地址": self.embedding_url, "Embedding密钥": self.embedding_key, "EXP5_EMBEDDING_MODEL": self.embedding_model}
        names = [k for k, v in values.items() if not v]
        if not self.live:
            names.append("EXP5_LIVE_ENABLED=1（确认允许真实调用）")
        if self.max_calls <= 0:
            names.append("EXP5_MAX_CALLS（本次进程调用次数上限）")
        return names


def estimate_cost(records, config):
    total=0.0
    for item in records:
        used=item.get("usage")
        if not isinstance(used,dict):
            return None
        if item["endpoint"]=="embeddings":
            tokens=used.get("total_tokens",used.get("prompt_tokens"))
            if config.embedding_price is None or not isinstance(tokens,int):
                return None
            total += tokens*config.embedding_price/1_000_000
        else:
            if config.input_price is None or config.output_price is None or not all(isinstance(used.get(k),int) for k in ("prompt_tokens","completion_tokens")):
                return None
            total += (used["prompt_tokens"]*config.input_price+used["completion_tokens"]*config.output_price)/1_000_000
    return round(total,8)

"""Reranker de DeepInfra (Qwen3-Reranker-8B).

A diferencia de v1, esta versión devuelve TAMBIÉN los `input_tokens` que reporta
DeepInfra en la raíz de la respuesta, para registrarlos como McpUsageEvent
(kind='reranker', output_tokens=0).
"""

import httpx
from dataclasses import dataclass
from typing import List, Tuple

from .. import conf

from shared.logging_config import get_logger

logger = get_logger(module_name="reranker", DIR="DiscordEchoRetrive")


@dataclass
class RerankResult:
    # (índice_en_documents, score) de los top_k, ordenados de mayor a menor.
    ranked: List[Tuple[int, float]]
    input_tokens: int


async def rerank(query: str, documents: List[str], api_key: str, top_k: int) -> RerankResult:
    if not documents:
        return RerankResult(ranked=[], input_tokens=0)

    payload = {"queries": [query] * len(documents), "documents": documents}
    headers = {
        "Authorization": f"bearer {api_key}",
        "Content-Type": "application/json",
    }

    async with httpx.AsyncClient(timeout=conf.RERANKER_TIMEOUT) as client:
        resp = await client.post(conf.RERANKER_URL, json=payload, headers=headers)
        resp.raise_for_status()
        data = resp.json()

    input_tokens = int(data.get("input_tokens") or 0)
    scores = data.get("scores", [])

    if len(scores) != len(documents):
        logger.warning(
            f"El reranker devolvió {len(scores)} scores para {len(documents)} documentos; "
            f"se conserva el orden original."
        )
        fallback = [(i, 0.0) for i in range(min(top_k, len(documents)))]
        return RerankResult(ranked=fallback, input_tokens=input_tokens)

    order = sorted(range(len(documents)), key=lambda i: scores[i], reverse=True)[:top_k]
    return RerankResult(ranked=[(i, scores[i]) for i in order], input_tokens=input_tokens)

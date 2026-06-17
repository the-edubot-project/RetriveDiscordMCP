"""Ranking léxico BM25 (Okapi). CPU-bound y puro (portado de v1)."""

import re
from typing import List, Tuple
from rank_bm25 import BM25Okapi

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

# Stopwords es/en para que palabras vacías muy comunes no dominen el score.
_STOPWORDS = {
    "a", "al", "algo", "alguna", "algunas", "alguno", "algunos", "ante", "antes",
    "como", "con", "contra", "cual", "cuando", "de", "del", "desde", "donde", "dos",
    "el", "ella", "ellas", "ellos", "en", "entre", "era", "es", "esa", "esas", "ese",
    "eso", "esos", "esta", "estaba", "estado", "estan", "estas", "este", "esto",
    "estos", "ha", "han", "hay", "la", "las", "le", "les", "lo", "los", "mas", "me",
    "mi", "mientras", "muy", "nada", "ni", "no", "nos", "o", "otra", "otras", "otro",
    "otros", "para", "pero", "poco", "por", "porque", "que", "quien", "se", "sea",
    "ser", "si", "sin", "sobre", "solo", "son", "su", "sus", "tambien", "tanto", "te",
    "tiene", "todo", "todos", "tu", "un", "una", "uno", "unos", "y", "ya", "yo",
    "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has",
    "have", "in", "is", "it", "its", "of", "on", "or", "that", "the", "this", "to",
    "was", "were", "will", "with",
}


def _tokenize(text: str) -> List[str]:
    return [tok for tok in _TOKEN_RE.findall((text or "").lower()) if tok not in _STOPWORDS]


def bm25_top_k(query: str, documents: List[str], top_k: int) -> List[Tuple[int, float]]:
    """Rankea `documents` respecto a `query`. Retorna (índice, score) de los top_k."""
    if not documents:
        return []

    corpus = [_tokenize(d) for d in documents]
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(_tokenize(query))

    ranked = sorted(range(len(documents)), key=lambda i: scores[i], reverse=True)[:top_k]
    return [(i, float(scores[i])) for i in ranked]

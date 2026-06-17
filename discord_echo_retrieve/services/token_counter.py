"""Conteo aproximado de tokens para las llamadas a embeddings.

LangChain no devuelve los tokens consumidos por el embedding, así que los
aproximamos con el tokenizer de Gemma (misma familia SentencePiece que Gemini,
vocab 256k). No necesita ser exacto: solo alimenta el McpUsageEvent del embedding.

El tokenizer se carga una sola vez (singleton perezoso); la primera carga dispara
una descarga desde HuggingFace.
"""

from typing import Optional

from .. import conf

_tokenizer = None


def _get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        from tokenizers import Tokenizer

        _tokenizer = Tokenizer.from_pretrained(conf.GEMMA_TOKENIZER)
    return _tokenizer


def count_tokens(text: Optional[str]) -> int:
    """Tokens aproximados de `text` según el tokenizer de Gemma. 0 si vacío."""
    if not text:
        return 0
    return len(_get_tokenizer().encode(text).ids)

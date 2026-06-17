"""Configuración del servicio DiscordEchoRetrieve.

Autocontenida: los parámetros de recuperación son constantes; los secretos van por
variable de entorno.
"""

import os

# --- Auth servicio-a-servicio (MCP → backend) ---
# Secreto compartido SOLO entre el MCP y este backend. El MCP lo manda en
# `Authorization: Bearer <MCP_SERVICE_KEY>` junto con la identidad OAuth verificada
# en headers (X-Mcp-Subject / X-Mcp-Email). Debe ser largo y vivir solo en la red
# interna (el backend no se expone a internet).
MCP_SERVICE_KEY = os.getenv("MCP_SERVICE_KEY")

# --- Intervalo por defecto cuando el cliente no especifica fechas ---
DEFAULT_LOOKBACK_MONTHS = 4

# --- Búsqueda léxica (BM25) ---
TOP_K_BM25 = 100          # candidatos rankeados por BM25 sobre el campo `summary`
TOP_K_RERANK_BM25 = 25    # resultados finales tras el reranker

# --- Búsqueda semántica (NaiveRag) ---
EMBEDDING_MODEL = "models/gemini-embedding-2"
EMBEDDING_DIM = 3072      # debe coincidir con Vector[3072] de discord_chunk_embeddings
TOP_K_EMBEDDING = 100     # candidatos por producto punto contra los embeddings
TOP_K_RERANK_NAIVE = 10   # resultados finales tras el reranker

# --- Reranker (DeepInfra) ---
RERANKER_MODEL = "Qwen/Qwen3-Reranker-8B"
RERANKER_URL = "https://api.deepinfra.com/v1/inference/Qwen/Qwen3-Reranker-8B"
RERANKER_TIMEOUT = 60     # segundos

# --- Búsqueda por keyword (RegexSearch) ---
MAX_MESSAGES_FETCHED = 400
MAX_APROX_TOKENS = 500_000
CHARS_PER_TOKEN = 4          # heurística de la ventana de contexto
CONTEXT_TOKEN_WINDOW = 5000  # presupuesto de tokens por dirección alrededor de la coincidencia
WINDOW_STEP_DAYS = 1         # la ventana crece en pasos de N días
MAX_WINDOW_DAYS = 30         # tope de crecimiento por dirección

# --- LLMs (Groq) ---
LLM_ANSWER_MODEL = "openai/gpt-oss-120b"  # síntesis final en bm25_answer / naive_rag_answer
LLM_REGEX_MODEL = "openai/gpt-oss-20b"    # respuestas parciales por canal en regex/search
LLM_TEMPERATURE = 0.3
REGEX_LLM_CONCURRENCY = 3                 # llamadas LLM concurrentes por request de regex

# --- Tokenizer para aproximar tokens de embedding ---
# Mirror no-gated de Gemma (misma familia SentencePiece que Gemini, vocab 256k).
GEMMA_TOKENIZER = "unsloth/gemma-2-2b"

# --- Pool del engine async (multi-usuario) ---
DB_POOL_SIZE = 10
DB_MAX_OVERFLOW = 20
DB_POOL_TIMEOUT = 30

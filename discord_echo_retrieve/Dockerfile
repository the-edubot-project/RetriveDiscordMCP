# Imagen del backend FastAPI DiscordEchoRetrieve.
# El contexto de build es la RAÍZ del repo (ver docker-compose.yml) porque la app
# importa el paquete `shared` (settings, modelos, logging) además de su propio código.
FROM python:3.12-slim

WORKDIR /app

# Dependencias primero (capa cacheable).
COPY discord_echo_retrieve/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Pre-descargar el tokenizer de Gemma para que el primer request de NaiveRag no
# tenga que bajarlo en runtime (queda horneado en la imagen).
RUN python -c "from tokenizers import Tokenizer; Tokenizer.from_pretrained('unsloth/gemma-2-2b')"

# Código de la aplicación: el paquete compartido y el backend.
COPY shared ./shared
COPY discord_echo_retrieve ./discord_echo_retrieve

ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "discord_echo_retrieve.api.main:app", "--host", "0.0.0.0", "--port", "8000"]

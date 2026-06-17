FROM python:3.12-slim

WORKDIR /app

# Dependencias primero (capa cacheable).
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# El paquete se copia como discord_echo_mcp para poder ejecutarlo con -m.
COPY . ./discord_echo_mcp

ENV PYTHONUNBUFFERED=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8080 \
    MCP_PATH=/mcp

EXPOSE 8080

CMD ["python", "-m", "discord_echo_mcp.server"]

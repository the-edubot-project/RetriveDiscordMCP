from sqlalchemy import URL
from dotenv import load_dotenv
from pathlib import Path
import os


load_dotenv()

ROOT = Path(__file__).resolve().parent.parent

DB_USER = os.getenv("DB_USER")
DB_PASS = os.getenv("DB_PASS")
DB_HOST = os.getenv("DB_HOST")
DB_PORT = os.getenv("DB_PORT")
DB_NAME = os.getenv("DB_NAME")

THE_EDUBOT_DB_CONN_STRING = URL.create(
    drivername="postgresql+psycopg2",
    username=DB_USER,
    password=DB_PASS,
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME
)

# Variante asíncrona (asyncpg) usada por el servicio v2 DiscordEchoRetrive.
# Misma BD; solo cambia el driver para soportar AsyncSession bajo FastAPI.
THE_EDUBOT_DB_ASYNC_CONN_STRING = URL.create(
    drivername="postgresql+asyncpg",
    username=DB_USER,
    password=DB_PASS,
    host=DB_HOST,
    port=DB_PORT,
    database=DB_NAME
)



GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DEEPINFRA_API_KEY = os.getenv("DEEPINFRA_API_KEY")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")


if __name__ == "__main__":
    print(GROQ_API_KEY)



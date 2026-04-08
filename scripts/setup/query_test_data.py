import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

conn = psycopg.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
)

query_embedding = [0.1] * 1536

with conn.cursor() as cur:
    cur.execute("""
        SELECT id, chunk_text
        FROM chunks
        ORDER BY embedding <-> %s::vector
        LIMIT 5
    """, (str(query_embedding),))

    rows = cur.fetchall()

for row in rows:
    print(row)

conn.close()

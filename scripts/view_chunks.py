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

with conn.cursor() as cur:
    cur.execute("""
        SELECT file_id, chunk_index, LEFT(chunk_text, 200)
        FROM chunks
        ORDER BY file_id, chunk_index
        LIMIT 20
    """)
    rows = cur.fetchall()

for row in rows:
    print(row)

conn.close()

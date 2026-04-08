import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

conn = psycopg.connect(
    host=os.environ["DB_HOST"],
    port=os.environ["DB_PORT"],
    dbname=os.environ["DB_NAME"],
    user=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
)

with conn.cursor() as cur:
    cur.execute("DROP TABLE IF EXISTS chunks;")

    cur.execute("""
        CREATE TABLE chunks (
            id TEXT PRIMARY KEY,
            file_id TEXT,
            chunk_index INT,
            chunk_text TEXT,
            embedding vector(1024)
        );
    """)

    conn.commit()

print("Chunks table recreated with vector(1024)")
conn.close()

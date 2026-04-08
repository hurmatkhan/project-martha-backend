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
    cur.execute("""
        ALTER TABLE files
        ADD COLUMN IF NOT EXISTS content_hash TEXT;
    """)

    cur.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS files_content_hash_idx
        ON files (content_hash)
        WHERE content_hash IS NOT NULL;
    """)

    conn.commit()

print("Added content_hash column and unique index to files table.")
conn.close()

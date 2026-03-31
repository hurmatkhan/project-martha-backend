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
        CREATE TABLE IF NOT EXISTS indexing_state (
            job_name TEXT PRIMARY KEY,
            last_indexed_at TIMESTAMPTZ
        );
    """)

    cur.execute("""
        INSERT INTO indexing_state (job_name, last_indexed_at)
        VALUES (%s, %s)
        ON CONFLICT (job_name) DO NOTHING;
    """, ("s3_to_aurora", None))

    conn.commit()

print("indexing_state table ready")
conn.close()

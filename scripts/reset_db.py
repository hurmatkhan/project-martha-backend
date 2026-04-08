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
    cur.execute("DELETE FROM chunks;")
    cur.execute("DELETE FROM files;")
    cur.execute("""
        UPDATE indexing_state
        SET last_indexed_at = NULL
        WHERE job_name = 's3_to_aurora';
    """)
    conn.commit()

print("Reset complete")
conn.close()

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

fake_embedding = [0.1] * 1536

with conn.cursor() as cur:
    cur.execute("""
        INSERT INTO files (id, file_name, s3_key, sender, content_type)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
    """, ("file-1", "test.pdf", "attachments/test.pdf", "test@hoodo.ai", "application/pdf"))

    cur.execute("""
        INSERT INTO chunks (id, file_id, chunk_index, chunk_text, embedding)
        VALUES (%s, %s, %s, %s, %s::vector)
        ON CONFLICT (id) DO NOTHING
    """, ("chunk-1", "file-1", 0, "This is a test chunk about onboarding.", str(fake_embedding)))

    conn.commit()

print("test data inserted")
conn.close()

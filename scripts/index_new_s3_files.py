import os
from datetime import datetime, timezone
import boto3
import psycopg
from dotenv import load_dotenv

load_dotenv()

BUCKET = os.getenv("S3_BUCKET", "hoodo-documents")
PREFIX = os.getenv("S3_PREFIX", "")  # optional
JOB_NAME = "s3_to_aurora"

s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION"))

conn = psycopg.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
)

def get_last_indexed_at(cur):
    cur.execute(
        "SELECT last_indexed_at FROM indexing_state WHERE job_name = %s",
        (JOB_NAME,)
    )
    row = cur.fetchone()
    return row[0] if row else None

def update_last_indexed_at(cur, ts):
    cur.execute("""
        INSERT INTO indexing_state (job_name, last_indexed_at)
        VALUES (%s, %s)
        ON CONFLICT (job_name)
        DO UPDATE SET last_indexed_at = EXCLUDED.last_indexed_at
    """, (JOB_NAME, ts))

def already_indexed(cur, s3_key):
    cur.execute("SELECT 1 FROM files WHERE s3_key = %s LIMIT 1", (s3_key,))
    return cur.fetchone() is not None

def insert_file_row(cur, key, head):
    metadata = head.get("Metadata", {})
    file_id = metadata.get("message_id", key)
    file_name = key.split("/")[-1]
    sender = metadata.get("from")
    received_at = metadata.get("date")
    content_type = head.get("ContentType")

    cur.execute("""
        INSERT INTO files (id, file_name, s3_key, sender, received_at, content_type)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
    """, (file_id, file_name, key, sender, received_at, content_type))

with conn.cursor() as cur:
    last_indexed_at = get_last_indexed_at(cur)
    newest_seen = last_indexed_at

    paginator = s3.get_paginator("list_objects_v2")
    page_iterator = paginator.paginate(Bucket=BUCKET, Prefix=PREFIX)

    indexed_count = 0

    for page in page_iterator:
        for obj in page.get("Contents", []):
            key = obj["Key"]
            last_modified = obj["LastModified"]

            if last_indexed_at and last_modified <= last_indexed_at:
                continue

            if already_indexed(cur, key):
                if newest_seen is None or last_modified > newest_seen:
                    newest_seen = last_modified
                continue

            head = s3.head_object(Bucket=BUCKET, Key=key)
            insert_file_row(cur, key, head)

            # Later:
            # 1. s3.get_object(...)
            # 2. extract text
            # 3. chunk
            # 4. embed
            # 5. insert into chunks

            indexed_count += 1

            if newest_seen is None or last_modified > newest_seen:
                newest_seen = last_modified

    if newest_seen and newest_seen != last_indexed_at:
        update_last_indexed_at(cur, newest_seen)

    conn.commit()

print(f"Indexed {indexed_count} new file(s).")
conn.close()

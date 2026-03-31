import os
import psycopg
import boto3
from dotenv import load_dotenv

load_dotenv()

s3 = boto3.client("s3", region_name=os.getenv("AWS_REGION"))

conn = psycopg.connect(
    host=os.getenv("DB_HOST"),
    port=os.getenv("DB_PORT"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD"),
)

BUCKET = "hoodo-documents"
KEY = "ca-central-1:2e8463ff-ab86-c0ae-82d2-99fc0f453a58/email-attachments/2025-11-17_201848_cats_wiki.pdf"

# Get object metadata
response = s3.head_object(Bucket=BUCKET, Key=KEY)

metadata = response.get("Metadata", {})

file_id = metadata.get("x-amz-meta-message_id", KEY)
file_name = KEY.split("/")[-1]
sender = metadata.get("x-amz-meta-from")
received_at = metadata.get("x-amz-meta-date")
content_type = response.get("ContentType")

with conn.cursor() as cur:
    cur.execute("""
        INSERT INTO files (id, file_name, s3_key, sender, received_at, content_type)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (id) DO NOTHING
    """, (file_id, file_name, KEY, sender, received_at, content_type))
    conn.commit()

print("Inserted REAL S3 file into Aurora")

conn.close()

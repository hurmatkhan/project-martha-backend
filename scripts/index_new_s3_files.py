import json
import os
from collections import defaultdict
from typing import Optional

import boto3
import psycopg
from dotenv import load_dotenv

load_dotenv()

bedrock = boto3.client("bedrock-runtime", region_name=os.environ["AWS_REGION"])

conn = psycopg.connect(
    host=os.environ["DB_HOST"],
    port=os.environ["DB_PORT"],
    dbname=os.environ["DB_NAME"],
    user=os.environ["DB_USER"],
    password=os.environ["DB_PASSWORD"],
)


def get_embedding(text: str) -> list[float]:
    model_id = "amazon.titan-embed-text-v2:0"

    body = json.dumps({
        "inputText": text,
        "dimensions": 1024
    })

    response = bedrock.invoke_model(
        modelId=model_id,
        body=body,
        contentType="application/json",
        accept="application/json",
    )

    result = json.loads(response["body"].read())
    return result["embedding"]


def search(
    query: str,
    limit: int = 5,
    mailbox: Optional[str] = None,
    max_chunks_per_file: int = 3,
    max_distance: float = 1.20,
):
    query_embedding = get_embedding(query)

    with conn.cursor() as cur:
        if mailbox:
            cur.execute(
                """
                SELECT
                    c.file_id,
                    f.file_name,
                    f.s3_key,
                    c.chunk_index,
                    LEFT(c.chunk_text, 400) AS snippet,
                    c.embedding <-> %s::vector AS distance
                FROM chunks c
                JOIN files f ON c.file_id = f.id
                WHERE c.embedding IS NOT NULL
                  AND f.sender = %s
                ORDER BY c.embedding <-> %s::vector
                LIMIT 50;
                """,
                (str(query_embedding), mailbox, str(query_embedding)),
            )
        else:
            cur.execute(
                """
                SELECT
                    c.file_id,
                    f.file_name,
                    f.s3_key,
                    c.chunk_index,
                    LEFT(c.chunk_text, 400) AS snippet,
                    c.embedding <-> %s::vector AS distance
                FROM chunks c
                JOIN files f ON c.file_id = f.id
                WHERE c.embedding IS NOT NULL
                ORDER BY c.embedding <-> %s::vector
                LIMIT 50;
                """,
                (str(query_embedding),),
            )

        raw_results = cur.fetchall()

    filtered = []
    counts_by_file = defaultdict(int)

    for row in raw_results:
        file_id, file_name, s3_key, chunk_index, snippet, distance = row

        if distance > max_distance:
            continue

        if counts_by_file[file_id] >= max_chunks_per_file:
            continue

        filtered.append(row)
        counts_by_file[file_id] += 1

        if len(filtered) >= limit:
            break

    return filtered


def main():
    query = input("Enter search query: ").strip()
    if not query:
        print("No query entered.")
        return

    mailbox = input("Optional sender/mailbox filter (press Enter to skip): ").strip()
    mailbox = mailbox or None

    limit_input = input("How many results? (default 5): ").strip()
    limit = int(limit_input) if limit_input else 5

    results = search(query, limit=limit)

    print(f"\nTop {len(results)} result(s):\n")
    for i, row in enumerate(results, start=1):
        file_id, file_name, s3_key, chunk_index, snippet, distance = row
        print(f"[{i}] {file_name}")
        print(f"    file_id: {file_id}")
        print(f"    s3_key: {s3_key}")
        print(f"    chunk_index: {chunk_index}")
        print(f"    distance: {distance}")
        print(f"    snippet: {snippet}")
        print()


if __name__ == "__main__":
    try:
        main()
    finally:
        conn.close()

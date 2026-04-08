import json
import os
from collections import defaultdict

import boto3
import psycopg
from dotenv import load_dotenv

load_dotenv()

AWS_REGION = os.environ["AWS_REGION"]

bedrock = boto3.client("bedrock-runtime", region_name=AWS_REGION)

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


def search_chunks(query: str, limit: int = 5, max_chunks_per_file: int = 3, max_distance: float = 1.20):
    query_embedding = get_embedding(query)

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                c.file_id,
                f.file_name,
                f.s3_key,
                c.chunk_index,
                c.chunk_text,
                c.embedding <-> %s::vector AS distance
            FROM chunks c
            JOIN files f ON c.file_id = f.id
            WHERE c.embedding IS NOT NULL
            ORDER BY c.embedding <-> %s::vector
            LIMIT 50;
            """,
            (str(query_embedding), str(query_embedding)),
        )
        raw_results = cur.fetchall()

    filtered = []
    counts_by_file = defaultdict(int)

    for row in raw_results:
        file_id, file_name, s3_key, chunk_index, chunk_text, distance = row

        if distance > max_distance:
            continue

        if counts_by_file[file_id] >= max_chunks_per_file:
            continue

        filtered.append(row)
        counts_by_file[file_id] += 1

        if len(filtered) >= limit:
            break

    return filtered


def generate_answer(query: str, retrieved_rows):
    context_blocks = []
    citations = []

    for i, row in enumerate(retrieved_rows, start=1):
        file_id, file_name, s3_key, chunk_index, chunk_text, distance = row
        context_blocks.append(
            f"[Source {i}] file_name={file_name} | s3_key={s3_key} | chunk_index={chunk_index}\n{chunk_text}"
        )
        citations.append({
            "source_number": i,
            "file_name": file_name,
            "s3_key": s3_key,
            "chunk_index": chunk_index,
            "distance": distance,
        })

    context_text = "\n\n".join(context_blocks)

    system_prompt = (
        "You answer questions using only the provided context. "
        "If the answer is not supported by the context, say you don't have enough information. "
        "When you use information from a source, cite it inline like [Source 1]."
        "Do not mention sources you did not use."
        "Keep answers concise and factual."
    )

    user_prompt = f"""Question:
{query}

Context:
{context_text}
"""

    # Pick a model your account has access to.
    # Example common choice:
    model_id = "us.anthropic.claude-sonnet-4-6"

    response = bedrock.converse(
        modelId=model_id,
        system=[{"text": system_prompt}],
        messages=[
            {
                "role": "user",
                "content": [{"text": user_prompt}],
            }
        ],
        inferenceConfig={
            "maxTokens": 500,
            "temperature": 0.2,
        },
    )

    answer_text = response["output"]["message"]["content"][0]["text"]
    return answer_text, citations


def main():
    query = input("Enter question: ").strip()
    if not query:
        print("No query entered.")
        return

    retrieved = search_chunks(query, limit=5)

    if not retrieved:
        print("No relevant chunks found.")
        return

    answer, citations = generate_answer(query, retrieved)

    print("\nANSWER:\n")
    print(answer)

    print("\nCITATIONS:\n")
    for c in citations:
        print(
            f'[Source {c["source_number"]}] {c["file_name"]} | '
            f'chunk_index={c["chunk_index"]} | distance={c["distance"]:.4f}'
        )


if __name__ == "__main__":
    try:
        main()
    finally:
        conn.close()

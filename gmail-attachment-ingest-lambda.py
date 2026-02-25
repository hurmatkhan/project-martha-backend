import base64
import json
import boto3
from email.utils import parsedate_to_datetime

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SECRET_NAME = "gmail-oauth-credentials"
GMAIL_USER = "martha@hoodo.ca"
DEFAULT_E_ID = "ca-west-1:2e8463ff-abea-ce9e-4745-5a62b4d74452"
S3_BUCKET = "amplify-sampleamplifystora-hoododocsbucketd84cad59-zqgcpg8pjk5r"

def get_gmail_creds():
    """
    Read OAuth client_id, client_secret, refresh_token from Secrets Manager
    and build a Credentials object that can refresh access tokens.
    """
    sm = boto3.client("secretsmanager")

    resp = sm.get_secret_value(SecretId=SECRET_NAME)
    data = json.loads(resp["SecretString"])

    client_id = data["client_id"]
    client_secret = data["client_secret"]
    refresh_token = data["refresh_token"]

    creds = Credentials(
        None,  # no access token yet
        refresh_token=refresh_token,
        client_id=client_id,
        client_secret=client_secret,
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
    )

    return creds


def get_header(headers, name):
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def save_pdf_attachment(s3, pdf_bytes, filename, email_meta, message_id, date_str, entity_id=None):
    # Parse the email date and format it as YYYY-MM-DD_HHMMSS for the filename prefix
    try:
        dt = parsedate_to_datetime(date_str)
        date_prefix = dt.strftime("%Y-%m-%d_%H%M%S")
        # Add date prefix to filename to make it unique and sortable
        filename_with_date = f"{date_prefix}_{filename}"
    except Exception as e:
        # Fallback to message_id prefix if date parsing fails
        print(f"Failed to parse date '{date_str}': {e}")
        filename_with_date = f"{message_id}_{filename}"
    
    # S3 "folder" structure: private/<entity_id>/email-attachments/<filename>
    if entity_id:
        key = f"private/{entity_id}/email-attachments/{filename_with_date}"
    else:
        key = f"email-attachments/{filename_with_date}"

    s3.put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=pdf_bytes,
        ContentType="application/pdf",
        Metadata=email_meta,
    )

    print(f"Uploaded PDF to s3://{S3_BUCKET}/{key}")


def process_message(service, s3, msg_summary, entity_id=None):
    msg_id = msg_summary["id"]
    msg = service.users().messages().get(
        userId=GMAIL_USER, id=msg_id, format="full"
    ).execute()

    payload = msg.get("payload", {})
    headers = payload.get("headers", [])

    email_meta = {
        "subject": get_header(headers, "Subject"),
        "from": get_header(headers, "From"),
        "to": get_header(headers, "To"),
        "date": get_header(headers, "Date"),
        "message_id": msg_id,
    }

    def walk_parts(part):
        # Recurse through MIME structure looking for attachments
        if "parts" in part:
            for p in part["parts"]:
                walk_parts(p)
        else:
            filename = part.get("filename")
            body = part.get("body", {})
            mime_type = part.get("mimeType", "")

            attachment_id = body.get("attachmentId")
            if not filename or not attachment_id:
                return

            # Only keep PDFs
            if not (filename.lower().endswith(".pdf") or mime_type == "application/pdf"):
                return

            print(f"Downloading attachment {filename} from message {msg_id}")
            att = (
                service.users()
                .messages()
                .attachments()
                .get(userId=GMAIL_USER, messageId=msg_id, id=attachment_id)
                .execute()
            )
            data = att.get("data")
            if not data:
                print("Attachment has no data?")
                return

            pdf_bytes = base64.urlsafe_b64decode(data.encode("utf-8"))
            save_pdf_attachment(s3, pdf_bytes, filename, email_meta, msg_id, email_meta["date"], entity_id)
 
    walk_parts(payload)


def lambda_handler(event, context):
    # Extract entity ID from event (from body or queryStringParameters)
    entity_id = None
    if event.get("body"):
        body = json.loads(event["body"])
        entity_id = body.get("entityId") or body.get("identityId")
    elif event.get("queryStringParameters"):
        entity_id = event["queryStringParameters"].get("entityId")
    
    # Use DEFAULT_E_ID if no entity ID provided
    if not entity_id:
        entity_id = DEFAULT_E_ID
        print(f"No entity ID provided, using default: {entity_id}")
    else:
        print(f"Processing emails for entity ID: {entity_id}")
    
    creds = get_gmail_creds()
    service = build("gmail", "v1", credentials=creds)
    s3 = boto3.client("s3")

    # List recent messages that have attachments
    result = service.users().messages().list(
        userId=GMAIL_USER,
        maxResults=10,
        q="has:attachment"
    ).execute()

    messages = result.get("messages", [])
    print(f"Found {len(messages)} messages with attachments")

    for msg in messages:
        process_message(service, s3, msg, entity_id)

    return {
        "statusCode": 200,
        "body": json.dumps({"message_count": len(messages)})
    }


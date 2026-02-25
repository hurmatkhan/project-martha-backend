import json
import boto3
import base64
from email.utils import parsedate_to_datetime
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SECRET_NAME = "gmail-oauth-credentials"
GMAIL_USER = "martha@hoodo.ca"
DEFAULT_E_ID = "ca-west-1:2e8463ff-abea-ce9e-4745-5a62b4d74452"
S3_BUCKET = "amplify-sampleamplifystora-hoododocsbucketd84cad59-zqgcpg8pjk5r"
DYNAMODB_TABLE = "processed-emails"  # Table to track which emails we've already processed

def get_gmail_creds():
    # Same as Minori's code - gets OAuth credentials from AWS Secrets Manager
    sm = boto3.client("secretsmanager")
    resp = sm.get_secret_value(SecretId=SECRET_NAME)
    data = json.loads(resp["SecretString"])
    
    creds = Credentials(
        None,
        refresh_token=data["refresh_token"],
        client_id=data["client_id"],
        client_secret=data["client_secret"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/gmail.readonly"],
    )
    return creds


def get_header(headers, name):
    # Same as Minori's code - extracts a specific header from the email (like Subject, From, etc.)
    for h in headers:
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def is_already_processed(dynamodb, message_id):
    # Check if we've already processed this email before by looking in DynamoDB
    try:
        response = dynamodb.get_item(
            TableName=DYNAMODB_TABLE,
            Key={'message_id': {'S': message_id}}
        )
        return 'Item' in response  # Returns True if email was already processed
    except Exception as e:
        print(f"Error checking if processed: {e}")
        return False


def mark_as_processed(dynamodb, message_id):
    # Record in DynamoDB that we've processed this email so we don't process it again
    try:
        from datetime import datetime
        dynamodb.put_item(
            TableName=DYNAMODB_TABLE,
            Item={
                'message_id': {'S': message_id},
                'processed_at': {'S': datetime.now().isoformat()}
            }
        )
    except Exception as e:
        print(f"Error marking as processed: {e}")


def extract_email_body(payload):
    # Walk through the email structure and extract the text content
    # Prioritizes plain text over HTML to avoid duplicate content
    plain_text = ""
    html_text = ""
    
    def walk_parts(part):
        nonlocal plain_text, html_text
        
        mime_type = part.get("mimeType", "")
        
        # If this part contains other parts, check each one
        if "parts" in part:
            for p in part["parts"]:
                walk_parts(p)
        else:
            # Extract text based on type
            body_data = part.get("body", {}).get("data")
            if not body_data:
                return
                
            decoded = base64.urlsafe_b64decode(body_data).decode("utf-8", errors="ignore")
            
            if mime_type == "text/plain":
                plain_text += decoded + "\n"
            elif mime_type == "text/html":
                html_text += decoded + "\n"
    
    walk_parts(payload)
    
    # Prefer plain text if available, otherwise use HTML
    if plain_text.strip():
        return plain_text.strip()
    elif html_text.strip():
        # Strip HTML tags to get just the text content
        import re
        # Remove HTML tags
        clean_text = re.sub(r'<[^>]+>', '', html_text)
        # Remove excessive whitespace
        clean_text = re.sub(r'\n\s*\n', '\n\n', clean_text)
        # Remove HTML entities
        clean_text = clean_text.replace('&nbsp;', ' ')
        clean_text = clean_text.replace('&lt;', '<')
        clean_text = clean_text.replace('&gt;', '>')
        clean_text = clean_text.replace('&amp;', '&')
        return clean_text.strip()
    
    return ""


def save_email_body(s3, body_text, email_meta, message_id, date_str, entity_id=None):
    # Save the email body text to S3 as a .txt file with metadata preserved in the file
    # Creates filename with date prefix like: 2026-02-05_143000_msg123.txt
    try:
        dt = parsedate_to_datetime(date_str)
        date_prefix = dt.strftime("%Y-%m-%d_%H%M%S")
        filename = f"{date_prefix}_{message_id}.txt"
    except:
        filename = f"{message_id}.txt"
    
    # Build S3 path - same structure as Minori's code but in email-bodies folder
    if entity_id:
        key = f"private/{entity_id}/email-bodies/{filename}"
    else:
        key = f"email-bodies/{filename}"
    
    # Create file content with metadata header followed by body
    file_content = f"""EMAIL METADATA
================
Subject: {email_meta['subject']}
From: {email_meta['from']}
To: {email_meta['to']}
Date: {email_meta['date']}
Message ID: {email_meta['message_id']}
================

{body_text}
"""
    
    # Clean metadata for S3 (only basic ASCII for compatibility)
    # This is just for S3's metadata field - full data is in the file
    clean_metadata = {}
    for k, v in email_meta.items():
        clean_value = v.encode('ascii', errors='replace').decode('ascii')
        clean_metadata[k] = clean_value[:256]  # S3 metadata values max 256 chars
    
    # Upload to S3
    s3.put_object(
        Bucket=S3_BUCKET,
        Key=key,
        Body=file_content.encode('utf-8'),
        ContentType="text/plain",
        Metadata=clean_metadata
    )
    
    print(f"Uploaded email body to s3://{S3_BUCKET}/{key}")


def process_message(service, s3, dynamodb, msg_summary, entity_id=None):
    # Process a single email - extract body text and save to S3
    msg_id = msg_summary["id"]
    
    # Skip if we already processed this email
    if is_already_processed(dynamodb, msg_id):
        print(f"Message {msg_id} already processed, skipping")
        return False
    
    # Download the full email from Gmail
    msg = service.users().messages().get(
        userId=GMAIL_USER, id=msg_id, format="full"
    ).execute()
    
    payload = msg.get("payload", {})
    headers = payload.get("headers", [])
    
    # Extract important email metadata
    email_meta = {
        "subject": get_header(headers, "Subject"),
        "from": get_header(headers, "From"),
        "to": get_header(headers, "To"),
        "date": get_header(headers, "Date"),
        "message_id": msg_id,
    }
    
    # Extract the email body text
    body_text = extract_email_body(payload)
    
    if not body_text:
        print(f"No body text found for message {msg_id}")
        # Still mark as processed so we don't keep trying this empty email
        mark_as_processed(dynamodb, msg_id)
        return False
    
    # Save body text to S3
    save_email_body(s3, body_text, email_meta, msg_id, email_meta["date"], entity_id)
    
    # Mark as processed in DynamoDB
    mark_as_processed(dynamodb, msg_id)
    
    return True


def lambda_handler(event, context):
    # Main function that runs when Lambda is triggered
    
    # Try to get entity ID from the event (for organizing files by user)
    entity_id = None
    if event.get("body"):
        body = json.loads(event["body"])
        entity_id = body.get("entityId") or body.get("identityId")
    elif event.get("queryStringParameters"):
        entity_id = event["queryStringParameters"].get("entityId")
    
    # Use default entity ID if none provided
    if not entity_id:
        entity_id = DEFAULT_E_ID
        print(f"Using default entity ID: {entity_id}")
    
    # Connect to Gmail, S3, and DynamoDB
    creds = get_gmail_creds()
    service = build("gmail", "v1", credentials=creds)
    s3 = boto3.client("s3")
    dynamodb = boto3.client("dynamodb")
    
    processed_count = 0
    page_token = None
    
    # Process emails in batches (paginate through Gmail results)
    while True:
        # Search for ALL emails (no filter - gets both with and without attachments)
        result = service.users().messages().list(
            userId=GMAIL_USER,
            maxResults=100,  # Process up to 100 emails per page
            q="-in:spam -in:trash",  # Exclude spam and trash
            pageToken=page_token
        ).execute()
        
        messages = result.get("messages", [])
        print(f"Found {len(messages)} messages on this page")
        
        # Process each email
        for msg in messages:
            if process_message(service, s3, dynamodb, msg, entity_id):
                processed_count += 1
        
        # Check if there are more pages of results
        page_token = result.get("nextPageToken")
        if not page_token:
            break  # No more emails to process
        
        # Stop after processing 500 emails to avoid Lambda timeout (15 min max)
        if processed_count >= 500:
            print(f"Reached processing cap of 500 emails")
            break
    
    # Return success response with count of emails processed
    return {
        "statusCode": 200,
        "body": json.dumps({
            "processed_count": processed_count,
            "entity_id": entity_id
        })
    }

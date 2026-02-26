import sys
import os
import json
import base64
from unittest.mock import patch, MagicMock

import body_lambda as gmail_body_ingest_lambda

# get_header() tests
def test_get_header_found():
    """Should return the value when the header exists"""
    headers = [
        {"name": "Subject", "value": "Test Email"},
        {"name": "From", "value": "sender@example.com"}
    ]
    assert gmail_body_ingest_lambda.get_header(headers, "Subject") == "Test Email"


def test_get_header_not_found():
    """Should return empty string when header doesn't exist"""
    headers = [
        {"name": "Subject", "value": "Test Email"}
    ]
    assert gmail_body_ingest_lambda.get_header(headers, "From") == ""


def test_get_header_case_insensitive():
    """Should find header regardless of case"""
    headers = [{"name": "SUBJECT", "value": "Hello"}]
    assert gmail_body_ingest_lambda.get_header(headers, "subject") == "Hello"


# extract_email_body() tests
def make_payload(text=None, html=None):
    """Helper to build a fake Gmail payload with encoded body"""
    parts = []
    if text:
        encoded = base64.urlsafe_b64encode(text.encode()).decode()
        parts.append({"mimeType": "text/plain", "body": {"data": encoded}})
    if html:
        encoded = base64.urlsafe_b64encode(html.encode()).decode()
        parts.append({"mimeType": "text/html", "body": {"data": encoded}})
    return {"mimeType": "multipart/alternative", "parts": parts}


def test_extract_body_plain_text():
    """Should extract plain text from email"""
    payload = make_payload(text="Hello from Martha!")
    result = gmail_body_ingest_lambda.extract_email_body(payload)
    assert result == "Hello from Martha!"


def test_extract_body_prefers_plain_over_html():
    """Should prefer plain text over HTML when both exist"""
    payload = make_payload(text="Plain text version", html="<p>HTML version</p>")
    result = gmail_body_ingest_lambda.extract_email_body(payload)
    assert result == "Plain text version"


def test_extract_body_falls_back_to_html():
    """Should fall back to HTML (stripped) when no plain text"""
    payload = make_payload(html="<p>Hello <b>World</b></p>")
    result = gmail_body_ingest_lambda.extract_email_body(payload)
    assert "Hello" in result
    assert "<p>" not in result  # HTML tags should be stripped


def test_extract_body_empty():
    """Should return empty string when no body content"""
    payload = {"mimeType": "text/plain", "body": {}}
    result = gmail_body_ingest_lambda.extract_email_body(payload)
    assert result == ""


# is_already_processed() tests

def test_is_already_processed_true():
    """Should return True when email exists in DynamoDB"""
    mock_dynamodb = MagicMock()
    mock_dynamodb.get_item.return_value = {"Item": {"message_id": {"S": "msg123"}}}

    result = gmail_body_ingest_lambda.is_already_processed(mock_dynamodb, "msg123")
    assert result == True


def test_is_already_processed_false():
    """Should return False when email is not in DynamoDB"""
    mock_dynamodb = MagicMock()
    mock_dynamodb.get_item.return_value = {}  # No 'Item' key = not found

    result = gmail_body_ingest_lambda.is_already_processed(mock_dynamodb, "msg456")
    assert result == False


# lambda_handler() tests

@patch("gmail_body_ingest_lambda.build")
@patch("gmail_body_ingest_lambda.get_gmail_creds")
@patch("gmail_body_ingest_lambda.boto3.client")
def test_lambda_handler_returns_200(mock_boto3, mock_creds, mock_build):
    """Should return statusCode 200 on success"""
    mock_service = MagicMock()
    mock_build.return_value = mock_service
    mock_service.users().messages().list().execute.return_value = {"messages": []}

    result = gmail_body_ingest_lambda.lambda_handler({}, {})

    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert "processed_count" in body
    assert "entity_id" in body


@patch("gmail_body_ingest_lambda.build")
@patch("gmail_body_ingest_lambda.get_gmail_creds")
@patch("gmail_body_ingest_lambda.boto3.client")
def test_lambda_handler_uses_default_entity_id(mock_boto3, mock_creds, mock_build):
    """Should use DEFAULT_E_ID when no entity ID is provided in the event"""
    mock_service = MagicMock()
    mock_build.return_value = mock_service
    mock_service.users().messages().list().execute.return_value = {"messages": []}

    result = gmail_body_ingest_lambda.lambda_handler({}, {})

    body = json.loads(result["body"])
    assert body["entity_id"] == gmail_body_ingest_lambda.DEFAULT_E_ID

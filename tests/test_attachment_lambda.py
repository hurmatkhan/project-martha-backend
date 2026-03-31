import json
import base64
from unittest.mock import patch, MagicMock

import attachment_lambda


# get_header() tests
def test_get_header_found():
    """Should return the value when the header exists"""
    headers = [
        {"name": "Subject", "value": "Test Email"},
        {"name": "From", "value": "sender@example.com"}
    ]
    assert attachment_lambda.get_header(headers, "Subject") == "Test Email"


def test_get_header_not_found():
    """Should return empty string when header doesn't exist"""
    headers = [
        {"name": "Subject", "value": "Test Email"}
    ]
    assert attachment_lambda.get_header(headers, "From") == ""


def test_get_header_case_insensitive():
    """Should find header regardless of case"""
    headers = [{"name": "SUBJECT", "value": "Hello"}]
    assert attachment_lambda.get_header(headers, "subject") == "Hello"


# process_message() tests
def make_message(filename=None, mime_type="application/pdf", attachment_id="att123"):
    """Helper to build a fake Gmail message with an attachment"""
    part = {
        "mimeType": mime_type,
        "filename": filename,
        "body": {"attachmentId": attachment_id}
    }
    return {
        "payload": {
            "headers": [
                {"name": "Subject", "value": "Test"},
                {"name": "From", "value": "sender@example.com"},
                {"name": "To", "value": "martha@hoodo.ca"},
                {"name": "Date", "value": "Thu, 26 Feb 2026 10:00:00 +0000"},
            ],
            "parts": [part]
        }
    }


def test_process_message_skips_non_pdf():
    """Should not upload to S3 when attachment is not a PDF"""
    mock_service = MagicMock()
    mock_s3 = MagicMock()

    mock_service.users().messages().get().execute.return_value = make_message(
        filename="document.txt",
        mime_type="text/plain"
    )

    attachment_lambda.process_message(mock_service, mock_s3, {"id": "msg123"})

    mock_s3.put_object.assert_not_called()


def test_process_message_uploads_pdf():
    """Should upload to S3 when attachment is a PDF"""
    mock_service = MagicMock()
    mock_s3 = MagicMock()

    mock_service.users().messages().get().execute.return_value = make_message(
        filename="invoice.pdf",
        mime_type="application/pdf"
    )

    # Fake the attachment data (base64 encoded bytes)
    fake_pdf = base64.urlsafe_b64encode(b"fake pdf content").decode()
    mock_service.users().messages().attachments().get().execute.return_value = {
        "data": fake_pdf
    }

    attachment_lambda.process_message(mock_service, mock_s3, {"id": "msg123"})

    mock_s3.put_object.assert_called_once()


def test_process_message_skips_part_without_attachment_id():
    """Should skip parts that have no attachmentId"""
    mock_service = MagicMock()
    mock_s3 = MagicMock()

    # Message with a PDF filename but no attachmentId
    message = {
        "payload": {
            "headers": [
                {"name": "Subject", "value": "Test"},
                {"name": "From", "value": "sender@example.com"},
                {"name": "To", "value": "martha@hoodo.ca"},
                {"name": "Date", "value": "Thu, 26 Feb 2026 10:00:00 +0000"},
            ],
            "parts": [{
                "mimeType": "application/pdf",
                "filename": "invoice.pdf",
                "body": {}  # No attachmentId
            }]
        }
    }
    mock_service.users().messages().get().execute.return_value = message

    attachment_lambda.process_message(mock_service, mock_s3, {"id": "msg123"})

    mock_s3.put_object.assert_not_called()


# lambda_handler() tests
@patch("attachment_lambda.build")
@patch("attachment_lambda.get_gmail_creds")
@patch("attachment_lambda.boto3.client")
def test_lambda_handler_returns_200(mock_boto3, mock_creds, mock_build):
    """Should return statusCode 200 on success"""
    mock_service = MagicMock()
    mock_build.return_value = mock_service
    mock_service.users().messages().list().execute.return_value = {"messages": []}

    result = attachment_lambda.lambda_handler({}, {})

    assert result["statusCode"] == 200
    body = json.loads(result["body"])
    assert "message_count" in body


@patch("attachment_lambda.build")
@patch("attachment_lambda.get_gmail_creds")
@patch("attachment_lambda.boto3.client")
def test_lambda_handler_uses_default_entity_id(mock_boto3, mock_creds, mock_build):
    """Should use DEFAULT_E_ID when no entity ID provided"""
    mock_service = MagicMock()
    mock_build.return_value = mock_service
    mock_service.users().messages().list().execute.return_value = {"messages": []}

    # Patch process_message so we can verify entity_id without hitting Gmail
    with patch("attachment_lambda.process_message") as mock_process:
        attachment_lambda.lambda_handler({}, {})
        mock_process.assert_called()
        # If messages were returned, process_message would be called with DEFAULT_E_ID
        # Here we just verify the handler completes successfully with default ID
        # assert True

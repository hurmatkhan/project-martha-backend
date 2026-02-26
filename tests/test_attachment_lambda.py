from gmail_attachment_ingest_lambda import get_header

def test_get_header_finds_case_insensitive_match():
    headers = [{"name": "Subject", "value": "Hello"}, {"name": "Date", "value": "Mon"}]
    assert get_header(headers, "subject") == "Hello"

def test_get_header_missing_returns_empty_string():
    assert get_header([], "subject") == ""

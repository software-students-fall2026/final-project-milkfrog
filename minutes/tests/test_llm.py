import json
import pytest
import requests
import llm







def fake_response(result, status=200, headers=None):
    response = requests.Response()
    response.status_code = status
    response.headers.update(headers or {})
    response._content = json.dumps(result).encode()
    return response






def test_summarize_success(monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "test-key")

    result = {
        "did": [{"text": "Finished upload page", "evidence": [0]}],
        "doing": [],
        "blockers": [],
    }
    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: fake_response({
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(result)},
            }]
        }),
    )
    output = llm.summarize(
        {"name": "Ada"},
        [{"n": 0, "text": "I finished the upload page."}],
    )

    assert output == result






def test_missing_api_key(monkeypatch):
    monkeypatch.delenv("GROQ_KEY", raising=False)
    with pytest.raises(llm.LLMError, match="GROQ_KEY"):
        llm.summarize({"name": "Ada"}, [])







def test_truncated_response(monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "test-key")
    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: fake_response({
            "choices": [{
                "finish_reason": "length",
                "message": {"content": "{}"},
            }]
        }),
    )
    with pytest.raises(llm.LLMError, match="truncated"):
        llm.summarize({"name": "Ada"}, [])








def test_rate_limit_exhausted(monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "test-key")
    monkeypatch.setattr(llm.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: fake_response(
            {"error": "rate limited"},
            status=429,
            headers={"Retry-After": "1"},
        ),
    )
    with pytest.raises(llm.RateLimitError):
        llm.summarize({"name": "Ada"}, [])








def test_invalid_json(monkeypatch):
    monkeypatch.setenv("GROQ_KEY", "test-key")
    response = requests.Response()
    response.status_code = 200
    response._content = (
        b'{"choices":[{"finish_reason":"stop",'
        b'"message":{"content":"not json"}}]}'
    )
    monkeypatch.setattr(
        llm.requests,
        "post",
        lambda *args, **kwargs: response,
    )

    with pytest.raises(llm.LLMError, match="Invalid Groq response"):
        llm.summarize({"name": "Ada"}, [])
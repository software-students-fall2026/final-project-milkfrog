import json
import os
import time
import requests
from prompt import build_member_prompt


API_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"
TIMEOUT = 30
MAX_WAITS = 2
MAX_WAIT_SECONDS = 120






class LLMError(Exception):
    pass

class RateLimitError(LLMError):
    pass






def retry_delay(response):
    value = response.headers.get("retry-after", "1")
    try:
        return max(0, min(float(value), MAX_WAIT_SECONDS))
    except ValueError:
        return 1






def summarize(member, sentences):
    api_key = os.getenv("GROQ_KEY")
    if not api_key:
        raise LLMError("GROQ_KEY is missing")

    prompt = build_member_prompt(member, sentences)

    payload = {
        "model": os.getenv("LLM_MODEL", DEFAULT_MODEL),
        "messages": [
            {"role": "system", "content": prompt["system"]},
            {"role": "user", "content": prompt["user"]},
        ],
        "temperature": 0,
        "max_completion_tokens": 1500,
        "reasoning_effort": "low",
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "member_update",
                "strict": True,
                "schema": prompt["schema"],
            },
        },
    }

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    waits = 0

    while True:
        try:
            response = requests.post(
                API_URL,
                headers=headers,
                json=payload,
                timeout=TIMEOUT,
            )
        except requests.RequestException as error:
            raise LLMError(f"Groq request failed: {error}") from error
        if response.status_code == 429:
            if waits >= MAX_WAITS:
                raise RateLimitError("Groq rate limit wait limit exceeded")
            delay = retry_delay(response)
            if delay > MAX_WAIT_SECONDS:
                raise RateLimitError("Groq retry delay is too long")
            waits += 1
            time.sleep(delay)
            continue
        if not response.ok:
            raise LLMError(
                f"Groq returned HTTP {response.status_code}"
            )
        try:
            data = response.json()
            choice = data["choices"][0]

            if choice.get("finish_reason") == "length":
                raise LLMError("Groq response was truncated")

            content = choice["message"]["content"]
            result = json.loads(content)
        except LLMError:
            raise
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise LLMError("Invalid Groq response") from error

        if not isinstance(result, dict):
            raise LLMError("Groq response must be a JSON object")


        return result
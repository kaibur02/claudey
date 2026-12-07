"""Chat replies from Claude Haiku through the Anthropic API (billed per token to the owner's Console
account). The key is always the one the owner gave Claudey: never one found in the environment or in
another program's sign-in, so nothing can be billed before the owner connects it."""
from __future__ import annotations

import math

import anthropic

MODEL = "claude-haiku-5-5"
BASE_URL = "https://api.anthropic.com"
MAX_TOKENS = 600  # includes thinking at low effort; the reply itself is asked to be short
# Millionths of a US dollar per token, for prompts up to 100k tokens.
INPUT_MICROS, OUTPUT_MICROS = 0.10, 0.50


def worst_case_micros(prompt_bytes: int) -> int:
    """An upper bound to reserve before sending: a token is never smaller than a byte."""
    return math.ceil((prompt_bytes + 1000) * INPUT_MICROS + MAX_TOKENS * OUTPUT_MICROS)


def _client(key: str, base: str, timeout: float) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=key, base_url=base, max_retries=0, timeout=timeout)


def check_key(key: str, base: str = BASE_URL) -> None:
    """Free: looks the model up without generating anything. Raises on a bad key."""
    _client(key, base, 20).models.retrieve(MODEL)


def reply(key: str, instructions: str, messages: list[dict], timeout: float, base: str = BASE_URL) -> dict:
    try:
        response = _client(key, base, timeout).messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=instructions, messages=messages,
            output_config={"effort": "low"})
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        return {"status": "failed", "reason": "auth_expired"}
    except anthropic.RateLimitError:
        return {"status": "failed", "reason": "quota_exhausted"}
    except anthropic.APIStatusError as error:
        spent = "credit balance" in str(error.message).lower() or error.status_code == 402
        return {"status": "failed", "reason": "quota_exhausted" if spent else "upstream_error"}
    except anthropic.APITimeoutError:
        return {"status": "outcome_unknown", "reason": "timeout"}
    except anthropic.APIConnectionError:
        return {"status": "failed", "reason": "upstream_error"}
    used = response.usage
    tokens_in = (used.input_tokens or 0) + (used.cache_creation_input_tokens or 0) + (used.cache_read_input_tokens or 0)
    usage = {"attempts": 1, "inputTokens": tokens_in, "outputTokens": used.output_tokens, "tokenSource": "provider",
             "costMicros": math.ceil(tokens_in * INPUT_MICROS + used.output_tokens * OUTPUT_MICROS),
             "currency": "USD", "costSource": "estimate_from_list_price"}
    if response.stop_reason == "refusal":
        return {"status": "failed", "reason": "refusal", "usage": usage}
    text = "".join(block.text for block in response.content if block.type == "text").strip()
    if not text:
        return {"status": "failed", "reason": "malformed_output", "usage": usage}
    return {"status": "succeeded", "text": text, "usage": usage}

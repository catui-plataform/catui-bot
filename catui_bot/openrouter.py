"""Requests to OpenRouter, shared by the bot and the build tools."""
import os
import re

URL = "https://openrouter.ai/api/v1/chat/completions"
# tried in this order; OpenRouter bills a fallback at its own price, so keep them all :free
MODELS = ("particle-ai/particle-1:free", "z-ai/glm-5.3:free", "nvidia/nemotron-3.5-super-vl:free")
# reasoning counts against max_tokens and some of the models cannot turn it off
REASONING_ROOM = 4000


class OpenRouterError(RuntimeError):
    def __init__(self, status):
        super().__init__(f"OpenRouter error {status}")
        self.status = status


def configured_models():
    names = [name.strip() for name in os.environ.get("OPENROUTER_MODELS", "").split(",")]
    return tuple(name for name in names if name) or MODELS


def chat_payload(models, system, user, max_tokens, as_json=False):
    payload = {"models": list(models), "max_tokens": max_tokens + REASONING_ROOM,
               "reasoning": {"effort": "low", "exclude": True},
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if as_json:
        payload["response_format"] = {"type": "json_object"}
    return payload


def reply_text(result):
    """The text of a reply, empty if there is none. Errors can also come with HTTP 200."""
    choice = (result.get("choices") or [{}])[0]
    error = result.get("error") or choice.get("error")
    if error:
        raise OpenRouterError(error.get("code") if isinstance(error, dict) else None)
    text = (choice.get("message") or {}).get("content")
    return text.strip() if isinstance(text, str) else ""


def reply_json_text(result):
    text = reply_text(result)
    if text.startswith("```"):
        text = re.sub(r"\s*```$", "", re.sub(r"^```(?:json)?\s*", "", text)).strip()
    return text

import json
import time

import httpx
from pydantic import BaseModel, ValidationError

from app.config import settings

ATTEMPTS = 3
REFUSALS = {
    401: "the API key was rejected",
    402: "the account has no balance left",
    403: "this key may not use the model",
}


class LLMError(RuntimeError):
    pass


def ask(system: str, payload: dict, shape: type[BaseModel]) -> BaseModel:
    name = settings.llm_provider
    if not settings.llm_key:
        raise LLMError(f"{name.upper()}_API_KEY is empty in .env")
    question = [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    correction = []
    problem = ""
    for attempt in range(ATTEMPTS):
        if attempt:
            time.sleep(2**attempt)
        try:
            response = httpx.post(
                f"{settings.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_key}"},
                json={
                    "model": settings.model,
                    "messages": question + correction,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                    "max_tokens": 8000,
                },
                timeout=httpx.Timeout(180, connect=10),
            )
        except httpx.TransportError as error:
            problem = f"no connection ({type(error).__name__})"
            continue
        if response.status_code in REFUSALS:
            raise LLMError(f"{name}: {REFUSALS[response.status_code]}")
        if response.status_code == 429 or response.status_code >= 500:
            problem = f"the service is busy ({response.status_code})"
            continue
        if response.status_code != 200:
            try:
                reason = response.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                reason = response.text
            raise LLMError(f"{name} answered {response.status_code} for {settings.model}: {reason[:250]}")
        choices = response.json().get("choices")
        if not choices:
            problem = "the service sent no answer"
            continue
        answer = (choices[0]["message"].get("content") or "").strip()
        try:
            return shape.model_validate_json(answer)
        except ValidationError as error:
            problem = "the answer was cut off" if choices[0].get("finish_reason") == "length" else "the answer was not in the asked format"
            if answer:
                details = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()[:5])
                correction = [
                    {"role": "assistant", "content": answer},
                    {"role": "user", "content": f"That JSON was not valid: {details}. Send the full corrected JSON only."},
                ]
    raise LLMError(f"{name}: {problem}, tried {ATTEMPTS} times")

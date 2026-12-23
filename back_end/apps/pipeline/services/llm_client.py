import json
import logging
import threading
import time
from types import UnionType
from typing import Any, Literal, Union, TypeVar, get_args, get_origin

import httpx
from django.conf import settings
from pydantic import BaseModel, ValidationError

logger = logging.getLogger("apps.pipeline")
_llm_sema = threading.Semaphore(3)
_EXHAUSTED_MODELS: dict[str, float] = {}
_EXHAUSTED_TTL_SECONDS = 300.0

_CATEGORY_ALIASES = {
    "fragrance": "other",
    "perfume": "other",
    "parfum": "other",
    "parfyum": "other",
    "cologne": "other",
}

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    pass


class LLMNotConfigured(LLMError):
    pass


def llm_configured() -> bool:
    return bool(settings.LLM_API_KEY)


def _headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {settings.LLM_API_KEY}",
        "Content-Type": "application/json",
    }


def _candidate_models(primary: str) -> list[str]:
    models = [primary]
    for fallback in getattr(settings, "LLM_FALLBACK_MODELS", []) or []:
        if fallback and fallback not in models:
            models.append(fallback)
    now = time.monotonic()
    fresh = [m for m in models if now - _EXHAUSTED_MODELS.get(m, 0.0) > _EXHAUSTED_TTL_SECONDS]
    return fresh or models


def _is_daily_quota_error(response: httpx.Response) -> bool:
    body = response.text or ""
    return "PerDay" in body or "FreeTier" in body or "limit: 20" in body


def _post(payload: dict[str, Any]) -> dict[str, Any]:
    if not llm_configured():
        raise LLMNotConfigured("LLM_API_KEY sozlanmagan.")
    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    primary_model = payload.get("model") or settings.LLM_MODEL
    models = _candidate_models(primary_model)
    last_error: Exception | None = None

    for model_name in models:
        attempt_payload = dict(payload)
        attempt_payload["model"] = model_name
        for attempt in range(2):
            try:
                with _llm_sema:
                    with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
                        response = client.post(url, headers=_headers(), json=attempt_payload)
                if response.status_code == 404:
                    _EXHAUSTED_MODELS[model_name] = time.monotonic()
                    last_error = LLMError(f"LLM HTTP 404 ({model_name})")
                    break
                if response.status_code == 429:
                    last_error = LLMError(f"LLM HTTP 429 ({model_name})")
                    if _is_daily_quota_error(response):
                        _EXHAUSTED_MODELS[model_name] = time.monotonic()
                        logger.warning("LLM daily quota exhausted for %s; trying fallback", model_name)
                        break
                    if attempt == 0:
                        time.sleep(1.2)
                        continue
                    break
                if response.status_code in {500, 502, 503, 504}:
                    last_error = LLMError(f"LLM HTTP {response.status_code} ({model_name})")
                    if attempt == 0:
                        time.sleep(1.0)
                        continue
                    break
                response.raise_for_status()
                return response.json()
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_error = exc
                if attempt == 0:
                    time.sleep(1.0)
                    continue
                break
    raise LLMError(str(last_error) if last_error else "LLM so‘rovi muvaffaqiyatsiz.")


def _extract_content(data: dict[str, Any]) -> str:
    try:
        return data["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("LLM javobi kutilgan formatda emas.") from exc


def chat_json(
    *,
    system: str,
    user: str,
    schema: type[T],
    model: str | None = None,
    image_b64: str | None = None,
    image_mime: str = "image/jpeg",
) -> T:
    user_content: Any
    if image_b64:
        user_content = [
            {"type": "text", "text": user},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{image_mime};base64,{image_b64}"},
            },
        ]
    else:
        user_content = user

    payload = {
        "model": model or (settings.LLM_VISION_MODEL if image_b64 else settings.LLM_MODEL),
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
    }
    raw = _extract_content(_post(payload))
    parsed = _parse_and_validate(raw, schema)
    if parsed is not None:
        return parsed

    expected_keys = ", ".join(schema.model_fields.keys())
    repair_payload = {
        "model": model or settings.LLM_MODEL,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    f"Quyidagi matnni faqat shu kalitlardan iborat yaroqli JSON obyektiga tuzat: [{expected_keys}]. "
                    "Boshqa kalit qo‘shma, qiymatlarni o‘ylab topma. Faqat JSON qaytar."
                ),
            },
            {"role": "user", "content": raw[:8000]},
        ],
    }
    repaired = _extract_content(_post(repair_payload))
    parsed = _parse_and_validate(repaired, schema)
    if parsed is None:
        raise LLMError("LLM JSON Schema’ga mos javob qaytarmadi.")
    return parsed


def _parse_and_validate(raw: str, schema: type[T]) -> T | None:
    try:
        data = json.loads(_strip_fences(raw))
        try:
            return schema.model_validate(data)
        except ValidationError:
            return schema.model_validate(_coerce_to_schema(data, schema))
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError):
        logger.warning("LLM JSON validation failed for %s", schema.__name__)
        return None


def _strip_fences(raw: str) -> str:
    text = (raw or "").strip()
    if "<thought>" in text and "</thought>" in text:
        text = text.split("</thought>", 1)[-1].strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    return text


def _coerce_to_schema(data: Any, schema: type[BaseModel]) -> Any:
    if isinstance(data, list):
        for list_key in ("items", "reviews", "offers", "ingredients"):
            if list_key in schema.model_fields:
                wrapped: dict[str, Any] = {list_key: data}
                if "summary" in schema.model_fields:
                    wrapped["summary"] = ""
                if "found" in schema.model_fields:
                    wrapped["found"] = bool(data)
                data = wrapped
                break
        else:
            if len(data) == 1 and isinstance(data[0], dict):
                data = data[0]
    if not isinstance(data, dict):
        return data

    working = dict(data)
    if "name" in schema.model_fields and "name" not in working:
        for alias in ("product_name", "title"):
            if working.get(alias) is not None:
                working["name"] = working[alias]
                break
    if "variant" in schema.model_fields and working.get("variant") is None:
        parts = [str(working[k]).strip() for k in ("volume", "shade", "size") if working.get(k)]
        if parts:
            working["variant"] = " ".join(parts)
    if "is_cosmetic" in schema.model_fields and "is_cosmetic" not in working:
        cat = str(working.get("category") or "").lower()
        if cat in {"skincare", "makeup", "other", "fragrance", "perfume", "parfum"}:
            working["is_cosmetic"] = True
        elif working.get("brand") or working.get("name"):
            working["is_cosmetic"] = True
    if "confidence" in schema.model_fields and "confidence" not in working:
        if working.get("brand") and working.get("name"):
            working["confidence"] = 0.85
        elif working.get("brand") or working.get("name"):
            working["confidence"] = 0.55
        else:
            working["confidence"] = 0.2

    coerced: dict[str, Any] = {}
    for name, field in schema.model_fields.items():
        if name not in working:
            continue
        coerced[name] = _coerce_value(working[name], field.annotation, field.is_required())
    return coerced


def _coerce_value(value: Any, annotation: Any, is_required: bool = False) -> Any:
    origin = get_origin(annotation)
    args = get_args(annotation)
    if origin in {Union, UnionType}:
        if value is None:
            return None
        non_none = [item for item in args if item is not type(None)]
        if len(non_none) == 1:
            return _coerce_value(value, non_none[0], is_required)
        return value
    if origin is Literal:
        allowed = set(args)
        if value in allowed:
            return value
        alias = _CATEGORY_ALIASES.get(str(value).strip().lower())
        if alias in allowed:
            return alias
        if "unknown" in allowed:
            return "unknown"
        if "other" in allowed:
            return "other"
        return value
    if annotation is str:
        if value is None:
            return ""
        if isinstance(value, list):
            return " ".join(str(item) for item in value if item not in (None, ""))
        return str(value)
    if annotation is float and value is not None:
        try:
            num = float(value)
            return num
        except (TypeError, ValueError):
            return value
    if origin is list:
        if value is None:
            return []
        if isinstance(value, list) and args:
            item_type = args[0]
            if isinstance(item_type, type) and issubclass(item_type, BaseModel):
                return [_coerce_to_schema(item, item_type) for item in value if isinstance(item, dict)]
        return value
    return value

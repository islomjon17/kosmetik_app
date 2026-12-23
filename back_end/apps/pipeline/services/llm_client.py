import json
import logging
import re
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


def _candidate_models(primary: str, *, is_vision: bool = False) -> list[str]:
    models = [primary]
    for fallback in getattr(settings, "LLM_FALLBACK_MODELS", []) or []:
        if not fallback or fallback in models:
            continue
        if is_vision and fallback.startswith("gemma-"):
            continue
        models.append(fallback)
    now = time.monotonic()
    fresh = [m for m in models if now - _EXHAUSTED_MODELS.get(m, 0.0) > _EXHAUSTED_TTL_SECONDS]
    return fresh or models


def _is_daily_quota_error(response: httpx.Response) -> bool:
    body = response.text or ""
    return "PerDay" in body or "per day" in body.lower()


def _post(payload: dict[str, Any], *, is_vision: bool = False) -> dict[str, Any]:
    if not llm_configured():
        raise LLMNotConfigured("LLM_API_KEY sozlanmagan.")
    url = settings.LLM_BASE_URL.rstrip("/") + "/chat/completions"
    primary_model = payload.get("model") or settings.LLM_MODEL
    models = _candidate_models(primary_model, is_vision=is_vision)
    last_error: Exception | None = None

    for model_name in models:
        attempt_payload = dict(payload)
        attempt_payload["model"] = model_name
        req_timeout = min(settings.LLM_TIMEOUT_SECONDS, 20) if len(models) > 1 else settings.LLM_TIMEOUT_SECONDS
        for attempt in range(2):
            try:
                with _llm_sema:
                    with httpx.Client(timeout=req_timeout) as client:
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
                        time.sleep(2.0)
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

    max_tokens = max(int(getattr(settings, "LLM_MAX_TOKENS", 4096) or 4096), 4096)
    payload = {
        "model": model or (settings.LLM_VISION_MODEL if image_b64 else settings.LLM_MODEL),
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
    }
    raw = _extract_content(_post(payload, is_vision=bool(image_b64)))
    parsed, error_detail = _parse_and_validate_with_error(raw, schema)
    if parsed is not None:
        return parsed

    expected_keys = ", ".join(schema.model_fields.keys())
    repair_payload = {
        "model": model or settings.LLM_MODEL,
        "temperature": 0,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Avvalgi javob JSON/Pydantic tekshiruvidan o‘tmadi. "
                    f"Faqat shu xatolarni tuzatib toza JSON qaytar (kutilgan kalitlar: [{expected_keys}]). "
                    "Qiymatlarni o‘ylab topma yoki mavjud bo‘lmagan ma’lumot qo‘shma."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"ValidationError / parse xatosi:\n{error_detail or 'Unknown error'}\n\n"
                    f"Faqat shu xatolarni tuzatib toza JSON qaytar. Avvalgi javob:\n{raw[:8000]}"
                ),
            },
        ],
    }
    repaired = _extract_content(_post(repair_payload))
    parsed, _ = _parse_and_validate_with_error(repaired, schema)
    if parsed is None:
        raise LLMError("LLM JSON Schema’ga mos javob qaytarmadi.")
    return parsed


def _format_validation_error(exc: ValidationError) -> str:
    parts: list[str] = []
    for err in exc.errors(include_url=False, include_context=False):
        loc = ".".join(str(p) for p in err.get("loc", ())) or "<root>"
        msg = err.get("msg", "validation error")
        parts.append(f"{loc}: {msg}")
    return "; ".join(parts) or str(exc)


def _parse_and_validate_with_error(raw: str, schema: type[T]) -> tuple[T | None, str | None]:
    preview = (raw or "")[:300]
    try:
        cleaned = _strip_fences(raw)
        data = json.loads(cleaned)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        logger.warning(
            "LLM JSON validation failed for %s (%s) | raw[:300]=%r",
            schema.__name__,
            err_msg,
            preview,
        )
        return None, err_msg

    try:
        return schema.model_validate(data), None
    except ValidationError as direct_exc:
        try:
            coerced = _coerce_to_schema(data, schema)
            return schema.model_validate(coerced), None
        except ValidationError as coerced_exc:
            err_msg = _format_validation_error(coerced_exc)
            direct_msg = _format_validation_error(direct_exc)
            logger.warning(
                "LLM JSON validation failed for %s (ValidationError: %s; initial: %s) | raw[:300]=%r",
                schema.__name__,
                err_msg,
                direct_msg,
                preview,
            )
            return None, err_msg
        except (TypeError, ValueError) as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            logger.warning(
                "LLM JSON validation failed for %s (%s) | raw[:300]=%r",
                schema.__name__,
                err_msg,
                preview,
            )
            return None, err_msg


def _parse_and_validate(raw: str, schema: type[T]) -> T | None:
    parsed, _ = _parse_and_validate_with_error(raw, schema)
    return parsed


def _strip_fences(raw: str) -> str:
    text = (raw or "").strip()
    if "<thought>" in text:
        text = re.sub(r"<thought>.*?</thought>", "", text, flags=re.S).strip()
    text = re.sub(r"```(?:json)?", "", text, flags=re.I)
    text = text.replace("```", "").strip()

    first_obj = text.find("{")
    last_obj = text.rfind("}")
    first_arr = text.find("[")
    last_arr = text.rfind("]")

    # Preserve root JSON arrays (which coercion wraps into list fields) unless prefix brackets are prose.
    if first_arr != -1 and last_arr > first_arr and (first_obj == -1 or first_arr < first_obj):
        arr_slice = text[first_arr : last_arr + 1]
        try:
            if isinstance(json.loads(arr_slice), list):
                return arr_slice
        except json.JSONDecodeError:
            pass

    if first_obj != -1 and last_obj > first_obj:
        return text[first_obj : last_obj + 1]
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

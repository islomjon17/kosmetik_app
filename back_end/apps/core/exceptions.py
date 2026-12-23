from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    MethodNotAllowed,
    NotFound,
    Throttled,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler


class Conflict(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Bu amal joriy holatda mumkin emas."
    default_code = "conflict"


class PayloadTooLarge(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "So‘rov hajmi juda katta."
    default_code = "payload_too_large"


def _first_message(detail) -> str:
    if isinstance(detail, list) and detail:
        return _first_message(detail[0])
    if isinstance(detail, dict):
        if "non_field_errors" in detail:
            return _first_message(detail["non_field_errors"])
        for value in detail.values():
            return _first_message(value)
    return str(detail)


def api_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is None:
        return Response(
            {
                "error": {
                    "code": "internal_error",
                    "message": "Kutilmagan server xatosi yuz berdi.",
                    "details": {},
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = "internal_error"
    message = "Xatolik yuz berdi."
    details = {}

    if isinstance(exc, ValidationError):
        code = "validation_error"
        details = response.data if isinstance(response.data, dict) else {"detail": response.data}
        message = _first_message(response.data)
    elif isinstance(exc, NotFound):
        code = "not_found"
        message = "Skan yoki mahsulot topilmadi."
        details = {"detail": str(exc.detail)}
    elif isinstance(exc, MethodNotAllowed):
        code = "method_not_allowed"
        message = "Bu metod ruxsat etilmagan."
        details = {"detail": str(exc.detail)}
    elif isinstance(exc, Conflict):
        code = "conflict"
        message = str(exc.detail)
        details = {"detail": str(exc.detail)}
    elif isinstance(exc, PayloadTooLarge):
        code = "payload_too_large"
        message = str(exc.detail)
        details = {"detail": str(exc.detail)}
    elif isinstance(exc, Throttled):
        code = "rate_limited"
        message = "Juda ko‘p so‘rov yuborildi. Birozdan keyin qayta urinib ko‘ring."
        details = {"detail": str(exc.detail)}
    elif response.status_code == 413:
        code = "payload_too_large"
        message = "Fayl juda katta."
        details = response.data if isinstance(response.data, dict) else {}
    elif response.status_code == 404:
        code = "not_found"
        message = "Skan yoki mahsulot topilmadi."
        details = response.data if isinstance(response.data, dict) else {}
    elif response.status_code == 400:
        code = "validation_error"
        details = response.data if isinstance(response.data, dict) else {"detail": response.data}
        message = _first_message(response.data)
    elif response.status_code >= 500:
        code = "internal_error"
        message = "Kutilmagan server xatosi yuz berdi."
        details = {}
    else:
        details = response.data if isinstance(response.data, dict) else {"detail": response.data}
        message = _first_message(response.data)

    response.data = {"error": {"code": code, "message": message, "details": details}}
    return response

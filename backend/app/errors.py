"""Error format required by the frontend: {"detail": ..., "code": "STABLE_CODE"} (API_CONTRACT §1.2)."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("app")

_STATUS_CODES = {
    400: "BAD_REQUEST", 401: "UNAUTHORIZED", 403: "FORBIDDEN", 404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT", 413: "FILE_TOO_LARGE", 415: "INVALID_FILE_TYPE", 422: "VALIDATION_ERROR", 429: "TOO_MANY_REQUESTS",
}


class ApiError(Exception):
    def __init__(self, status: int, code: str, detail="") -> None:
        super().__init__(str(detail) or code)
        self.status, self.code, self.detail = status, code, detail or code


def field_error(field: str, msg: str, where: str = "body") -> ApiError:
    """422 in FastAPI's own shape, so the frontend can attach the message to the right field."""
    return ApiError(422, "VALIDATION_ERROR", [{"loc": [where, field], "msg": msg, "type": "value_error"}])


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail, "code": exc.code})

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors, "code": "VALIDATION_ERROR"})

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": str(exc.detail), "code": _STATUS_CODES.get(exc.status_code, "UNKNOWN_ERROR")},
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        log.exception("Unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "code": "SERVER_ERROR"})

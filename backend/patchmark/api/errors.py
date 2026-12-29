"""Errors leave the API as `{"error": {"code", "message", "details"}}`. The one exception is
a refused Host header, which Starlette answers in plain text."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.errors import UndefinedColumn, UndefinedTable, UniqueViolation
from sqlalchemy.exc import DataError, IntegrityError, OperationalError, ProgrammingError
from starlette.exceptions import HTTPException

from patchmark.core.errors import AppError, ConflictError, InvalidRequestError, NotFoundError
from patchmark.schemas.common import ErrorBody, ErrorResponse

_STATUS: dict[type[AppError], int] = {
    NotFoundError: 404,
    ConflictError: 409,
    InvalidRequestError: 422,
}


def error_response(
    status: int, code: str, message: str, details: dict[str, object] | None = None
) -> JSONResponse:
    body = ErrorResponse(error=ErrorBody(code=code, message=message, details=details or {}))
    return JSONResponse(body.model_dump(mode="json"), status_code=status)


def _app_error(_: Request, error: AppError) -> JSONResponse:
    return error_response(_STATUS[type(error)], error.code, error.message, error.details)


def _validation(_: Request, error: RequestValidationError) -> JSONResponse:
    # The rejected input is left out: it can be large, or private.
    problems = [
        {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
        for item in error.errors()
    ]
    return error_response(
        422, "validation_error", "the request is not valid", {"problems": problems}
    )


def _http(_: Request, error: HTTPException) -> JSONResponse:
    code = HTTPStatus(error.status_code).name.lower()
    response = error_response(error.status_code, code, str(error.detail))
    response.headers.update(error.headers or {})
    return response


def _unavailable(_: Request, error: OperationalError) -> JSONResponse:
    return error_response(503, "database_unavailable", "the database is not available")


def _programming(_: Request, error: ProgrammingError) -> JSONResponse:
    if not isinstance(error.orig, UndefinedTable | UndefinedColumn):
        raise error
    return error_response(503, "database_outdated", "the database needs `make migrate`")


def _data(_: Request, error: DataError) -> JSONResponse:
    return error_response(
        422, "invalid_request", "a value is out of range or has characters that cannot be stored"
    )


def _integrity(_: Request, error: IntegrityError) -> JSONResponse:
    # Services check for duplicates first; this is two requests racing each other.
    if not isinstance(error.orig, UniqueViolation):
        raise error
    return error_response(409, ConflictError.code, "this already exists")


def register_error_handlers(app: FastAPI) -> None:
    for error in _STATUS:
        app.exception_handler(error)(_app_error)
    app.exception_handler(RequestValidationError)(_validation)
    app.exception_handler(HTTPException)(_http)
    app.exception_handler(OperationalError)(_unavailable)
    app.exception_handler(ProgrammingError)(_programming)
    app.exception_handler(DataError)(_data)
    app.exception_handler(IntegrityError)(_integrity)

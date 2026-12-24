"""Errors that services raise and the API/CLI translate for the user."""


class AppError(Exception):
    code = "error"

    def __init__(self, message: str, *, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(AppError):
    code = "not_found"


class ConflictError(AppError):
    code = "conflict"


class InvalidRequestError(AppError):
    code = "invalid_request"

"""Serves the built dashboard from the same address as the API."""

from pathlib import PurePath

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# The dashboard shows model output, which is untrusted: only our own scripts may run.
# The component library adds its styles at run time.
_POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Dashboard(StaticFiles):
    """An address without a file extension is a page of the app, which `index.html` opens."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        parts = PurePath(path)
        if parts.parts[:1] == ("api",):
            raise HTTPException(404)
        response = await super().get_response(path if parts.suffix else "index.html", scope)
        response.headers["Content-Security-Policy"] = _POLICY
        # The names of built assets change with their content; index.html stays the same.
        hashed = parts.parts[:1] == ("assets",)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache"
        )
        return response

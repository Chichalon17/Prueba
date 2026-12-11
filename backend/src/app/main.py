from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .errors import AppError
from .routes import router


def create_app(db=None, secret: str | None = None) -> FastAPI:
    """db/secret: se pasan en pruebas o servidor local; en Cloudflare salen del entorno del Worker."""
    app = FastAPI(title="Inventario HEMCO", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.db = db
    app.state.secret = secret
    # La app (PWA en Pages, APK con Capacitor) llama desde otro origen
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError):
        return JSONResponse({"detail": exc.message}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        first = exc.errors()[0] if exc.errors() else {}
        campo = ".".join(str(x) for x in first.get("loc", [])[1:])
        return JSONResponse({"detail": f"Dato inválido en '{campo}'", "errors": exc.errors()}, status_code=422)

    app.include_router(router)
    return app

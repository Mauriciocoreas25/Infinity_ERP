from contextlib import asynccontextmanager
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine, ensure_schema_upgrades
from app.models import models  # noqa: F401
from app.routers import auth, clientes_cxc, compras, cotizaciones, fel, inventario, pagos_wompi, pos, productos, reportes, web
from app.services.seed_service import run_seed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("carmenza.api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_upgrades()
    db = SessionLocal()
    try:
        run_seed(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.2.0",
    description="API REST segura para Ferretería La Carmenza: POS, Inventario Dual, Compras/CxP, CxC y E-Commerce.",
    lifespan=lifespan,
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
)

# A-03: CORS restrictivo con lista explícita de orígenes (sin '*' ni allow_credentials=True)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "X-Requested-With"],
)


# M-06: Middleware de cabeceras de seguridad HTTP
@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if request.url.path.startswith("/api/v1/auth") or request.url.path.startswith("/api/v1/reportes"):
        response.headers["Cache-Control"] = "no-store"
    elif (
        request.method == "GET"
        and response.status_code == 200
        and request.url.path.startswith(
            ("/api/v1/web/catalogo", "/api/v1/web/productos/", "/api/v1/categorias", "/api/v1/marcas", "/api/v1/unidades-medida")
        )
    ):
        # Cache CDN corto en Vercel Edge para proteger la cuota gratuita de Supabase en picos de tienda web
        response.headers["Cache-Control"] = "public, max-age=15, s-maxage=30, stale-while-revalidate=60"
    return response


# Manejo global de errores: nunca exponer stack traces ni errores crudos de BD al cliente
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    correlation_id = str(uuid.uuid4())[:12]
    logger.exception("Unhandled error correlation_id=%s path=%s", correlation_id, request.url.path, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "Error interno del servidor.", "correlation_id": correlation_id},
    )


app.include_router(auth.router)
app.include_router(productos.router)
app.include_router(pos.router)
app.include_router(cotizaciones.router)
app.include_router(compras.router)
app.include_router(inventario.router)
app.include_router(clientes_cxc.router)
app.include_router(reportes.router)
app.include_router(pagos_wompi.router)
app.include_router(fel.router)
app.include_router(web.router)


@app.get("/health", tags=["Sistema"])
def health_check():
    return {"status": "ok"}

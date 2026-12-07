from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import Base, SessionLocal, engine
from app.models.models import Rol
from app.routers import auth, clientes_cxc, compras, cotizaciones, inventario, pos, productos, reportes, web
from app.services.seed_service import run_seed

_db_initialized = False


def ensure_db_initialized() -> None:
    """Inicializa tablas y datos base una sola vez por instancia (compatible con Vercel Serverless y local)."""
    global _db_initialized
    if _db_initialized:
        return
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Rol).count() == 0:
            run_seed(db)
    finally:
        db.close()
    _db_initialized = True


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_db_initialized()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="API REST para Punto de Venta y Tienda en Línea de Ferretería La Carmenza.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _serverless_init_middleware(request: Request, call_next):
    ensure_db_initialized()
    return await call_next(request)


app.include_router(auth.router)
app.include_router(auth.usuarios_router)
app.include_router(productos.router)
app.include_router(inventario.router)
app.include_router(pos.router)
app.include_router(cotizaciones.router)
app.include_router(compras.router)
app.include_router(clientes_cxc.router)
app.include_router(reportes.router)
app.include_router(web.router)


@app.get("/", tags=["Sistema"])
def root():
    return {"service": settings.APP_NAME, "status": "ok", "docs": "/docs"}


@app.get("/health", tags=["Sistema"])
def health_check():
    return {"status": "ok", "service": settings.APP_NAME, "env": settings.APP_ENV}

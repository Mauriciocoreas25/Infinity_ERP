from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
import re
from threading import Lock
import time
import uuid

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.models import Cliente, Usuario

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
oauth2_cliente_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/web/auth/login")

# Hash dummy precomputado para mitigar enumeración de usuarios por diferencia de tiempo (timing)
_DUMMY_BCRYPT_HASH = bcrypt.hashpw(b"dummy-timing-guard-carmenza-2026", bcrypt.gensalt(rounds=12)).decode("utf-8")


def hash_password(password: str) -> str:
    raw = password.encode("utf-8")[:72]
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8")[:72], hashed_password.encode("utf-8"))
    except ValueError:
        return False


def verify_password_constant_time(plain_password: str, hashed_password: str | None) -> bool:
    """Ejecuta siempre bcrypt.checkpw para evitar filtración por tiempo cuando el usuario no existe."""
    target = hashed_password or _DUMMY_BCRYPT_HASH
    ok = verify_password(plain_password, target)
    return bool(hashed_password) and ok


def validate_password_strength(password: str) -> None:
    if len(password) < 10 or len(password) > 72:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña debe tener entre 10 y 72 caracteres.",
        )
    if not (re.search(r"[A-Z]", password) and re.search(r"[a-z]", password) and re.search(r"[0-9\W_]", password)):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La contraseña debe incluir mayúsculas, minúsculas y al menos un número o símbolo.",
        )


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.JWT_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now, "jti": str(uuid.uuid4())})
    return jwt.encode(to_encode, settings.JWT_SECRET_KEY, algorithm="HS256")


def get_client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return request.client.host[:64]
    return "unknown"


class SlidingWindowRateLimiter:
    """Rate limiter en memoria por ventana deslizante (protección contra fuerza bruta y abuso de endpoints)."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Demasiadas solicitudes. Intenta de nuevo en unos momentos.",
                )
            q.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def enforce_rate_limit(request: Request, bucket: str, max_requests: int, window_seconds: int) -> None:
    ip = get_client_ip(request)
    rate_limiter.check(f"{bucket}:{ip}", max_requests=max_requests, window_seconds=window_seconds)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Usuario:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido o expirado.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
        # Aislamiento estricto: un token de cliente web jamás puede operar endpoints ERP/POS
        if payload.get("scope") != "erp":
            raise credentials_exception
        user_id_raw = payload.get("sub")
        token_version = payload.get("tv")
        if user_id_raw is None:
            raise credentials_exception
        user_id = int(user_id_raw)
    except (JWTError, ValueError, TypeError):
        raise credentials_exception

    user = db.query(Usuario).filter(Usuario.id_usuario == user_id, Usuario.estado == True).first()
    if not user:
        raise credentials_exception
    if token_version is None or int(token_version) != int(user.token_version):
        raise credentials_exception
    return user


def get_current_cliente(token: str = Depends(oauth2_cliente_scheme), db: Session = Depends(get_db)) -> Cliente:
    """Dependencia exclusiva para clientes autenticados del E-Commerce (scope='cliente')."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Debes iniciar sesión en tu cuenta de cliente para continuar.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=["HS256"])
        if payload.get("scope") != "cliente":
            raise credentials_exception
        cliente_id_raw = payload.get("sub")
        token_version = payload.get("tv")
        if cliente_id_raw is None:
            raise credentials_exception
        cliente_id = int(cliente_id_raw)
    except (JWTError, ValueError, TypeError):
        raise credentials_exception

    cliente = (
        db.query(Cliente)
        .filter(Cliente.id_cliente == cliente_id, Cliente.estado == True, Cliente.clave_hash.isnot(None))
        .first()
    )
    if not cliente:
        raise credentials_exception
    if token_version is None or int(token_version) != int(cliente.token_version):
        raise credentials_exception
    return cliente


def is_admin(user: Usuario) -> bool:
    return bool(user.rol and user.rol.nombre == "Admin")


def require_admin(current_user: Usuario = Depends(get_current_user)) -> Usuario:
    if not is_admin(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acceso denegado: esta operación requiere rol de Administrador.",
        )
    return current_user


def require_roles(*allowed_roles: str):
    def _dep(current_user: Usuario = Depends(get_current_user)) -> Usuario:
        role_name = current_user.rol.nombre if current_user.rol else ""
        if role_name not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acceso denegado: no cuenta con permisos suficientes para esta operación.",
            )
        return current_user

    return _dep

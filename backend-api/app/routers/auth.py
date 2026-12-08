from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    enforce_rate_limit,
    get_client_ip,
    get_current_user,
    hash_password,
    require_admin,
    validate_password_strength,
    verify_password_constant_time,
)
from app.models.models import Rol, Usuario
from app.schemas.schemas import LoginRequest, LoginResponse, UsuarioOut
from app.services.audit_service import registrar_auditoria

router = APIRouter(prefix="/api/v1", tags=["Autenticación y Usuarios"])


class UsuarioCreateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre_completo: str = Field(..., min_length=3, max_length=120)
    usuario_nombre: str = Field(..., min_length=3, max_length=50)
    correo: str | None = Field(default=None, max_length=150)
    clave: str = Field(..., min_length=10, max_length=72)
    id_rol: int = Field(..., ge=1)


class UsuarioUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nombre_completo: str | None = Field(default=None, min_length=3, max_length=120)
    correo: str | None = Field(default=None, max_length=150)
    id_rol: int | None = Field(default=None, ge=1)
    estado: bool | None = None
    nueva_clave: str | None = Field(default=None, min_length=10, max_length=72)


@router.post("/auth/login", response_model=LoginResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    enforce_rate_limit(request, bucket="auth_login", max_requests=12, window_seconds=60)

    user = (
        db.query(Usuario)
        .filter(Usuario.usuario_nombre == payload.usuario_nombre.strip())
        .first()
    )
    clave_ok = verify_password_constant_time(payload.clave, user.clave_hash if user else None)
    if not user or not user.estado or not clave_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
        )

    user.ultimo_acceso = datetime.now(timezone.utc).replace(tzinfo=None)
    db.commit()

    rol_nombre = user.rol.nombre if user.rol else "Cajero"
    token = create_access_token(
        {"sub": str(user.id_usuario), "rol": rol_nombre, "tv": int(user.token_version), "scope": "erp"}
    )
    return LoginResponse(
        access_token=token,
        usuario=UsuarioOut(
            id_usuario=user.id_usuario,
            nombre_completo=user.nombre_completo,
            usuario_nombre=user.usuario_nombre,
            rol=rol_nombre,
        ),
    )


@router.post("/auth/logout")
def logout(
    request: Request,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    current_user.token_version = int(current_user.token_version) + 1
    registrar_auditoria(
        db, current_user, "LOGOUT", "Usuario", current_user.id_usuario, ip_origen=get_client_ip(request)
    )
    db.commit()
    return {"message": "Sesión cerrada y token revocado."}


@router.get("/auth/me", response_model=UsuarioOut)
def me(current_user: Usuario = Depends(get_current_user)):
    return UsuarioOut(
        id_usuario=current_user.id_usuario,
        nombre_completo=current_user.nombre_completo,
        usuario_nombre=current_user.usuario_nombre,
        rol=current_user.rol.nombre if current_user.rol else "Cajero",
    )


@router.post("/auth/autorizar-admin")
def autorizar_admin(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Valida credenciales de un Administrador para autorizaciones en caja."""
    enforce_rate_limit(request, bucket="auth_admin_override", max_requests=6, window_seconds=60)

    user = (
        db.query(Usuario)
        .filter(Usuario.usuario_nombre == payload.usuario_nombre.strip())
        .first()
    )
    clave_ok = verify_password_constant_time(payload.clave, user.clave_hash if user else None)
    if not user or not user.estado or not clave_ok:
        raise HTTPException(status_code=401, detail="Credenciales de administrador inválidas.")
    if not user.rol or user.rol.nombre != "Admin":
        raise HTTPException(status_code=403, detail="El usuario no posee rol de Administrador.")
    registrar_auditoria(
        db, user, "AUTORIZACION_SUPERVISOR", "Usuario", user.id_usuario, ip_origen=get_client_ip(request)
    )
    db.commit()
    return {"autorizado": True, "id_admin": user.id_usuario, "nombre": user.nombre_completo}


# === GESTIÓN DE USUARIOS Y ROLES (SOLO ADMIN) ===
@router.get("/roles")
def listar_roles(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    rows = db.query(Rol).filter(Rol.estado == True).order_by(Rol.id_rol).all()
    return [{"id_rol": r.id_rol, "nombre": r.nombre, "descripcion": r.descripcion} for r in rows]


@router.get("/usuarios")
def listar_usuarios(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    rows = db.query(Usuario).order_by(Usuario.id_usuario).all()
    return [
        {
            "id_usuario": u.id_usuario,
            "nombre_completo": u.nombre_completo,
            "usuario_nombre": u.usuario_nombre,
            "correo": u.correo,
            "id_rol": u.id_rol,
            "rol": u.rol.nombre if u.rol else "Cajero",
            "estado": u.estado,
            "ultimo_acceso": u.ultimo_acceso,
        }
        for u in rows
    ]


@router.post("/usuarios", status_code=201)
def crear_usuario(
    payload: UsuarioCreateIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    validate_password_strength(payload.clave)
    uname = payload.usuario_nombre.strip().lower()
    if db.query(Usuario).filter(Usuario.usuario_nombre == uname).first():
        raise HTTPException(status_code=409, detail=f"El usuario '{uname}' ya existe.")
    rol = db.query(Rol).filter(Rol.id_rol == payload.id_rol, Rol.estado == True).first()
    if not rol:
        raise HTTPException(status_code=404, detail="Rol no encontrado.")

    u = Usuario(
        nombre_completo=payload.nombre_completo.strip(),
        usuario_nombre=uname,
        correo=payload.correo.strip() if payload.correo else None,
        clave_hash=hash_password(payload.clave),
        id_rol=rol.id_rol,
        estado=True,
        token_version=1,
    )
    db.add(u)
    db.flush()
    registrar_auditoria(
        db,
        admin,
        "CREAR_USUARIO",
        "Usuario",
        u.id_usuario,
        {"usuario_nombre": u.usuario_nombre, "rol": rol.nombre},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    db.refresh(u)
    return {
        "id_usuario": u.id_usuario,
        "nombre_completo": u.nombre_completo,
        "usuario_nombre": u.usuario_nombre,
        "rol": rol.nombre,
        "estado": u.estado,
    }


@router.put("/usuarios/{id_usuario}")
def actualizar_usuario(
    id_usuario: int,
    payload: UsuarioUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    u = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if u.id_usuario == admin.id_usuario and payload.estado is False:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propia cuenta activa.")

    revocar_tokens = False
    if payload.nombre_completo is not None:
        u.nombre_completo = payload.nombre_completo.strip()
    if payload.correo is not None:
        u.correo = payload.correo.strip() or None
    if payload.id_rol is not None:
        rol = db.query(Rol).filter(Rol.id_rol == payload.id_rol, Rol.estado == True).first()
        if not rol:
            raise HTTPException(status_code=404, detail="Rol inválido.")
        if u.id_rol != rol.id_rol:
            u.id_rol = rol.id_rol
            revocar_tokens = True
    if payload.estado is not None and u.estado != payload.estado:
        u.estado = payload.estado
        revocar_tokens = True
    if payload.nueva_clave:
        validate_password_strength(payload.nueva_clave)
        u.clave_hash = hash_password(payload.nueva_clave)
        revocar_tokens = True

    if revocar_tokens:
        u.token_version = int(u.token_version) + 1

    registrar_auditoria(
        db,
        admin,
        "ACTUALIZAR_USUARIO",
        "Usuario",
        u.id_usuario,
        {"id_rol": u.id_rol, "estado": u.estado, "clave_actualizada": bool(payload.nueva_clave)},
        ip_origen=get_client_ip(request),
    )
    db.commit()
    return {"id_usuario": u.id_usuario, "estado": u.estado, "message": "Usuario actualizado."}

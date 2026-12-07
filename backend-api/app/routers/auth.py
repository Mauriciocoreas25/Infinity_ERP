from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token, get_current_user, hash_password, require_admin, verify_password
from app.models.models import Rol, Usuario
from app.schemas.schemas import LoginRequest, LoginResponse, UsuarioOut

router = APIRouter(prefix="/api/v1/auth", tags=["Autenticación"])
usuarios_router = APIRouter(prefix="/api/v1", tags=["Usuarios y Roles"])


class UsuarioCreateIn(BaseModel):
    nombre_completo: str = Field(..., min_length=2, max_length=120)
    usuario_nombre: str = Field(..., min_length=3, max_length=50)
    correo: str | None = None
    clave: str = Field(..., min_length=4, max_length=100)
    id_rol: int = 2


class UsuarioUpdateIn(BaseModel):
    nombre_completo: str = Field(..., min_length=2, max_length=120)
    correo: str | None = None
    id_rol: int
    estado: bool = True
    nueva_clave: str | None = None


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(Usuario)
        .filter(Usuario.usuario_nombre == payload.usuario_nombre, Usuario.estado == True)
        .first()
    )
    if not user or not verify_password(payload.clave, user.clave_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos.",
        )

    user.ultimo_acceso = datetime.now()
    db.commit()

    role_name = user.rol.nombre if user.rol else "Cajero"
    token = create_access_token(user.id_usuario, user.usuario_nombre, role_name)
    return LoginResponse(
        access_token=token,
        usuario=UsuarioOut(
            id_usuario=user.id_usuario,
            nombre_completo=user.nombre_completo,
            usuario_nombre=user.usuario_nombre,
            rol=role_name,
        ),
    )


@router.post("/autorizar-admin")
def autorizar_admin(payload: LoginRequest, db: Session = Depends(get_db)):
    user = (
        db.query(Usuario)
        .filter(Usuario.usuario_nombre == payload.usuario_nombre, Usuario.estado == True)
        .first()
    )
    if not user or not verify_password(payload.clave, user.clave_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciales inválidas.")
    if not user.rol or user.rol.nombre != "Admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="El usuario no tiene rol de Administrador.")
    return {
        "autorizado": True,
        "id_usuario_admin": user.id_usuario,
        "nombre_admin": user.nombre_completo,
    }


@router.get("/me", response_model=UsuarioOut)
def me(current_user: Usuario = Depends(get_current_user)):
    return UsuarioOut(
        id_usuario=current_user.id_usuario,
        nombre_completo=current_user.nombre_completo,
        usuario_nombre=current_user.usuario_nombre,
        rol=current_user.rol.nombre if current_user.rol else "Cajero",
    )


@usuarios_router.get("/roles")
def listar_roles(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    rows = db.query(Rol).filter(Rol.estado == True).order_by(Rol.id_rol).all()
    return [{"id_rol": r.id_rol, "nombre": r.nombre, "descripcion": r.descripcion} for r in rows]


@usuarios_router.get("/usuarios")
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


@usuarios_router.post("/usuarios", status_code=201)
def crear_usuario(payload: UsuarioCreateIn, db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    uname = payload.usuario_nombre.strip().lower()
    if db.query(Usuario).filter(Usuario.usuario_nombre == uname).first():
        raise HTTPException(status_code=400, detail=f"El nombre de usuario '{uname}' ya existe.")
    if not db.query(Rol).filter(Rol.id_rol == payload.id_rol).first():
        raise HTTPException(status_code=404, detail="Rol no encontrado.")

    nuevo = Usuario(
        nombre_completo=payload.nombre_completo.strip(),
        usuario_nombre=uname,
        correo=(payload.correo or "").strip() or None,
        clave_hash=hash_password(payload.clave),
        id_rol=payload.id_rol,
        estado=True,
    )
    db.add(nuevo)
    db.commit()
    db.refresh(nuevo)
    return {"id_usuario": nuevo.id_usuario, "usuario_nombre": nuevo.usuario_nombre}


@usuarios_router.put("/usuarios/{id_usuario}")
def actualizar_usuario(
    id_usuario: int,
    payload: UsuarioUpdateIn,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    u = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no encontrado.")
    if u.id_usuario == admin.id_usuario and not payload.estado:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propio usuario administrador.")

    u.nombre_completo = payload.nombre_completo.strip()
    u.correo = (payload.correo or "").strip() or None
    u.id_rol = payload.id_rol
    u.estado = payload.estado
    if payload.nueva_clave and len(payload.nueva_clave.strip()) >= 4:
        u.clave_hash = hash_password(payload.nueva_clave.strip())

    db.commit()
    return {"id_usuario": u.id_usuario, "estado": u.estado}

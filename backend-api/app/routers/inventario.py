from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.financial import round2, round3, round4
from app.core.security import get_current_user, require_admin
from app.models.models import DetalleConteo, KardexInventario, Merma, Producto, SesionConteo, Usuario

router = APIRouter(prefix="/api/v1", tags=["Conteos Físicos y Mermas (RF-03)"])


class IniciarConteoIn(BaseModel):
    descripcion: str = Field(..., min_length=3, max_length=200)
    id_categoria_filtro: int | None = None


class EscanearConteoIn(BaseModel):
    codigo: str = Field(..., min_length=1)
    cantidad: Decimal = Field(..., ge=0)
    modo_acumular: bool = False
    observacion: str | None = None


class RegistrarMermaIn(BaseModel):
    id_producto: int
    cantidad: Decimal = Field(..., gt=0)
    tipo: Literal["Averia", "Vencimiento", "ConsumoInterno", "RoboExtravio"] = "Averia"
    motivo: str = Field(..., min_length=3, max_length=300)


def _recalcular_totales_sesion(db: Session, sesion: SesionConteo) -> None:
    detalles = db.query(DetalleConteo).filter(DetalleConteo.id_sesion_conteo == sesion.id_sesion_conteo).all()
    sesion.total_items_auditados = len(detalles)
    sesion.diferencia_neta_unidades = round3(sum((Decimal(d.diferencia_unidades) for d in detalles), Decimal("0.000")))
    sesion.total_faltante_dinero = round4(
        sum((abs(Decimal(d.diferencia_monetaria)) for d in detalles if Decimal(d.diferencia_monetaria) < 0), Decimal("0.0000"))
    )
    sesion.total_sobrante_dinero = round4(
        sum((Decimal(d.diferencia_monetaria) for d in detalles if Decimal(d.diferencia_monetaria) > 0), Decimal("0.0000"))
    )


@router.get("/conteos")
def listar_conteos(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    rows = db.query(SesionConteo).order_by(SesionConteo.fecha_inicio.desc()).limit(50).all()
    return [
        {
            "id_sesion_conteo": s.id_sesion_conteo,
            "codigo_conteo": s.codigo_conteo,
            "descripcion": s.descripcion,
            "categoria": s.categoria.nombre if s.categoria else "Catálogo Completo",
            "estado": s.estado,
            "total_items_auditados": s.total_items_auditados,
            "diferencia_neta_unidades": s.diferencia_neta_unidades,
            "total_faltante_dinero": s.total_faltante_dinero,
            "total_sobrante_dinero": s.total_sobrante_dinero,
            "fecha_inicio": s.fecha_inicio,
        }
        for s in rows
    ]


@router.post("/conteos/iniciar", status_code=201)
def iniciar_conteo(
    payload: IniciarConteoIn,
    db: Session = Depends(get_db),
    user: Usuario = Depends(get_current_user),
):
    hoy_str = datetime.now().strftime("%Y%m%d")
    correlativo = (db.query(func.count(SesionConteo.id_sesion_conteo)).scalar() or 0) + 1
    codigo = f"CNT-{hoy_str}-{correlativo:03d}"

    sesion = SesionConteo(
        codigo_conteo=codigo,
        descripcion=payload.descripcion.strip(),
        id_usuario_responsable=user.id_usuario,
        id_categoria_filtro=payload.id_categoria_filtro,
        estado="Abierta",
    )
    db.add(sesion)
    db.commit()
    db.refresh(sesion)
    return {"id_sesion_conteo": sesion.id_sesion_conteo, "codigo_conteo": sesion.codigo_conteo, "estado": sesion.estado}


@router.get("/conteos/{id_sesion}")
def detalle_sesion_conteo(id_sesion: int, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    sesion = db.query(SesionConteo).filter(SesionConteo.id_sesion_conteo == id_sesion).first()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión de conteo no encontrada.")
    return {
        "id_sesion_conteo": sesion.id_sesion_conteo,
        "codigo_conteo": sesion.codigo_conteo,
        "descripcion": sesion.descripcion,
        "estado": sesion.estado,
        "total_items_auditados": sesion.total_items_auditados,
        "diferencia_neta_unidades": sesion.diferencia_neta_unidades,
        "total_faltante_dinero": sesion.total_faltante_dinero,
        "total_sobrante_dinero": sesion.total_sobrante_dinero,
        "detalles": [
            {
                "id_detalle_conteo": d.id_detalle_conteo,
                "sku": d.producto.sku_interno if d.producto else "",
                "producto": d.producto.nombre if d.producto else "",
                "stock_sistema": d.stock_sistema,
                "cantidad_fisica": d.cantidad_fisica,
                "diferencia_unidades": d.diferencia_unidades,
                "diferencia_monetaria": d.diferencia_monetaria,
                "estado_item": d.estado_item,
            }
            for d in sesion.detalles
        ],
    }


@router.post("/conteos/{id_sesion}/escanear")
def escanear_conteo(
    id_sesion: int,
    payload: EscanearConteoIn,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    sesion = db.query(SesionConteo).filter(SesionConteo.id_sesion_conteo == id_sesion).first()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión de conteo no encontrada.")
    if sesion.estado != "Abierta":
        raise HTTPException(status_code=400, detail="Solo se puede escanear en sesiones en estado Abierta.")

    code = payload.codigo.strip()
    prod = (
        db.query(Producto)
        .filter(Producto.estado == True, or_(Producto.codigo_barras == code, Producto.sku_interno == code))
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail=f"Producto '{code}' no encontrado.")

    det = (
        db.query(DetalleConteo)
        .filter(DetalleConteo.id_sesion_conteo == sesion.id_sesion_conteo, DetalleConteo.id_producto == prod.id_producto)
        .first()
    )

    stock_sis = round3(prod.stock_actual)
    costo = round4(prod.precio_compra)

    if det:
        cant_fis = round3(Decimal(det.cantidad_fisica) + Decimal(payload.cantidad)) if payload.modo_acumular else round3(payload.cantidad)
        det.stock_sistema = stock_sis
        det.cantidad_fisica = cant_fis
        det.costo_unitario = costo
        det.observacion = payload.observacion
    else:
        cant_fis = round3(payload.cantidad)
        det = DetalleConteo(
            id_sesion_conteo=sesion.id_sesion_conteo,
            id_producto=prod.id_producto,
            stock_sistema=stock_sis,
            cantidad_fisica=cant_fis,
            diferencia_unidades=Decimal("0.000"),
            costo_unitario=costo,
            diferencia_monetaria=Decimal("0.0000"),
            estado_item="Cuadrado",
            observacion=payload.observacion,
        )
        db.add(det)

    dif_u = round3(cant_fis - stock_sis)
    dif_m = round4(dif_u * costo)
    det.diferencia_unidades = dif_u
    det.diferencia_monetaria = dif_m
    det.estado_item = "Cuadrado" if dif_u == 0 else ("Faltante" if dif_u < 0 else "Sobrante")

    db.flush()
    _recalcular_totales_sesion(db, sesion)
    db.commit()
    return {
        "producto": prod.nombre,
        "stock_sistema": det.stock_sistema,
        "cantidad_fisica": det.cantidad_fisica,
        "diferencia_unidades": det.diferencia_unidades,
        "diferencia_monetaria": det.diferencia_monetaria,
        "estado_item": det.estado_item,
    }


@router.post("/conteos/{id_sesion}/aplicar-ajuste")
def aplicar_ajuste_conteo(
    id_sesion: int,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    sesion = db.query(SesionConteo).filter(SesionConteo.id_sesion_conteo == id_sesion).first()
    if not sesion:
        raise HTTPException(status_code=404, detail="Sesión de conteo no encontrada.")
    if sesion.estado == "Aplicada":
        raise HTTPException(status_code=400, detail="Este conteo ya fue aplicado al inventario.")

    ajustados = 0
    for d in sesion.detalles:
        if Decimal(d.diferencia_unidades) == 0:
            continue
        prod = d.producto
        saldo_ant = Decimal(prod.stock_actual)
        saldo_nuevo = round3(d.cantidad_fisica)
        mov = round3(saldo_nuevo - saldo_ant)
        prod.stock_actual = saldo_nuevo
        db.add(
            KardexInventario(
                id_producto=prod.id_producto,
                id_usuario=admin.id_usuario,
                tipo_movimiento="AJUSTE_CONTEO",
                referencia_documento=sesion.codigo_conteo,
                cantidad_movimiento=mov,
                costo_unitario=round4(prod.precio_compra),
                saldo_anterior=saldo_ant,
                saldo_resultante=saldo_nuevo,
                observacion=f"Ajuste perpetuo aprobado desde conteo {sesion.codigo_conteo}",
            )
        )
        ajustados += 1

    sesion.estado = "Aplicada"
    sesion.id_usuario_admin_aprueba = admin.id_usuario
    sesion.fecha_aplicacion = datetime.now()
    sesion.fecha_cierre = sesion.fecha_cierre or datetime.now()
    db.commit()
    return {"codigo_conteo": sesion.codigo_conteo, "productos_ajustados": ajustados, "estado": sesion.estado}


@router.get("/mermas")
def listar_mermas(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    rows = db.query(Merma).order_by(Merma.fecha_hora.desc()).limit(100).all()
    return [
        {
            "id_merma": m.id_merma,
            "sku": m.producto.sku_interno if m.producto else "",
            "producto": m.producto.nombre if m.producto else "",
            "cantidad": m.cantidad,
            "costo_unitario": m.costo_unitario,
            "costo_total": m.costo_total,
            "tipo": m.tipo,
            "motivo": m.motivo,
            "fecha_hora": m.fecha_hora,
        }
        for m in rows
    ]


@router.post("/mermas", status_code=201)
def registrar_merma(
    payload: RegistrarMermaIn,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin),
):
    prod = db.query(Producto).filter(Producto.id_producto == payload.id_producto, Producto.estado == True).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Producto no encontrado.")

    cant = round3(payload.cantidad)
    if Decimal(prod.stock_actual) < cant:
        raise HTTPException(status_code=409, detail="La merma supera el stock actual del producto.")

    saldo_ant = Decimal(prod.stock_actual)
    saldo_nuevo = round3(saldo_ant - cant)
    costo_u = round4(prod.precio_compra)
    costo_tot = round2(cant * costo_u)

    prod.stock_actual = saldo_nuevo
    merma = Merma(
        id_producto=prod.id_producto,
        id_usuario_autoriza=admin.id_usuario,
        id_usuario_registra=admin.id_usuario,
        cantidad=cant,
        costo_unitario=costo_u,
        costo_total=costo_tot,
        tipo=payload.tipo,
        motivo=payload.motivo.strip(),
    )
    db.add(merma)
    db.flush()

    db.add(
        KardexInventario(
            id_producto=prod.id_producto,
            id_usuario=admin.id_usuario,
            tipo_movimiento="MERMA",
            referencia_documento=f"MRM-{merma.id_merma:04d}",
            cantidad_movimiento=-cant,
            costo_unitario=costo_u,
            saldo_anterior=saldo_ant,
            saldo_resultante=saldo_nuevo,
            observacion=f"{payload.tipo}: {payload.motivo}",
        )
    )
    db.commit()
    return {"id_merma": merma.id_merma, "costo_total": merma.costo_total, "stock_restante": saldo_nuevo}

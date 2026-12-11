"""
Prueba integral End-to-End y de Seguridad (AppSec) de la API REST de Ferretería La Carmenza.
Valida toda la operación ERP/POS/Web + controles de seguridad OWASP (HMAC Wompi, JWT revocable,
RBAC estricto, anti-IDOR, anti-formula injection Excel, magic bytes, rate limiting y bitácora).
"""
import hashlib
import hmac
import io
import json
import os
import sys
import uuid

from openpyxl import load_workbook

# Usar base SQLite temporal limpia para la prueba
TEST_DB = os.path.abspath("test_e2e_carmenza.db")
if os.path.exists(TEST_DB):
    os.remove(TEST_DB)

TEST_WOMPI_SECRET = "test-wompi-hmac-secret-carmenza-2026"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["WOMPI_WEBHOOK_SECRET"] = TEST_WOMPI_SECRET
sys.path.insert(0, os.path.abspath("backend-api"))

from fastapi.testclient import TestClient  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.security import rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models.models import BitacoraAuditoria  # noqa: E402


def _sign_wompi(body_bytes: bytes) -> str:
    return hmac.new(TEST_WOMPI_SECRET.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


def run_e2e():
    rate_limiter.reset()
    with TestClient(app) as client:
        # 1. Health Check y cabeceras de seguridad (B-02, M-06)
        r = client.get("/health")
        assert r.status_code == 200 and r.json() == {"status": "ok"}, r.text
        assert r.headers.get("x-content-type-options") == "nosniff"
        assert r.headers.get("x-frame-options") == "DENY"
        print("[OK] 1. Health check mínimo y cabeceras de seguridad HTTP")

        # 2. Login Admin & Cajero (JWT + BCrypt)
        r_admin = client.post("/api/v1/auth/login", json={"usuario_nombre": "admin", "clave": "Admin2026*"})
        assert r_admin.status_code == 200, r_admin.text
        admin_headers = {"Authorization": f"Bearer {r_admin.json()['access_token']}"}

        r_cajero = client.post("/api/v1/auth/login", json={"usuario_nombre": "cajero", "clave": "Cajero2026*"})
        assert r_cajero.status_code == 200, r_cajero.text
        cajero_headers = {"Authorization": f"Bearer {r_cajero.json()['access_token']}"}
        print("[OK] 2. Login JWT Admin y Cajero")

        # 3. Verificar las 13 categorías y 8 unidades ferreteras del seed
        cats = client.get("/api/v1/categorias").json()
        unds = client.get("/api/v1/unidades-medida").json()
        assert len(cats) == 13, f"Esperadas 13 categorías, hay {len(cats)}"
        assert len(unds) == 8, f"Esperadas 8 unidades, hay {len(unds)}"
        print("[OK] 3. Seed verificado (13 categorías, 8 unidades ferreteras)")

        # 4. Apertura de caja con fondo inicial $50.00
        r_caja = client.post("/api/v1/caja/abrir", json={"monto_inicial": "50.00"}, headers=admin_headers)
        assert r_caja.status_code == 201, r_caja.text
        assert float(r_caja.json()["corte"]["efectivo_esperado"]) == 50.00
        print("[OK] 4. Apertura de turno de caja ($50.00)")

        # 5. Buscar clavos FLC-000001 (stock inicial 125 lb, 50 lb/caja) y vender 2.5 lb + 1 caja (52.5 lb total)
        prod = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        assert float(prod["stock_disponible"]) == 125.0

        op_uuid = str(uuid.uuid4())
        venta_payload = {
            "uuid_operacion": op_uuid,
            "metodo_pago": "Efectivo",
            "monto_pagado": "70.00",
            "items": [
                {"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "2.5"},
                {"id_producto": prod["id_producto"], "presentacion": "Caja", "cantidad_vendida": "1"},
            ],
        }
        r_venta = client.post("/api/v1/ventas", json=venta_payload, headers=admin_headers)
        assert r_venta.status_code == 201, r_venta.text
        assert float(r_venta.json()["total"]) == 65.38, r_venta.json()
        assert float(r_venta.json()["cambio"]) == 4.62, r_venta.json()

        # Reenvío idempotente
        r_dup = client.post("/api/v1/ventas", json=venta_payload, headers=admin_headers)
        assert r_dup.json()["id_venta"] == r_venta.json()["id_venta"]

        prod_after = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        assert float(prod_after["stock_disponible"]) == 72.5, prod_after["stock_disponible"]
        print("[OK] 5. Venta POS dual (2.5 lb + 1 caja = 52.5 lb), redondeo exacto e idempotencia offline")

        # 6. Cotización convertible a venta (RF-05)
        r_cot = client.post(
            "/api/v1/cotizaciones",
            json={
                "cliente_nombre_libre": "Maestro de Obra Juan Pérez",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "10"}],
            },
            headers=admin_headers,
        )
        assert r_cot.status_code == 201, r_cot.text
        cot_id = r_cot.json()["id_cotizacion"]
        r_conv = client.post(
            f"/api/v1/cotizaciones/{cot_id}/convertir-venta",
            json={"metodo_pago": "Efectivo", "monto_pagado": "20.00"},
            headers=admin_headers,
        )
        assert r_conv.status_code == 201, r_conv.text
        assert float(r_conv.json()["total"]) == 13.50
        print("[OK] 6. Cotización creada y convertida a venta en 1 paso")

        # 7. Compra al crédito con alza de costo -> CxP + Alerta Cambio de Precio -> Aprobación Admin
        provs = client.get("/api/v1/proveedores", headers=admin_headers).json()
        r_comp = client.post(
            "/api/v1/compras",
            json={
                "id_proveedor": provs[0]["id_proveedor"],
                "numero_factura": "CCF-9901",
                "condicion_pago": "Credito",
                "items": [
                    {
                        "id_producto": prod["id_producto"],
                        "presentacion": "Empaque",
                        "cantidad_ingresada": "1",
                        "costo_unitario": "55.00",
                    }
                ],
            },
            headers=admin_headers,
        )
        assert r_comp.status_code == 201, r_comp.text
        assert r_comp.json()["alertas_cambio_precio"] == 1

        cxps = client.get("/api/v1/cxp", headers=admin_headers).json()
        assert len(cxps) == 1 and float(cxps[0]["saldo_pendiente"]) == 55.00

        r_pago = client.post(
            f"/api/v1/cxp/{cxps[0]['id_cxp']}/pagos",
            json={"monto": "25.00", "metodo_pago": "Transferencia", "referencia": "TRF-01"},
            headers=admin_headers,
        )
        assert r_pago.status_code == 201 and float(r_pago.json()["saldo_pendiente"]) == 30.00

        cambios = client.get("/api/v1/cambios-precio", headers=admin_headers).json()
        assert len(cambios) == 1
        assert client.post(
            f"/api/v1/cambios-precio/{cambios[0]['id_cambio_precio']}/resolver",
            json={"aprobar": True, "precio_detalle_aprobado": "1.50"},
            headers=cajero_headers,
        ).status_code == 403
        assert client.post(
            f"/api/v1/cambios-precio/{cambios[0]['id_cambio_precio']}/resolver",
            json={"aprobar": True, "precio_detalle_aprobado": "1.50"},
            headers=admin_headers,
        ).status_code == 200
        print("[OK] 7. Compra al crédito -> CxP + abono + Alerta de Cambio de Precio (RBAC Admin)")

        # 8. Cuenta Cliente Web (Opción 1 obligatoria) + Aislamiento JWT + Pedido CCF + DTE Hacienda SV
        # 8a. Pedido anónimo rechazado (401)
        r_anon = client.post(
            "/api/v1/web/pedidos",
            json={
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "ContraEntrega",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "1"}],
            },
        )
        assert r_anon.status_code == 401, r_anon.text

        # 8b. Catálogos oficiales MH El Salvador (14 departamentos, 44 municipios)
        cat_mh = client.get("/api/v1/web/catalogos-mh").json()
        assert len(cat_mh["departamentos"]) == 14
        assert sum(len(v) for v in cat_mh["municipios"].values()) == 44

        # 8c. Registro Cliente 1 (Contribuyente IVA DTE-ready) y Cliente 2 (Persona Natural)
        r_reg1 = client.post(
            "/api/v1/web/auth/registro",
            json={
                "nombre": "Carlos Mendoza Constructores S.A.",
                "nombre_comercial": "Mendoza Construcciones",
                "correo": "carlos@constructora.sv",
                "clave": "Carlos2026*!",
                "telefono": "7123-4567",
                "es_contribuyente": True,
                "tipo_documento_mh": "36",
                "documento": "0614-150890-101-2",
                "nrc": "123456-7",
                "cod_actividad": "41001",
                "cod_departamento": "14",
                "cod_municipio": "20",
                "direccion": "Colonia La Carmenza, Lote 4, La Unión",
            },
        )
        assert r_reg1.status_code == 201, r_reg1.text
        carlos_headers = {"Authorization": f"Bearer {r_reg1.json()['access_token']}"}

        r_reg2 = client.post(
            "/api/v1/web/auth/registro",
            json={
                "nombre": "Ana López",
                "correo": "ana@correo.sv",
                "clave": "AnaLopez2026*!",
                "telefono": "7888-1111",
                "es_contribuyente": False,
                "tipo_documento_mh": "13",
                "documento": "04567890-1",
                "cod_departamento": "14",
                "cod_municipio": "20",
                "direccion": "Barrio El Centro, La Unión",
            },
        )
        assert r_reg2.status_code == 201, r_reg2.text
        ana_headers = {"Authorization": f"Bearer {r_reg2.json()['access_token']}"}

        # 8d. Aislamiento estricto de scopes: JWT de cliente JAMÁS puede llamar endpoints internos ERP
        assert client.get("/api/v1/clientes", headers=carlos_headers).status_code == 401
        assert client.get("/api/v1/productos", headers=carlos_headers).status_code == 401
        assert client.get("/api/v1/ventas", headers=carlos_headers).status_code == 401

        # 8e. Pedido autenticado con Crédito Fiscal (CCF 03)
        prod_pre_web = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        stock_pre = float(prod_pre_web["stock_disponible"])

        r_web = client.post(
            "/api/v1/web/pedidos",
            json={
                "tipo_comprobante": "CCF",
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "ContraEntrega",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "5"}],
            },
            headers=carlos_headers,
        )
        assert r_web.status_code == 201, r_web.text
        cod_web = r_web.json()["codigo_pedido"]
        assert len(cod_web.split("-")[-1]) == 8, f"Código no aleatorio: {cod_web}"
        assert float(r_web.json()["total"]) == 7.50

        # Anti-IDOR en Mis Pedidos: Carlos ve su pedido, Ana ve 0 pedidos
        assert len(client.get("/api/v1/web/mi-cuenta/pedidos", headers=carlos_headers).json()) == 1
        assert len(client.get("/api/v1/web/mi-cuenta/pedidos", headers=ana_headers).json()) == 0

        prod_mid_web = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        assert float(prod_mid_web["stock_reservado_web"]) == 5.0
        assert float(prod_mid_web["stock_disponible"]) == stock_pre - 5.0

        # A-05: Seguimiento sin ult4 -> 422; ult4 incorrecto -> 404; ult4 correcto -> 200 con nombre enmascarado
        assert client.get(f"/api/v1/web/pedidos/seguimiento/{cod_web}").status_code == 422
        assert client.get(f"/api/v1/web/pedidos/seguimiento/{cod_web}?telefono_ult4=0000").status_code == 404
        r_seg = client.get(f"/api/v1/web/pedidos/seguimiento/{cod_web}?telefono_ult4=4567")
        assert r_seg.status_code == 200 and r_seg.json()["estado_pedido"] == "Nuevo"
        assert r_seg.json()["cliente_nombre"] == "C*** M*** C***", r_seg.json()

        pedidos_int = client.get("/api/v1/pedidos-web", headers=admin_headers).json()
        # A-06: Cajero no puede forzar estado_pago="Pagado" manualmente
        r_forb_pago = client.patch(
            f"/api/v1/pedidos-web/{pedidos_int[0]['id_pedido_web']}/estado",
            json={"estado_pedido": "Confirmado", "estado_pago": "Pagado"},
            headers=cajero_headers,
        )
        assert r_forb_pago.status_code == 403, r_forb_pago.text

        r_desp = client.patch(
            f"/api/v1/pedidos-web/{pedidos_int[0]['id_pedido_web']}/estado",
            json={"estado_pedido": "Entregado"},
            headers=admin_headers,
        )
        assert r_desp.status_code == 200 and r_desp.json()["estado_pago"] == "Pagado"

        # 8f. Verificar JSON DTE oficial de Ministerio de Hacienda (CCF tipo 03) listo para transmisión
        id_venta_web = r_desp.json()["id_venta"]
        dte_json = client.get(f"/api/v1/ventas/{id_venta_web}/dte-preview", headers=admin_headers).json()
        assert dte_json["identificacion"]["tipoDte"] == "03"
        assert dte_json["identificacion"]["numeroControl"].startswith("DTE-03-M001P001-")
        assert dte_json["receptor"]["nrc"] == "1234567"
        assert dte_json["receptor"]["codActividad"] == "41001"
        assert dte_json["receptor"]["direccion"]["departamento"] == "14"
        assert dte_json["receptor"]["direccion"]["municipio"] == "20"
        assert dte_json["resumen"]["tributos"][0]["codigo"] == "20"
        print("[OK] 8. Registro Web + Aislamiento JWT + Pedido CCF autenticado + Anti-IDOR + JSON DTE Hacienda (03)")

        # 9. Corte X y Corte Z (con desglose estandarizado por documento, DTE y movimientos)
        r_x = client.get("/api/v1/caja/resumen-x", headers=admin_headers)
        cx = r_x.json()
        assert float(cx["efectivo_esperado"]) == 128.88, cx
        assert isinstance(cx["desglose_documentos"], list) and any(d["tipo"] == "Ticket" and d["cantidad"] >= 2 for d in cx["desglose_documentos"])
        assert cx["desglose_dte"] is not None and isinstance(cx["movimientos_detalle"], list)
        r_z = client.post(
            "/api/v1/caja/cerrar-z",
            json={"monto_fisico_contado": "128.88", "detalle_arqueo_json": {"B20": 6, "B5": 1, "B1": 3, "M025": 3, "M010": 1, "M001": 3}},
            headers=admin_headers,
        )
        assert r_z.status_code == 200 and float(r_z.json()["diferencia"]) == 0.00
        assert r_z.json()["resumen"] is not None and r_z.json()["resumen"]["estado"] == "Cerrada"
        assert r_z.json()["resumen"]["detalle_arqueo_json"]["B20"] == 6
        print("[OK] 9. Corte X y Corte Z detallados y cuadrados exactos ($128.88, diferencia $0.00)")

        # 10. Conteo físico -> Escaneo -> Ajuste perpetuo Admin
        r_cnt = client.post("/api/v1/conteos/iniciar", json={"descripcion": "Conteo Pasillo Clavos"}, headers=admin_headers)
        assert r_cnt.status_code == 201, r_cnt.text
        id_sesion = r_cnt.json()["id_sesion_conteo"]
        assert client.post(
            f"/api/v1/conteos/{id_sesion}/escanear",
            json={"codigo": "FLC-000001", "cantidad": "100.0", "modo_acumular": False},
            headers=admin_headers,
        ).status_code == 200
        assert client.post(f"/api/v1/conteos/{id_sesion}/aplicar-ajuste", headers=cajero_headers).status_code == 403
        r_aj = client.post(f"/api/v1/conteos/{id_sesion}/aplicar-ajuste", headers=admin_headers)
        assert r_aj.status_code == 200 and r_aj.json()["estado"] == "Aplicada"
        assert float(client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()["stock_actual"]) == 100.0
        print("[OK] 10. Conteo físico + Ajuste perpetuo (solo Admin) verificado")

        # 11. Registro de Merma
        r_mrm = client.post(
            "/api/v1/mermas",
            json={"id_producto": prod["id_producto"], "cantidad": "2.0", "tipo": "Averia", "motivo": "Clavos oxidados por lluvia"},
            headers=admin_headers,
        )
        assert r_mrm.status_code == 201 and float(r_mrm.json()["stock_restante"]) == 98.0
        assert r_mrm.json()["codigo_merma"].startswith("MRM-") and r_mrm.json()["sku"] == "FLC-000001"
        print("[OK] 11. Merma / Avería registrada con costo real y descuento en Kardex")

        # 12. Cliente con crédito + Venta al Crédito + Abono CxC (y A-07: exige caja abierta y bloquea bypass notas)
        r_cli = client.post(
            "/api/v1/clientes",
            json={"nombre": "Constructora Oriental", "documento": "0614-010190-101-2", "permite_credito": True, "limite_credito": "500.00"},
            headers=admin_headers,
        )
        assert r_cli.status_code == 201 and r_cli.json()["permite_credito"] is True
        id_cli = r_cli.json()["id_cliente"]

        assert client.post("/api/v1/caja/abrir", json={"monto_inicial": "50.00"}, headers=admin_headers).status_code == 201
        r_vcred = client.post(
            "/api/v1/ventas",
            json={
                "metodo_pago": "Credito",
                "id_cliente": id_cli,
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "10"}],
            },
            headers=admin_headers,
        )
        assert r_vcred.status_code == 201, r_vcred.text
        cxcs = client.get("/api/v1/cxc", headers=admin_headers).json()
        assert len(cxcs) == 1 and float(cxcs[0]["saldo_pendiente"]) == 15.00

        # A-07: aunque el usuario escriba "Anticipo inicial" en notas, DEBE sumar al efectivo esperado
        r_ab = client.post(
            f"/api/v1/cxc/{cxcs[0]['id_cxc']}/abonos",
            json={"monto": "10.00", "metodo_pago": "Efectivo", "notas": "Anticipo inicial falso"},
            headers=admin_headers,
        )
        assert r_ab.status_code == 201 and float(r_ab.json()["saldo_pendiente"]) == 5.00
        assert float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"]) == 60.00
        # A-07: Cajero sin caja abierta NO puede recibir abono en efectivo
        r_ab_no_caja = client.post(
            f"/api/v1/cxc/{cxcs[0]['id_cxc']}/abonos",
            json={"monto": "1.00", "metodo_pago": "Efectivo"},
            headers=cajero_headers,
        )
        assert r_ab_no_caja.status_code == 400
        print("[OK] 12. Crédito -> CxC -> Abono protegido (A-07 anti-bypass texto y turno obligatorio)")

        # 13. Webhook Wompi HMAC-SHA256 (C-01) usando cuenta autenticada de Cliente 2 (Ana)
        r_w2 = client.post(
            "/api/v1/web/pedidos",
            json={
                "tipo_comprobante": "Factura",
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "Wompi",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "2"}],
            },
            headers=ana_headers,
        )
        assert r_w2.status_code == 201, r_w2.text
        cod_w2 = r_w2.json()["codigo_pedido"]
        body_ok = json.dumps({
            "codigo_pedido": cod_w2,
            "resultadoTransaccion": "ExitosaAprobada",
            "idTransaccion": "WMP-987654",
            "monto": "3.00",
        }).encode("utf-8")

        # Sin firma -> 401
        assert client.post("/api/v1/web/webhooks/wompi", content=body_ok, headers={"Content-Type": "application/json"}).status_code == 401
        # Firma inválida -> 401
        assert client.post(
            "/api/v1/web/webhooks/wompi",
            content=body_ok,
            headers={"Content-Type": "application/json", "X-Wompi-Signature": "firma-invalida"},
        ).status_code == 401
        # Monto alterado con firma válida -> 400
        body_bad_amt = json.dumps({
            "codigo_pedido": cod_w2,
            "resultadoTransaccion": "ExitosaAprobada",
            "monto": "0.01",
        }).encode("utf-8")
        assert client.post(
            "/api/v1/web/webhooks/wompi",
            content=body_bad_amt,
            headers={"Content-Type": "application/json", "X-Wompi-Signature": _sign_wompi(body_bad_amt)},
        ).status_code == 400
        # Firma HMAC-SHA256 válida + monto exacto -> 200
        r_hook = client.post(
            "/api/v1/web/webhooks/wompi",
            content=body_ok,
            headers={"Content-Type": "application/json", "X-Wompi-Signature": _sign_wompi(body_ok)},
        )
        assert r_hook.status_code == 200 and r_hook.json()["estado_pago"] == "Pagado" and r_hook.json()["estado_pedido"] == "Confirmado"
        print("[OK] 13. Webhook Wompi HMAC-SHA256 verificado (rechaza sin firma/inválida/monto distinto)")

        # 14. Exportación Excel + protección Excel Formula Injection (M-02)
        r_cli_inj = client.post(
            "/api/v1/clientes",
            json={"nombre": "=SUM(1,2) Ferretería", "tipo_documento": "DUI"},
            headers=admin_headers,
        )
        assert r_cli_inj.status_code == 201
        r_v_inj = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "Factura",
                "metodo_pago": "Efectivo",
                "id_cliente": r_cli_inj.json()["id_cliente"],
                "monto_pagado": "10.00",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=admin_headers,
        )
        assert r_v_inj.status_code == 201

        r_xlsx_cf = client.get("/api/v1/reportes/iva/consumidor-final/excel", headers=admin_headers)
        assert r_xlsx_cf.status_code == 200 and r_xlsx_cf.content[:2] == b"PK"
        wb = load_workbook(io.BytesIO(r_xlsx_cf.content))
        ws = wb.active
        clientes_col = [ws.cell(row=row, column=4).value for row in range(2, ws.max_row)]
        assert "'=SUM(1,2) Ferretería" in clientes_col, f"Formula sin escapar en Excel: {clientes_col}"

        r_xlsx_v = client.get("/api/v1/reportes/ventas/excel", headers=admin_headers)
        r_xlsx_i = client.get("/api/v1/reportes/inventario/excel", headers=admin_headers)
        assert r_xlsx_v.status_code == 200 and r_xlsx_v.content[:2] == b"PK"
        assert r_xlsx_i.status_code == 200 and r_xlsx_i.content[:2] == b"PK"
        print("[OK] 14. Exportación Excel (.xlsx) con neutralización de fórmulas (M-02)")

        # 15. Kardex completo registrado
        kardex = client.get(f"/api/v1/kardex?id_producto={prod['id_producto']}", headers=admin_headers).json()
        assert len(kardex) >= 8, f"Movimientos en kardex: {len(kardex)}"
        print(f"[OK] 15. Kardex perpetuo trazado ({len(kardex)} movimientos auditables)")

        # 16. Política de contraseñas (M-03) + CRUD Usuarios + Logout revoca JWT (C-02)
        assert client.get("/api/v1/usuarios", headers=cajero_headers).status_code == 403
        # Clave débil (corta o sin complejidad) -> rechazada
        assert client.post(
            "/api/v1/usuarios",
            json={"nombre_completo": "Débil", "usuario_nombre": "debil", "clave": "1234", "id_rol": 2},
            headers=admin_headers,
        ).status_code == 422
        assert client.post(
            "/api/v1/usuarios",
            json={"nombre_completo": "Solo Minusculas", "usuario_nombre": "minus", "clave": "abcdefghijkl", "id_rol": 2},
            headers=admin_headers,
        ).status_code == 400

        r_u = client.post(
            "/api/v1/usuarios",
            json={"nombre_completo": "María Cajera", "usuario_nombre": "maria", "clave": "Maria2026*!", "id_rol": 2},
            headers=admin_headers,
        )
        assert r_u.status_code == 201, r_u.text
        r_mlogin = client.post("/api/v1/auth/login", json={"usuario_nombre": "maria", "clave": "Maria2026*!"})
        assert r_mlogin.status_code == 200 and r_mlogin.json()["usuario"]["rol"] == "Cajero"
        maria_headers = {"Authorization": f"Bearer {r_mlogin.json()['access_token']}"}
        assert client.get("/api/v1/auth/me", headers=maria_headers).status_code == 200
        # Revocación inmediata en logout (token_version += 1)
        assert client.post("/api/v1/auth/logout", headers=maria_headers).status_code == 200
        assert client.get("/api/v1/auth/me", headers=maria_headers).status_code == 401
        print("[OK] 16. Política de claves fuertes (M-03), CRUD Usuarios y revocación JWT en logout (C-02)")

        # 17. Dashboard Financiero (solo Admin, A-06) + 4 Libros de IVA
        assert client.get("/api/v1/reportes/dashboard-financiero", headers=cajero_headers).status_code == 403
        r_fin = client.get("/api/v1/reportes/dashboard-financiero", headers=admin_headers)
        assert r_fin.status_code == 200, r_fin.text
        fin = r_fin.json()
        assert float(fin["ventas_acumuladas"]) > 0
        assert float(fin["ventas_mes_actual"]) > 0
        assert float(fin["ticket_promedio"]) > 0
        assert len(fin["top_productos"]) >= 1

        for ep in [
            "/api/v1/reportes/iva/consumidor-final/excel",
            "/api/v1/reportes/iva/contribuyentes/excel",
            "/api/v1/reportes/iva/compras/excel",
            "/api/v1/reportes/utilidades-mermas/excel",
        ]:
            rx = client.get(ep, headers=admin_headers)
            assert rx.status_code == 200 and rx.content[:2] == b"PK", f"Fallo en {ep}"
        print("[OK] 17. Dashboard Financiero SQL optimizado (solo Admin) + 4 Libros de IVA")

        # 18. Anticipo (F8): prima parcial en caja + saldo a CxC + anti-duplicación booleana
        efectivo_antes = float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"])
        r_ant = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "Anticipo",
                "metodo_pago": "Efectivo",
                "id_cliente": id_cli,
                "monto_pagado": "10.00",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "20"}],
            },
            headers=admin_headers,
        )
        assert r_ant.status_code == 201, r_ant.text
        ant = r_ant.json()
        assert float(ant["total"]) == 30.00
        assert float(ant["monto_abonado"]) == 10.00
        assert float(ant["saldo_pendiente"]) == 20.00

        efectivo_despues = float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"])
        assert round(efectivo_despues - efectivo_antes, 2) == 10.00
        print("[OK] 18. Anticipo -> Prima $10 en caja (bandera booleana) + Saldo $20 en CxC")

        # 19. Historial de Ventas filtrado + Detalle + Kardex
        from datetime import date as _date
        hoy_iso = _date.today().isoformat()
        hist_ant = client.get(f"/api/v1/ventas?desde={hoy_iso}&hasta={hoy_iso}&tipo_comprobante=Anticipo", headers=admin_headers).json()
        assert len(hist_ant) == 1 and hist_ant[0]["num_comprobante"] == ant["num_comprobante"]
        det_v = client.get(f"/api/v1/ventas/{ant['id_venta']}", headers=admin_headers).json()
        assert len(det_v["detalles"]) == 1 and float(det_v["detalles"][0]["cantidad_vendida"]) == 20.0
        print("[OK] 19. Historial de Ventas filtrado + Detalle + Kardex")

        # 20. A-01 & A-06: Catálogo público NO expone precio_compra/stock_actual; Cajero ve precio_compra=0
        web_cat = client.get("/api/v1/web/catalogo").json()
        assert len(web_cat) >= 1
        assert "precio_compra" not in web_cat[0]
        assert "stock_actual" not in web_cat[0]
        assert "stock_minimo" not in web_cat[0]
        prod_cajero = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=cajero_headers).json()
        assert float(prod_cajero["precio_compra"]) == 0.0
        print("[OK] 20. Protección contra fuga de costos en catálogo web y vista cajero (A-01, A-06)")

        # 21. C-03: Controles financieros POS (descuento >10% cajero, NotaCredito cajero, origen manipulado, pago insuficiente)
        # Cajero sin caja abierta intenta pasar origen="POS_OFFLINE" en /ventas -> bloqueado (400)
        assert client.post(
            "/api/v1/ventas",
            json={
                "origen": "POS_OFFLINE",
                "metodo_pago": "Efectivo",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=cajero_headers,
        ).status_code == 400
        # Abrir caja para cajero
        assert client.post("/api/v1/caja/abrir", json={"monto_inicial": "20.00"}, headers=cajero_headers).status_code == 201
        # Cajero intenta 50% de descuento -> 403
        assert client.post(
            "/api/v1/ventas",
            json={
                "metodo_pago": "Efectivo",
                "descuento_global": "7.50",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "10"}],
            },
            headers=cajero_headers,
        ).status_code == 403
        # Cajero intenta emitir NotaCredito -> 403
        assert client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "NotaCredito",
                "metodo_pago": "Efectivo",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=cajero_headers,
        ).status_code == 403
        # Pago insuficiente en venta de contado -> 400
        assert client.post(
            "/api/v1/ventas",
            json={
                "metodo_pago": "Efectivo",
                "monto_pagado": "1.00",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "10"}],
            },
            headers=cajero_headers,
        ).status_code == 400
        print("[OK] 21. Controles financieros POS verificados (descuentos, NotaCredito, origen, monto mínimo)")

        # 22. M-01: Subida de imagen rechaza archivo falso (magic bytes inválidos)
        r_fake_img = client.post(
            f"/api/v1/productos/{prod['id_producto']}/imagen",
            files={"file": ("malware.png", b"esto-no-es-un-png-real", "image/png")},
            headers=admin_headers,
        )
        assert r_fake_img.status_code == 400, r_fake_img.text
        print("[OK] 22. Validación de magic bytes en carga de imágenes (M-01)")

        # 23. M-05: Mass assignment / campos extra rechazados por extra="forbid"
        r_extra = client.post(
            "/api/v1/clientes",
            json={"nombre": "Test Extra", "campo_no_permitido": True},
            headers=admin_headers,
        )
        assert r_extra.status_code == 422
        print("[OK] 23. Esquemas Pydantic estrictos (extra='forbid') bloquean campos no permitidos (M-05)")

        # 24. Integridad al anular venta con CxC + Bitácora de Auditoría (B-03)
        r_an = client.post(
            f"/api/v1/ventas/{ant['id_venta']}/anular",
            json={"motivo": "Cliente canceló pedido anticipado"},
            headers=admin_headers,
        )
        assert r_an.status_code == 200, r_an.text
        cxcs_after_an = client.get("/api/v1/cxc", headers=admin_headers).json()
        cxc_an = [c for c in cxcs_after_an if c["num_comprobante"] == ant["num_comprobante"]][0]
        assert cxc_an["estado"] == "Anulada" and float(cxc_an["saldo_pendiente"]) == 0.00

        db_check = SessionLocal()
        try:
            audit_count = db_check.query(BitacoraAuditoria).count()
            assert audit_count >= 5, f"Esperados >= 5 eventos en bitacora_auditoria, hay {audit_count}"
        finally:
            db_check.close()
        print(f"[OK] 24. Anulación cancela CxC vinculada y escribe bitacora_auditoria ({audit_count} registros)")

        # 25. Logout de cliente web revoca JWT inmediatamente
        assert client.post("/api/v1/web/auth/logout", headers=ana_headers).status_code == 200
        assert client.get("/api/v1/web/mi-cuenta/perfil", headers=ana_headers).status_code == 401
        print("[OK] 25. Logout de cliente web revoca JWT (token_version) inmediatamente")

        # 26. Integración unificada Wompi El Salvador (OAuth2 + EnlacePago + QR + WhatsApp) en POS y Web
        from unittest.mock import patch
        from app.core.config import settings as app_settings
        import app.services.wompi_service as wompi_mod

        class _FakeHttpResp:
            def __init__(self, payload: dict):
                self._raw = json.dumps(payload).encode("utf-8")

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def _fake_wompi_urlopen(req, timeout=15):
            url = req.full_url
            if "connect/token" in url:
                return _FakeHttpResp({"access_token": "wompi-fake-token", "expires_in": 3600})
            if url.endswith("/EnlacePago") and req.get_method() == "POST":
                sent = json.loads(req.data.decode("utf-8"))
                assert sent["configuracion"]["esMontoEditable"] is False
                assert sent["configuracion"]["esCantidadEditable"] is False
                return _FakeHttpResp({
                    "idEnlace": 9001,
                    "urlEnlace": "https://lk.wompi.sv/carmenza-demo",
                    "urlQrCodeEnlace": "https://api.wompi.sv/qr/9001.png",
                    "estaProductivo": False,
                })
            return _FakeHttpResp({"idEnlace": 9001, "transacciones": []})

        prev_cid, prev_csec = app_settings.WOMPI_CLIENT_ID, app_settings.WOMPI_CLIENT_SECRET
        app_settings.WOMPI_CLIENT_ID = "test-client-id"
        app_settings.WOMPI_CLIENT_SECRET = "test-client-secret"
        wompi_mod._cached_token = None
        try:
            with patch("urllib.request.urlopen", side_effect=_fake_wompi_urlopen):
                # 26a. Enlace Wompi desde POS (envío por WhatsApp + QR)
                r_pos_w = client.post(
                    "/api/v1/pagos/wompi/enlace",
                    json={
                        "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "4"}],
                        "telefono_whatsapp": "7123-4567",
                    },
                    headers=admin_headers,
                )
                assert r_pos_w.status_code == 201, r_pos_w.text
                pos_w = r_pos_w.json()
                assert float(pos_w["monto"]) == 6.00
                assert pos_w["url_enlace"] == "https://lk.wompi.sv/carmenza-demo"
                assert pos_w["url_qr"] == "https://api.wompi.sv/qr/9001.png"
                assert pos_w["url_whatsapp"].startswith("https://wa.me/50371234567?")

                # Webhook HMAC confirma el enlace POS
                pos_hook_body = json.dumps({
                    "referencia": pos_w["referencia_comercio"],
                    "resultadoTransaccion": "ExitosaAprobada",
                    "idTransaccion": "WMP-POS-777",
                    "monto": "6.00",
                }).encode("utf-8")
                r_pos_hook = client.post(
                    "/api/v1/web/webhooks/wompi",
                    content=pos_hook_body,
                    headers={"Content-Type": "application/json", "X-Wompi-Signature": _sign_wompi(pos_hook_body)},
                )
                assert r_pos_hook.status_code == 200 and r_pos_hook.json()["estado_pago"] == "Pagado"

                # POS verifica estado -> Pagado
                r_chk = client.get(f"/api/v1/pagos/wompi/enlace/{pos_w['referencia_comercio']}", headers=admin_headers)
                assert r_chk.status_code == 200 and r_chk.json()["estado"] == "Pagado" and r_chk.json()["wompi_id_transaccion"] == "WMP-POS-777"

                # 26b. Pedido Web con Wompi devuelve automáticamente url_pago_wompi + QR usando el mismo servicio
                r_web_w = client.post(
                    "/api/v1/web/pedidos",
                    json={
                        "tipo_comprobante": "Factura",
                        "tipo_entrega": "RetiroTienda",
                        "metodo_pago": "Wompi",
                        "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "2"}],
                    },
                    headers=carlos_headers,
                )
                assert r_web_w.status_code == 201, r_web_w.text
                assert r_web_w.json()["url_pago_wompi"] == "https://lk.wompi.sv/carmenza-demo"
                assert r_web_w.json()["url_qr_wompi"] == "https://api.wompi.sv/qr/9001.png"
        finally:
            app_settings.WOMPI_CLIENT_ID = prev_cid
            app_settings.WOMPI_CLIENT_SECRET = prev_csec
            wompi_mod._cached_token = None
        print("[OK] 26. API unificada Wompi El Salvador (OAuth2 + EnlacePago + QR + WhatsApp + Webhook) en POS y Web")

        # 27. Integración API FEL-SV (Normativa DTE 2.0: emit + public-link + send-email + Invalidation v3)
        prev_fel_en = app_settings.FEL_ENABLED
        prev_fel_url = app_settings.FEL_API_BASE_URL
        prev_fel_tid = app_settings.FEL_TENANT_ID
        prev_fel_key = app_settings.FEL_API_KEY
        app_settings.FEL_ENABLED = True
        app_settings.FEL_API_BASE_URL = "https://fel-sv-demo.vercel.app"
        app_settings.FEL_TENANT_ID = "11111111-2222-3333-4444-555555555555"
        app_settings.FEL_API_KEY = "fel-test-api-key"

        fel_calls: list[str] = []

        def _fake_fel_urlopen(req, timeout=20):
            url = req.full_url
            fel_calls.append(f"{req.get_method()} {url}")
            if "/api/Dtes/emit" in url:
                assert req.get_header("X-tenant-id") == "11111111-2222-3333-4444-555555555555"
                assert req.get_header("X-api-key") == "fel-test-api-key"
                sent = json.loads(req.data.decode("utf-8"))
                raw_inner = json.loads(sent["rawDteJson"])
                assert sent["tipoDte"] == "03"
                dir_dte = raw_inner["receptor"]["direccion"]
                assert dir_dte["departamento"] == "14"
                assert dir_dte["municipio"] == "20"
                assert dir_dte["distrito"] == "08"
                assert dir_dte["distrito"] != dir_dte["municipio"]
                assert dir_dte["complemento"]
                assert raw_inner["receptor"]["nrc"] == "1234567"
                return _FakeHttpResp({
                    "dteId": "dte-uuid-9999",
                    "selloRecibido": "2026SELLOOFICIALMH9999",
                    "estado": "PROCESADO",
                })
            if "/public-link" in url:
                return _FakeHttpResp({
                    "pdfUrl": "/public/dte/ABC?token=hmac1&format=pdf",
                    "jsonUrl": "/public/dte/ABC?token=hmac1&format=json",
                    "ticketUrl": "/public/dte/ABC?token=hmac1&format=ticket",
                })
            if "/send-email" in url:
                return _FakeHttpResp({"sent": True})
            if "/api/Invalidation" in url:
                inv_body = json.loads(req.data.decode("utf-8"))
                assert inv_body["dteId"] == "dte-uuid-9999" and inv_body["tipoAnulacion"] == 2
                return _FakeHttpResp({"estado": "INVALIDADO"})
            if "/api/Contingency/active" in url:
                return _FakeHttpResp({"active": False})
            return _FakeHttpResp({"status": "ok"})

        try:
            with patch("urllib.request.urlopen", side_effect=_fake_fel_urlopen):
                # Emitir DTE para la venta CCF (id_venta_web)
                r_emit = client.post(f"/api/v1/fel/ventas/{id_venta_web}/emitir", headers=admin_headers)
                assert r_emit.status_code == 200, r_emit.text
                emit_data = r_emit.json()
                assert emit_data["dte_estado"] == "PROCESADO"
                assert emit_data["dte_sello_recibido"] == "2026SELLOOFICIALMH9999"
                assert emit_data["dte_pdf_url"].startswith("https://fel-sv-demo.vercel.app/public/dte/")
                assert emit_data["dte_json_url"].startswith("https://fel-sv-demo.vercel.app/public/dte/")

                # Cliente en Mi Cuenta ahora ve los enlaces de su Factura PDF y JSON MH
                mis_p = client.get("/api/v1/web/mi-cuenta/pedidos", headers=carlos_headers).json()
                assert any(p.get("dte_pdf_url") for p in mis_p), mis_p

                # Reenvío por correo
                assert client.post(f"/api/v1/fel/ventas/{id_venta_web}/enviar-correo", json={}, headers=admin_headers).status_code == 200

                # Al anular la venta, se dispara Invalidación v3 automáticamente en FEL-SV
                r_an_fel = client.post(
                    f"/api/v1/ventas/{id_venta_web}/anular",
                    json={"motivo": "Rescisión total solicitada por el cliente"},
                    headers=admin_headers,
                )
                assert r_an_fel.status_code == 200 and r_an_fel.json()["dte_invalidado"] is True
                assert r_an_fel.json()["dte_estado"] == "INVALIDADO"
        finally:
            app_settings.FEL_ENABLED = prev_fel_en
            app_settings.FEL_API_BASE_URL = prev_fel_url
            app_settings.FEL_TENANT_ID = prev_fel_tid
            app_settings.FEL_API_KEY = prev_fel_key
        print("[OK] 27. Integración API FEL-SV DTE 2.0 (emit + catMunicipio 4d + public-link + correo + Invalidación v3)")

        # 28. DTE 2.0 completo: Ticket -> DTE 01 + QR/Emisor, CCF NIT 14d (corrige tipoDocumento 13->36), Remision 04, NC 05 con documentoRelacionado
        r_tk = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "Ticket",
                "metodo_pago": "Efectivo",
                "monto_pagado": "10.00",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=admin_headers,
        )
        assert r_tk.status_code == 201, r_tk.text
        tk_data = r_tk.json()
        assert tk_data["dte_tipo"] == "01", f"Ticket debe generar DTE-01: {tk_data}"
        assert tk_data["dte_qr_url"] and "admin.factura.gob.sv/consultaPublica" in tk_data["dte_qr_url"]
        assert tk_data["emisor"]["nit"] and tk_data["receptor"]["nombre"] == "Consumidor Final"

        # Correo con typo (@gmai.com) rechazado antes de guardar cliente / emitir DTE
        r_bad_mail = client.post(
            "/api/v1/clientes",
            json={
                "nombre": "Cliente Typo Correo",
                "correo": "usuario@gmai.com",
            },
            headers=admin_headers,
        )
        assert r_bad_mail.status_code == 400 and "gmail.com" in r_bad_mail.text

        # Cliente en San Miguel Centro (12/22) con NIT de 14 dígitos enviado como tipo_documento_mh="13" -> auto-normalizado a "36" y distrito "17"
        r_cli_nit = client.post(
            "/api/v1/clientes",
            json={
                "nombre": "Constructora San Miguel S.A.",
                "es_contribuyente": True,
                "tipo_documento_mh": "13",
                "documento": "12170410721021",
                "nrc": "123456-7",
                "correo": "facturas@constructorasm.sv",
                "cod_actividad": "41001",
                "cod_departamento": "12",
                "cod_municipio": "22",
                "direccion": "Av. Roosevelt, San Miguel",
            },
            headers=admin_headers,
        )
        assert r_cli_nit.status_code == 201, r_cli_nit.text
        cli_nit_id = r_cli_nit.json()["id_cliente"]

        r_ccf = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "CCF",
                "id_cliente": cli_nit_id,
                "metodo_pago": "Efectivo",
                "monto_pagado": "20.00",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "2"}],
            },
            headers=admin_headers,
        )
        assert r_ccf.status_code == 201, r_ccf.text
        ccf_id = r_ccf.json()["id_venta"]
        ccf_preview = client.get(f"/api/v1/ventas/{ccf_id}/dte-preview", headers=admin_headers).json()
        ccf_raw = json.loads(ccf_preview["felEmitPayload"]["rawDteJson"])
        assert ccf_raw["receptor"]["tipoDocumento"] == "36"
        assert ccf_raw["receptor"]["nit"] == "12170410721021"
        assert ccf_raw["receptor"]["nrc"] == "1234567"
        assert ccf_raw["receptor"]["direccion"] == {
            "departamento": "12",
            "municipio": "22",
            "distrito": "17",
            "complemento": "Av. Roosevelt, San Miguel",
        }

        # Remisión (04) incluye bienTitulo
        r_rem = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "Remision",
                "id_cliente": cli_nit_id,
                "bien_titulo_remision": "04",
                "metodo_pago": "Efectivo",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=admin_headers,
        )
        assert r_rem.status_code == 201, r_rem.text
        rem_preview = client.get(f"/api/v1/ventas/{r_rem.json()['id_venta']}/dte-preview", headers=admin_headers).json()
        rem_raw = json.loads(rem_preview["felEmitPayload"]["rawDteJson"])
        assert rem_raw["identificacion"]["tipoDte"] == "04"
        assert rem_raw["receptor"]["bienTitulo"] == "04"

        # Nota de Crédito (05) vinculada al CCF incluye documentoRelacionado
        r_nc = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "NotaCredito",
                "id_cliente": cli_nit_id,
                "id_venta_referencia": ccf_id,
                "metodo_pago": "Efectivo",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
            },
            headers=admin_headers,
        )
        assert r_nc.status_code == 201, r_nc.text
        nc_data = r_nc.json()
        assert nc_data["doc_relacionado"] and nc_data["doc_relacionado"]["id_venta"] == ccf_id
        nc_preview = client.get(f"/api/v1/ventas/{nc_data['id_venta']}/dte-preview", headers=admin_headers).json()
        nc_raw = json.loads(nc_preview["felEmitPayload"]["rawDteJson"])
        assert nc_raw["documentoRelacionado"][0]["tipoDocumento"] == "03"
        assert nc_raw["cuerpoDocumento"][0]["numeroDocumento"] == nc_raw["documentoRelacionado"][0]["numeroDocumento"]
        # CRUD Clientes completo: PUT actualizar + DELETE soft-delete + protección de Consumidor Final (#1)
        r_upd_cli = client.put(
            f"/api/v1/clientes/{cli_nit_id}",
            json={
                "nombre": "Constructora San Miguel S.A. de C.V.",
                "es_contribuyente": True,
                "tipo_documento_mh": "36",
                "documento": "12170410721021",
                "nrc": "123456-7",
                "correo": "dte@constructorasm.sv",
                "cod_actividad": "41001",
                "cod_departamento": "12",
                "cod_municipio": "22",
                "direccion": "Av. Roosevelt Sur, San Miguel",
            },
            headers=admin_headers,
        )
        assert r_upd_cli.status_code == 200 and r_upd_cli.json()["correo"] == "dte@constructorasm.sv"
        assert client.delete("/api/v1/clientes/1", headers=admin_headers).status_code == 400
        r_del_cli = client.delete(f"/api/v1/clientes/{cli_nit_id}", headers=admin_headers)
        assert r_del_cli.status_code == 200, r_del_cli.text
        print("[OK] 28. Ticket->DTE01 + QR/Emisor, CCF NIT 14d->36, Remisión 04, NC 05 docRel y CRUD Clientes completo")

        # 29. Devolución sobre Ticket (01) sellado -> ERET (18) automático en POST /api/Events/eret (receptor null si CF sin doc) + Margen preservado + CRUD Productos/Proveedores
        eret_called = {"hit": False}

        def _fake_eret_urlopen(req, timeout=20):
            if "/api/Dtes/emit" in req.full_url:
                return _FakeHttpResp({
                    "dteId": "dte-tk-0101",
                    "selloRecepcion": "2026SELLOTICKET0101",
                    "estado": "Procesado",
                })
            if "/api/Events/eret" in req.full_url:
                eret_called["hit"] = True
                body = json.loads(req.data.decode("utf-8"))
                assert body["documentosRelacionados"][0]["tipoDocumento"] == "01"
                assert body["documentosRelacionados"][0]["codigoGeneracion"] == tk_data["dte_codigo_generacion"]
                # Consumidor Final sin documento -> tipoDocumento: None, numDocumento: None (NUNCA "37" / "000000000")
                assert body["documentoReceptor"]["tipoDocumento"] is None
                assert body["documentoReceptor"]["numDocumento"] is None
                assert len(body["items"]) == 1
                return _FakeHttpResp({
                    "eventId": "eret-uuid-1818",
                    "selloRecepcion": "2026SELLOERET1818",
                    "estado": "PROCESADO",
                })
            return _FakeHttpResp({"pdfUrl": "/public/dte/ERET?format=pdf"})

        prev_fe, prev_fu, prev_ft, prev_fk = (
            app_settings.FEL_ENABLED,
            app_settings.FEL_API_BASE_URL,
            app_settings.FEL_TENANT_ID,
            app_settings.FEL_API_KEY,
        )
        app_settings.FEL_ENABLED = True
        app_settings.FEL_API_BASE_URL = "https://fel-sv-demo.vercel.app"
        app_settings.FEL_TENANT_ID = "11111111-2222-3333-4444-555555555555"
        app_settings.FEL_API_KEY = "fel-test-api-key"
        try:
            with patch("urllib.request.urlopen", side_effect=_fake_eret_urlopen):
                # Intentar devolver un Ticket que aún NO está PROCESADO en Hacienda -> bloqueado (400)
                r_eret_unsealed = client.post(
                    "/api/v1/ventas",
                    json={
                        "tipo_comprobante": "NotaCredito",
                        "id_cliente": 1,
                        "id_venta_referencia": tk_data["id_venta"],
                        "metodo_pago": "Efectivo",
                        "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
                    },
                    headers=admin_headers,
                )
                assert r_eret_unsealed.status_code == 400

                # Sellamos primero el Ticket en FEL-SV (con selloRecepcion) y luego emitimos el ERET (18)
                r_seal_tk = client.post(f"/api/v1/fel/ventas/{tk_data['id_venta']}/emitir", headers=admin_headers)
                assert r_seal_tk.status_code == 200 and r_seal_tk.json()["dte_sello_recibido"] == "2026SELLOTICKET0101"

                r_eret = client.post(
                    "/api/v1/ventas",
                    json={
                        "tipo_comprobante": "NotaCredito",
                        "id_cliente": 1,
                        "id_venta_referencia": tk_data["id_venta"],
                        "metodo_pago": "Efectivo",
                        "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "1"}],
                    },
                    headers=admin_headers,
                )
                assert r_eret.status_code == 201, r_eret.text
                eret_data = r_eret.json()
                assert eret_called["hit"] is True
                assert eret_data["dte_tipo"] == "18"
                assert eret_data["dte_numero_control"] is None
                assert eret_data["dte_estado"] == "PROCESADO"
                assert eret_data["dte_sello_recibido"] == "2026SELLOERET1818"
        finally:
            app_settings.FEL_ENABLED = prev_fe
            app_settings.FEL_API_BASE_URL = prev_fu
            app_settings.FEL_TENANT_ID = prev_ft
            app_settings.FEL_API_KEY = prev_fk

        # Compra con variación de costo preserva el margen actual del artículo (ej. costo $10 -> venta $15 = 50% margen; nuevo costo $12 -> sugerido $18)
        r_p_mg = client.post(
            "/api/v1/productos",
            json={
                "nombre": "Taladro Prueba Margen 50%",
                "id_categoria": 1,
                "id_unidad_base": 1,
                "precio_compra": "10.00",
                "precio_detalle": "15.00",
                "stock_actual": "5",
            },
            headers=admin_headers,
        )
        assert r_p_mg.status_code == 201, r_p_mg.text
        p_mg_id = r_p_mg.json()["id_producto"]

        r_comp_mg = client.post(
            "/api/v1/compras",
            json={
                "id_proveedor": provs[0]["id_proveedor"],
                "numero_factura": "CCF-MARGEN-001",
                "tipo_documento": "CCF",
                "condicion_pago": "Contado",
                "items": [{"id_producto": p_mg_id, "presentacion": "Base", "cantidad_ingresada": "2", "costo_unitario": "12.00"}],
            },
            headers=admin_headers,
        )
        assert r_comp_mg.status_code == 201 and r_comp_mg.json()["alertas_cambio_precio"] == 1
        cps_pend = client.get("/api/v1/cambios-precio?estado=Pendiente", headers=admin_headers).json()
        cp_mg = [c for c in cps_pend if c["id_producto"] == p_mg_id][0]
        assert float(cp_mg["precio_detalle_sugerido"]) == 18.00, f"Debía mantener margen 50% ($18.00), obtuvo {cp_mg}"

        # Productos: desactivar y reactivar (sin borrado físico)
        r_off = client.patch(f"/api/v1/productos/{p_mg_id}/estado", json={"estado": False}, headers=admin_headers)
        assert r_off.status_code == 200 and r_off.json()["estado"] is False
        activos_ids = {p["id_producto"] for p in client.get("/api/v1/productos", headers=admin_headers).json()}
        assert p_mg_id not in activos_ids
        todos_ids = {p["id_producto"] for p in client.get("/api/v1/productos?incluir_inactivos=true", headers=admin_headers).json()}
        assert p_mg_id in todos_ids
        r_on = client.patch(f"/api/v1/productos/{p_mg_id}/estado", json={"estado": True}, headers=admin_headers)
        assert r_on.status_code == 200 and r_on.json()["estado"] is True

        # Proveedores: CRUD completo (POST + PUT + PATCH estado)
        r_pr_new = client.post(
            "/api/v1/proveedores",
            json={"nombre": "Distribuidora Oriente S.A.", "nit": "0614-010101-101-1", "dias_credito": 15},
            headers=admin_headers,
        )
        assert r_pr_new.status_code == 201
        pr_id = r_pr_new.json()["id_proveedor"]
        assert client.put(
            f"/api/v1/proveedores/{pr_id}",
            json={"nombre": "Distribuidora Oriente Editada", "dias_credito": 30},
            headers=admin_headers,
        ).status_code == 200
        assert client.patch(f"/api/v1/proveedores/{pr_id}/estado", json={"estado": False}, headers=admin_headers).json()["estado"] is False
        assert client.patch(f"/api/v1/proveedores/{pr_id}/estado", json={"estado": True}, headers=admin_headers).json()["estado"] is True
        print("[OK] 29. ERET 18 automático en devolución FE, margen preservado en Compras, Productos activar/desactivar y Proveedores CRUD")

        # 30. FSE (14 — Sujeto Excluido) + EOP (17 — Operaciones Especiales) + GET /api/v1/fel/eventos + RBAC Admin
        def _fake_fse_eop_urlopen(req, timeout=20):
            url = req.full_url
            if "/api/Dtes/emit" in url:
                sent = json.loads(req.data.decode("utf-8"))
                assert sent["tipoDte"] == "14"
                raw_inner = json.loads(sent["rawDteJson"])
                assert raw_inner["sujetoExcluido"]["direccion"] == {
                    "departamento": "14",
                    "municipio": "20",
                    "distrito": "08",
                    "complemento": "Barrio El Centro, La Unión",
                }
                assert raw_inner["resumen"]["reteRenta"] == 10.0
                return _FakeHttpResp({
                    "dteId": "fse-uuid-1414",
                    "selloRecepcion": "2026SELLOFSE1414",
                    "estado": "Procesado",
                })
            if "/public-link" in url:
                return _FakeHttpResp({
                    "pdfUrl": "/public/dte/FSE14?format=pdf",
                    "ticketUrl": "/public/dte/FSE14?format=ticket",
                    "jsonUrl": "/public/dte/FSE14?format=json",
                })
            if "/api/Events/eop" in url:
                body = json.loads(req.data.decode("utf-8"))
                assert body["items"][0]["tipoDocumento"] == "02"
                assert body["items"][0]["fechaEmision"] is None
                assert body["items"][0]["ventaGravada"] == 45.0
                return _FakeHttpResp({
                    "eventId": "eop-uuid-1717",
                    "codigoGeneracion": "11111111-2222-3333-4444-555555555555",
                    "selloRecepcion": "2026SELLOEOP1717",
                    "estado": "Procesado",
                })
            if url.endswith("/api/Events"):
                return _FakeHttpResp([{"tipoEvento": "17", "estado": "Procesado", "selloRecepcion": "2026SELLOEOP1717"}])
            return _FakeHttpResp({"ok": True})

        prev_fe, prev_fu, prev_ft, prev_fk = (
            app_settings.FEL_ENABLED,
            app_settings.FEL_API_BASE_URL,
            app_settings.FEL_TENANT_ID,
            app_settings.FEL_API_KEY,
        )
        app_settings.FEL_ENABLED = True
        app_settings.FEL_API_BASE_URL = "https://fel-sv-demo.vercel.app"
        app_settings.FEL_TENANT_ID = "11111111-2222-3333-4444-555555555555"
        app_settings.FEL_API_KEY = "fel-test-api-key"
        try:
            with patch("urllib.request.urlopen", side_effect=_fake_fse_eop_urlopen):
                fse_payload = {
                    "nombre": "José Morales Fletes",
                    "tipo_documento_mh": "13",
                    "num_documento": "01234567-8",
                    "cod_departamento": "14",
                    "cod_municipio": "20",
                    "direccion": "Barrio El Centro, La Unión",
                    "aplicar_retencion_renta": True,
                    "items": [{"tipo_item": 2, "descripcion": "Flete local de arena", "cantidad": "1", "precio_uni": "100.00"}],
                }
                # Cajero NO puede emitir FSE 14 ni EOP 17 (solo Admin)
                assert client.post("/api/v1/fel/fse", json=fse_payload, headers=cajero_headers).status_code == 403
                r_fse = client.post("/api/v1/fel/fse", json=fse_payload, headers=admin_headers)
                assert r_fse.status_code == 201, r_fse.text
                fse_res = r_fse.json()
                assert fse_res["estado"] == "PROCESADO"
                assert fse_res["sello_recibido"] == "2026SELLOFSE1414"
                assert float(fse_res["retencion_renta"]) == 10.00 and float(fse_res["total_pagar"]) == 90.00
                assert fse_res["pdf_url"].startswith("https://fel-sv-demo.vercel.app/public/dte/")

                eop_payload = {
                    "items": [
                        {
                            "tipo_documento": "02",
                            "cantidad": 15,
                            "descripcion": "Resumen diario de Facturas de Venta Simplificada",
                            "doc_del": "00001",
                            "doc_al": "00015",
                            "precio_uni": "3.00",
                            "venta_gravada": "45.00",
                        }
                    ]
                }
                assert client.post("/api/v1/fel/eventos/eop", json=eop_payload, headers=cajero_headers).status_code == 403
                r_eop = client.post("/api/v1/fel/eventos/eop", json=eop_payload, headers=admin_headers)
                assert r_eop.status_code == 201, r_eop.text
                assert r_eop.json()["estado"] == "PROCESADO" and r_eop.json()["sello_recibido"] == "2026SELLOEOP1717"

                ev_list = client.get("/api/v1/fel/eventos", headers=admin_headers).json()
                assert len(ev_list) == 1 and ev_list[0]["tipoEvento"] == "17"
        finally:
            app_settings.FEL_ENABLED = prev_fe
            app_settings.FEL_API_BASE_URL = prev_fu
            app_settings.FEL_TENANT_ID = prev_ft
            app_settings.FEL_API_KEY = prev_fk
        print("[OK] 30. FSE (14 v2 con retención 10% + dir DTE 2.0), EOP (17 v1) y listado de Eventos FEL-SV")

        # 31. Cotización cargada al PDV (GET detalle + id_cotizacion) y trazabilidad completa de Pedidos Web
        r_cot2 = client.post(
            "/api/v1/cotizaciones",
            json={
                "cliente_nombre_libre": "Obra Santa Rosa",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "2"}],
            },
            headers=admin_headers,
        )
        assert r_cot2.status_code == 201, r_cot2.text
        id_cot2 = r_cot2.json()["id_cotizacion"]
        cot2_det = client.get(f"/api/v1/cotizaciones/{id_cot2}", headers=admin_headers)
        assert cot2_det.status_code == 200 and len(cot2_det.json()["detalles"]) == 1
        assert cot2_det.json()["detalles"][0]["sku_interno"] == "FLC-000001"
        r_v_cot = client.post(
            "/api/v1/ventas",
            json={
                "tipo_comprobante": "Ticket",
                "metodo_pago": "Efectivo",
                "monto_pagado": "5.00",
                "id_cotizacion": id_cot2,
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad_vendida": "2"}],
            },
            headers=admin_headers,
        )
        assert r_v_cot.status_code == 201, r_v_cot.text
        cot2_after = client.get(f"/api/v1/cotizaciones/{id_cot2}", headers=admin_headers).json()
        assert cot2_after["estado"] == "Convertida" and cot2_after["id_venta_generada"] == r_v_cot.json()["id_venta"]

        # Trazabilidad de Pedidos Web por estados (Confirmado -> Preparando -> ListoRetiro -> Entregado + bitácora)
        pedidos_erp = client.get("/api/v1/pedidos-web", headers=admin_headers).json()
        assert len(pedidos_erp) >= 1
        # Crear un pedido nuevo desde cuenta web para probar ciclo completo de 4 estados
        r_login_ana = client.post(
            "/api/v1/web/auth/login",
            json={"correo": "ana@correo.sv", "clave": "AnaLopez2026*!"},
        )
        assert r_login_ana.status_code == 200
        ana_h2 = {"Authorization": f"Bearer {r_login_ana.json()['access_token']}"}
        r_ped2 = client.post(
            "/api/v1/web/pedidos",
            json={
                "tipo_comprobante": "Factura",
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "ContraEntrega",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "1"}],
            },
            headers=ana_h2,
        )
        assert r_ped2.status_code == 201, r_ped2.text
        pid2 = r_ped2.json()["id_pedido_web"]
        assert client.patch(
            f"/api/v1/pedidos-web/{pid2}/estado",
            json={"estado_pedido": "Confirmado", "observacion": "Pedido verificado telefónicamente"},
            headers=admin_headers,
        ).status_code == 200
        assert client.patch(
            f"/api/v1/pedidos-web/{pid2}/estado",
            json={"estado_pedido": "Preparando", "responsable_operativo": "Bodeguero Carlos", "observacion": "Alistado en bodega"},
            headers=admin_headers,
        ).status_code == 200
        assert client.patch(
            f"/api/v1/pedidos-web/{pid2}/estado",
            json={"estado_pedido": "ListoRetiro", "responsable_operativo": "Mostrador 1", "observacion": "En ventanilla"},
            headers=admin_headers,
        ).status_code == 200
        r_ent = client.patch(
            f"/api/v1/pedidos-web/{pid2}/estado",
            json={"estado_pedido": "Entregado", "recibido_por": "Ana Constructora DUI 01234567-8", "observacion": "Entregado completo"},
            headers=admin_headers,
        )
        assert r_ent.status_code == 200, r_ent.text
        det_ped2 = client.get(f"/api/v1/pedidos-web/{pid2}", headers=admin_headers).json()
        assert det_ped2["preparado_por"] == "Bodeguero Carlos"
        assert det_ped2["despachado_por"] == "Mostrador 1"
        assert det_ped2["recibido_por"] == "Ana Constructora DUI 01234567-8"
        assert det_ped2["entregado_por"] is not None
        assert len(det_ped2["historial"]) == 5  # Nuevo + Confirmado + Preparando + ListoRetiro + Entregado
        print("[OK] 31. Cotización -> PDV (detalle + conversión automática) y trazabilidad auditable de Pedidos Web (5 estados)")

        # 31b. Filtro solo_con_stock=true oculta productos con stock 0 en POS + Cache-Control CDN en catálogo web
        r_p0 = client.post(
            "/api/v1/productos",
            json={
                "nombre": "Producto Agotado Test",
                "id_categoria": prod["id_categoria"],
                "id_unidad_base": prod["id_unidad_base"],
                "precio_compra": "1.00",
                "precio_detalle": "2.00",
                "stock_actual": "0",
            },
            headers=admin_headers,
        )
        assert r_p0.status_code == 201, r_p0.text
        id_p0 = r_p0.json()["id_producto"]
        lista_stock = client.get("/api/v1/productos?solo_con_stock=true", headers=admin_headers).json()
        assert all(p["id_producto"] != id_p0 for p in lista_stock), "Producto con stock 0 apareció con solo_con_stock=true"
        lista_todos = client.get("/api/v1/productos?solo_con_stock=false", headers=admin_headers).json()
        assert any(p["id_producto"] == id_p0 for p in lista_todos)
        r_cat_web = client.get("/api/v1/web/catalogo")
        assert r_cat_web.status_code == 200 and "s-maxage=30" in (r_cat_web.headers.get("cache-control") or "")

        # 32. A-04: Rate limiting en /auth/login
        rate_limiter.reset()
        got_429 = False
        for _ in range(15):
            rl = client.post("/api/v1/auth/login", json={"usuario_nombre": "noexiste", "clave": "WrongPassword1!"})
            if rl.status_code == 429:
                got_429 = True
                break
        assert got_429, "Rate limiter no activó HTTP 429 en /auth/login"
        print("[OK] 32. Rate limiting activo en /auth/login (HTTP 429 confirmado)")

    engine.dispose()
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    print("\n=== TODAS LAS 32 PRUEBAS END-TO-END, FEL-SV DTE 2.0, WOMPI Y APPSEC PASARON AL 100% ===")


if __name__ == "__main__":
    run_e2e()

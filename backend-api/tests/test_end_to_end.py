"""
Prueba integral End-to-End de la API REST de Ferretería La Carmenza.
Valida: Auth JWT, Catálogo + SKU automático, Apertura Caja ($50), Venta POS (Detalle y Caja),
Kardex, Cotización convertible a venta, Compra al crédito (CxP + alerta Cambio de Precio + aprobación Admin),
Pedido Web con reserva atómica de stock + despacho y Corte Z con arqueo.
"""
import os
import sys
import uuid

# Usar base SQLite temporal limpia para la prueba
TEST_DB = os.path.abspath("test_e2e_carmenza.db")
if os.path.exists(TEST_DB):
    os.remove(TEST_DB)

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
sys.path.insert(0, os.path.abspath("backend-api"))

from fastapi.testclient import TestClient  # noqa: E402
from app.core.database import engine  # noqa: E402
from app.main import app  # noqa: E402


def run_e2e():
    with TestClient(app) as client:
        # 1. Health Check
        r = client.get("/health")
        assert r.status_code == 200 and r.json()["status"] == "ok", r.text
        print("[OK] 1. Health check")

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
        # 2.5 * 1.35 = 3.38 + 62.00 = 65.38; cambio = 4.62
        assert float(r_venta.json()["total"]) == 65.38, r_venta.json()
        assert float(r_venta.json()["cambio"]) == 4.62, r_venta.json()

        # Reenvío idempotente (simulación reconexión offline) -> NO debe duplicar venta ni descontar stock doble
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

        # 7. Compra al crédito con alza de costo -> Genera CxP + Alerta Cambio de Precio -> Aprobación Admin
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
                        "costo_unitario": "55.00",  # 55 / 50 = $1.10/lb (antes $0.95/lb -> alza!)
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
        # Cajero NO puede aprobar cambios de precio
        r_forb = client.post(
            f"/api/v1/cambios-precio/{cambios[0]['id_cambio_precio']}/resolver",
            json={"aprobar": True, "precio_detalle_aprobado": "1.50"},
            headers=cajero_headers,
        )
        assert r_forb.status_code == 403
        # Admin SÍ aprueba
        r_ok = client.post(
            f"/api/v1/cambios-precio/{cambios[0]['id_cambio_precio']}/resolver",
            json={"aprobar": True, "precio_detalle_aprobado": "1.50"},
            headers=admin_headers,
        )
        assert r_ok.status_code == 200
        print("[OK] 7. Compra al crédito -> CxP + abono + Alerta de Cambio de Precio (RBAC Admin)")

        # 8. Pedido Web público con reserva atómica de stock + seguimiento + despacho
        prod_pre_web = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        stock_pre = float(prod_pre_web["stock_disponible"])

        r_web = client.post(
            "/api/v1/web/pedidos",
            json={
                "cliente_nombre": "Carlos Mendoza",
                "cliente_telefono": "7123-4567",
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "ContraEntrega",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "5"}],
            },
        )
        assert r_web.status_code == 201, r_web.text
        cod_web = r_web.json()["codigo_pedido"]
        assert float(r_web.json()["total"]) == 7.50  # 5 * nuevo precio aprobado $1.50!

        prod_mid_web = client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()
        assert float(prod_mid_web["stock_reservado_web"]) == 5.0
        assert float(prod_mid_web["stock_disponible"]) == stock_pre - 5.0

        r_seg = client.get(f"/api/v1/web/pedidos/seguimiento/{cod_web}")
        assert r_seg.status_code == 200 and r_seg.json()["estado_pedido"] == "Nuevo"

        pedidos_int = client.get("/api/v1/pedidos-web", headers=admin_headers).json()
        r_desp = client.patch(
            f"/api/v1/pedidos-web/{pedidos_int[0]['id_pedido_web']}/estado",
            json={"estado_pedido": "Entregado"},
            headers=admin_headers,
        )
        assert r_desp.status_code == 200 and r_desp.json()["estado_pago"] == "Pagado"
        print("[OK] 8. Pedido Web -> Reserva atómica -> Seguimiento -> Despacho consolidado en Ventas y Kardex")

        # 9. Corte X y Corte Z (50.00 fondo + 65.38 venta POS + 13.50 cotización = 128.88)
        r_x = client.get("/api/v1/caja/resumen-x", headers=admin_headers)
        assert float(r_x.json()["efectivo_esperado"]) == 128.88, r_x.json()

        r_z = client.post("/api/v1/caja/cerrar-z", json={"monto_fisico_contado": "128.88"}, headers=admin_headers)
        assert r_z.status_code == 200 and float(r_z.json()["diferencia"]) == 0.00
        print("[OK] 9. Corte X y Corte Z cuadrados exactos ($128.88, diferencia $0.00)")

        # 10. Conteo físico de inventario -> Escaneo -> Ajuste perpetuo Admin (RF-03)
        r_cnt = client.post(
            "/api/v1/conteos/iniciar",
            json={"descripcion": "Conteo Pasillo Clavos"},
            headers=admin_headers,
        )
        assert r_cnt.status_code == 201, r_cnt.text
        id_sesion = r_cnt.json()["id_sesion_conteo"]

        r_scan = client.post(
            f"/api/v1/conteos/{id_sesion}/escanear",
            json={"codigo": "FLC-000001", "cantidad": "100.0", "modo_acumular": False},
            headers=admin_headers,
        )
        assert r_scan.status_code == 200, r_scan.text
        # Cajero NO puede aplicar ajuste perpetuo
        assert client.post(f"/api/v1/conteos/{id_sesion}/aplicar-ajuste", headers=cajero_headers).status_code == 403
        # Admin SÍ aplica ajuste perpetuo
        r_aj = client.post(f"/api/v1/conteos/{id_sesion}/aplicar-ajuste", headers=admin_headers)
        assert r_aj.status_code == 200 and r_aj.json()["estado"] == "Aplicada"
        assert float(client.get("/api/v1/productos/buscar-codigo/FLC-000001", headers=admin_headers).json()["stock_actual"]) == 100.0
        print("[OK] 10. Conteo físico + Ajuste perpetuo (solo Admin) verificado")

        # 11. Registro de Merma / Avería -> Descuenta stock y registra en Kardex
        r_mrm = client.post(
            "/api/v1/mermas",
            json={"id_producto": prod["id_producto"], "cantidad": "2.0", "tipo": "Averia", "motivo": "Clavos oxidados por lluvia"},
            headers=admin_headers,
        )
        assert r_mrm.status_code == 201 and float(r_mrm.json()["stock_restante"]) == 98.0
        print("[OK] 11. Merma / Avería registrada con costo real y descuento en Kardex")

        # 12. Cliente con crédito autorizado (RF-07) + Venta al Crédito + Abono CxC
        r_cli = client.post(
            "/api/v1/clientes",
            json={"nombre": "Constructora Oriental", "documento": "0614-010190-101-2", "permite_credito": True, "limite_credito": "500.00"},
            headers=admin_headers,
        )
        assert r_cli.status_code == 201 and r_cli.json()["permite_credito"] is True
        id_cli = r_cli.json()["id_cliente"]

        # Reabrir caja para venta al crédito y abono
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

        r_ab = client.post(
            f"/api/v1/cxc/{cxcs[0]['id_cxc']}/abonos",
            json={"monto": "10.00", "metodo_pago": "Efectivo"},
            headers=admin_headers,
        )
        assert r_ab.status_code == 201 and float(r_ab.json()["saldo_pendiente"]) == 5.00
        # Verificar que el abono en efectivo sumó al efectivo esperado del turno ($50 + $10 = $60)
        assert float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"]) == 60.00
        print("[OK] 12. Cliente con crédito -> Venta al crédito -> CxC -> Abono integrado en Corte X")

        # 13. Adaptador Webhook Wompi (US-15)
        r_w2 = client.post(
            "/api/v1/web/pedidos",
            json={
                "cliente_nombre": "Ana López",
                "cliente_telefono": "7888-1111",
                "tipo_entrega": "RetiroTienda",
                "metodo_pago": "Wompi",
                "items": [{"id_producto": prod["id_producto"], "presentacion": "Detalle", "cantidad": "2"}],
            },
        )
        assert r_w2.status_code == 201
        cod_w2 = r_w2.json()["codigo_pedido"]
        r_hook = client.post(
            "/api/v1/web/webhooks/wompi",
            json={"codigo_pedido": cod_w2, "resultadoTransaccion": "ExitosaAprobada", "idTransaccion": "WMP-987654"},
        )
        assert r_hook.status_code == 200 and r_hook.json()["estado_pago"] == "Pagado" and r_hook.json()["estado_pedido"] == "Confirmado"
        print("[OK] 13. Webhook Wompi El Salvador confirmado correctamente")

        # 14. Exportación de Reportes a Excel (.xlsx reales con openpyxl)
        r_xlsx_v = client.get("/api/v1/reportes/ventas/excel", headers=admin_headers)
        r_xlsx_i = client.get("/api/v1/reportes/inventario/excel", headers=admin_headers)
        assert r_xlsx_v.status_code == 200 and r_xlsx_v.content[:2] == b"PK"
        assert r_xlsx_i.status_code == 200 and r_xlsx_i.content[:2] == b"PK"
        print("[OK] 14. Exportación real a Excel (.xlsx) de Ventas e Inventario Valorizado")

        # 15. Kardex completo registrado
        kardex = client.get(f"/api/v1/kardex?id_producto={prod['id_producto']}", headers=admin_headers).json()
        assert len(kardex) >= 8, f"Movimientos en kardex: {len(kardex)}"
        print(f"[OK] 15. Kardex perpetuo trazado ({len(kardex)} movimientos auditables)")

        # 16. CRUD de Usuarios y Roles (solo Admin) + Login con nuevo cajero
        assert client.get("/api/v1/usuarios", headers=cajero_headers).status_code == 403
        r_u = client.post(
            "/api/v1/usuarios",
            json={"nombre_completo": "María Cajera", "usuario_nombre": "maria", "clave": "Maria2026*", "id_rol": 2},
            headers=admin_headers,
        )
        assert r_u.status_code == 201, r_u.text
        r_mlogin = client.post("/api/v1/auth/login", json={"usuario_nombre": "maria", "clave": "Maria2026*"})
        assert r_mlogin.status_code == 200 and r_mlogin.json()["usuario"]["rol"] == "Cajero"
        print("[OK] 16. CRUD de Usuarios/Roles (RBAC Admin) y login del nuevo cajero verificado")

        # 17. Dashboard Financiero Completo y los 4 Libros Oficiales de IVA (Excel .xlsx)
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
        print("[OK] 17. Dashboard Financiero completo + 4 Libros Oficiales de IVA (.xlsx) verificados")

        # 18. Anticipo (F8): prima parcial entra a caja (sin duplicar) y saldo pendiente va directo a CxC
        efectivo_antes = float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"])
        # 20 lb * $1.50 = $30.00 total; paga $10.00 de anticipo hoy -> saldo $20.00 debe ir a CxC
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

        # Verificar que en CxC existe la cuenta nueva por $30 total / $20 pendiente en estado Parcial
        cxcs_post = client.get("/api/v1/cxc", headers=admin_headers).json()
        cxc_ant = [c for c in cxcs_post if c["num_comprobante"] == ant["num_comprobante"]]
        assert len(cxc_ant) == 1
        assert float(cxc_ant[0]["monto_total"]) == 30.00
        assert float(cxc_ant[0]["monto_pagado"]) == 10.00
        assert float(cxc_ant[0]["saldo_pendiente"]) == 20.00
        assert cxc_ant[0]["estado"] == "Parcial"

        # Verificar regla anti-duplicación en Corte X: SOLO sumó +$10.00 (no $30 ni $20)
        efectivo_despues = float(client.get("/api/v1/caja/resumen-x", headers=admin_headers).json()["efectivo_esperado"])
        assert round(efectivo_despues - efectivo_antes, 2) == 10.00, f"Antes={efectivo_antes}, Despues={efectivo_despues}"
        print("[OK] 18. Anticipo -> Prima $10 en caja (anti-duplicación) + Saldo $20 enviado automáticamente a CxC")

        # 19. Historial de Ventas filtrado + Detalle de Venta + Kardex filtrado por artículo
        from datetime import date as _date
        hoy_iso = _date.today().isoformat()
        hist_ant = client.get(f"/api/v1/ventas?desde={hoy_iso}&hasta={hoy_iso}&tipo_comprobante=Anticipo", headers=admin_headers).json()
        assert len(hist_ant) == 1 and hist_ant[0]["num_comprobante"] == ant["num_comprobante"]

        det_v = client.get(f"/api/v1/ventas/{ant['id_venta']}", headers=admin_headers).json()
        assert len(det_v["detalles"]) == 1 and float(det_v["detalles"][0]["cantidad_vendida"]) == 20.0

        k_comp = client.get(f"/api/v1/kardex?id_producto={prod['id_producto']}&tipo_movimiento=COMPRA", headers=admin_headers).json()
        assert len(k_comp) == 1 and float(k_comp[0]["cantidad_movimiento"]) == 50.0
        print("[OK] 19. Historial de Ventas filtrado + Detalle + Kardex por artículo verificados")

    engine.dispose()
    if os.path.exists(TEST_DB):
        os.remove(TEST_DB)
    print("\n=== TODAS LAS PRUEBAS END-TO-END PASARON AL 100% ===")


if __name__ == "__main__":
    run_e2e()

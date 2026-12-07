-- =============================================================================
-- FERRETERÍA LA CARMENZA — ERP / POS / API REST / E-COMMERCE
-- Script 03: Vistas de Consulta Rápida y Reportes Gerenciales (MySQL 8.0)
-- =============================================================================

USE `ferreteria_la_carmenza`;

-- 1. Catálogo Operativo con Stock Disponible Real (descontando reservas web)
CREATE OR REPLACE VIEW `vw_productos_disponibles` AS
SELECT
  p.id_producto,
  p.sku_interno,
  COALESCE(p.codigo_barras, p.sku_interno) AS codigo_escaneo,
  p.nombre,
  p.slug,
  c.id_categoria,
  c.nombre AS categoria,
  m.id_marca,
  COALESCE(m.nombre, 'Genérica') AS marca,
  ub.nombre AS unidad_base,
  ub.abreviatura AS unidad_base_abrev,
  ue.nombre AS unidad_empaque,
  ue.abreviatura AS unidad_empaque_abrev,
  p.es_granel,
  p.cantidad_por_empaque,
  p.precio_compra,
  p.precio_detalle,
  p.precio_caja,
  p.precio_mayoreo,
  p.stock_actual,
  p.stock_reservado_web,
  ROUND(p.stock_actual - p.stock_reservado_web, 3) AS stock_disponible,
  p.stock_minimo,
  CASE
    WHEN (p.stock_actual - p.stock_reservado_web) <= 0 THEN 'AGOTADO'
    WHEN (p.stock_actual - p.stock_reservado_web) <= p.stock_minimo THEN 'STOCK_BAJO'
    ELSE 'NORMAL'
  END AS estado_stock,
  p.imagen_principal_url,
  p.es_destacado,
  p.visible_web,
  p.estado
FROM productos p
INNER JOIN categorias c ON c.id_categoria = p.id_categoria
INNER JOIN unidades_medida ub ON ub.id_unidad = p.id_unidad_base
LEFT JOIN marcas m ON m.id_marca = p.id_marca
LEFT JOIN unidades_medida ue ON ue.id_unidad = p.id_unidad_empaque
WHERE p.estado = 1;

-- 2. Alertas de Reposición (Stock Disponible <= Stock Mínimo; default 3 uds)
CREATE OR REPLACE VIEW `vw_alertas_stock_bajo` AS
SELECT *
FROM vw_productos_disponibles
WHERE stock_disponible <= stock_minimo
ORDER BY stock_disponible ASC, nombre ASC;

-- 3. Cuentas por Pagar (CxP) Pendientes a Proveedores con Días de Vencimiento
CREATE OR REPLACE VIEW `vw_cxp_pendientes` AS
SELECT
  cxp.id_cxp,
  cxp.id_compra,
  co.numero_factura,
  pr.id_proveedor,
  pr.nombre AS proveedor,
  pr.telefono AS telefono_proveedor,
  cxp.monto_total,
  cxp.monto_pagado,
  cxp.saldo_pendiente,
  cxp.fecha_emision,
  cxp.fecha_vencimiento,
  DATEDIFF(CURDATE(), cxp.fecha_vencimiento) AS dias_mora,
  CASE
    WHEN cxp.fecha_vencimiento < CURDATE() THEN 'VENCIDA'
    WHEN DATEDIFF(cxp.fecha_vencimiento, CURDATE()) <= 5 THEN 'POR_VENCER'
    ELSE 'VIGENTE'
  END AS alerta_vencimiento,
  cxp.estado
FROM cuentas_por_pagar cxp
INNER JOIN compras co ON co.id_compra = cxp.id_compra
INNER JOIN proveedores pr ON pr.id_proveedor = cxp.id_proveedor
WHERE cxp.estado IN ('Pendiente', 'Parcial')
ORDER BY cxp.fecha_vencimiento ASC;

-- 4. Cuentas por Cobrar (CxC) Pendientes (módulo listo si habilitan clientes)
CREATE OR REPLACE VIEW `vw_cxc_pendientes` AS
SELECT
  cxc.id_cxc,
  cxc.id_venta,
  v.num_comprobante,
  cl.id_cliente,
  cl.nombre AS cliente,
  cl.telefono,
  cxc.monto_total,
  cxc.monto_pagado,
  cxc.saldo_pendiente,
  cxc.fecha_emision,
  cxc.fecha_vencimiento,
  DATEDIFF(CURDATE(), cxc.fecha_vencimiento) AS dias_mora,
  cxc.estado
FROM cuentas_por_cobrar cxc
INNER JOIN ventas v ON v.id_venta = cxc.id_venta
INNER JOIN clientes cl ON cl.id_cliente = cxc.id_cliente
WHERE cxc.estado IN ('Pendiente', 'Parcial')
ORDER BY cxc.fecha_vencimiento ASC;

-- 5. Resumen Diario de Ventas y Utilidad Bruta Real
CREATE OR REPLACE VIEW `vw_resumen_ventas_diarias` AS
SELECT
  DATE(v.fecha_hora) AS fecha,
  COUNT(DISTINCT v.id_venta) AS cantidad_ventas,
  ROUND(SUM(v.total), 2) AS ingresos_brutos,
  ROUND(SUM(v.subtotal), 2) AS ingresos_netos,
  ROUND(SUM(v.impuesto), 2) AS iva_total,
  ROUND(SUM(dv_agg.costo_venta_total), 2) AS costo_mercaderia,
  ROUND(SUM(v.total) - SUM(dv_agg.costo_venta_total), 2) AS utilidad_bruta
FROM ventas v
INNER JOIN (
  SELECT
    id_venta,
    SUM(cantidad_unidades_base * costo_unitario_base) AS costo_venta_total
  FROM detalle_ventas
  GROUP BY id_venta
) dv_agg ON dv_agg.id_venta = v.id_venta
WHERE v.estado = 'Completada'
GROUP BY DATE(v.fecha_hora)
ORDER BY fecha DESC;

-- 6. Bandeja de Cambios de Precio Pendientes de Autorización Admin
CREATE OR REPLACE VIEW `vw_cambios_precio_pendientes` AS
SELECT
  cp.id_cambio_precio,
  p.sku_interno,
  p.nombre AS producto,
  cp.costo_anterior,
  cp.costo_nuevo,
  ROUND(cp.costo_nuevo - cp.costo_anterior, 4) AS variacion_costo,
  cp.precio_detalle_anterior,
  cp.precio_detalle_sugerido,
  cp.precio_caja_anterior,
  u.nombre_completo AS solicitado_por,
  cp.fecha_solicitud
FROM cambios_precios cp
INNER JOIN productos p ON p.id_producto = cp.id_producto
INNER JOIN usuarios u ON u.id_usuario = cp.id_usuario_solicita
WHERE cp.estado = 'Pendiente'
ORDER BY cp.fecha_solicitud DESC;

-- 7. Bandeja de Pedidos Web Pendientes de Gestión / Despacho
CREATE OR REPLACE VIEW `vw_pedidos_web_pendientes` AS
SELECT
  pw.id_pedido_web,
  pw.codigo_pedido,
  pw.cliente_nombre,
  pw.cliente_telefono,
  pw.tipo_entrega,
  pw.metodo_pago,
  pw.total,
  pw.estado_pago,
  pw.estado_pedido,
  COUNT(dpw.id_detalle_web) AS lineas_productos,
  pw.fecha_creacion
FROM pedidos_web pw
LEFT JOIN detalle_pedidos_web dpw ON dpw.id_pedido_web = pw.id_pedido_web
WHERE pw.estado_pedido NOT IN ('Entregado', 'Cancelado')
GROUP BY pw.id_pedido_web
ORDER BY pw.fecha_creacion ASC;

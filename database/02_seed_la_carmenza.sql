-- =============================================================================
-- FERRETERÍA LA CARMENZA — ERP / POS / API REST / E-COMMERCE
-- Script 02: Datos Semilla Oficiales (Levantamiento 23/11/2026)
-- =============================================================================

USE `ferreteria_la_carmenza`;
SET NAMES utf8mb4;

-- 1. Roles del sistema
INSERT IGNORE INTO `roles` (`id_rol`, `nombre`, `descripcion`, `estado`) VALUES
  (1, 'Admin',  'Administrador total: costos, precios, compras, anulaciones, ajustes de inventario y reportes', 1),
  (2, 'Cajero', 'Operación de punto de venta, cotizaciones, apertura/cierre de caja y despacho web', 1),
  (3, 'Bodega', 'Recepción de mercadería, conteos físicos de inventario y preparación de pedidos', 1);

-- 2. Usuarios Iniciales (Admin: "Admin2026*", Cajero: "Cajero2026*" — CAMBIAR en producción)
INSERT IGNORE INTO `usuarios` (`id_usuario`, `nombre_completo`, `usuario_nombre`, `correo`, `clave_hash`, `id_rol`, `estado`) VALUES
  (1, 'Claudia Carolina Araujo Márquez', 'admin',  'admin@ferreterialacarmenza.com', '$2b$12$n.nh7OlnRD00nk914ZNmmerhSmm5GVm8D/gGAd68RYz1u.LoUwyvS', 1, 1),
  (2, 'Caja Mostrador Principal',        'cajero', 'caja@ferreterialacarmenza.com',  '$2b$12$m87VkZuhx5RFp19dDl.8/OPBN/q1IKG/B.ZbZAtsaZhzOYDVr3tje', 2, 1);

-- 3. Configuración Inicial de Ferretería La Carmenza
INSERT INTO `configuracion_negocio` (
  `id_configuracion`,
  `nombre_comercial`,
  `razon_social`,
  `direccion`,
  `horario_atencion`,
  `simbolo_moneda`,
  `porcentaje_iva`,
  `margen_ganancia_default`,
  `fondo_inicial_default`,
  `stock_minimo_default`,
  `max_descuento_cajero_pct`,
  `dias_vigencia_cotizacion`,
  `habilitar_cxc`,
  `habilitar_dte`,
  `ancho_ticket_mm`,
  `mensaje_pie_ticket`,
  `tiempo_preparacion_pickup`,
  `wompi_habilitado`,
  `wompi_ambiente`
) VALUES (
  1,
  'Ferretería La Carmenza',
  'Claudia Carolina Araujo Márquez',
  'Carretera Ruta Militar, Lote 1, Sección B, Entrada Colonia La Carmenza',
  'Lunes a Viernes: 7:00 AM - 5:00 PM | Sábados: 7:00 AM - 12:00 MD',
  '$',
  13.00,
  30.00,
  50.00,
  3.000,
  10.00,
  7,
  0,
  0,
  80,
  '¡Gracias por su compra en Ferretería La Carmenza! Calidad y servicio para su obra.',
  '1 a 2 horas hábiles',
  0,
  'PRUEBAS'
) ON DUPLICATE KEY UPDATE
  `nombre_comercial` = VALUES(`nombre_comercial`),
  `razon_social`     = VALUES(`razon_social`),
  `direccion`        = VALUES(`direccion`),
  `horario_atencion` = VALUES(`horario_atencion`);

-- 4. Las 13 Categorías Confirmadas por la Propietaria
INSERT IGNORE INTO `categorias` (`nombre`, `slug`, `descripcion`, `icono`, `orden_web`, `estado`) VALUES
  ('Herramientas Manuales',                 'herramientas-manuales',                 'Martillos, llaves, destornilladores, alicates y medición', 'bi-wrench',             1,  1),
  ('Herramientas Eléctricas e Inalámbricas','herramientas-electricas-inalambricas',  'Taladros, pulidoras, sierras, esmeriles y baterías',       'bi-lightning-charge',   2,  1),
  ('Pintura y Accesorios',                  'pintura-y-accesorios',                  'Pinturas de agua/aceite, brochas, rodillos, solventes',    'bi-brush',              3,  1),
  ('PVC',                                   'pvc',                                   'Tuberías, codos, tees, uniones y pegamentos PVC',          'bi-diagram-3',          4,  1),
  ('Cementos y Adhesivos',                  'cementos-y-adhesivos',                  'Cemento gris/blanco, porcelana, pegamentos y selladores',  'bi-bricks',             5,  1),
  ('Plásticos',                             'plasticos',                             'Polietileno, mangueras, baldes, cajas y lonas plásticas',  'bi-box-seam',           6,  1),
  ('Madera',                                'madera',                                'Reglas, cuartones, tablas, plywood y derivados de madera', 'bi-tree',               7,  1),
  ('Lámina',                                'lamina',                                'Láminas galvanizadas, zinc-alum, traslúcidas y capotes',   'bi-layers',             8,  1),
  ('Estructuras Metálicas',                 'estructuras-metalicas',                 'Polines, ángulos, tubos industriales y hierro corrugado',  'bi-grid-3x3',           9,  1),
  ('Tornillería',                           'tornilleria',                           'Tornillos para madera, lámina, pernos, tuercas y arandelas','bi-nut',               10, 1),
  ('Clavos',                                'clavos',                                'Clavos corrientes, acero, techo y grapas por libra o caja','bi-hammer',             11, 1),
  ('Alambres',                              'alambres',                              'Alambre de amarre, galvanizado, púas y mallas',            'bi-bezier2',            12, 1),
  ('Grifería',                              'griferia',                              'Chorros, llaves de paso, mezcladoras, duchas y válvulas',  'bi-droplet',            13, 1);

-- 5. Las 8 Unidades de Medida Ferreteras Confirmadas
INSERT IGNORE INTO `unidades_medida` (`nombre`, `abreviatura`, `permite_decimales`, `estado`) VALUES
  ('Unidad',     'UND', 0, 1),
  ('Caja',       'CAJ', 0, 1),
  ('Libra',      'LB',  1, 1),
  ('Yarda',      'YD',  1, 1),
  ('Vara',       'VR',  1, 1),
  ('Metro',      'M',   1, 1),
  ('Centímetro', 'CM',  1, 1),
  ('Quintal',    'QQ',  1, 1);

-- 6. Marcas Ferreteras Base
INSERT IGNORE INTO `marcas` (`nombre`, `estado`) VALUES
  ('Genérica',        1),
  ('Truper',          1),
  ('Pretul',          1),
  ('Stanley',         1),
  ('DeWalt',          1),
  ('Bosch',           1),
  ('Sherwin-Williams',1),
  ('Sur',             1),
  ('Amanco',          1),
  ('Holcim',          1);

-- 7. Cliente Genérico Obligatorio para Ventas de Mostrador (Contado)
INSERT IGNORE INTO `clientes` (`id_cliente`, `nombre`, `tipo_documento`, `permite_credito`, `limite_credito`, `estado`) VALUES
  (1, 'Consumidor Final', 'ConsumidorFinal', 0, 0.00, 1);

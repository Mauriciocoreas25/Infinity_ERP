-- =============================================================================
-- FERRETERÍA LA CARMENZA — ERP / POS / API REST / E-COMMERCE
-- Script 01: Esquema Relacional Normalizado (3FN) para MySQL 8.0 (InnoDB)
-- Equipo ITCA-FEPADE (MEGATEC La Unión) | Basado en Blueprint Maestro Unificado
-- =============================================================================

CREATE DATABASE IF NOT EXISTS `ferreteria_la_carmenza`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `ferreteria_la_carmenza`;

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- =============================================================================
-- BLOQUE A: SEGURIDAD, AUDITORÍA Y CONFIGURACIÓN (4 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `roles` (
  `id_rol`        INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre`        VARCHAR(50)  NOT NULL,
  `descripcion`   VARCHAR(200) NULL,
  `estado`        TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_rol`),
  UNIQUE KEY `uq_roles_nombre` (`nombre`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `usuarios` (
  `id_usuario`      INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre_completo` VARCHAR(120) NOT NULL,
  `usuario_nombre`  VARCHAR(50)  NOT NULL,
  `correo`          VARCHAR(150) NULL,
  `clave_hash`      VARCHAR(255) NOT NULL,
  `id_rol`          INT UNSIGNED NOT NULL,
  `estado`          TINYINT(1)   NOT NULL DEFAULT 1,
  `fecha_creacion`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `ultimo_acceso`   DATETIME     NULL,
  PRIMARY KEY (`id_usuario`),
  UNIQUE KEY `uq_usuarios_usuario_nombre` (`usuario_nombre`),
  UNIQUE KEY `uq_usuarios_correo` (`correo`),
  KEY `idx_usuarios_rol` (`id_rol`),
  CONSTRAINT `fk_usuarios_rol` FOREIGN KEY (`id_rol`) REFERENCES `roles` (`id_rol`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `configuracion_negocio` (
  `id_configuracion`          TINYINT UNSIGNED NOT NULL DEFAULT 1,
  `nombre_comercial`          VARCHAR(150)  NOT NULL,
  `razon_social`              VARCHAR(150)  NOT NULL,
  `nit`                       VARCHAR(25)   NULL,
  `nrc`                       VARCHAR(25)   NULL,
  `giro`                      VARCHAR(200)  NULL,
  `direccion`                 VARCHAR(300)  NOT NULL,
  `telefono`                  VARCHAR(25)   NULL,
  `whatsapp_pedidos`          VARCHAR(25)   NULL,
  `correo`                    VARCHAR(150)  NULL,
  `horario_atencion`          VARCHAR(150)  NULL,
  `logo_url`                  VARCHAR(500)  NULL,
  -- Parámetros financieros y POS
  `simbolo_moneda`            VARCHAR(10)   NOT NULL DEFAULT '$',
  `porcentaje_iva`            DECIMAL(5,2)  NOT NULL DEFAULT 13.00,
  `margen_ganancia_default`   DECIMAL(5,2)  NOT NULL DEFAULT 30.00,
  `fondo_inicial_default`     DECIMAL(18,2) NOT NULL DEFAULT 50.00,
  `stock_minimo_default`      DECIMAL(18,3) NOT NULL DEFAULT 3.000,
  `max_descuento_cajero_pct`  DECIMAL(5,2)  NOT NULL DEFAULT 10.00,
  `dias_vigencia_cotizacion`  SMALLINT UNSIGNED NOT NULL DEFAULT 7,
  `habilitar_cxc`             TINYINT(1)    NOT NULL DEFAULT 0,
  `habilitar_dte`             TINYINT(1)    NOT NULL DEFAULT 0,
  -- Impresión térmica
  `impresora_termica_nombre`  VARCHAR(150)  NULL,
  `ancho_ticket_mm`           SMALLINT UNSIGNED NOT NULL DEFAULT 80,
  `cortar_papel`              TINYINT(1)    NOT NULL DEFAULT 1,
  `abrir_gaveta`              TINYINT(1)    NOT NULL DEFAULT 1,
  `mensaje_pie_ticket`        VARCHAR(300)  NULL,
  -- E-Commerce y pagos
  `tarifa_envio_local`        DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `monto_envio_gratis`        DECIMAL(18,2) NULL,
  `tiempo_preparacion_pickup` VARCHAR(100)  NULL DEFAULT '1 a 2 horas hábiles',
  `banco_transferencia`       VARCHAR(100)  NULL,
  `numero_cuenta_banco`       VARCHAR(60)   NULL,
  `titular_cuenta_banco`      VARCHAR(150)  NULL,
  `wompi_habilitado`          TINYINT(1)    NOT NULL DEFAULT 0,
  `wompi_ambiente`            ENUM('PRUEBAS','PRODUCCION') NOT NULL DEFAULT 'PRUEBAS',
  `fecha_actualizacion`       DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_configuracion`),
  CONSTRAINT `chk_config_single_row` CHECK (`id_configuracion` = 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `bitacora_auditoria` (
  `id_bitacora`  BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_usuario`   INT UNSIGNED    NULL,
  `modulo`       VARCHAR(60)     NOT NULL,
  `accion`       VARCHAR(60)     NOT NULL,
  `entidad`      VARCHAR(60)     NOT NULL,
  `id_registro`  VARCHAR(60)     NULL,
  `detalle_json` JSON            NULL,
  `ip_origen`    VARCHAR(45)     NULL,
  `fecha_hora`   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_bitacora`),
  KEY `idx_bitacora_fecha` (`fecha_hora`),
  KEY `idx_bitacora_modulo` (`modulo`, `accion`),
  KEY `idx_bitacora_usuario` (`id_usuario`),
  CONSTRAINT `fk_bitacora_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- BLOQUE B: CATÁLOGO MAESTRO FERRETERO E INVENTARIO (7 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `categorias` (
  `id_categoria` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre`       VARCHAR(100) NOT NULL,
  `slug`         VARCHAR(120) NOT NULL,
  `descripcion`  VARCHAR(255) NULL,
  `icono`        VARCHAR(60)  NULL,
  `orden_web`    SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `estado`       TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_categoria`),
  UNIQUE KEY `uq_categorias_nombre` (`nombre`),
  UNIQUE KEY `uq_categorias_slug` (`slug`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `marcas` (
  `id_marca` INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre`   VARCHAR(100) NOT NULL,
  `estado`   TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_marca`),
  UNIQUE KEY `uq_marcas_nombre` (`nombre`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `unidades_medida` (
  `id_unidad`         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre`            VARCHAR(40)  NOT NULL,
  `abreviatura`       VARCHAR(15)  NOT NULL,
  `permite_decimales` TINYINT(1)   NOT NULL DEFAULT 0,
  `estado`            TINYINT(1)   NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_unidad`),
  UNIQUE KEY `uq_unidades_nombre` (`nombre`),
  UNIQUE KEY `uq_unidades_abreviatura` (`abreviatura`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `proveedores` (
  `id_proveedor`    INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `nombre`          VARCHAR(150) NOT NULL,
  `nit`             VARCHAR(25)  NULL,
  `nrc`             VARCHAR(25)  NULL,
  `contacto_nombre` VARCHAR(120) NULL,
  `telefono`        VARCHAR(25)  NULL,
  `correo`          VARCHAR(150) NULL,
  `direccion`       VARCHAR(300) NULL,
  `dias_credito`    SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  `estado`          TINYINT(1)   NOT NULL DEFAULT 1,
  `fecha_creacion`  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_proveedor`),
  KEY `idx_proveedores_nombre` (`nombre`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `productos` (
  `id_producto`              INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `sku_interno`              VARCHAR(50)   NOT NULL,
  `codigo_barras`            VARCHAR(50)   NULL,
  `nombre`                   VARCHAR(180)  NOT NULL,
  `slug`                     VARCHAR(200)  NOT NULL,
  `descripcion`              TEXT          NULL,
  `especificaciones_tecnicas` TEXT         NULL,
  `id_categoria`             INT UNSIGNED  NOT NULL,
  `id_marca`                 INT UNSIGNED  NULL,
  `id_proveedor_principal`   INT UNSIGNED  NULL,
  -- Unidades y fraccionamiento dual (Detalle vs. Caja/Empaque)
  `id_unidad_base`           INT UNSIGNED  NOT NULL,
  `id_unidad_empaque`        INT UNSIGNED  NULL,
  `es_granel`                TINYINT(1)    NOT NULL DEFAULT 0,
  `cantidad_por_empaque`     DECIMAL(18,3) NULL,
  -- Costos y precios (DECIMAL 18,4 para precisión contable)
  `precio_compra`            DECIMAL(18,4) NOT NULL DEFAULT 0.0000,
  `precio_detalle`           DECIMAL(18,4) NOT NULL DEFAULT 0.0000,
  `precio_caja`              DECIMAL(18,4) NULL,
  `precio_mayoreo`           DECIMAL(18,4) NULL,
  `cantidad_minima_mayoreo`  DECIMAL(18,3) NULL,
  -- Inventario perpetuo (expresado en id_unidad_base)
  `stock_actual`             DECIMAL(18,3) NOT NULL DEFAULT 0.000,
  `stock_reservado_web`      DECIMAL(18,3) NOT NULL DEFAULT 0.000,
  `stock_minimo`             DECIMAL(18,3) NOT NULL DEFAULT 3.000,
  -- E-Commerce y estado
  `imagen_principal_url`     VARCHAR(500)  NULL,
  `es_destacado`             TINYINT(1)    NOT NULL DEFAULT 0,
  `visible_web`              TINYINT(1)    NOT NULL DEFAULT 1,
  `estado`                   TINYINT(1)    NOT NULL DEFAULT 1,
  `fecha_creacion`           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_actualizacion`      DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_producto`),
  UNIQUE KEY `uq_productos_sku` (`sku_interno`),
  UNIQUE KEY `uq_productos_codigo_barras` (`codigo_barras`),
  UNIQUE KEY `uq_productos_slug` (`slug`),
  KEY `idx_productos_categoria` (`id_categoria`),
  KEY `idx_productos_marca` (`id_marca`),
  KEY `idx_productos_web_destacado` (`visible_web`, `es_destacado`, `estado`),
  KEY `idx_productos_sync` (`fecha_actualizacion`),
  FULLTEXT KEY `ft_productos_busqueda` (`nombre`, `descripcion`),
  CONSTRAINT `chk_productos_precios` CHECK (`precio_compra` >= 0 AND `precio_detalle` >= 0),
  CONSTRAINT `chk_productos_stock_reservado` CHECK (`stock_reservado_web` >= 0),
  CONSTRAINT `chk_productos_empaque` CHECK (`cantidad_por_empaque` IS NULL OR `cantidad_por_empaque` > 0),
  CONSTRAINT `fk_productos_categoria` FOREIGN KEY (`id_categoria`) REFERENCES `categorias` (`id_categoria`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_productos_marca` FOREIGN KEY (`id_marca`) REFERENCES `marcas` (`id_marca`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_productos_proveedor` FOREIGN KEY (`id_proveedor_principal`) REFERENCES `proveedores` (`id_proveedor`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_productos_unidad_base` FOREIGN KEY (`id_unidad_base`) REFERENCES `unidades_medida` (`id_unidad`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_productos_unidad_empaque` FOREIGN KEY (`id_unidad_empaque`) REFERENCES `unidades_medida` (`id_unidad`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `producto_imagenes` (
  `id_imagen`    INT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_producto`  INT UNSIGNED NOT NULL,
  `url_imagen`   VARCHAR(500) NOT NULL,
  `es_principal` TINYINT(1)   NOT NULL DEFAULT 0,
  `orden`        SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (`id_imagen`),
  KEY `idx_prod_img_producto` (`id_producto`),
  CONSTRAINT `fk_prod_img_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `promociones` (
  `id_promocion`         INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `nombre`               VARCHAR(150)  NOT NULL,
  `id_producto`          INT UNSIGNED  NOT NULL,
  `tipo_promocion`       ENUM('Porcentaje','PrecioEspecial','Volumen') NOT NULL DEFAULT 'Porcentaje',
  `cantidad_minima`      DECIMAL(18,3) NOT NULL DEFAULT 1.000,
  `porcentaje_descuento` DECIMAL(5,2)  NULL DEFAULT 0.00,
  `precio_promocional`   DECIMAL(18,4) NULL,
  `fecha_inicio`         DATETIME      NOT NULL,
  `fecha_fin`            DATETIME      NOT NULL,
  `aplica_web`           TINYINT(1)    NOT NULL DEFAULT 1,
  `aplica_pos`           TINYINT(1)    NOT NULL DEFAULT 1,
  `activa`               TINYINT(1)    NOT NULL DEFAULT 1,
  PRIMARY KEY (`id_promocion`),
  KEY `idx_promociones_vigencia` (`id_producto`, `activa`, `fecha_inicio`, `fecha_fin`),
  CONSTRAINT `fk_promociones_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `kardex_inventario` (
  `id_kardex`            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_producto`          INT UNSIGNED    NOT NULL,
  `id_usuario`           INT UNSIGNED    NULL,
  `tipo_movimiento`      ENUM(
    'COMPRA','VENTA_POS','VENTA_WEB','ANULACION_VENTA',
    'MERMA','AJUSTE_CONTEO','AJUSTE_MANUAL','RESERVA_WEB','LIBERACION_WEB'
  ) NOT NULL,
  `referencia_documento` VARCHAR(60)     NULL,
  `cantidad_movimiento`  DECIMAL(18,3)   NOT NULL,
  `costo_unitario`       DECIMAL(18,4)   NOT NULL DEFAULT 0.0000,
  `saldo_anterior`       DECIMAL(18,3)   NOT NULL,
  `saldo_resultante`     DECIMAL(18,3)   NOT NULL,
  `observacion`          VARCHAR(300)    NULL,
  `fecha_hora`           DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_kardex`),
  KEY `idx_kardex_producto_fecha` (`id_producto`, `fecha_hora`),
  KEY `idx_kardex_tipo` (`tipo_movimiento`),
  CONSTRAINT `fk_kardex_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_kardex_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- BLOQUE C: COMPRAS, CXP Y AUDITORÍA DE CAMBIOS DE PRECIO (5 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `compras` (
  `id_compra`      INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_proveedor`   INT UNSIGNED  NOT NULL,
  `id_usuario`     INT UNSIGNED  NOT NULL,
  `numero_factura` VARCHAR(60)   NOT NULL,
  `tipo_documento` ENUM('CCF','Factura','Recibo') NOT NULL DEFAULT 'CCF',
  `condicion_pago` ENUM('Contado','Credito')      NOT NULL DEFAULT 'Contado',
  `subtotal`       DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `iva`            DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total`          DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `estado`         ENUM('Completada','Anulada')   NOT NULL DEFAULT 'Completada',
  `observaciones`  VARCHAR(300)  NULL,
  `fecha_compra`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_compra`),
  KEY `idx_compras_proveedor` (`id_proveedor`),
  KEY `idx_compras_fecha` (`fecha_compra`),
  CONSTRAINT `fk_compras_proveedor` FOREIGN KEY (`id_proveedor`) REFERENCES `proveedores` (`id_proveedor`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_compras_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `detalle_compras` (
  `id_detalle_compra`      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_compra`              INT UNSIGNED    NOT NULL,
  `id_producto`            INT UNSIGNED    NOT NULL,
  `presentacion`           ENUM('Base','Empaque') NOT NULL DEFAULT 'Base',
  `cantidad_ingresada`     DECIMAL(18,3)   NOT NULL,
  `cantidad_unidades_base` DECIMAL(18,3)   NOT NULL,
  `costo_unitario_base`    DECIMAL(18,4)   NOT NULL,
  `subtotal`               DECIMAL(18,2)   NOT NULL,
  PRIMARY KEY (`id_detalle_compra`),
  KEY `idx_det_compra_compra` (`id_compra`),
  KEY `idx_det_compra_producto` (`id_producto`),
  CONSTRAINT `chk_det_compra_cant` CHECK (`cantidad_ingresada` > 0 AND `cantidad_unidades_base` > 0),
  CONSTRAINT `fk_det_compra_compra` FOREIGN KEY (`id_compra`) REFERENCES `compras` (`id_compra`) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_det_compra_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `cuentas_por_pagar` (
  `id_cxp`            INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_compra`         INT UNSIGNED  NOT NULL,
  `id_proveedor`      INT UNSIGNED  NOT NULL,
  `monto_total`       DECIMAL(18,2) NOT NULL,
  `monto_pagado`      DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `saldo_pendiente`   DECIMAL(18,2) NOT NULL,
  `fecha_emision`     DATE          NOT NULL,
  `fecha_vencimiento` DATE          NOT NULL,
  `estado`            ENUM('Pendiente','Parcial','Pagada','Anulada') NOT NULL DEFAULT 'Pendiente',
  PRIMARY KEY (`id_cxp`),
  UNIQUE KEY `uq_cxp_compra` (`id_compra`),
  KEY `idx_cxp_proveedor_estado` (`id_proveedor`, `estado`),
  KEY `idx_cxp_vencimiento` (`fecha_vencimiento`, `estado`),
  CONSTRAINT `fk_cxp_compra` FOREIGN KEY (`id_compra`) REFERENCES `compras` (`id_compra`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_cxp_proveedor` FOREIGN KEY (`id_proveedor`) REFERENCES `proveedores` (`id_proveedor`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `pagos_proveedores` (
  `id_pago_prov` INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_cxp`       INT UNSIGNED  NOT NULL,
  `id_usuario`   INT UNSIGNED  NOT NULL,
  `monto`        DECIMAL(18,2) NOT NULL,
  `metodo_pago`  ENUM('Efectivo','Transferencia','Cheque') NOT NULL DEFAULT 'Transferencia',
  `referencia`   VARCHAR(100)  NULL,
  `notas`        VARCHAR(300)  NULL,
  `fecha_pago`   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_pago_prov`),
  KEY `idx_pagos_prov_cxp` (`id_cxp`),
  CONSTRAINT `chk_pago_prov_monto` CHECK (`monto` > 0),
  CONSTRAINT `fk_pagos_prov_cxp` FOREIGN KEY (`id_cxp`) REFERENCES `cuentas_por_pagar` (`id_cxp`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_pagos_prov_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `cambios_precios` (
  `id_cambio_precio`        INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_producto`             INT UNSIGNED  NOT NULL,
  `id_compra`               INT UNSIGNED  NULL,
  `id_usuario_solicita`     INT UNSIGNED  NOT NULL,
  `id_usuario_autoriza`     INT UNSIGNED  NULL,
  `costo_anterior`          DECIMAL(18,4) NOT NULL,
  `costo_nuevo`             DECIMAL(18,4) NOT NULL,
  `precio_detalle_anterior` DECIMAL(18,4) NOT NULL,
  `precio_detalle_sugerido` DECIMAL(18,4) NOT NULL,
  `precio_detalle_aprobado` DECIMAL(18,4) NULL,
  `precio_caja_anterior`    DECIMAL(18,4) NULL,
  `precio_caja_aprobado`    DECIMAL(18,4) NULL,
  `estado`                  ENUM('Pendiente','Aprobado','Rechazado') NOT NULL DEFAULT 'Pendiente',
  `motivo`                  VARCHAR(300)  NULL,
  `fecha_solicitud`         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_resolucion`        DATETIME      NULL,
  PRIMARY KEY (`id_cambio_precio`),
  KEY `idx_cambios_estado` (`estado`, `fecha_solicitud`),
  KEY `idx_cambios_producto` (`id_producto`),
  CONSTRAINT `fk_cambios_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_cambios_compra` FOREIGN KEY (`id_compra`) REFERENCES `compras` (`id_compra`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_cambios_solicita` FOREIGN KEY (`id_usuario_solicita`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_cambios_autoriza` FOREIGN KEY (`id_usuario_autoriza`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- BLOQUE D: CONTEOS FÍSICOS DE INVENTARIO Y MERMAS (3 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `sesiones_conteo` (
  `id_sesion_conteo`       INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `codigo_conteo`          VARCHAR(30)   NOT NULL,
  `descripcion`            VARCHAR(200)  NOT NULL,
  `id_usuario_responsable` INT UNSIGNED  NOT NULL,
  `id_usuario_admin_aprueba` INT UNSIGNED NULL,
  `id_categoria_filtro`    INT UNSIGNED  NULL,
  `estado`                 ENUM('Abierta','En_Revision','Aplicada','Cancelada') NOT NULL DEFAULT 'Abierta',
  `total_items_auditados`  INT UNSIGNED  NOT NULL DEFAULT 0,
  `diferencia_neta_unidades` DECIMAL(18,3) NOT NULL DEFAULT 0.000,
  `total_faltante_dinero`  DECIMAL(18,4) NOT NULL DEFAULT 0.0000,
  `total_sobrante_dinero`  DECIMAL(18,4) NOT NULL DEFAULT 0.0000,
  `observaciones`          VARCHAR(500)  NULL,
  `fecha_inicio`           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_cierre`           DATETIME      NULL,
  `fecha_aplicacion`       DATETIME      NULL,
  PRIMARY KEY (`id_sesion_conteo`),
  UNIQUE KEY `uq_sesiones_codigo` (`codigo_conteo`),
  KEY `idx_sesiones_estado` (`estado`),
  CONSTRAINT `fk_sesiones_resp` FOREIGN KEY (`id_usuario_responsable`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_sesiones_admin` FOREIGN KEY (`id_usuario_admin_aprueba`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_sesiones_categoria` FOREIGN KEY (`id_categoria_filtro`) REFERENCES `categorias` (`id_categoria`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `detalle_conteos` (
  `id_detalle_conteo`   BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_sesion_conteo`    INT UNSIGNED    NOT NULL,
  `id_producto`         INT UNSIGNED    NOT NULL,
  `stock_sistema`       DECIMAL(18,3)   NOT NULL,
  `cantidad_fisica`     DECIMAL(18,3)   NOT NULL,
  `diferencia_unidades` DECIMAL(18,3)   NOT NULL,
  `costo_unitario`      DECIMAL(18,4)   NOT NULL,
  `diferencia_monetaria` DECIMAL(18,4)  NOT NULL,
  `estado_item`         ENUM('Cuadrado','Faltante','Sobrante') NOT NULL,
  `observacion`         VARCHAR(300)    NULL,
  `fecha_hora_registro` DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_detalle_conteo`),
  UNIQUE KEY `uq_detalle_conteo_prod` (`id_sesion_conteo`, `id_producto`),
  CONSTRAINT `fk_det_conteo_sesion` FOREIGN KEY (`id_sesion_conteo`) REFERENCES `sesiones_conteo` (`id_sesion_conteo`) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_det_conteo_prod` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `mermas` (
  `id_merma`            INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_producto`         INT UNSIGNED  NOT NULL,
  `id_usuario_autoriza` INT UNSIGNED  NOT NULL,
  `id_usuario_registra` INT UNSIGNED  NOT NULL,
  `cantidad`            DECIMAL(18,3) NOT NULL,
  `costo_unitario`      DECIMAL(18,4) NOT NULL,
  `costo_total`         DECIMAL(18,2) NOT NULL,
  `tipo`                ENUM('Averia','Vencimiento','ConsumoInterno','RoboExtravio') NOT NULL DEFAULT 'Averia',
  `motivo`              VARCHAR(300)  NOT NULL,
  `fecha_hora`          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_merma`),
  KEY `idx_mermas_fecha` (`fecha_hora`),
  CONSTRAINT `chk_mermas_cant` CHECK (`cantidad` > 0),
  CONSTRAINT `fk_mermas_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_mermas_autoriza` FOREIGN KEY (`id_usuario_autoriza`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_mermas_registra` FOREIGN KEY (`id_usuario_registra`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- BLOQUE E: CLIENTES, CAJA, VENTAS, COTIZACIONES Y CXC (9 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `clientes` (
  `id_cliente`      INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `nombre`          VARCHAR(150)  NOT NULL,
  `tipo_documento`  ENUM('ConsumidorFinal','DUI','NIT') NOT NULL DEFAULT 'ConsumidorFinal',
  `documento`       VARCHAR(30)   NULL,
  `nrc`             VARCHAR(25)   NULL,
  `giro`            VARCHAR(200)  NULL,
  `telefono`        VARCHAR(25)   NULL,
  `correo`          VARCHAR(150)  NULL,
  `direccion`       VARCHAR(300)  NULL,
  `clave_web_hash`  VARCHAR(255)  NULL,
  `permite_credito` TINYINT(1)    NOT NULL DEFAULT 0,
  `limite_credito`  DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `dias_credito`    SMALLINT UNSIGNED NOT NULL DEFAULT 30,
  `estado`          TINYINT(1)    NOT NULL DEFAULT 1,
  `fecha_creacion`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_cliente`),
  KEY `idx_clientes_nombre` (`nombre`),
  KEY `idx_clientes_documento` (`documento`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `cortes_caja` (
  `id_corte`                   INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_usuario`                 INT UNSIGNED  NOT NULL,
  `monto_inicial`              DECIMAL(18,2) NOT NULL DEFAULT 50.00,
  `total_ventas_efectivo`      DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total_ventas_tarjeta`       DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total_ventas_transferencia` DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `efectivo_esperado`          DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `monto_fisico_contado`       DECIMAL(18,2) NULL,
  `diferencia`                 DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `detalle_arqueo_json`        JSON          NULL,
  `fecha_apertura`             DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_cierre`               DATETIME      NULL,
  `estado`                     ENUM('Abierta','Cerrada') NOT NULL DEFAULT 'Abierta',
  PRIMARY KEY (`id_corte`),
  KEY `idx_cortes_usuario_estado` (`id_usuario`, `estado`),
  KEY `idx_cortes_apertura` (`fecha_apertura`),
  CONSTRAINT `fk_cortes_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `movimientos_caja` (
  `id_movimiento`       INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_corte`            INT UNSIGNED  NOT NULL,
  `id_usuario`          INT UNSIGNED  NOT NULL,
  `id_usuario_autoriza` INT UNSIGNED  NULL,
  `tipo`                ENUM('Ingreso','Egreso','Retiro','Gasto') NOT NULL,
  `monto`               DECIMAL(18,2) NOT NULL,
  `motivo`              VARCHAR(300)  NOT NULL,
  `fecha_hora`          DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_movimiento`),
  KEY `idx_mov_caja_corte` (`id_corte`),
  CONSTRAINT `chk_mov_caja_monto` CHECK (`monto` > 0),
  CONSTRAINT `fk_mov_caja_corte` FOREIGN KEY (`id_corte`) REFERENCES `cortes_caja` (`id_corte`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_mov_caja_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_mov_caja_autoriza` FOREIGN KEY (`id_usuario_autoriza`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `ventas` (
  `id_venta`          INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `uuid_operacion`    CHAR(36)      NOT NULL,
  `num_comprobante`   VARCHAR(35)   NOT NULL,
  `origen`            ENUM('POS','POS_OFFLINE','WEB') NOT NULL DEFAULT 'POS',
  `tipo_comprobante`  ENUM('Ticket','NotaVenta','Factura','CCF') NOT NULL DEFAULT 'Ticket',
  `metodo_pago`       ENUM('Efectivo','Tarjeta','Transferencia','Mixto','Credito','Wompi') NOT NULL DEFAULT 'Efectivo',
  `detalle_pagos_json` JSON         NULL,
  `id_corte`          INT UNSIGNED  NULL,
  `id_usuario`        INT UNSIGNED  NOT NULL,
  `id_cliente`        INT UNSIGNED  NOT NULL DEFAULT 1,
  `subtotal`          DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `impuesto`          DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `descuento`         DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total`             DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `monto_pagado`      DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `cambio`            DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `estado`            ENUM('Completada','Pendiente','Anulada') NOT NULL DEFAULT 'Completada',
  `motivo_anulacion`  VARCHAR(300)  NULL,
  `id_usuario_anula`  INT UNSIGNED  NULL,
  `fecha_hora`        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  -- Campos preparados para futura activación de Facturación Electrónica DTE SV
  `codigo_generacion` CHAR(36)      NULL,
  `numero_control`    VARCHAR(35)   NULL,
  `sello_recepcion`   VARCHAR(100)  NULL,
  `estado_dte`        VARCHAR(30)   NULL,
  PRIMARY KEY (`id_venta`),
  UNIQUE KEY `uq_ventas_uuid` (`uuid_operacion`),
  UNIQUE KEY `uq_ventas_comprobante` (`num_comprobante`),
  KEY `idx_ventas_fecha_estado` (`fecha_hora`, `estado`),
  KEY `idx_ventas_corte` (`id_corte`),
  KEY `idx_ventas_cliente` (`id_cliente`),
  CONSTRAINT `fk_ventas_corte` FOREIGN KEY (`id_corte`) REFERENCES `cortes_caja` (`id_corte`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_ventas_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_ventas_cliente` FOREIGN KEY (`id_cliente`) REFERENCES `clientes` (`id_cliente`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_ventas_anula` FOREIGN KEY (`id_usuario_anula`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `detalle_ventas` (
  `id_detalle`             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_venta`               INT UNSIGNED    NOT NULL,
  `id_producto`            INT UNSIGNED    NOT NULL,
  `presentacion`           ENUM('Detalle','Caja','Mayoreo') NOT NULL DEFAULT 'Detalle',
  `cantidad_vendida`       DECIMAL(18,3)   NOT NULL,
  `cantidad_unidades_base` DECIMAL(18,3)   NOT NULL,
  `precio_unitario`        DECIMAL(18,4)   NOT NULL,
  `costo_unitario_base`    DECIMAL(18,4)   NOT NULL DEFAULT 0.0000,
  `descuento`              DECIMAL(18,2)   NOT NULL DEFAULT 0.00,
  `subtotal`               DECIMAL(18,2)   NOT NULL,
  PRIMARY KEY (`id_detalle`),
  KEY `idx_det_venta_venta` (`id_venta`),
  KEY `idx_det_venta_producto` (`id_producto`),
  CONSTRAINT `chk_det_venta_cant` CHECK (`cantidad_vendida` > 0 AND `cantidad_unidades_base` > 0),
  CONSTRAINT `fk_det_venta_venta` FOREIGN KEY (`id_venta`) REFERENCES `ventas` (`id_venta`) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_det_venta_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `cotizaciones` (
  `id_cotizacion`        INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `num_cotizacion`       VARCHAR(35)   NOT NULL,
  `id_usuario`           INT UNSIGNED  NOT NULL,
  `id_cliente`           INT UNSIGNED  NULL,
  `cliente_nombre_libre` VARCHAR(150)  NULL,
  `subtotal`             DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `descuento`            DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total`                DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `fecha_emision`        DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_vencimiento`    DATE          NOT NULL,
  `estado`               ENUM('Activa','Convertida','Vencida','Cancelada') NOT NULL DEFAULT 'Activa',
  `id_venta_generada`    INT UNSIGNED  NULL,
  `observaciones`        VARCHAR(300)  NULL,
  PRIMARY KEY (`id_cotizacion`),
  UNIQUE KEY `uq_cotizaciones_num` (`num_cotizacion`),
  KEY `idx_cotizaciones_estado` (`estado`, `fecha_vencimiento`),
  CONSTRAINT `fk_cotiz_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_cotiz_cliente` FOREIGN KEY (`id_cliente`) REFERENCES `clientes` (`id_cliente`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_cotiz_venta` FOREIGN KEY (`id_venta_generada`) REFERENCES `ventas` (`id_venta`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `detalle_cotizaciones` (
  `id_detalle_cot`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_cotizacion`          INT UNSIGNED    NOT NULL,
  `id_producto`            INT UNSIGNED    NOT NULL,
  `presentacion`           ENUM('Detalle','Caja','Mayoreo') NOT NULL DEFAULT 'Detalle',
  `cantidad_vendida`       DECIMAL(18,3)   NOT NULL,
  `cantidad_unidades_base` DECIMAL(18,3)   NOT NULL,
  `precio_unitario`        DECIMAL(18,4)   NOT NULL,
  `descuento`              DECIMAL(18,2)   NOT NULL DEFAULT 0.00,
  `subtotal`               DECIMAL(18,2)   NOT NULL,
  PRIMARY KEY (`id_detalle_cot`),
  KEY `idx_det_cot_cotizacion` (`id_cotizacion`),
  CONSTRAINT `fk_det_cot_cotizacion` FOREIGN KEY (`id_cotizacion`) REFERENCES `cotizaciones` (`id_cotizacion`) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_det_cot_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `cuentas_por_cobrar` (
  `id_cxc`            INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_venta`          INT UNSIGNED  NOT NULL,
  `id_cliente`        INT UNSIGNED  NOT NULL,
  `monto_total`       DECIMAL(18,2) NOT NULL,
  `monto_pagado`      DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `saldo_pendiente`   DECIMAL(18,2) NOT NULL,
  `fecha_emision`     DATE          NOT NULL,
  `fecha_vencimiento` DATE          NOT NULL,
  `estado`            ENUM('Pendiente','Parcial','Pagada','Anulada') NOT NULL DEFAULT 'Pendiente',
  PRIMARY KEY (`id_cxc`),
  UNIQUE KEY `uq_cxc_venta` (`id_venta`),
  KEY `idx_cxc_cliente_estado` (`id_cliente`, `estado`),
  CONSTRAINT `fk_cxc_venta` FOREIGN KEY (`id_venta`) REFERENCES `ventas` (`id_venta`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_cxc_cliente` FOREIGN KEY (`id_cliente`) REFERENCES `clientes` (`id_cliente`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `abonos_cxc` (
  `id_abono`    INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `id_cxc`      INT UNSIGNED  NOT NULL,
  `id_corte`    INT UNSIGNED  NULL,
  `id_usuario`  INT UNSIGNED  NOT NULL,
  `monto`       DECIMAL(18,2) NOT NULL,
  `metodo_pago` ENUM('Efectivo','Transferencia','Tarjeta') NOT NULL DEFAULT 'Efectivo',
  `referencia`  VARCHAR(100)  NULL,
  `notas`       VARCHAR(300)  NULL,
  `fecha_hora`  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_abono`),
  KEY `idx_abonos_cxc` (`id_cxc`),
  KEY `idx_abonos_corte` (`id_corte`),
  CONSTRAINT `chk_abono_monto` CHECK (`monto` > 0),
  CONSTRAINT `fk_abonos_cxc` FOREIGN KEY (`id_cxc`) REFERENCES `cuentas_por_cobrar` (`id_cxc`) ON UPDATE CASCADE ON DELETE RESTRICT,
  CONSTRAINT `fk_abonos_corte` FOREIGN KEY (`id_corte`) REFERENCES `cortes_caja` (`id_corte`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_abonos_usuario` FOREIGN KEY (`id_usuario`) REFERENCES `usuarios` (`id_usuario`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- =============================================================================
-- BLOQUE F: COMERCIO ELECTRÓNICO (2 TABLAS)
-- =============================================================================

CREATE TABLE IF NOT EXISTS `pedidos_web` (
  `id_pedido_web`               INT UNSIGNED  NOT NULL AUTO_INCREMENT,
  `codigo_pedido`               VARCHAR(35)   NOT NULL,
  `id_cliente`                  INT UNSIGNED  NULL,
  `cliente_nombre`              VARCHAR(150)  NOT NULL,
  `cliente_telefono`            VARCHAR(25)   NOT NULL,
  `cliente_correo`              VARCHAR(150)  NULL,
  `tipo_entrega`                ENUM('RetiroTienda','EnvioDomicilio') NOT NULL DEFAULT 'RetiroTienda',
  `direccion_entrega`           VARCHAR(300)  NULL,
  `referencia_ubicacion`        VARCHAR(250)  NULL,
  `metodo_pago`                 ENUM('ContraEntrega','Transferencia','Wompi') NOT NULL DEFAULT 'ContraEntrega',
  `referencia_pago_pasarela`    VARCHAR(120)  NULL,
  `comprobante_transferencia_url` VARCHAR(500) NULL,
  `subtotal`                    DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `costo_envio`                 DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `total`                       DECIMAL(18,2) NOT NULL DEFAULT 0.00,
  `estado_pago`                 ENUM('Pendiente','Pagado','Rechazado','Reembolsado') NOT NULL DEFAULT 'Pendiente',
  `estado_pedido`               ENUM('Nuevo','Confirmado','Preparando','ListoRetiro','EnRuta','Entregado','Cancelado') NOT NULL DEFAULT 'Nuevo',
  `id_venta`                    INT UNSIGNED  NULL,
  `notas_cliente`               VARCHAR(400)  NULL,
  `fecha_creacion`              DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  `fecha_actualizacion`         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id_pedido_web`),
  UNIQUE KEY `uq_pedidos_web_codigo` (`codigo_pedido`),
  KEY `idx_pedidos_web_estado` (`estado_pedido`, `fecha_creacion`),
  KEY `idx_pedidos_web_cliente` (`id_cliente`),
  CONSTRAINT `fk_pedidos_web_cliente` FOREIGN KEY (`id_cliente`) REFERENCES `clientes` (`id_cliente`) ON UPDATE CASCADE ON DELETE SET NULL,
  CONSTRAINT `fk_pedidos_web_venta` FOREIGN KEY (`id_venta`) REFERENCES `ventas` (`id_venta`) ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `detalle_pedidos_web` (
  `id_detalle_web`         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  `id_pedido_web`          INT UNSIGNED    NOT NULL,
  `id_producto`            INT UNSIGNED    NOT NULL,
  `presentacion`           ENUM('Detalle','Caja') NOT NULL DEFAULT 'Detalle',
  `cantidad`               DECIMAL(18,3)   NOT NULL,
  `cantidad_unidades_base` DECIMAL(18,3)   NOT NULL,
  `precio_unitario`        DECIMAL(18,4)   NOT NULL,
  `subtotal`               DECIMAL(18,2)   NOT NULL,
  PRIMARY KEY (`id_detalle_web`),
  KEY `idx_det_web_pedido` (`id_pedido_web`),
  CONSTRAINT `chk_det_web_cant` CHECK (`cantidad` > 0 AND `cantidad_unidades_base` > 0),
  CONSTRAINT `fk_det_web_pedido` FOREIGN KEY (`id_pedido_web`) REFERENCES `pedidos_web` (`id_pedido_web`) ON UPDATE CASCADE ON DELETE CASCADE,
  CONSTRAINT `fk_det_web_producto` FOREIGN KEY (`id_producto`) REFERENCES `productos` (`id_producto`) ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET FOREIGN_KEY_CHECKS = 1;

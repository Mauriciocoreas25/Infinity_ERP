# Blueprint Maestro de Arquitectura, Diseño y Lógica de Negocio — Ferretería La Carmenza (ERP / POS / API REST / E-Commerce)

> **Propósito del Documento:** Especificación técnica, funcional, visual, matemática y de despliegue definitivo para el **Sistema Integral de Gestión Empresarial (ERP / POS), API REST y Comercio Electrónico** de **Ferretería La Carmenza**. Fusiona la arquitectura probada de **Coreas ERP** con los requerimientos formales de la propuesta académica (**ITCA-FEPADE, MEGATEC La Unión**) y las reglas reales levantadas con la propietaria (**Claudia Carolina Araujo Márquez**).

---

## Ficha del Proyecto

| Campo | Detalle |
| :--- | :--- |
| **Empresa Beneficiaria** | Ferretería La Carmenza — Propietaria: Claudia Carolina Araujo Márquez |
| **Ubicación** | Carretera Ruta Militar, Lote 1, Sección B, Entrada Colonia La Carmenza |
| **Horario Operativo** | Lunes a Viernes `07:00 – 17:00` \| Sábados `07:00 – 12:00` |
| **Identidad de Marca** | Colores institucionales: **Azul, Amarillo y Rojo** (Logotipo digital por integrar) |
| **Equipo Scrum** | **Mauricio Enrique Coreas Chávez** (PO / ERP & POS C# .NET)<br>**José Moisés Buruca Girón** (SM / MySQL 8.0 & API FastAPI)<br>**Ruth Marina Morales de Alvarado** (E-Commerce Web HTML5/Bootstrap 5) |
| **Asesor Académico** | Ing. Eduardo José Vásquez Flores (ITCA-FEPADE) |
| **Horizonte de Ejecución** | 8 Semanas / 4 Sprints quincenales (`US-01` a `US-24`) |

---

## Índice General

1. [Arquitectura General (3 Capas Desacopladas + Contingencia Offline)](#1-arquitectura-general-3-capas-desacopladas--contingencia-offline)
2. [Decisiones Clave del Levantamiento (Checklist vs. Coreas ERP)](#2-decisiones-clave-del-levantamiento-checklist-vs-coreas-erp)
3. [Sistema de Diseño Dual (POS Antifatiga + E-Commerce Marca La Carmenza)](#3-sistema-de-diseño-dual-pos-antifatiga--e-commerce-marca-la-carmenza)
4. [Modelo de Datos Relacional Normalizado (MySQL 8.0 InnoDB — 3FN)](#4-modelo-de-datos-relacional-normalizado-mysql-80-innodb--3fn)
5. [Motor Matemático, Financiero y Reglas del Negocio Ferretero](#5-motor-matemático-financiero-y-reglas-del-negocio-ferretero)
6. [Arquitectura de Contingencia Offline (Cola Local SQLite en C# .NET)](#6-arquitectura-de-contingencia-offline-cola-local-sqlite-en-c-net)
7. [Contrato de API REST Centralizada (Python FastAPI + JWT)](#7-contrato-de-api-rest-centralizada-python-fastapi--jwt)
8. [Especificación del ERP / POS de Escritorio (C# .NET)](#8-especificación-del-erp--pos-de-escritorio-c-net)
9. [Especificación de la Plataforma Web E-Commerce (HTML5 / CSS3 / JS / Bootstrap 5)](#9-especificación-de-la-plataforma-web-e-commerce-html5--css3--js--bootstrap-5)
10. [Matriz de Seguridad, Roles y Autorizaciones](#10-matriz-de-seguridad-roles-y-autorizaciones)
11. [Motores de Impresión Térmica (ESC/POS), Viñetas de Código de Barras y Reportes](#11-motores-de-impresión-térmica-escpos-viñetas-de-código-de-barras-y-reportes)
12. [Estructura del Repositorio y Mapa de Sprints (US-01 a US-24)](#12-estructura-del-repositorio-y-mapa-de-sprints-us-01-a-us-24)

---

## 1. Arquitectura General (3 Capas Desacopladas + Contingencia Offline)

El sistema elimina el licenciamiento mensual externo (\$45/mes) mediante una arquitectura **API-First** con una única fuente de verdad en la nube (**MySQL 8.0**), asegurando sincronización en tiempo real entre la caja física y la tienda web, más resiliencia ante caídas de internet mediante una caché/cola local SQLite en el terminal POS.

```mermaid
flowchart TB
    subgraph TiendaFisica["Local Comercial — Ferretería La Carmenza"]
        POS["App Escritorio ERP / POS\n(C# .NET — Windows 10/11)"]
        SQLite[("Cola y Caché Local\n(SQLite Offline)")]
        Perifericos["Impresora Térmica 80/58mm\nLector Código de Barras USB\nGaveta de Dinero"]
        POS <-->|"Respaldo / Sync Idempotente"| SQLite
        POS -->|"ESC/POS Nativo / GDI+"| Perifericos
    end

    subgraph ClientesWeb["Clientes en Línea (Móvil / PC)"]
        Web["Tienda E-Commerce\n(HTML5 + CSS3 + JS + Bootstrap 5)"]
    end

    subgraph Cloud["Servidor Cloud (HTTPS / TLS 1.3)"]
        API["API REST Centralizada\n(Python 3.11+ / FastAPI + Pydantic + JWT)"]
        DB[("Base de Datos Única\nMySQL 8.0 InnoDB — 3FN")]
        Media["Almacenamiento Multimedia\n(Imágenes WebP Optimizadas)"]
        Backups["Respaldos Automáticos Diarios\n(mysqldump cifrado)"]
        API <-->|"Transacciones ACID\nSELECT FOR UPDATE"| DB
        API <--> Media
        DB -.-> Backups
    end

    subgraph Pagos["Servicios Externos"]
        Wompi["Pasarela de Pagos\n(Wompi El Salvador)"]
    end

    POS <-->|"HTTPS JSON + Bearer JWT"| API
    Web <-->|"HTTPS Fetch JSON"| API
    API <-->|"Webhook / Checkout HTTPS"| Wompi
```

### Principios Arquitectónicos Obligatorios
1. **Fuente Única de Verdad (SSOT):** Ningún cliente (ni el POS ni el E-Commerce) se conecta directamente a MySQL. Toda escritura pasa por **FastAPI**, garantizando validaciones uniformes, kardex atómico y bloqueo pesimista de stock (`SELECT ... FOR UPDATE`).
2. **Concurrencia Segura (Caja + Web):** Si un cliente web y el cajero intentan comprar las últimas unidades simultáneamente, las transacciones InnoDB serializan el descuento sobre la fila del producto evitando saldos negativos involuntarios (`US-23`).
3. **Rendimiento en Mostrador (`RNF-01`):** Respuesta de API `< 500 ms` en consultas de productos, apoyada en índices MySQL sobre `codigo_barras`, `sku_interno` y `FULLTEXT(nombre, descripcion)`, además de espejo local de catálogo en SQLite en el POS para búsquedas instantáneas (`< 20 ms`).
4. **Tolerancia a Fallos (`RNF-03`):** Ante corte de internet, el POS sigue cobrando en modo offline usando su espejo local y encola las ventas con un `uuid_operacion` (UUID v4) para sincronización idempotente al recuperar conexión.

---

## 2. Decisiones Clave del Levantamiento (Checklist vs. Coreas ERP)

Reglas definitivas acordadas en la reunión de inicio del 23/11/2026 integradas con las capacidades de **Coreas ERP**:

| Área | Regla Confirmada para Ferretería La Carmenza | Implementación Técnica |
| :--- | :--- | :--- |
| **Catálogo inicial** | **0%** trae código de barras de fábrica y **no** hay respaldo Excel del software anterior. | Generador automático de `SKU / Código de Barras` interno (formato `FLC-000001` / Code 128), buscador predictivo con `[Espacio]` y módulo de impresión de viñetas/etiquetas. |
| **Categorías iniciales** | 13 categorías definidas por pasillo. | Precargadas en el `seed` inicial (ver Sección 4.3). |
| **Unidades de medida** | `Unidad`, `Caja`, `Libra`, `Yarda`, `Vara`, `Metro`, `Centímetro`, `Quintal (QQ)`. | Tabla normalizada `unidades_medida` + lógica dual de empaque y granel con precisión `DECIMAL(18,3)`. |
| **Escalas de precio** | **2 escalas activas:** `Precio Detalle` y `Precio de Caja` *(con soporte opcional de `Precio Mayoreo/Contratista` por `RF-01`)*. | Columnas explícitas en `productos` + alternancia instantánea en POS con `[Barra Espaciadora]`. |
| **Stock mínimo default** | **3 unidades**. | `DEFAULT 3.000` en `productos.stock_minimo` y alertas en Dashboard / Inventario. |
| **Fondo inicial caja** | **\$50.00** cada mañana. | `fondo_inicial_default = 50.00` en `configuracion_negocio`, prellenado en apertura de turno. |
| **Descuentos en POS** | Cajero **SÍ** puede aplicar descuentos. | Habilitado para rol `Cajero` con límite máximo porcentual configurable (`max_descuento_cajero_pct`, default `10%`; montos mayores piden clave `Admin`). |
| **Alzas de costo en compra** | Requieren **autorización del Admin** antes de cambiar precio de venta. | Bandeja `cambios_precios` heredada de Coreas ERP (`Pendiente` → `Aprobado` / `Rechazado` con impresión de nuevas viñetas). |
| **Créditos (CxC vs. CxP)** | **CxC (clientes):** NO otorgan crédito actualmente.<br>**CxP (proveedores):** SÍ manejan crédito. | **CxP** totalmente activo en compras a proveedores.<br>**CxC** implementado (`RF-07`/`US-14`) pero con `permite_credito = 0` por defecto en clientes y switch maestro en configuración. |
| **Roles y permisos** | `Admin` (único autorizado para costos, anulaciones y ajustes de inventario) y `Cajero`. | Tabla `roles` con `Admin`, `Cajero` (y `Bodega` opcional por propuesta). |
| **E-Commerce** | Se vende **todo el catálogo**; entrega **Pickup + Domicilio**; pagos **Efectivo/Contra entrega + Transferencia + Wompi**; sección de **Productos Destacados**. | Switch `es_destacado` y `visible_web` en `productos`; estados de pedido web; pasarela desacoplada vía adaptador (`PaymentGatewayAdapter`). |
| **DTE Hacienda SV** | **Fuera de alcance** en Fase 1 (comprobantes internos en impresora térmica). | Switch `habilitar_dte = 0` por defecto; tabla `ventas` preparada con campos fiscales nulos para futura activación sin refactorizar. |

---

## 3. Sistema de Diseño Dual (POS Antifatiga + E-Commerce Marca La Carmenza)

### 3.1 Tema del ERP / POS de Escritorio: *"Crema Suave / Papel Cálido Ferretero"*
Conserva la ergonomía antifatiga de **Coreas ERP** para turnos de 10 horas frente al monitor (cero blancos `#FFFFFF` puros), incorporando los acentos funcionales claros:

```css
:root {
    /* Superficies Antifatiga (Coreas ERP) */
    --surface-bg: #EBEBE6;
    --surface-hover: #E2E0D5;
    --card-bg: #F6F5F0;
    --header-bg: #EFECE5;
    --table-header-bg: #E5E2D8;
    --input-bg: #FAF9F5;

    /* Bordes y Tipografía Piedra */
    --border-color: #D8D4C8;
    --border-strong: #C7C2B4;
    --text-main: #1C1917;
    --text-body: #44403C;
    --text-muted: #78716C;

    /* Acentos Operativos */
    --primary-cobro: #059669;      /* Verde Esmeralda: Cobrar / Confirmar */
    --primary-cobro-hover: #047857;
    --brand-accent: #1D4ED8;       /* Azul La Carmenza: Navegación / Foco activo */
    --warning-accent: #D97706;     /* Amarillo/Ámbar: Stock bajo / Pendientes */
    --danger-accent: #B91C1C;      /* Rojo: Anulaciones / Faltantes / Agotado */
}
```
- **Tipografía:** `Plus Jakarta Sans` (interfaz) + `JetBrains Mono` (SKU, códigos de barras, precios) con `font-variant-numeric: tabular-nums`.

### 3.2 Tema del E-Commerce Web: *Identidad Ferretería La Carmenza (Azul, Amarillo, Rojo)*
Sobre Bootstrap 5, combinando los 3 colores solicitados por la propietaria con equilibrio visual profesional (regla 60-30-10 para evitar saturación):

```css
:root {
    /* Regla 60-30-10 para E-Commerce */
    --ecom-bg: #F8FAFC;            /* 60% Neutro limpio para fotografías de producto */
    --ecom-card: #FFFFFF;
    --ecom-primary: #0F3D7A;       /* 30% Azul Ferretero: Navbar, Footer, Títulos */
    --ecom-primary-dark: #0A2B57;
    --ecom-secondary: #F59E0B;     /* 10% Amarillo Construcción: CTA Carrito, Destacados */
    --ecom-secondary-hover: #D97706;
    --ecom-promo: #DC2626;         /* Acento Rojo: Badges de Oferta / Descuento / Alertas */
    --ecom-text: #1E293B;
    --ecom-muted: #64748B;
}
```
- **Mobile-First:** Diseño responsivo pensado para clientes que cotizan o compran desde el celular en obra (`RNF-05`), con botón flotante de WhatsApp Business para consultas rápidas y barra de búsqueda fija superior.

---

## 4. Modelo de Datos Relacional Normalizado (MySQL 8.0 InnoDB — 3FN)

El modelo consolida **27 tablas en Tercera Forma Normal (3FN)** con motor `InnoDB` y charset `utf8mb4_unicode_ci`.

### 4.1 Diagrama Entidad-Relación (Core + E-Commerce + CxP/CxC + Kardex)

```mermaid
erDiagram
    roles ||--o{ usuarios : "asigna"
    categorias ||--o{ productos : "clasifica"
    marcas ||--o{ productos : "identifica"
    unidades_medida ||--o{ productos : "unidad_base"
    unidades_medida ||--o{ productos : "unidad_empaque"

    productos ||--o{ producto_imagenes : "galeria"
    productos ||--o{ promociones : "aplica_en"
    productos ||--o{ kardex_inventario : "trazabilidad"
    productos ||--o{ cambios_precios : "auditoria_costo"
    productos ||--o{ mermas : "bajas"

    proveedores ||--o{ compras : "factura"
    compras ||--|{ detalle_compras : "items"
    compras ||--o| cuentas_por_pagar : "genera_cxp"
    cuentas_por_pagar ||--o{ pagos_proveedores : "amortiza"

    usuarios ||--o{ cortes_caja : "abre_cierra"
    cortes_caja ||--o{ movimientos_caja : "flujos"
    cortes_caja ||--o{ ventas : "agrupa"

    clientes ||--o{ ventas : "compra"
    ventas ||--|{ detalle_ventas : "lineas"
    ventas ||--o| cuentas_por_cobrar : "genera_cxc"
    cuentas_por_cobrar ||--o{ abonos_cxc : "abona"

    clientes ||--o{ cotizaciones : "solicita"
    cotizaciones ||--|{ detalle_cotizaciones : "lineas"
    cotizaciones ||--o| ventas : "convierte_a"

    clientes ||--o{ pedidos_web : "ordena"
    pedidos_web ||--|{ detalle_pedidos_web : "lineas"
    pedidos_web ||--o| ventas : "despacha_como"

    usuarios ||--o{ sesiones_conteo : "ejecuta"
    sesiones_conteo ||--|{ detalle_conteos : "escaneos"
```

### 4.2 Catálogo Completo de las 27 Tablas

#### Bloque A — Seguridad, Auditoría y Configuración (4 tablas)
1. **`roles`**: `id_rol (PK)`, `nombre (UNIQUE)` (`Admin`, `Cajero`, `Bodega`), `descripcion`, `estado`.
2. **`usuarios`**: `id_usuario (PK)`, `nombre_completo`, `usuario_nombre (UNIQUE)`, `correo (UNIQUE NULL)`, `clave_hash` (BCrypt), `id_rol (FK)`, `estado`, `fecha_creacion`, `ultimo_acceso`.
3. **`configuracion_negocio`** *(fila única `id_configuracion = 1`)*:
   - Identidad: `nombre_comercial`, `razon_social`, `nit`, `nrc`, `giro`, `direccion`, `telefono`, `whatsapp_pedidos`, `correo`, `horario_atencion`, `logo_url`.
   - Operación POS: `simbolo_moneda` (`$`), `porcentaje_iva` (`13.00`), `margen_ganancia_default` (`30.00`), `fondo_inicial_default` (`50.00`), `stock_minimo_default` (`3.000`), `max_descuento_cajero_pct` (`10.00`), `dias_vigencia_cotizacion` (`7`), `habilitar_cxc` (`0`), `habilitar_dte` (`0`).
   - Impresión: `impresora_termica_nombre`, `ancho_ticket_mm` (`80`), `cortar_papel`, `abrir_gaveta`, `mensaje_pie_ticket`.
   - E-Commerce y Pagos: `tarifa_envio_local`, `monto_envio_gratis`, `tiempo_preparacion_pickup`, `banco_transferencia`, `numero_cuenta_banco`, `titular_cuenta_banco`, `wompi_habilitado`, `wompi_ambiente`.
4. **`bitacora_auditoria`**: `id_bitacora (PK)`, `id_usuario (FK NULL)`, `modulo`, `accion`, `entidad`, `id_registro`, `detalle_json (JSON)`, `ip_origen`, `fecha_hora` (`US-21`).

#### Bloque B — Catálogo Maestro Ferretero e Inventario (7 tablas)
5. **`categorias`**: `id_categoria (PK)`, `nombre (UNIQUE)`, `slug (UNIQUE)`, `descripcion`, `icono`, `orden_web`, `estado`.
6. **`marcas`**: `id_marca (PK)`, `nombre (UNIQUE)`, `estado` *(ej. Truper, Pretul, Stanley, DeWalt, Sherwin-Williams, Amanco, Holcim, Genérica)*.
7. **`unidades_medida`**: `id_unidad (PK)`, `nombre (UNIQUE)`, `abreviatura (UNIQUE)`, `permite_decimales (TINYINT(1))` (`Unidad/UND`, `Caja/CAJ`, `Libra/LB`, `Yarda/YD`, `Vara/VR`, `Metro/M`, `Centímetro/CM`, `Quintal/QQ`).
8. **`productos`**:
   - Identificación: `id_producto (PK)`, `sku_interno (UNIQUE)` (autogenerado `FLC-000001`), `codigo_barras (UNIQUE NULL)` (puede igualar `sku_interno` para impresión de viñetas), `nombre`, `slug (UNIQUE)`, `descripcion`, `especificaciones_tecnicas`.
   - Clasificación: `id_categoria (FK)`, `id_marca (FK NULL)`, `id_proveedor_principal (FK NULL)`.
   - Unidades y Fraccionamiento Dual:
     - `id_unidad_base (FK -> unidades_medida)` *(unidad en que se lleva el inventario y se vende al detalle, ej. Unidad, Libra, Metro)*
     - `id_unidad_empaque (FK NULL -> unidades_medida)` *(ej. Caja, Quintal, Rollo)*
     - `es_granel (TINYINT(1) DEFAULT 0)` *(1 = permite decimales en POS o venta por fracción)*
     - `cantidad_por_empaque (DECIMAL(18,3) NULL)` *(cuántas unidades base contiene 1 caja/empaque; ej. 100 libras por quintal, 12 unidades por caja)*
   - Costos y Precios (`DECIMAL(18,4)`):
     - `precio_compra` *(costo por unidad base)*
     - `precio_detalle` *(precio público por unidad base / fracción, IVA incluido)*
     - `precio_caja` *(precio especial al vender por caja/empaque completo)*
     - `precio_mayoreo` *(opcional para contratistas/mayoreo por `RF-01`)*
     - `cantidad_minima_mayoreo (DECIMAL(18,3) NULL)`
   - Existencias (`DECIMAL(18,3)`):
     - `stock_actual (DECIMAL(18,3) DEFAULT 0.000)` *(siempre expresado en `id_unidad_base`)*
     - `stock_reservado_web (DECIMAL(18,3) DEFAULT 0.000)` *(unidades apartadas por pedidos web en proceso)*
     - `stock_minimo (DECIMAL(18,3) DEFAULT 3.000)`
   - E-Commerce y Estado: `imagen_principal_url`, `es_destacado (TINYINT(1) DEFAULT 0)`, `visible_web (TINYINT(1) DEFAULT 1)`, `estado (TINYINT(1) DEFAULT 1)`, `fecha_creacion`, `fecha_actualizacion`.
9. **`producto_imagenes`**: `id_imagen (PK)`, `id_producto (FK)`, `url_imagen`, `es_principal`, `orden`.
10. **`promociones`**: `id_promocion (PK)`, `nombre`, `id_producto (FK)`, `tipo_promocion` (`Porcentaje`, `PrecioEspecial`, `Volumen`), `cantidad_minima (DECIMAL(18,3))`, `porcentaje_descuento (DECIMAL(5,2))`, `precio_promocional (DECIMAL(18,4))`, `fecha_inicio`, `fecha_fin`, `aplica_web`, `aplica_pos`, `activa`.
11. **`kardex_inventario`**: `id_kardex (PK)`, `id_producto (FK)`, `id_usuario (FK NULL)`, `tipo_movimiento` (`COMPRA`, `VENTA_POS`, `VENTA_WEB`, `ANULACION_VENTA`, `MERMA`, `AJUSTE_CONTEO`, `AJUSTE_MANUAL`, `RESERVA_WEB`, `LIBERACION_WEB`), `referencia_documento`, `cantidad_movimiento (DECIMAL(18,3))` *(positiva entrada, negativa salida)*, `costo_unitario (DECIMAL(18,4))`, `saldo_anterior (DECIMAL(18,3))`, `saldo_resultante (DECIMAL(18,3))`, `observacion`, `fecha_hora`.

#### Bloque C — Compras, Proveedores, CxP y Auditoría de Costos (6 tablas)
12. **`proveedores`**: `id_proveedor (PK)`, `nombre`, `nit`, `nrc`, `contacto_nombre`, `telefono`, `correo`, `direccion`, `dias_credito (INT DEFAULT 0)`, `estado`.
13. **`compras`**: `id_compra (PK)`, `id_proveedor (FK)`, `id_usuario (FK)`, `numero_factura`, `tipo_documento` (`CCF`, `Factura`, `Recibo`), `condicion_pago` (`Contado`, `Credito`), `subtotal (DECIMAL(18,2))`, `iva (DECIMAL(18,2))`, `total (DECIMAL(18,2))`, `estado` (`Completada`, `Anulada`), `observaciones`, `fecha_compra`.
14. **`detalle_compras`**: `id_detalle_compra (PK)`, `id_compra (FK)`, `id_producto (FK)`, `presentacion` (`Base`, `Empaque`), `cantidad_ingresada (DECIMAL(18,3))`, `cantidad_unidades_base (DECIMAL(18,3))`, `costo_unitario_base (DECIMAL(18,4))`, `subtotal (DECIMAL(18,2))`.
15. **`cuentas_por_pagar` (CxP)**: `id_cxp (PK)`, `id_compra (FK UNIQUE)`, `id_proveedor (FK)`, `monto_total (DECIMAL(18,2))`, `monto_pagado (DECIMAL(18,2) DEFAULT 0.00)`, `saldo_pendiente (DECIMAL(18,2))`, `fecha_emision`, `fecha_vencimiento`, `estado` (`Pendiente`, `Parcial`, `Pagada`, `Anulada`).
16. **`pagos_proveedores`**: `id_pago_prov (PK)`, `id_cxp (FK)`, `id_usuario (FK)`, `monto (DECIMAL(18,2))`, `metodo_pago` (`Efectivo`, `Transferencia`, `Cheque`), `referencia`, `notas`, `fecha_pago`.
17. **`cambios_precios`**: `id_cambio_precio (PK)`, `id_producto (FK)`, `id_compra (FK NULL)`, `id_usuario_solicita (FK)`, `id_usuario_autoriza (FK NULL)`, `costo_anterior (DECIMAL(18,4))`, `costo_nuevo (DECIMAL(18,4))`, `precio_detalle_anterior (DECIMAL(18,4))`, `precio_detalle_sugerido (DECIMAL(18,4))`, `precio_detalle_aprobado (DECIMAL(18,4) NULL)`, `precio_caja_anterior (DECIMAL(18,4) NULL)`, `precio_caja_aprobado (DECIMAL(18,4) NULL)`, `estado` (`Pendiente`, `Aprobado`, `Rechazado`), `motivo`, `fecha_solicitud`, `fecha_resolucion`.

#### Bloque D — Conteos Físicos y Mermas (3 tablas)
18. **`sesiones_conteo`**: `id_sesion_conteo (PK)`, `codigo_conteo (UNIQUE)` (`CNT-YYYYMMDD-001`), `descripcion`, `id_usuario_responsable (FK)`, `id_usuario_admin_aprueba (FK NULL)`, `id_categoria_filtro (FK NULL)`, `estado` (`Abierta`, `En_Revision`, `Aplicada`, `Cancelada`), `total_items_auditados`, `diferencia_neta_unidades (DECIMAL(18,3))`, `total_faltante_dinero (DECIMAL(18,4))`, `total_sobrante_dinero (DECIMAL(18,4))`, `fecha_inicio`, `fecha_cierre`, `fecha_aplicacion`.
19. **`detalle_conteos`**: `id_detalle_conteo (PK)`, `id_sesion_conteo (FK)`, `id_producto (FK)`, `stock_sistema (DECIMAL(18,3))`, `cantidad_fisica (DECIMAL(18,3))`, `diferencia_unidades (DECIMAL(18,3))`, `costo_unitario (DECIMAL(18,4))`, `diferencia_monetaria (DECIMAL(18,4))`, `estado_item` (`Cuadrado`, `Faltante`, `Sobrante`), `observacion`, `fecha_hora_registro`.
20. **`mermas`**: `id_merma (PK)`, `id_producto (FK)`, `id_usuario_autoriza (FK)`, `id_usuario_registra (FK)`, `cantidad (DECIMAL(18,3))`, `costo_unitario (DECIMAL(18,4))`, `costo_total (DECIMAL(18,2))`, `tipo` (`Averia`, `Vencimiento`, `ConsumoInterno`, `RoboExtravio`), `motivo`, `fecha_hora`.

#### Bloque E — Caja, Ventas, Cotizaciones y CxC (7 tablas)
21. **`clientes`**: `id_cliente (PK)`, `nombre`, `tipo_documento` (`DUI`, `NIT`, `ConsumidorFinal`), `documento`, `nrc`, `giro`, `telefono`, `correo`, `direccion`, `clave_web_hash (NULL)` *(opcional para cuentas web)*, `permite_credito (TINYINT(1) DEFAULT 0)`, `limite_credito (DECIMAL(18,2) DEFAULT 0.00)`, `dias_credito (INT DEFAULT 30)`, `estado`.
22. **`cortes_caja`**: `id_corte (PK)`, `id_usuario (FK)`, `monto_inicial (DECIMAL(18,2) DEFAULT 50.00)`, `total_ventas_efectivo (DECIMAL(18,2) DEFAULT 0.00)`, `total_ventas_tarjeta (DECIMAL(18,2) DEFAULT 0.00)`, `total_ventas_transferencia (DECIMAL(18,2) DEFAULT 0.00)`, `efectivo_esperado (DECIMAL(18,2) DEFAULT 0.00)`, `monto_fisico_contado (DECIMAL(18,2) NULL)`, `diferencia (DECIMAL(18,2) DEFAULT 0.00)`, `detalle_arqueo_json (JSON NULL)`, `fecha_apertura`, `fecha_cierre (NULL)`, `estado` (`Abierta`, `Cerrada`).
23. **`movimientos_caja`**: `id_movimiento (PK)`, `id_corte (FK)`, `id_usuario (FK)`, `id_usuario_autoriza (FK NULL)`, `tipo` (`Ingreso`, `Egreso`, `Retiro`, `Gasto`), `monto (DECIMAL(18,2))`, `motivo`, `fecha_hora`.
24. **`cotizaciones`** + **`detalle_cotizaciones`**:
    - `cotizaciones`: `id_cotizacion (PK)`, `num_cotizacion (UNIQUE)` (`COT-YYYYMMDD-0001`), `id_usuario (FK)`, `id_cliente (FK NULL)`, `cliente_nombre_libre`, `subtotal`, `descuento`, `total`, `fecha_emision`, `fecha_vencimiento`, `estado` (`Activa`, `Convertida`, `Vencida`, `Cancelada`), `id_venta_generada (FK NULL)`.
    - `detalle_cotizaciones`: `id_detalle_cot (PK)`, `id_cotizacion (FK)`, `id_producto (FK)`, `presentacion` (`Detalle`, `Caja`, `Mayoreo`), `cantidad_vendida (DECIMAL(18,3))`, `cantidad_unidades_base (DECIMAL(18,3))`, `precio_unitario (DECIMAL(18,4))`, `descuento (DECIMAL(18,2))`, `subtotal (DECIMAL(18,2))`.
25. **`ventas`** + **`detalle_ventas`**:
    - `ventas`: `id_venta (PK)`, `uuid_operacion (CHAR(36) UNIQUE)` *(clave de idempotencia para cola offline)*, `num_comprobante (UNIQUE)` (`T-YYYYMMDD-0001`), `origen` (`POS`, `POS_OFFLINE`, `WEB`), `tipo_comprobante` (`Ticket`, `NotaVenta`, `Factura`, `CCF`), `metodo_pago` (`Efectivo`, `Tarjeta`, `Transferencia`, `Mixto`, `Credito`, `Wompi`), `detalle_pagos_json (JSON NULL)` *(para pagos combinados)*, `id_corte (FK NULL)`, `id_usuario (FK)`, `id_cliente (FK NULL)`, `subtotal`, `impuesto`, `descuento`, `total`, `monto_pagado`, `cambio`, `estado` (`Completada`, `Pendiente`, `Anulada`), `motivo_anulacion`, `id_usuario_anula (FK NULL)`, `fecha_hora`, *(campos extensibles DTE: `codigo_generacion`, `numero_control`, `sello_recepcion`, `estado_dte`)*.
    - `detalle_ventas`: `id_detalle (PK)`, `id_venta (FK)`, `id_producto (FK)`, `presentacion` (`Detalle`, `Caja`, `Mayoreo`), `cantidad_vendida (DECIMAL(18,3))`, `cantidad_unidades_base (DECIMAL(18,3))`, `precio_unitario (DECIMAL(18,4))`, `costo_unitario_base (DECIMAL(18,4))`, `descuento (DECIMAL(18,2))`, `subtotal (DECIMAL(18,2))`.
26. **`cuentas_por_cobrar` (CxC)** + **`abonos_cxc`** *(preparado y funcional por `RF-07`/`US-14`, inactivo si ningún cliente tiene `permite_credito = 1`)*:
    - `cuentas_por_cobrar`: `id_cxc (PK)`, `id_venta (FK UNIQUE)`, `id_cliente (FK)`, `monto_total`, `monto_pagado`, `saldo_pendiente`, `fecha_emision`, `fecha_vencimiento`, `estado` (`Pendiente`, `Parcial`, `Pagada`, `Anulada`).
    - `abonos_cxc`: `id_abono (PK)`, `id_cxc (FK)`, `id_corte (FK NULL)`, `id_usuario (FK)`, `monto`, `metodo_pago`, `referencia`, `notas`, `fecha_hora`.

#### Bloque F — Comercio Electrónico (2 tablas adicionales)
27. **`pedidos_web`** + **`detalle_pedidos_web`**:
    - `pedidos_web`: `id_pedido_web (PK)`, `codigo_pedido (UNIQUE)` (`WEB-YYYYMMDD-0001`), `id_cliente (FK NULL)`, `cliente_nombre`, `cliente_telefono`, `cliente_correo`, `tipo_entrega` (`RetiroTienda`, `EnvioDomicilio`), `direccion_entrega`, `referencia_ubicacion`, `metodo_pago` (`ContraEntrega`, `Transferencia`, `Wompi`), `referencia_pago_pasarela`, `comprobante_transferencia_url`, `subtotal`, `costo_envio`, `total`, `estado_pago` (`Pendiente`, `Pagado`, `Rechazado`, `Reembolsado`), `estado_pedido` (`Nuevo`, `Confirmado`, `Preparando`, `ListoRetiro`, `EnRuta`, `Entregado`, `Cancelado`), `id_venta (FK NULL)`, `notas_cliente`, `fecha_creacion`, `fecha_actualizacion`.
    - `detalle_pedidos_web`: `id_detalle_web (PK)`, `id_pedido_web (FK)`, `id_producto (FK)`, `presentacion` (`Detalle`, `Caja`), `cantidad (DECIMAL(18,3))`, `cantidad_unidades_base (DECIMAL(18,3))`, `precio_unitario (DECIMAL(18,4))`, `subtotal (DECIMAL(18,2))`.

### 4.3 Datos Semilla Iniciales (Seed Obligatorio)
- **13 Categorías de Ferretería La Carmenza:** `Herramientas Manuales`, `Herramientas Eléctricas e Inalámbricas`, `Pintura y Accesorios`, `PVC`, `Cementos y Adhesivos`, `Plásticos`, `Madera`, `Lámina`, `Estructuras Metálicas`, `Tornillería`, `Clavos`, `Alambres`, `Grifería`.
- **8 Unidades de Medida:** `Unidad (UND, dec=0)`, `Caja (CAJ, dec=0)`, `Libra (LB, dec=1)`, `Yarda (YD, dec=1)`, `Vara (VR, dec=1)`, `Metro (M, dec=1)`, `Centímetro (CM, dec=1)`, `Quintal (QQ, dec=1)`.
- **3 Roles:** `Admin`, `Cajero`, `Bodega`.
- **Cliente Genérico:** `Consumidor Final` (`id_cliente = 1`, `permite_credito = 0`).
- **Configuración Inicial:** Datos de Claudia Carolina Araujo Márquez, dirección Ruta Militar, horario `L-V 7-17 / S 7-12`, fondo inicial `\$50.00`, stock mínimo `3`.

---

## 5. Motor Matemático, Financiero y Reglas del Negocio Ferretero

### 5.1 Precisión y Redondeo Financiero
En Python (`decimal.Decimal` con `ROUND_HALF_UP`) y en C# (`decimal` con `MidpointRounding.AwayFromZero`):
- **Totales monetarios:** 2 decimales (`Round2`).
- **Cantidades / Stock / Fracciones:** 3 decimales (`Round3`).
- **Costos y precios unitarios:** 4 decimales (`Round4`).
- **Desglose de IVA 13% incluido (El Salvador):**
  $$\text{Subtotal Neto} = \text{Round2}\left(\frac{\text{Total}}{1.13}\right), \qquad \text{IVA} = \text{Round2}(\text{Total} - \text{Subtotal Neto})$$

### 5.2 Lógica Unificada de Inventario en Unidad Base y Venta Dual (Detalle vs. Caja)
A diferencia de sistemas rígidos que se confunden con quintales y libras, **todo el inventario se almacena en la unidad de venta más pequeña (`id_unidad_base`)**:

1. **Ejemplo A — Clavos (Base: `Libra`, Empaque: `Caja/Quintal`, `cantidad_por_empaque = 100`):**
   - Compran 2 quintales → el sistema suma automáticamente `2 × 100 = 200.000` libras al `stock_actual`.
   - En POS venden `2.5` libras (modo **Detalle**, `es_granel = 1`) → descuenta `2.500` libras a `precio_detalle`.
   - En POS venden `1` caja/quintal (modo **Caja**, alternando con `[Espacio]`) → descuenta `100.000` libras a `precio_caja`.
2. **Ejemplo B — Tornillos o Accesorios (Base: `Unidad`, Empaque: `Caja`, `cantidad_por_empaque = 50`):**
   - Venden `12` tornillos → modo **Detalle**, descuenta `12.000` unidades a `precio_detalle`.
   - Venden `2` cajas → modo **Caja**, descuenta `100.000` unidades a `precio_caja`.
3. **Ejemplo C — Cable / Manguera / Varilla (Base: `Metro` o `Yarda` o `Vara`):**
   - `es_granel = 1`, permite vender `3.5` metros o `0.5` varas directamente.
4. **Cálculo de Stock Disponible Real (para POS y E-Commerce):**
   $$\text{Stock Disponible} = \text{Round3}(\text{stock\_actual} - \text{stock\_reservado\_web})$$

### 5.3 Fórmula de Efectivo Esperado en Corte X / Corte Z (Heredada de Coreas ERP)
$$\begin{aligned}
\text{Efectivo Esperado} &= \text{Fondo Inicial (\$50.00 default)} \\
&+ \text{Ventas en Efectivo del Turno (incluye fracción efectivo en pagos mixtos)} \\
&+ \text{Abonos CxC en Efectivo del Turno (excluyendo anticipos iniciales duplicados)} \\
&+ \text{Ingresos Manuales de Caja} \\
&- \text{Retiros y Gastos Manuales de Caja} \\
&- \text{Anulaciones / Devoluciones en Efectivo del Turno}
\end{aligned}$$
- **Diferencia de Arqueo:** $\text{Round2}(\text{Efectivo Físico Contado por Denominaciones} - \text{Efectivo Esperado})$.

### 5.4 Flujo de Alzas de Costo en Compras (Autorización de Admin)
Al registrar una compra (`POST /api/v1/compras`):
1. Convierte `cantidad_ingresada` a `cantidad_unidades_base` y calcula `costo_unitario_base`.
2. Incrementa `productos.stock_actual` y registra entrada en `kardex_inventario`.
3. Si `condicion_pago == "Credito"`, genera automáticamente la fila en `cuentas_por_pagar` sumando `proveedores.dias_credito` a la fecha de vencimiento.
4. Si `|costo_nuevo - precio_compra_actual| >= 0.0001`:
   - Actualiza `productos.precio_compra = costo_nuevo`.
   - **No cambia `precio_detalle` ni `precio_caja` todavía.**
   - Inserta solicitud en `cambios_precios` con estado `Pendiente` y `precio_detalle_sugerido = Round2(costo_nuevo * (1 + margen_default/100))`.
   - Al entrar el **Admin**, aprueba/ajusta el nuevo precio y el sistema ofrece imprimir de inmediato las nuevas viñetas de góndola.

### 5.5 Flujo Transaccional de Pedidos Web y Reserva Atómica de Stock
1. Cliente confirma carrito en la tienda web (`POST /api/v1/web/pedidos`).
2. En una transacción InnoDB, FastAPI ejecuta `SELECT stock_actual, stock_reservado_web FROM productos WHERE id_producto IN (...) FOR UPDATE`.
3. Verifica que `(stock_actual - stock_reservado_web) >= cantidad_unidades_base` en cada línea. Si falla alguno, hace `ROLLBACK` y retorna `409 Conflict` detallando el artículo sin existencia suficiente.
4. Incrementa `stock_reservado_web` y registra movimiento `RESERVA_WEB` en `kardex_inventario`.
5. Cuando el pedido se paga vía **Wompi** (webhook verificado) o el cajero lo despacha/cobra en caja:
   - Se convierte formalmente en una fila de `ventas` (`origen = 'WEB'`).
   - Descuenta definitivamente `stock_actual` y libera `stock_reservado_web`, asentando `VENTA_WEB` en `kardex_inventario`.
6. Si el pedido web se cancela o expira sin pago, se libera `stock_reservado_web` (`LIBERACION_WEB`).

---

## 6. Arquitectura de Contingencia Offline (Cola Local SQLite en C# .NET)

Requisito crítico de la propuesta (`RNF-03`, `US-20`) para que la caja nunca se detenga si falla el internet en La Unión:

```mermaid
sequenceDiagram
    participant Cajero
    participant POS as POS C# .NET
    participant LocalDB as SQLite Local
    participant API as FastAPI Cloud

    Note over POS,LocalDB: Sincronización periódica (cada 5 min en línea)
    API-->>POS: GET /api/v1/sync/catalogo (delta por fecha_actualizacion)
    POS->>LocalDB: Actualiza espejo local de productos, precios y usuarios

    Note over Cajero,API: Escenario: Corte temporal de internet
    Cajero->>POS: Cobra venta en efectivo (F2)
    POS->>API: POST /api/v1/ventas (timeout 3s / Sin red)
    API--xPOS: Error de conexión
    POS->>LocalDB: Guarda venta en cola_offline (uuid_operacion, estado='PENDIENTE')
    POS->>LocalDB: Descuenta stock en espejo local
    POS->>Cajero: Imprime ticket térmico marcado "OFFLINE"

    Note over POS,API: Al restablecerse la conexión (Background Worker cada 30s)
    POS->>API: POST /api/v1/sync/ventas-offline (lote con uuid_operacion)
    API->>API: Verifica uuid_operacion (si ya existe, ignora sin duplicar)
    API-->>POS: 200 OK (mapeo uuid -> num_comprobante definitivo)
    POS->>LocalDB: Marca registros como SINCRONIZADO
```

- **Regla de Oro Offline:** En modo offline se permiten **ventas de contado (Efectivo)** y **cotizaciones**, restringiendo acciones críticas que exigen consistencia global (ajustes de inventario, aprobación de compras o pagos CxP) hasta recuperar conexión.

---

## 7. Contrato de API REST Centralizada (Python FastAPI + JWT)

**URL Base:** `https://api.ferreterialacarmenza.com/api/v1` (Documentación interactiva automática en `/docs` con Swagger UI).

### 7.1 Autenticación y Seguridad
- `POST /auth/login` → Retorna `access_token` (JWT HS256, 8h) + `refresh_token` + perfil y permisos del usuario.
- `POST /auth/autorizar-admin` → Valida credenciales de un `Admin` sin cerrar la sesión del `Cajero` activo (para autorizar anulaciones, retiros de caja, mermas o descuentos sobre el tope).
- `GET /auth/me` → Datos del usuario autenticado.

### 7.2 Catálogo e Inventario
- `GET /productos` *(filtros: `q`, `id_categoria`, `id_marca`, `stock_bajo`, `destacados`, `visible_web`, `page`, `limit`)*
- `GET /productos/buscar-codigo/{codigo}` *(busca por `codigo_barras` o `sku_interno` en `< 100 ms`)*
- `POST /productos` / `PUT /productos/{id}` / `DELETE /productos/{id}` *(borrado lógico)*
- `POST /productos/{id}/imagenes` *(subida y compresión automática a WebP)*
- `GET /productos/generar-sku` *(retorna siguiente correlativo `FLC-XXXXXX`)*
- `CRUD /categorias`, `CRUD /marcas`, `GET /unidades-medida`
- `GET /kardex?id_producto=&desde=&hasta=&tipo=`
- `GET /cambios-precio?estado=Pendiente` | `POST /cambios-precio/{id}/resolver` *(solo Admin)*
- `POST /mermas` | `GET /mermas`
- `POST /conteos/iniciar` | `POST /conteos/{id}/escanear` | `POST /conteos/{id}/cerrar` | `POST /conteos/{id}/aplicar-ajuste` *(solo Admin)*

### 7.3 Compras, Proveedores y CxP
- `CRUD /proveedores`
- `GET /compras` | `POST /compras` *(actualiza stock, kardex, CxP y detecta cambios de costo)*
- `GET /cxp` *(facturas pendientes/vencidas por proveedor)* | `POST /cxp/{id}/pagos`

### 7.4 POS, Caja, Cotizaciones y CxC
- `GET /caja/activa` | `POST /caja/abrir` *(default \$50)* | `POST /caja/movimientos` | `GET /caja/resumen-x` | `POST /caja/cerrar-z` | `GET /caja/historial`
- `GET /ventas` | `POST /ventas` *(idempotente vía `uuid_operacion`, soporta pagos combinados)* | `POST /ventas/{id}/anular` *(requiere Admin)*
- `POST /sync/catalogo` *(delta para SQLite offline)* | `POST /sync/ventas-offline`
- `GET /cotizaciones` | `POST /cotizaciones` | `POST /cotizaciones/{id}/convertir-venta`
- `CRUD /clientes` | `GET /cxc` | `POST /cxc/{id}/abonos`

### 7.5 Tienda Web E-Commerce y Pasarela Wompi (Endpoints Públicos + Gestión)
- **Públicos (sin JWT):**
  - `GET /web/catalogo` *(productos visibles con `stock_disponible > 0` o indicador agotado, filtros por categoría/marca/precio y destacados)*
  - `GET /web/productos/{slug}` *(ficha completa con galería y escalas Detalle/Caja)*
  - `GET /web/config-publica` *(horarios, dirección, WhatsApp, tarifas de envío, métodos de pago activos)*
  - `POST /web/pedidos` *(crea pedido, reserva stock atómicamente y opcionalmente genera enlace/transacción Wompi)*
  - `GET /web/pedidos/seguimiento/{codigo_pedido}` *(consulta de estado para el cliente)*
  - `POST /web/webhooks/wompi` *(validación de firma criptográfica y confirmación de pago)*
- **Privados (POS/Admin):**
  - `GET /pedidos-web` | `PATCH /pedidos-web/{id}/estado` | `POST /pedidos-web/{id}/despachar-venta`

### 7.6 Reportes y Exportación
- `GET /reportes/dashboard?desde=&hasta=` *(KPIs: ventas, utilidad bruta real, mermas, CxP por vencer, stock bajo, pedidos web pendientes)*
- `GET /reportes/ventas/excel` | `GET /reportes/ventas/pdf`
- `GET /reportes/inventario-valorizado/excel`
- `GET /reportes/flujo-caja/pdf`

---

## 8. Especificación del ERP / POS de Escritorio (C# .NET)

Aplicación Windows (.NET 8 — WPF / Blazor Hybrid o WinForms moderno) optimizada para el equipo de caja de Ferretería La Carmenza (Intel, 8 GB RAM, Windows 10/11).

### 8.1 Mapa de Atajos Keyboard-First (Heredado de Coreas ERP)
| Tecla | Acción en Terminal POS |
| :--- | :--- |
| **`F1`** | Foco inmediato a búsqueda / lector de código de barras |
| **`F2`** | Abrir modal de **Cobro** (Efectivo, Tarjeta, Transferencia o Pago Mixto) |
| **`F3`** | **Creación Rápida de Cliente** |
| **`F4`** | Aplicar **Descuento** (si supera el % del cajero, solicita PIN/clave de Admin) |
| **`F5`** | Guardar carrito actual como **Cotización** (o cargar cotización existente) |
| **`F6`** | Registrar **Merma / Avería** (con autorización Admin) |
| **`F7`** | Reimprimir **Último Ticket Térmico** |
| **`F8`** | **Entradas / Salidas / Retiros de Caja** |
| **`F9`** | Limpiar carrito / Nueva venta |
| **`F11` / `F12`** | **Corte X** (arqueo parcial) / **Corte Z** (cierre definitivo del día) |
| **`Espacio`** | *(Input vacío)* Abre **Buscador Predictivo**.<br>*(En celda Cantidad)* Alterna entre **Precio Detalle** y **Precio Caja**. |

### 8.2 Módulos Principales de Escritorio
1. **Dashboard Ejecutivo:** KPIs del día, alertas de stock bajo (`<= 3`), avisos de pedidos web nuevos y vencimientos de CxP.
2. **Punto de Venta (POS):** Carrito keyboard-first, indicador de estado de red (`En Línea` / `Modo Offline`), botón de cotizaciones y bandeja lateral de pedidos web por despachar.
3. **Catálogo e Inventario:** CRUD de productos con generador de SKU, carga de fotos para la web, switch `Destacado en Web`, alertas de stock, Kardex por producto e **impresión masiva de viñetas con código de barras**.
4. **Conteos Físicos y Mermas:** Sesiones de conteo por categoría/pasillo, reporte comparativo (Sistema vs. Físico vs. \$ Descuadre) y aplicación de ajuste exclusivo por Admin.
5. **Compras, Proveedores y CxP:** Registro de facturas de compra, programación de vencimientos CxP, registro de pagos a proveedores y **bandeja de Cambios de Precio pendientes de autorización**.
6. **Historial de Ventas, Cotizaciones y Pedidos Web:** Reimpresión de tickets, conversión de cotizaciones a venta en 1 clic, cambio de estado de pedidos web y anulaciones autorizadas.
7. **Cortes de Caja:** Apertura (default `\$50.00`), movimientos manuales, calculadora de arqueo por denominaciones (`\$100` a `\$0.01`) e impresión térmica de Corte X/Z.
8. **Clientes y CxC:** Directorio de clientes y módulo CxC opcional (habilitable por cliente).
9. **Reportes, Usuarios y Configuración:** Exportadores Excel/PDF, gestión de usuarios (`Admin`/`Cajero`) y configuración de impresora térmica y negocio.

---

## 9. Especificación de la Plataforma Web E-Commerce (HTML5 / CSS3 / JS / Bootstrap 5)

Desarrollada con carga ultrarrápida y arquitectura desacoplada consumiendo exclusivamente `/api/v1/web/*`:

1. **Portada (`index.html`):**
   - Navbar fija (Azul `#0F3D7A`) con logo, buscador instantáneo, categorías y contador de carrito (Amarillo `#F59E0B`).
   - Banner principal con horario (`L–V 7am–5pm / Sáb 7am–12pm`), ubicación Ruta Militar y acceso directo a WhatsApp.
   - Carrusel/Grilla dinámica de **Productos Destacados** (`es_destacado = 1`) y sección de **Ofertas Activas**.
   - Accesos visuales a las **13 categorías ferreteras**.
2. **Catálogo y Buscador (`catalogo.html`):**
   - Filtros laterales/móviles por categoría, marca, rango de precio y disponibilidad en tiempo real.
   - Tarjetas mostrando foto optimizada (WebP), nombre, precio Detalle y badge de precio por Caja si aplica.
3. **Ficha de Producto (`producto.html`):**
   - Galería de fotos, especificaciones técnicas, selector de presentación (**Unidad/Detalle** vs. **Caja**), stock disponible en vivo y botón **Agregar al Carrito**.
4. **Carrito y Checkout (`checkout.html`):**
   - Resumen editable de artículos y subtotales.
   - Selección de entrega: **Retiro en tienda (Gratis)** o **Envío a domicilio** (con dirección y referencia).
   - Selección de pago: **Efectivo / Pago contra entrega**, **Transferencia bancaria** (muestra datos de cuenta configurados) o **Pago en línea (Wompi)**.
   - Pantalla de confirmación con código `WEB-YYYYMMDD-XXXX` y botón para compartir el resumen por WhatsApp a la ferretería.
5. **Seguimiento de Pedido (`seguimiento.html`):**
   - Permite al cliente ingresar su código `WEB-...` y ver el estado actual (`Nuevo` → `Preparando` → `Listo para Retiro / En Ruta` → `Entregado`).

---

## 10. Matriz de Seguridad, Roles y Autorizaciones

| Operación / Módulo | Cajero | Bodega *(Opcional)* | Admin |
| :--- | :---: | :---: | :---: |
| Vender en POS, emitir tickets y cotizaciones | ✅ | ❌ | ✅ |
| Aplicar descuento dentro del tope configurado | ✅ | ❌ | ✅ |
| Aplicar descuento superior al tope | 🔒 *(Clave Admin)* | ❌ | ✅ |
| Abrir turno de caja y registrar movimientos | ✅ | ❌ | ✅ |
| Ejecutar Corte X / Corte Z | 🔒 *(Clave Admin)* | ❌ | ✅ |
| Anular ventas o descargar mermas | 🔒 *(Clave Admin)* | ❌ | ✅ |
| Consultar catálogo y ejecutar conteos físicos | ✅ | ✅ | ✅ |
| Modificar costos / Aprobar cambios de precio | ❌ | ❌ | ✅ |
| Aplicar ajustes definitivos de inventario | ❌ | ❌ | ✅ |
| Registrar compras y gestionar CxP / Proveedores | ❌ | ✅ *(Solo recepción)* | ✅ |
| Despachar pedidos web en mostrador | ✅ | ✅ | ✅ |
| Reportes financieros, Usuarios y Configuración | ❌ | ❌ | ✅ |

**Medidas de Seguridad Transversales (`RNF-04`):**
- Contraseñas con **BCrypt** (factor de costo 12).
- Comunicaciones externas obligatorias sobre **HTTPS (TLS/SSL)**.
- Consultas 100% parametrizadas (SQLAlchemy/ORM en FastAPI) contra inyección SQL.
- CORS estricto permitiendo únicamente el dominio del E-Commerce y el cliente POS.
- Registro en `bitacora_auditoria` de toda anulación, cambio de costo, ajuste de inventario y cierre de caja.

---

## 11. Motores de Impresión Térmica (ESC/POS), Viñetas de Código de Barras y Reportes

1. **Tickets Térmicos (80mm / 58mm):**
   - Impresión directa USB sin diálogos intermedios desde C# .NET (`PrintDocument` / comandos ESC/POS para corte automático y apertura de gaveta).
   - Formatos: Ticket de Venta (Detalle/Caja), Cotización con fecha de vigencia, Recibo de Movimiento de Caja, Corte X / Corte Z con arqueo por denominaciones y Comprobante de Despacho Web.
2. **Generador e Impresor de Viñetas con Código de Barras (Crítico por 0% códigos de fábrica):**
   - Genera código de barras **Code 128** a partir de `sku_interno` (`FLC-000001`).
   - Imprime etiquetas autoadhesivas o viñetas de góndola en rollo térmico o en hoja Carta (grilla 3×8) con: **Nombre del producto, Precio Detalle grande, Precio Caja (si aplica) y Código de Barras escaneable**.
3. **Reportes Gerenciales (Excel `.xlsx` y PDF):**
   - Ventas diarias/mensuales con utilidad bruta real (`Precio Venta - Costo Unitario - Mermas`).
   - Inventario valorizado a costo y alertas de reposición (`stock_actual <= stock_minimo`).
   - Calendario de Cuentas por Pagar (CxP) a proveedores y Flujo de Caja consolidado.

---

## 12. Estructura del Repositorio y Mapa de Sprints (US-01 a US-24)

Estructura recomendada de monorepo (o 3 carpetas independientes dentro de un solo repositorio Git para coordinar fácilmente a los 3 integrantes):

```text
ferreteria-la-carmenza/
├── docs/
│   └── BLUEPRINT_MAESTRO_LA_CARMENZA.md
├── database/                         # José Moisés Buruca (Sprint 1: US-02)
│   ├── 01_schema_mysql8_3fn.sql      # 27 tablas InnoDB 3FN + índices + FKs
│   ├── 02_seed_la_carmenza.sql       # 13 categorías, 8 unidades, roles, config
│   └── 03_views_reporting.sql        # Vistas de stock disponible, kardex, CxP
├── backend-api/                      # José Moisés Buruca (Sprints 1-4: US-05, US-08, US-15, US-21)
│   ├── app/
│   │   ├── core/                     # Config, Security JWT/BCrypt, Database
│   │   ├── models/                   # Modelos SQLAlchemy
│   │   ├── schemas/                  # Validación Pydantic v2
│   │   ├── services/                 # Lógica transaccional, Kardex, Caja, Wompi
│   │   └── routers/                  # Endpoints /api/v1/*
│   ├── requirements.txt
│   └── .env.example
├── desktop-erp/                      # Mauricio Coreas (Sprints 2-4: US-09, US-11, US-14, US-20)
│   ├── FerreteriaLaCarmenza.sln
│   ├── src/
│   │   ├── Core/                     # DTOs, FinancialRoundingHelper, Interfaces
│   │   ├── Infrastructure/           # ApiClient (HttpClient), SQLite Offline, PrintService ESC/POS
│   │   └── DesktopApp/               # Pantallas POS/ERP, Modales, Atajos F1-F12
├── ecommerce-web/                    # Ruth Marina Morales (Sprints 1-4: US-04, US-10, US-16, US-22)
│   ├── index.html
│   ├── catalogo.html
│   ├── producto.html
│   ├── checkout.html
│   ├── seguimiento.html
│   ├── css/                          # styles.css (Azul/Amarillo/Rojo)
│   └── js/                           # api.js, cart.js, catalog.js, checkout.js
└── README.md
```

### Hoja de Ruta Inmediata
- **Paso 1 (Completado):** Blueprint Maestro Unificado.
- **Paso 2 (Siguiente):** Generar el script SQL completo para **MySQL 8.0 (3FN)** (`database/01_schema_mysql8_3fn.sql`, `02_seed_la_carmenza.sql`, `03_views_reporting.sql`).
- **Paso 3 (Posterior):** Construir la estructura del proyecto y el código base de **FastAPI**, **ERP/POS C# .NET** y **E-Commerce Bootstrap 5**.

# Ferretería La Carmenza — Sistema Integral ERP / POS / API REST / E-Commerce

Proyecto de Prácticas Profesionales (**ITCA-FEPADE, MEGATEC La Unión**) desarrollado bajo marco ágil **Scrum (4 Sprints / 8 semanas)** para **Ferretería La Carmenza**.

- **Documentación Maestra:** [BLUEPRINT_MAESTRO_LA_CARMENZA.md](./BLUEPRINT_MAESTRO_LA_CARMENZA.md)
- **Equipo:**
  - **Mauricio Enrique Coreas Chávez** — Product Owner / ERP & POS de Escritorio (`desktop-erp/`)
  - **José Moisés Buruca Girón** — Scrum Master / Base de Datos MySQL 8.0 y API FastAPI (`database/`, `backend-api/`)
  - **Ruth Marina Morales de Alvarado** — Tienda Web E-Commerce (`ecommerce-web/`)

---

## Estructura del Proyecto

```text
├── BLUEPRINT_MAESTRO_LA_CARMENZA.md
├── database/
│   ├── 01_schema_mysql8_3fn.sql      # 27 tablas InnoDB en 3FN
│   ├── 02_seed_la_carmenza.sql       # 13 categorías, 8 unidades, roles, config
│   └── 03_views_reporting.sql        # 7 vistas gerenciales y de stock real
├── backend-api/                      # Python 3.11+ / FastAPI / SQLAlchemy / JWT
├── desktop-erp/                      # C# .NET 9 WinForms + Blazor Hybrid + SQLite Offline + ESC/POS
└── ecommerce-web/                    # HTML5 + CSS3 + JS + Bootstrap 5 (Azul/Amarillo/Rojo)
```

---

## Arranque Rápido en Desarrollo Local

### 1. Base de Datos (Producción MySQL 8.0 o Desarrollo SQLite)
- **Para MySQL 8.0 (Cloud o Local):** Ejecuta en orden los 3 scripts dentro de `database/`.
- **Para pruebas locales inmediatas:** `backend-api` trae configurada una base SQLite automática (`ferreteria_dev.db`) con seed de las 13 categorías, 8 unidades y 6 productos ferreteros de ejemplo.

### 2. Levantar el Backend API REST (`backend-api/`)
```powershell
cd backend-api
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
- **Swagger UI interactivo:** `http://127.0.0.1:8000/docs`
- **Usuarios iniciales de prueba:**
  - Admin: `admin` / `Admin2026*`
  - Cajero: `cajero` / `Cajero2026*`

### 3. Ejecutar la App de Escritorio ERP / POS (`desktop-erp/`)
```powershell
cd desktop-erp
dotnet restore
dotnet run --project src\DesktopApp\FerreteriaLaCarmenza.DesktopApp.csproj
```
- Inicia sesión con `admin` / `Admin2026*`, abre turno en **Cortes de Caja** (fondo sugerido `$50.00`) y prueba el POS con el SKU `FLC-000001` (clavos por libra o caja).

### 4. Abrir la Tienda Web E-Commerce (`ecommerce-web/`)
```powershell
cd ecommerce-web
python -m http.server 5500
```
- Abre `http://127.0.0.1:5500/index.html` en tu navegador. Los pedidos creados en el checkout reservan stock en vivo y aparecen inmediatamente en la pantalla **Pedidos E-Commerce** del ERP de escritorio.

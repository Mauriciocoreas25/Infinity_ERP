# Guía de Despliegue Gratis: Supabase (PostgreSQL) + Vercel + POS Windows

Esta guía explica cómo publicar **Base de Datos + API REST + Tienda Web** en la nube con costo **\$0** y conectar la aplicación de escritorio POS de **Ferretería La Carmenza**.

---

## Paso 1 — Crear la Base de Datos en Supabase (PostgreSQL)

1. Crea una cuenta gratis en [https://supabase.com](https://supabase.com) y pulsa **New Project**.
   - **Name:** `ferreteria-la-carmenza`
   - **Database Password:** guarda bien esta contraseña (evita caracteres especiales como `@`, `#`, `/` o codifícalos en URL).
   - **Region:** la más cercana a El Salvador (ej. `East US (North Virginia)` o `Central US`).
2. Una vez listo el proyecto, entra a **Connect** (botón superior) → pestaña **Connection String** → elige **Transaction Pooler (puerto `6543`)**.
3. Copia la URI (se verá parecida a):
   ```text
   postgresql://postgres.xxxxx:TU_PASSWORD@aws-0-us-east-1.pooler.supabase.com:6543/postgres
   ```
   *(No necesitas crear tablas manualmente: al primer arranque de la API en Vercel, SQLAlchemy crea todas las tablas en Supabase y carga automáticamente los roles, usuarios iniciales, las 13 categorías, las 8 unidades ferreteras y los 6 artículos de ejemplo).*

---

## Paso 2 — Subir el Proyecto a GitHub

Desde la raíz del proyecto:
```powershell
git init
git add .
git commit -m "Sistema Ferreteria La Carmenza listo para Supabase y Vercel"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/ferreteria-la-carmenza.git
git push -u origin main
```

---

## Paso 3 — Desplegar la API FastAPI (`backend-api`) en Vercel

1. Entra a [https://vercel.com](https://vercel.com) → **Add New → Project** e importa tu repositorio de GitHub.
2. En **Root Directory**, haz clic en **Edit** y selecciona **`backend-api`**.
3. En **Environment Variables**, agrega estas 4 variables:
   - `DATABASE_URL` → pega tu URI de **Supabase Transaction Pooler (puerto 6543)**.
   - `JWT_SECRET_KEY` → una clave secreta larga y aleatoria (mínimo 32 caracteres).
   - `CORS_ORIGINS` → `*` *(o la URL final de tu tienda web en Vercel)*.
   - `APP_ENV` → `production`
4. Pulsa **Deploy**.
5. Al terminar, abre `https://TU-API.vercel.app/health` y `https://TU-API.vercel.app/docs` para confirmar que la API respondió `{"status":"ok"}` y creó las tablas en Supabase (**Table Editor**).

---

## Paso 4 — Desplegar la Tienda Web (`ecommerce-web`) en Vercel

1. Edita [ecommerce-web/js/config.js](./ecommerce-web/js/config.js) y actualiza `PROD_API_URL` con la URL real que te dio Vercel en el Paso 3:
   ```js
   const PROD_API_URL = "https://TU-API.vercel.app/api/v1";
   ```
2. Haz `git commit` y `git push`.
3. En Vercel → **Add New → Project** → importa el **mismo repositorio**, pero en **Root Directory** selecciona **`ecommerce-web`**.
4. Pulsa **Deploy**. ¡Listo! Ya tienes la tienda en línea con HTTPS conectada en tiempo real a Supabase.

---

## Paso 5 — Conectar y Empaquetar la App de Escritorio POS (`desktop-erp`)

1. Para generar el ejecutable listo para la PC de caja de Ferretería La Carmenza (sin necesidad de instalar Visual Studio en la ferretería):
   ```powershell
   dotnet publish desktop-erp\src\DesktopApp\FerreteriaLaCarmenza.DesktopApp.csproj -c Release -r win-x64 --self-contained true -o .\publicacion_pos_windows
   ```
2. Abre `publicacion_pos_windows\FerreteriaLaCarmenza.DesktopApp.exe`.
3. En la pantalla de Login, haz clic en el **ícono de engranaje** (arriba a la derecha) y escribe la URL de tu API en Vercel:
   ```text
   https://TU-API.vercel.app
   ```
4. Inicia sesión con `admin` / `Admin2026*` *(cambia la contraseña desde el módulo **Usuarios** después del primer ingreso)*.

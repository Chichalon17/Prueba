# Inventario HEMCO

App de inventario y solicitudes de herramientas, materiales y EPP.

- **Administrador**: aprueba o rechaza solicitudes, ve gráficas y exporta a Excel. También gestiona usuarios, planteles, áreas, categorías y ubicaciones (locker y estante).
- **Encargado de inventario**: agrega, edita y da de baja artículos, escanea códigos de barra, registra entradas, ajustes, entregas y devoluciones.
- **Trabajador**: pide material indicando si lo va a devolver o es de un solo uso, en qué área y en qué plantel se usará.
- **Sin conexión**: la app guarda lo que hacés y lo envía cuando vuelve la señal, pensado para Bonanza.
- **Plataformas**: APK para Android, app web instalable (PWA) para iPhone desde Safari y navegador en la PC.

## Estructura

| Carpeta | Qué es |
|---|---|
| `backend/` | Servidor en Python (FastAPI) para Cloudflare Workers con base de datos D1 |
| `backend/migrations/` | `0001` crea las tablas; `0002` carga el inventario inicial pasado de las fotos del cuaderno |
| `desktop/` | App de escritorio para Windows (Electron) que empaqueta la misma app |
| `app/www/` | La app (pantalla de inicio animada, pantallas por rol, escáner, gráficas, Excel, modo sin conexión) |
| `data/` | Inventario inicial en Excel y CSV |
| `.github/workflows/publicar.yml` | Publica el servidor, la app web y la APK cada vez que se suben cambios |
| `docs/` | Diseño y plan |

## Puesta en marcha (una sola vez)

1. **Crear la cuenta de Cloudflare**, gratis, en <https://dash.cloudflare.com/sign-up>.
2. **Crear un token de API** en Cloudflare: *My Profile → API Tokens → Create Token*. Usá la plantilla **"Edit Cloudflare Workers"** y agregale el permiso **Account → D1 → Edit**. Copiá el token.
3. **Copiar tu Account ID**. Está en la página principal de Cloudflare, en la columna derecha de *Workers & Pages*.
4. En GitHub, entrá al repositorio y andá a **Settings → Secrets and variables → Actions → New repository secret**. Creá estos 5 secretos:
   - `CLOUDFLARE_API_TOKEN`: el token del paso 2.
   - `CLOUDFLARE_ACCOUNT_ID`: el ID del paso 3.
   - `JWT_SECRET`: cualquier texto largo y secreto, por ejemplo 40 letras y números al azar.
   - `ADMIN_USER`: tu usuario de administrador, por ejemplo `cesar`.
   - `ADMIN_PASSWORD`: tu contraseña de administrador (mínimo 6 caracteres).
5. En GitHub: **Settings → Pages → Source: GitHub Actions** (una sola vez).
6. Andá a **Actions → Publicar → Run workflow**. Al terminar:
   - El servidor queda en `https://inventario-hemco-api.<tu-subdominio>.workers.dev`.
   - La app web queda en `https://chichalon17.github.io/Prueba/`.
   - La **APK** queda en la sección **Releases** del repositorio, con el nombre `Inventario-HEMCO.apk`.

A partir de ahí, cada cambio que se sube vuelve a publicar todo solo.

## Instalar

- **Android**: descargá `Inventario-HEMCO.apk` desde Releases en el teléfono, abrila y permití "instalar apps de origen desconocido".
- **iPhone**: abrí `https://chichalon17.github.io/Prueba/` en **Safari**, tocá Compartir y luego **Agregar a pantalla de inicio**. Tiene que quedar instalada así para que funcione sin señal.
- **PC (Windows)**: descargá `Inventario-HEMCO-PC.exe` desde Releases (etiqueta *pc*) e instalalo. Si aparece "Windows protegió tu PC", tocá **Más información → Ejecutar de todas formas** (el instalador no está firmado). También funciona desde el navegador en la dirección de la app web.

## Inventario inicial

Viene de las fotos del cuaderno (`data/Inventario inicial HEMCO.xlsx`). Así se interpretaron:

- Las páginas 005 a 011 quedaron en **"Bodega general"**, y el segundo "Estante 8" se tomó como **Estante 9**.
- Las salidas anotadas en el cuaderno **se restaron** de la cantidad y quedan en el historial como "salida anterior al sistema".
- Los artículos sin cantidad entran con 0 para que el encargado los cuente y ajuste.

Para cambiar el inventario inicial antes de la primera publicación, editá `data/inventario_inicial.csv` y corré `python backend/scripts/build_seed.py`.

## Desarrollo

```bash
cd backend && pip install fastapi uvicorn httpx pytest pytest-asyncio
python -m pytest            # pruebas
JWT_SECRET=dev python server_local.py   # servidor local con SQLite en :8000
cd ../app && npm install && npm run vendor && python -m http.server -d www 5173
```

`server_local.py` también sirve como **respaldo sin Cloudflare**: corre el mismo servidor en cualquier PC o VPS con SQLite.

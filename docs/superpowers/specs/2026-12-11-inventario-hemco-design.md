# Diseño — App de inventario y solicitudes de materiales (HEMCO)

Fecha: 2026-12-11 · Autor del pedido: César

## 1. Intención y por qué

César trabaja en HEMCO, una empresa con varios planteles. Hoy no hay un control claro de qué herramientas, materiales y EPP se entregan, a quién, para qué área y en qué plantel, ni de qué herramientas siguen fuera sin devolver. La app debe:

- Dar a los trabajadores una forma simple de **solicitar** material desde el teléfono.
- Dar al administrador el **control y la aprobación** de cada salida.
- Dejar un **registro completo de movimientos** para saber cuánto se consume, quién lo pide y qué falta por devolver.
- Funcionar **sin servidor local**, con datos móviles o wifi, desde PC, Android e iPhone.
- Funcionar **sin conexión** donde la señal es mala (Bonanza) y sincronizar al recuperar red.

Por ahora es una herramienta para el equipo o área de César. No es un sistema corporativo integrado con TI de HEMCO, aunque el diseño no debe impedir crecer.

## 2. Usuarios y roles

| Rol | Puede |
|---|---|
| **Administrador** | Crear, editar y desactivar usuarios de cualquier rol; crear y editar **plantas/planteles**, **áreas** y **categorías**; aprobar o rechazar solicitudes; ver todo el historial; ver gráficas; exportar a Excel. Entra desde PC o teléfono con su usuario. |
| **Encargado de inventario** | Agregar, editar y eliminar artículos; ajustar existencias (entradas de stock); escanear códigos de barra con la cámara para registrar o buscar artículos; **entregar** el material de solicitudes aprobadas; **registrar devoluciones**. No aprueba solicitudes ni gestiona usuarios. |
| **Trabajador** | Ver el catálogo con disponibilidad; crear solicitudes; ver el estado y el historial de **sus** solicitudes. Nada más. |

Una sola app; la interfaz cambia según el rol al iniciar sesión (usuario + contraseña).

## 3. Catálogo (qué se controla)

Categorías iniciales (editables por el admin):
- Herramientas (taladros, escaleras, eslingas…)
- Material de instalaciones residenciales
- Repuestos y consumibles de motor (baleros, grasas…)
- EPP (lentes, tapones de oído, guantes, filtros de humo…)
- Material eléctrico (cables, borneras, transformadores…)
- Instrumentación (sensores, PLC…)

Cada artículo: nombre, categoría, código de barras (opcional, único), unidad (unidad, metro, litro, caja…), existencia actual, existencia mínima (para alerta), **tipo por defecto: retornable o consumible**, foto opcional, activo/inactivo.

**Una sola bodega** (hoy todo está en el plantel HEMCO). El plantel de la solicitud es un dato de *dónde se usa*, no de dónde sale. El admin puede agregar planteles; el modelo deja preparado (sin construirlo ahora) poder separar bodegas por plantel en el futuro. *(Respuesta de César.)*

**Control por cantidad**: las herramientas retornables se controlan por cantidad ("Juan tiene 2 taladros"), no unidad por unidad. *(Respuesta de César.)*

**Arranque desde cero**: no hay datos que importar; el encargado carga el catálogo (con ayuda del escáner). *(Respuesta de César.)*

## 4. Flujo de una solicitud

1. **Trabajador** crea solicitud: uno o varios artículos con cantidad; por cada línea, **¿se devuelve o es de un solo uso?** (precargado con el tipo del artículo, editable); **área** donde se usará; **plantel** donde se usará; comentario opcional.
2. Estado **Pendiente** → el administrador recibe aviso dentro de la app.
3. **Administrador** aprueba (puede ajustar cantidades) o rechaza con motivo.
4. **Encargado** entrega el material → estado **Entregada**; se descuenta del inventario del plantel.
5. Para líneas retornables: queda **Pendiente de devolución** hasta que el encargado registra la devolución (total o parcial, con estado: bueno / dañado / perdido). Al devolver en buen estado, vuelve a existencias.
6. Solicitud **Cerrada** cuando todo está entregado y devuelto (o era consumible).

Estados: Pendiente → Aprobada / Rechazada → Entregada (o Entregada parcialmente) → (Devolución parcial) → Cerrada. Cancelada (por el trabajador mientras esté Pendiente).

Reglas de existencias *(decisión del diseñador)*: el trabajador ve la disponibilidad; el admin puede aprobar aunque falte stock, pero la app le avisa. Al aprobar **se reserva** la cantidad (la disponibilidad = existencia − reservado), así dos solicitudes no se pelean el mismo material. El encargado puede entregar parcialmente; lo pendiente queda abierto.

## 5. Registro de movimientos (auditoría)

Toda acción que cambie inventario o solicitudes queda en un historial **inalterable**: alta/edición/baja de artículo, entrada de stock, ajuste, solicitud creada, aprobada, rechazada, entregada, devuelta, cancelada. Cada registro guarda: quién, cuándo, artículo, cantidad, plantel, área, solicitud relacionada y nota. Eliminar un artículo es una baja lógica; su historial se conserva.

## 6. Reportes, gráficas y Excel

**Gráficas (panel del admin):**
- Quién pide más EPP (ranking de trabajadores).
- Artículos más consumidos.
- Consumo por área y por plantel.
- Herramientas fuera sin devolver (lista con días fuera).
- Artículos bajo el mínimo.
Filtros: rango de fechas, plantel, área, categoría.

**Exportar a Excel (.xlsx):**
- Consumo por artículo (cantidad total usada en el periodo), con desglose por plantel y área.
- Consumo por trabajador.
- Historial de movimientos.
- Inventario actual por plantel.
- Herramientas pendientes de devolución.

## 7. Escáner de código de barras

Desde el teléfono, el encargado abre la cámara, escanea y:
- Si el código existe → abre el artículo (para ajustar stock, entregar o recibir).
- Si no existe → crea un artículo nuevo con ese código y le pone nombre.
El trabajador también puede escanear para buscar un artículo al solicitar. Funciona en Android (Chrome) y en iPhone (Safari) usando la cámara del navegador.

## 7b. Identidad visual y pantalla de inicio *(pedido de César)*

- Logo: **Mineros Nicaragua** (archivo `assets/logo-mineros-nicaragua.png`, aportado por César). Colores tomados del logo: verde oscuro (texto "Mineros"), verde lima (diente de león) y naranja ("NICARAGUA").
- **Pantalla de inicio animada** al abrir la app en PC, APK y PWA, al estilo de la de CR TECH (unos 2–3 s y luego el login o el panel):
  1. La palabra "Mineros" **sube desde abajo** y aparece.
  2. Aparece "NICARAGUA".
  3. El **diente de león suelta sus semillas**, que se van flotando hacia arriba a la derecha.
- El diente de león se redibuja como SVG para poder animar cada semilla; el texto se anima con CSS. Se respeta "reducir movimiento" del sistema (sin animación) y se muestra solo al abrir la app, no en cada pantalla.

## 8. Enfoques considerados

1. **App web instalable (PWA) + servidor Python en la nube** — *ELEGIDO por César.* Un solo código para PC, Android e iPhone; en iPhone se instala desde Safari ("Agregar a pantalla de inicio"), sin App Store ni costo. Actualizaciones instantáneas. No aparece en tiendas.
2. **Apps nativas (APK + App Store) + programa de PC aparte** — descartado: tres cosas que mantener, USD 99/año de Apple, revisiones de Apple, no es Python.
3. **PWA sobre Supabase sin servidor propio** — descartado: casi todo en JavaScript, más dependencia del proveedor; César prefiere Python.

**Distribución por plataforma** *(pedido de César)*, todo con el mismo código web:
- **Android → APK** instalable a mano (sin Play Store), generada con **Capacitor**: la app trae sus pantallas dentro, abre sin señal desde el primer uso y usa la cámara nativa para escanear.
- **iPhone → PWA** desde Safari ("Agregar a pantalla de inicio"). Debe instalarse en la pantalla de inicio para conservar los datos sin conexión.
- **PC → navegador** o app instalada desde Chrome/Edge.

## 9. Decisiones técnicas (del diseñador)

- **Plataforma: Cloudflare** (pedido de César). Backend en **Python + FastAPI sobre Cloudflare Python Workers** (disponibles de forma general desde sept. 2026), base de datos **Cloudflare D1** (SQL/SQLite), frontend PWA en **Cloudflare Pages**. Plan gratis; no se duerme. Límites gratis de D1 de sobra para este volumen; si un día se superan, se pasa al plan pago de Workers (USD 5/mes).
- **Autenticación:** usuario + contraseña con hash, token de sesión (JWT). Sesión larga en el teléfono (30 días); botón de cerrar sesión. Sin correo: **el admin restablece contraseñas**. *(Decisión del diseñador.)*
- **Frontend:** PWA responsiva (diseño móvil primero; vista ampliada en PC para el admin). Manifest + service worker para instalarla.
- **Escáner:** librería de lectura de códigos en el navegador (p. ej. ZXing / html5-qrcode), formatos EAN-13, Code-128 y QR.
- **Excel:** el servidor entrega los datos y el archivo .xlsx se arma en el navegador (SheetJS/ExcelJS), para no chocar con el límite de CPU por petición del plan gratis de Workers. *(Decisión del diseñador.)*
- **HTTPS:** incluido en Cloudflare (la cámara lo exige).
- **Áreas:** una lista única para todos los planteles, editable por el admin. *(Decisión del diseñador.)*
- **Idioma:** todo en español. Zona horaria America/Managua.
- **Modo sin conexión** *(pedido de César: en Bonanza no hay buena red)*:
  - La app guarda en el teléfono (IndexedDB) el catálogo, existencias, áreas, planteles y las solicitudes del usuario; se refrescan cada vez que hay red.
  - Sin señal se puede: ver catálogo, escanear, **crear solicitudes**, y (admin/encargado) **aprobar, entregar, registrar devoluciones y entradas de stock**. Cada acción queda en una **cola local** con hora y usuario, marcada "pendiente de sincronizar".
  - Al volver la red, la cola se envía en orden. En iPhone la sincronización ocurre al abrir la app con red (iOS no sincroniza en segundo plano); en Android también al recuperar señal con la app abierta.
  - Indicador visible: "Sin conexión · N cambios por enviar" / "Sincronizado".
  - Iniciar sesión por primera vez requiere red; después la sesión funciona sin conexión.
  - **Conflictos** *(decisión del diseñador)*: el servidor es la fuente de verdad. Cada acción lleva un identificador único (no se duplica si se reenvía). Si una entrega sin conexión deja el stock negativo o una solicitud ya fue rechazada, el servidor la acepta igual (lo físico ya pasó) pero la **marca para revisión del admin**. Lo que el servidor rechace se muestra al usuario con el motivo.

## 10. Metas, no-metas y anti-metas

**Metas:** solicitar en menos de un minuto desde el teléfono; saber en cualquier momento qué herramienta tiene quién; exportar consumo a Excel sin trabajo manual.

**No-metas (por ahora):** publicar en Play Store o App Store, compras a proveedores, costos y valoración monetaria del inventario, notificaciones push al teléfono, integración con sistemas de HEMCO, inicio de sesión con cuentas corporativas.

**Anti-metas (sería un fracaso aunque funcione):** que solicitar sea más lento que pedirlo de palabra; que el historial se pueda borrar o alterar; que un trabajador vea o apruebe solicitudes de otros; que el inventario quede descuadrado porque las devoluciones no se registran.

## 11. Lo que queda al constructor

Estructura de carpetas, nombres de tablas, diseño visual (limpio, botones grandes para uso en planta), librería de gráficas, paginación, datos de prueba, primer usuario admin creado al desplegar.

## 12. Agregados después de aprobar el diseño

- **Ubicaciones** *(pedido de César)*: cada artículo tiene una ubicación física = grupo (Locker 1–3, Bodega general, Área ESP #7, Herramientas inventariadas, Materiales de ampliación…) + estante. El admin y el encargado pueden agregar u ocultar ubicaciones; el catálogo filtra por ubicación.
- **Inventario inicial** *(pedido de César)*: 276 artículos pasados de 15 fotos del cuaderno (`data/`), cargados con la migración `0002`. Supuestos: págs. 005–011 → "Bodega general"; segundo "Estante 8" → "Estante 9"; las salidas anotadas se restan y quedan como `salida_historica`; filas sin cantidad entran en 0.
- **Repositorio y publicación**: GitHub `Chichalon17/Prueba`; un flujo de GitHub Actions publica el Worker + D1, la PWA en Cloudflare Pages y la APK (Capacitor) en Releases.

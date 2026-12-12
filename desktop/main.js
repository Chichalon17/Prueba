// App de escritorio (Windows) de Inventario HEMCO.
// Usa la misma app que el teléfono, guardada dentro del programa: abre sin internet
// y sincroniza con el servidor en Cloudflare cuando hay conexión.
const { app, BrowserWindow, protocol, net, session, shell, Menu } = require("electron");
const path = require("node:path");
const { pathToFileURL } = require("node:url");

protocol.registerSchemesAsPrivileged([
  { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true } },
]);

if (!app.requestSingleInstanceLock()) app.quit();

let win;
function createWindow() {
  win = new BrowserWindow({
    width: 1280, height: 820, minWidth: 900, minHeight: 600,
    title: "Inventario HEMCO", icon: path.join(__dirname, "icon.png"),
    backgroundColor: "#ffffff", autoHideMenuBar: true,
    webPreferences: { contextIsolation: true, sandbox: true },
  });
  win.loadURL("app://inventario/index.html");
  // Enlaces externos se abren en el navegador
  win.webContents.setWindowOpenHandler(({ url }) => { shell.openExternal(url); return { action: "deny" }; });
}

app.whenReady().then(() => {
  const root = path.join(__dirname, "www");
  protocol.handle("app", (req) => {
    let p = decodeURIComponent(new URL(req.url).pathname);
    if (p === "/" || p === "") p = "/index.html";
    const file = path.normalize(path.join(root, p));
    if (!file.startsWith(root)) return new Response("No permitido", { status: 403 });
    return net.fetch(pathToFileURL(file).toString());
  });
  // Cámara (webcam) para escanear códigos de barra
  session.defaultSession.setPermissionRequestHandler((_wc, perm, cb) => cb(perm === "media"));
  Menu.setApplicationMenu(null);
  createWindow();
});

app.on("second-instance", () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
app.on("window-all-closed", () => app.quit());

// Dirección del servidor (Cloudflare Worker). El despliegue automático la reemplaza.
// También se puede cambiar desde la pantalla de inicio de sesión ("Servidor").
export const DEFAULT_API = "https://inventario-hemco-api.REEMPLAZAR.workers.dev";

export function apiBase() {
  try {
    return (localStorage.getItem("api_base") || DEFAULT_API).replace(/\/$/, "");
  } catch {
    return DEFAULT_API;
  }
}

export function setApiBase(url) {
  try { localStorage.setItem("api_base", url.trim()); } catch { /* sin almacenamiento */ }
}

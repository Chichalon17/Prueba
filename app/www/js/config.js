// Dirección del servidor (Cloudflare Worker). El despliegue automático la reemplaza.
export const DEFAULT_API = "https://inventario-hemco-api.REEMPLAZAR.workers.dev";

// Se usa siempre la dirección publicada; se borra cualquier cambio manual viejo.
try { localStorage.removeItem("api_base"); } catch { /* sin almacenamiento */ }

export function apiBase() {
  return DEFAULT_API.replace(/\/$/, "");
}

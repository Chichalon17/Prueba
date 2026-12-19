// Notificaciones al teléfono (solo APK de Android, solo administradores).
import { S, http } from "./api.js";
import { PUSH_ENABLED } from "./config.js";

const P = () => window.Capacitor?.Plugins?.PushNotifications;
const native = () => !!window.Capacitor?.isNativePlatform?.();
let listening = false;

export async function setupPush(onNotification) {
  const plugin = P();
  if (!PUSH_ENABLED || !plugin || !native() || !S.token || S.user?.role !== "admin") return;
  try {
    await plugin.createChannel({ id: "solicitudes", name: "Solicitudes", description: "Solicitudes nuevas de material",
      importance: 5, visibility: 1, sound: "default", vibration: true }).catch(() => {});
    let perm = await plugin.checkPermissions();
    if (perm.receive === "prompt" || perm.receive === "prompt-with-rationale") perm = await plugin.requestPermissions();
    if (perm.receive !== "granted") return;
    if (!listening) {
      listening = true;
      await plugin.addListener("registration", async (t) => {
        try {
          await http("POST", "/api/push/register", { token: t.value, platform: "android" });
          localStorage.setItem("push_token", t.value);
        } catch { /* se reintenta en el próximo arranque */ }
      });
      await plugin.addListener("registrationError", (e) => console.warn("push", e));
      await plugin.addListener("pushNotificationReceived", (n) => onNotification?.(n, false));
      await plugin.addListener("pushNotificationActionPerformed", (a) => onNotification?.(a.notification, true));
    }
    await plugin.register();
  } catch (e) {
    console.warn("No se pudieron activar las notificaciones", e);
  }
}

// Al cerrar sesión: que este teléfono deje de recibir avisos de esa cuenta
export async function unregisterPush() {
  try {
    const t = localStorage.getItem("push_token");
    if (t && S.token) await http("POST", "/api/push/unregister", { token: t, platform: "android" });
    localStorage.removeItem("push_token");
  } catch { /* sin conexión: el servidor lo limpia cuando falle el envío */ }
}

// Entrar con la huella del teléfono (APK de Android).
// El usuario y la contraseña se guardan cifrados en el Android Keystore y
// solo se leen después de verificar la huella.
const SERVER = "inventario-hemco";
const NB = () => window.Capacitor?.Plugins?.NativeBiometric;
const native = () => !!window.Capacitor?.isNativePlatform?.();

export async function bioAvailable() {
  try {
    if (!native() || !NB()) return false;
    const r = await NB().isAvailable({ useFallback: false });
    return !!r.isAvailable;
  } catch { return false; }
}

export async function bioSaved() {
  try {
    if (!(await bioAvailable())) return false;
    return !!(await NB().isCredentialsSaved({ server: SERVER })).isSaved;
  } catch { return false; }
}

export const bioUser = () => { try { return localStorage.getItem("bio_user") || ""; } catch { return ""; } };

async function verify(subtitle) {
  await NB().verifyIdentity({ title: "Inventario HEMCO", subtitle, negativeButtonText: "Usar contraseña", maxAttempts: 5 });
}

// Devuelve {username, password} o null si se canceló
export async function bioGetCredentials() {
  try {
    await verify("Poné tu dedo para entrar");
    const c = await NB().getCredentials({ server: SERVER });
    return c?.username ? { username: c.username, password: c.password } : null;
  } catch { return null; }
}

export async function bioSave(username, password) {
  try {
    await verify("Confirmá tu huella para activarla");
    await NB().setCredentials({ username, password, server: SERVER });
    localStorage.setItem("bio_user", username);
    return true;
  } catch { return false; }
}

export async function bioForget() {
  try { await NB()?.deleteCredentials({ server: SERVER }); } catch { /* nada guardado */ }
  try { localStorage.removeItem("bio_user"); } catch { /* sin almacenamiento */ }
}

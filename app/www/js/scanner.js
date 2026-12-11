// Escáner de código de barras con la cámara (Android Chrome, iPhone Safari y APK).
import { closeModal, modal, toast } from "./app.js";

export function openScanner(onCode) {
  if (!window.Html5Qrcode) return toast("El escáner no está disponible", true);
  const sheet = modal(`<h2>Escanear código</h2><div id="reader"></div>
    <p class="muted small">Apuntá la cámara al código de barras o QR.</p>
    <label>¿No lee? Escribilo</label><div class="row"><input class="grow" id="manual" inputmode="numeric"><button class="btn" id="ok">Usar</button></div>
    <div style="height:10px"></div><button class="btn alt block" id="cancel">Cancelar</button>`);
  const F = window.Html5QrcodeSupportedFormats;
  const scanner = new window.Html5Qrcode("reader", {
    formatsToSupport: [F.EAN_13, F.EAN_8, F.CODE_128, F.CODE_39, F.UPC_A, F.UPC_E, F.QR_CODE, F.ITF],
    useBarCodeDetectorIfSupported: true, verbose: false,
  });
  let done = false;
  const stop = async () => { try { if (scanner.isScanning) await scanner.stop(); } catch { /* ya detenido */ } };
  const finish = async (code) => {
    if (done) return; done = true;
    await stop(); closeModal();
    if (code) onCode(String(code).trim());
  };
  window.addEventListener("modal-closed", stop, { once: true });
  scanner.start({ facingMode: "environment" }, { fps: 10, qrbox: (w, h) => ({ width: Math.min(w * 0.85, 320), height: Math.min(h * 0.5, 160) }) },
    (text) => { navigator.vibrate?.(80); finish(text); }, () => {})
    .catch(() => toast("No se pudo abrir la cámara. Revisá el permiso de cámara.", true));
  $("#ok").onclick = () => finish($("#manual").value);
  $("#cancel").onclick = () => finish(null);
  function $(s) { return sheet.querySelector(s); }
}

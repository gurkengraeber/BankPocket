import { api } from './api';
import { appBefehl, inApp } from './app';

export type PushZustand = 'nicht_moeglich' | 'blockiert' | 'aus' | 'an';

export function pushMoeglich() {
  return inApp || (window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window);
}

export async function pushZustand(): Promise<PushZustand> {
  if (!pushMoeglich()) return 'nicht_moeglich';
  if (inApp) {
    const { abo, erlaubt } = await appBefehl('push-stand');
    return !abo ? 'aus' : erlaubt ? 'an' : 'blockiert';
  }
  if (Notification.permission === 'denied') return 'blockiert';
  const reg = await navigator.serviceWorker.getRegistration();
  return (await reg?.pushManager.getSubscription()) ? 'an' : 'aus';
}

function schluesselBytes(b64: string) {
  const pad = '='.repeat((4 - (b64.length % 4)) % 4);
  const roh = atob((b64 + pad).replace(/-/g, '+').replace(/_/g, '/'));
  return Uint8Array.from(roh, (c) => c.charCodeAt(0));
}

export async function pushAktivieren() {
  if (inApp) {
    const { schluessel } = await api('/push');
    const { abo } = await appBefehl('push-an', schluessel);
    await api('/push/abo', { body: abo });
    return;
  }
  if ((await Notification.requestPermission()) !== 'granted') throw new Error('Benachrichtigungen wurden nicht erlaubt.');
  const reg = await navigator.serviceWorker.ready;
  const { schluessel } = await api('/push');
  const abo = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: schluesselBytes(schluessel) });
  await api('/push/abo', { body: abo.toJSON() });
}

/** Nach dem Anmelden: Ist Push in diesem Browser an, gehört er ab jetzt dieser Person. */
export async function pushAbgleichen() {
  if (!pushMoeglich()) return;
  if (inApp) {
    const { abo } = await appBefehl('push-stand');
    if (abo) await api('/push/abo', { body: abo });
    return;
  }
  const reg = await navigator.serviceWorker.getRegistration();
  const abo = await reg?.pushManager.getSubscription();
  if (abo) await api('/push/abo', { body: abo.toJSON() });
}

export async function pushDeaktivieren() {
  if (inApp) {
    const { abo } = await appBefehl('push-stand');
    if (abo) await api('/push/abo', { method: 'DELETE', body: { endpoint: abo.endpoint } });
    await appBefehl('push-aus');
    return;
  }
  const reg = await navigator.serviceWorker?.getRegistration();
  const abo = await reg?.pushManager?.getSubscription();
  if (!abo) return;
  await api('/push/abo', { method: 'DELETE', body: { endpoint: abo.endpoint } });
  await abo.unsubscribe();
}

import { api } from './api';
import { auth, merker, ui } from './store.svelte';

/**
 * Automatische Sperre: Dieses Fenster misst, wann es zuletzt benutzt wurde, und meldet das alle paar Sekunden dem Server.
 * Der sperrt nach Ablauf auch von sich aus und gibt dann keine Daten mehr heraus.
 */
export const SPERRZEITEN: [number, string][] = [[0, 'Nie'], [1, '1 Minute'], [5, '5 Minuten'], [15, '15 Minuten'], [60, '1 Stunde']];

const MELDEN_MS = 15_000; // kürzer als SPERRE_NACHLAUF in auth.py
let zuletzt = Date.now();
let gemeldet = 0;
let meldung: Promise<unknown> = Promise.resolve();

const laeuft = () => auth.aktiv && auth.angemeldet && auth.sperre.minuten > 0 && !auth.sperre.gesperrt;

/** Nach dem Öffnen und Entsperren zählt die Zeit von vorn. */
export function nutzungNeu() {
  zuletzt = Date.now();
  gemeldet = 0;
}

export async function sperren() {
  auth.sperre.gesperrt = true;
  ui.toast = null;
  await meldung; // eine Meldung, die noch unterwegs ist, würde sonst wieder entsperren
  await api('/sperren', { method: 'POST' }).catch(() => {}); // ohne Netz läuft die Zeit auf dem Server ab
}

function pruefen() {
  if (!laeuft()) return;
  // Ein anderes Fenster in diesem Browser kann noch in Benutzung sein
  const benutzt = Math.max(zuletzt, Number(merker.lesen('bp_aktiv')) || 0);
  if (Date.now() - benutzt >= auth.sperre.minuten * 60_000) sperren();
}

function benutzt() {
  pruefen(); // zuerst: Nach dem Aufwachen ist die erste Berührung oft früher da als der Zeitgeber
  if (!laeuft()) return;
  zuletzt = Date.now();
  if (zuletzt - gemeldet < MELDEN_MS) return;
  gemeldet = zuletzt;
  merker.schreiben('bp_aktiv', String(zuletzt));
  meldung = api('/aktiv', { method: 'POST' }).catch(() => {});
}

/** entsperrt: neu laden, falls ein anderes Fenster inzwischen entsperrt hat */
export function nutzungBeobachten(entsperrt: () => Promise<unknown>) {
  for (const e of ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchmove'])
    window.addEventListener(e, benutzt, { capture: true, passive: true });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (auth.sperre.gesperrt) entsperrt().catch(() => {});
    else pruefen();
  });
  setInterval(pruefen, 5000);
  if (laeuft()) benutzt();
}

import { kasseNr, kasseWechseln } from './kasse';
import { auth } from './store.svelte';

export class ApiFehler extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

type Optionen = { method?: string; body?: unknown; form?: FormData; kasse?: number | null };

export async function api<T = any>(pfad: string, opt: Optionen = {}): Promise<T> {
  const init: RequestInit = { method: opt.method ?? (opt.body || opt.form ? 'POST' : 'GET'), credentials: 'same-origin' };
  const nr = opt.kasse ?? kasseNr();
  const kopf: Record<string, string> = nr ? { 'X-Kasse': String(nr) } : {};
  if (opt.form) init.body = opt.form;
  else if (opt.body !== undefined) {
    init.body = JSON.stringify(opt.body);
    kopf['Content-Type'] = 'application/json';
  }
  init.headers = kopf;
  let res: Response;
  try {
    res = await fetch(`/api${pfad}`, init);
  } catch {
    throw new ApiFehler(0, 'Server nicht erreichbar – bist du im Heimnetz?');
  }
  if (res.status === 401 && !pfad.startsWith('/login') && !pfad.startsWith('/einladung')) {
    auth.angemeldet = false;
    throw new ApiFehler(401, 'Bitte melde dich an.');
  }
  if (res.status === 423) {
    auth.sperre.gesperrt = true;
    throw new ApiFehler(423, 'BankPocket ist gesperrt.');
  }
  if (!res.ok) {
    const daten = await res.json().catch(() => ({}));
    const detail = typeof daten.detail === 'string' ? daten.detail : 'Etwas ist schiefgelaufen.';
    // aus der Kasse entfernt oder sie wurde aufgelöst: zurück zur eigenen
    if (res.status === 404 && detail === 'Diese Kasse gibt es nicht.' && !opt.kasse) kasseWechseln(null);
    throw new ApiFehler(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

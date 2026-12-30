import { kasseNr, type Kasse } from './kasse';
import { merker } from './merker';

export const ui = $state({
  versteckt: merker.lesen('bp_versteckt') === '1',
  budgetsAus: merker.lesen('bp_budgets_aus') === '1',
  toast: null as null | { text: string; art: 'ok' | 'fehler' },
});

export const auth = $state({
  geprueft: false, aktiv: true, angemeldet: false, passwort_gesetzt: true,
  einrichtungscode_noetig: true,
  name_noetig: false, // erst ab der zweiten Person
  person: null as null | { id: number; name: string; betreiber: boolean; bild: string | null; wiederherstellung: boolean },
  sperre: { minuten: 0, pin: false, gesperrt: false }, // automatische Sperre, 0 Minuten: nie
  kassen: [] as Kasse[], // die eigene zuerst, dann die gemeinsamen
});

/** Die Kasse, die gerade zu sehen ist */
export const kasse = () => auth.kassen.find((k) => k.nr === kasseNr());

export function budgetsUmschalten() {
  ui.budgetsAus = !ui.budgetsAus;
  merker.schreiben('bp_budgets_aus', ui.budgetsAus ? '1' : '0');
}

export function versteckenUmschalten() {
  ui.versteckt = !ui.versteckt;
  merker.schreiben('bp_versteckt', ui.versteckt ? '1' : '0');
}

let toastTimer: ReturnType<typeof setTimeout> | undefined;
export function toast(text: string, art: 'ok' | 'fehler' = 'ok') {
  ui.toast = { text, art };
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (ui.toast = null), art === 'fehler' ? 5000 : 2800);
}

export function fehler(e: unknown) {
  if (auth.sperre.gesperrt) return; // der Sperrbildschirm sagt schon alles
  toast(e instanceof Error ? e.message : String(e), 'fehler');
}

export { merker };

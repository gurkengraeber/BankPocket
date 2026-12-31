import { merker } from './merker';

/**
 * Welche Kasse dieses Fenster zeigt. Steht für die Lebenszeit der Seite fest, gewechselt wird mit Neuladen: So mischt sich
 * nichts, auch wenn ein zweites Fenster eine andere Kasse zeigt. Ein Link kann sie mit /?kasse=2#/… vorgeben.
 */
const ausLink = new URLSearchParams(location.search).get('kasse');
if (ausLink) history.replaceState(history.state, '', `/${location.hash || '#/'}`);

export type Kasse = { nr: number; name: string; gemeinsam: boolean };
let nr = Number(ausLink || merker.lesen('bp_kasse')) || null;

export const kasseNr = () => nr;

/** Nach /auth: Gibt es die gemerkte Kasse nicht (mehr), gilt die eigene. */
export function kasseFestlegen(kassen: Kasse[]) {
  if (!kassen.length) return;
  if (!kassen.some((k) => k.nr === nr)) nr = kassen[0].nr;
  merker.schreiben('bp_kasse', String(nr));
}

export function kasseWechseln(neu: number | null, ziel = '#/') {
  merker.schreiben('bp_kasse', neu ? String(neu) : '');
  history.replaceState(null, '', `/${ziel}`);
  location.reload();
}

/** Schlüssel für etwas, das dieser Browser sich je Kasse merkt */
export const jeKasse = (schluessel: string) => (nr && nr > 1 ? `${schluessel}_${nr}` : schluessel);

export type Route = { teile: string[]; query: URLSearchParams; pfad: string };

function parse(): Route {
  const roh = location.hash.replace(/^#\/?/, '');
  const [pfad, q = ''] = roh.split('?');
  return { pfad, teile: pfad.split('/').filter(Boolean).map(decodeURIComponent), query: new URLSearchParams(q) };
}

export const route = $state(parse());

window.addEventListener('hashchange', () => {
  const vorher = route.pfad;
  Object.assign(route, parse());
  if (route.pfad !== vorher) window.scrollTo(0, 0);
});

/** Reiter und Filter in der Adresse merken: übersteht Neuladen und Zurück, ohne einen Eintrag im Verlauf anzulegen. */
export function querySetzen(werte: Record<string, string | null>) {
  const q = new URLSearchParams(route.query);
  for (const [k, w] of Object.entries(werte)) {
    if (w) q.set(k, w);
    else q.delete(k);
  }
  route.query = q;
  const text = q.toString();
  const pfad = location.hash.replace(/^#\/?/, '').split('?')[0];
  history.replaceState(history.state, '', `#/${pfad}${text ? `?${text}` : ''}`);
}

export function gehe(ziel: string) {
  location.hash = ziel.startsWith('#') ? ziel : `#${ziel}`;
}

export function zurueck(fallback = '#/') {
  if (history.length > 1 && document.referrer !== location.href) history.back();
  else gehe(fallback);
}

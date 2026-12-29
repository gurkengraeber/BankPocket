// Rückkehr von der Bank: Enable Banking leitet nur auf https-Adressen zurück, BankPocket läuft im Heimnetz aber oft
// ohne HTTPS. Diese Seite schickt den Browser weiter. Wohin, steht hinter dem Punkt im „state“, den BankPocket selbst
// erzeugt hat (siehe rueckkehr_state in bankpocket/fetchers/enablebanking.py). Sie speichert und sendet sonst nichts.
(() => {
  // Nur Adressen im eigenen Netz: Sonst ließe sich die Seite missbrauchen, um Leute auf fremde Seiten zu schicken
  function imEigenenNetz(host) {
    const ip = host.match(/^(\d+)\.(\d+)\.\d+\.\d+$/);
    if (ip) {
      const [a, b] = [Number(ip[1]), Number(ip[2])];
      return a === 10 || a === 127 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31) || (a === 100 && b >= 64 && b <= 127);
    }
    if (host.startsWith('[')) return host === '[::1]' || /^\[f[cd][0-9a-f]{2}:/.test(host);
    return !host.includes('.') || /\.(local|lan|home|internal|home\.arpa|fritz\.box)$/.test(host);
  }

  function ziel(query) {
    const teil = /^bp[k0-9-]+[0-9a-f]{12}\.([A-Za-z0-9_-]+)$/.exec(query.get('state') ?? '');
    if (!teil) return null;
    try {
      const url = new URL(atob(teil[1].replace(/-/g, '+').replace(/_/g, '/')));
      if (!/^https?:$/.test(url.protocol) || url.username || url.password || !imEigenenNetz(url.hostname)) return null;
      const weiter = new URL('/api/enablebanking/callback', url.origin);
      for (const name of ['state', 'code', 'error', 'error_description'])
        if (query.has(name)) weiter.searchParams.set(name, query.get(name));
      return weiter.href;
    } catch {
      return null;
    }
  }

  const query = new URLSearchParams(location.search);
  if (!query.has('state')) return; // ohne Freigabe aufgerufen: nur die Erklärung zeigen
  const adresse = ziel(query);
  if (!adresse) {
    document.getElementById('titel').textContent = 'Noch ein Schritt';
    document.getElementById('text').textContent =
      'Kopiere die ganze Adresse dieser Seite aus der Adresszeile. Öffne dann BankPocket und füge sie dort ein.';
    return;
  }
  const knopf = document.getElementById('weiter');
  knopf.href = adresse;
  knopf.hidden = false;
  document.getElementById('text').textContent = 'Du wirst gleich weitergeleitet. Falls nicht, tippe auf den Knopf.';
  location.replace(adresse);
})();

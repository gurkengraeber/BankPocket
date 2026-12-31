/** Was dieser Browser sich merkt (localStorage, ohne Fehler im privaten Modus) */
function lesen(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function schreiben(key: string, wert: string) {
  try { localStorage.setItem(key, wert); } catch { /* privater Modus */ }
}

export const merker = { lesen, schreiben };

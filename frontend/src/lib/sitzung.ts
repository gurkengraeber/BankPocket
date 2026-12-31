import { kasseWechseln } from './kasse';
import { pushAbgleichen, pushDeaktivieren } from './push';
import { merker } from './store.svelte';

// Beim Wechsel der Person die Seite neu laden: So bleibt nichts von der vorigen im Speicher
function neuLaden() {
  kasseWechseln(null);
}

export async function angemeldet(name = '') {
  if (name) merker.schreiben('bp_name', name);
  await pushAbgleichen().catch(() => {});
  neuLaden();
}

/** Vor dem Abmelden: Dieses Gerät soll danach keine Hinweise der Person mehr zeigen. */
export async function abgemeldet(abmelden: () => Promise<unknown>) {
  await pushDeaktivieren().catch(() => {});
  await abmelden();
  neuLaden();
}

<script lang="ts">
  import { CircleCheck, ExternalLink, LoaderCircle } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { EB_ANWENDUNGEN, rueckkehrAdresse, rueckkehrEingetragen } from '../lib/enablebanking';
  import { fehler } from '../lib/store.svelte';
  import AdresseKopieren from './AdresseKopieren.svelte';
  import EbBild from './EbBild.svelte';
  import Schritt from './Schritt.svelte';
  import Sheet from './Sheet.svelte';

  // Führt durch den einen Eintrag bei Enable Banking, mit dem es nach der Freigabe von selbst zurück zu BankPocket geht,
  // und prüft ihn. `id` ist eine beliebige Verbindung über Enable Banking.
  let { id, klasse = '', onfertig }: { id: number; klasse?: string; onfertig?: () => void } = $props();
  const adresse = rueckkehrAdresse();
  let offen = $state(false);
  let warDort = $state(false);
  let prueft = $state(false);
  let stand = $state<'offen' | 'fehlt' | 'fertig'>('offen');

  async function pruefen() {
    if (prueft || stand === 'fertig') return;
    prueft = true;
    try {
      stand = rueckkehrEingetragen(await api(`/verbindungen/${id}/rueckkehr-pruefen`, { method: 'POST' })) ? 'fertig' : 'fehlt';
    } catch (e) {
      fehler(e);
    } finally {
      prueft = false;
    }
  }

  // Erst beim Schließen melden: Sonst verschwände die Bestätigung mitsamt dem Hinweis
  $effect(() => {
    if (!offen && stand === 'fertig') onfertig?.();
  });

  onMount(() => {
    // Zurück aus dem Fenster von Enable Banking: von selbst nachsehen
    const zurueck = () => document.visibilityState === 'visible' && offen && warDort && pruefen();
    document.addEventListener('visibilitychange', zurueck);
    return () => document.removeEventListener('visibilitychange', zurueck);
  });
</script>

<div class="karte p-4 text-left {klasse}">
  <h2 class="text-[17px] font-semibold">Freigabe ohne Kopieren</h2>
  <p class="mt-1 text-[14px] leading-relaxed text-muted">Einmal einrichten, dann geht es nach jeder Freigabe von selbst in BankPocket weiter.</p>
  <button type="button" class="knopf-sekundaer mt-3 w-full" onclick={() => (offen = true)}>Einrichten</button>
</div>

<Sheet bind:offen titel="Freigabe ohne Kopieren">
  {#if stand === 'fertig'}
    <div class="flex flex-col items-center pb-2 text-center">
      <span class="grid size-20 place-items-center rounded-full bg-accent-soft text-accent"><CircleCheck size={44} /></span>
      <p class="mt-4 text-[17px] font-medium">Alles eingerichtet</p>
      <p class="mt-1 text-[15px] text-muted">Ab der nächsten Freigabe geht es von selbst weiter.</p>
      <button type="button" class="knopf-primaer mt-6 w-full" onclick={() => (offen = false)}>Fertig</button>
    </div>
  {:else}
    <ol class="space-y-7 text-left">
      <Schritt nr={1} titel="Adresse kopieren">
        <AdresseKopieren {adresse} label="Redirect-URL" />
      </Schritt>
      <Schritt nr={2} titel="Enable Banking öffnen">
        Tippe dort auf die drei Punkte links vor „BankPocket“ und dann auf „Edit“.
        <EbBild was="menue" />
        <a class="knopf-primaer mt-3 w-full" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer" onclick={() => (warDort = true)}>
          <ExternalLink size={18} />Enable Banking öffnen
        </a>
      </Schritt>
      <Schritt nr={3} titel="Adresse einfügen und speichern">
        Tippe im zweiten Feld ans Ende, drücke Enter und füge die Adresse ein. Die alte Zeile bleibt stehen. Dann „Save“.
        <EbBild was="felder" {adresse} />
      </Schritt>
      <Schritt nr={4} titel="Hierher zurückkommen">
        BankPocket prüft dann von selbst, ob alles stimmt.
        {#if stand === 'fehlt' && !prueft}
          <p class="mt-3 rounded-2xl bg-warn-soft p-3 text-warn" role="alert">
            Die Adresse steht noch nicht bei Enable Banking. Hast du dort auf „Save“ getippt? Sie muss in einer eigenen Zeile stehen.
          </p>
        {/if}
        <button type="button" class="knopf-sekundaer mt-3 w-full" disabled={prueft} onclick={pruefen}>
          {#if prueft}<LoaderCircle size={18} class="animate-spin" />Prüfe …{:else}Jetzt prüfen{/if}
        </button>
      </Schritt>
    </ol>
  {/if}
</Sheet>

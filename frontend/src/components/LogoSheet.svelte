<script lang="ts">
  import { Search, Upload } from '@lucide/svelte';
  import { api } from '../lib/api';
  import { logoVerkleinern } from '../lib/bild';
  import { fehler, toast } from '../lib/store.svelte';
  import KategorieAvatar from './KategorieAvatar.svelte';
  import Sheet from './Sheet.svelte';

  // Logo für einen Vertrag oder für alle Buchungen eines Händlers: aus der Suche, als eigenes Bild oder gar keins
  let { offen = $bindable(false), art, id, name, kategorie, wahl, ongeaendert }:
    { offen: boolean; art: 'vertrag' | 'buchung'; id: number; name: string; kategorie: string; wahl: string; ongeaendert: () => void } = $props();

  let text = $state('');
  let treffer = $state<string[]>([]);
  let adresse = $state<string | null>(null);
  let ohneBild = $state<Record<string, boolean>>({});
  let online = $state(true); // darf der Server Logos holen?
  let arbeitet = $state(false);
  let eingabe = $state<HTMLInputElement>();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let anfrage = 0;
  const sichtbar = $derived(treffer.filter((d) => !ohneBild[d]));

  $effect(() => {
    if (!offen) return;
    text = '';
    treffer = [];
    adresse = null;
    ohneBild = {};
  });

  async function suchen() {
    const nr = ++anfrage;
    try {
      const d = await api(`/logos/suche?${new URLSearchParams({ text })}`);
      if (nr !== anfrage) return; // inzwischen wurde weitergetippt
      treffer = d.treffer;
      adresse = d.adresse;
      online = d.online;
    } catch (e) {
      fehler(e);
    }
  }

  async function setzen(pfad: string, opt: Parameters<typeof api>[1]) {
    arbeitet = true;
    try {
      await api(`/logos/${art}/${id}${pfad}`, { method: 'PUT', ...opt });
      offen = false;
      toast('Logo geändert');
      ongeaendert();
    } catch (e) {
      fehler(e);
    } finally {
      arbeitet = false;
    }
  }

  async function hochladen() {
    const datei = eingabe?.files?.[0];
    if (!datei) return;
    eingabe!.value = ''; // dasselbe Bild soll sich noch einmal wählen lassen
    try {
      const form = new FormData();
      form.append('datei', await logoVerkleinern(datei), 'logo.png');
      await setzen('/bild', { form });
    } catch (e) {
      fehler(e);
    }
  }
</script>

<Sheet bind:offen titel="Logo ändern">
  <p class="mb-4 text-[14px] text-muted">{art === 'vertrag' ? `Gilt für „${name}“ und seine Buchungen.` : `Gilt für alle Buchungen von „${name}“.`}</p>
  <div class="relative">
    <Search size={18} class="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-faint" />
    <input class="feld !pl-11" placeholder="Anbieter oder Internetadresse" aria-label="Logo suchen" autocomplete="off" autocapitalize="off" spellcheck="false" maxlength="100"
      bind:value={text} oninput={() => { clearTimeout(timer); timer = setTimeout(suchen, 250); }} />
  </div>
  {#if sichtbar.length}
    <div class="mt-3 grid grid-cols-3 gap-2">
      {#each sichtbar as d (d)}
        <button class="flex min-w-0 flex-col items-center gap-2 rounded-2xl bg-card p-3 active:bg-card-hi {wahl === d ? 'ring-2 ring-accent' : ''}" disabled={arbeitet} onclick={() => setzen('', { body: { logo: d } })}>
          <span class="grid size-12 place-items-center rounded-[14px] border border-line bg-white">
            <img src="/api/logo/{d}" alt="" class="size-8 object-contain" onerror={() => (ohneBild[d] = true)} />
          </span>
          <span class="w-full truncate text-center text-[12px] text-muted">{d}</span>
        </button>
      {/each}
    </div>
  {/if}
  {#if adresse}
    <button class="knopf-sekundaer mt-3 w-full" disabled={arbeitet} onclick={() => setzen('', { body: { adresse } })}>
      <span class="truncate">{arbeitet ? 'Holt das Logo …' : `Logo von ${adresse} holen`}</span>
    </button>
  {:else if text.trim() && !sichtbar.length}
    <p class="mt-3 text-[13px] text-muted">{online ? 'Nicht dabei? Gib die Internetadresse ein, zum Beispiel firma.de, oder lade ein Bild hoch.' : 'Nicht dabei? Lade ein Bild hoch. Logos online holen ist ausgeschaltet.'}</p>
  {/if}

  <div class="karte mt-4 overflow-hidden">
    <button class="zeile" disabled={arbeitet} onclick={() => eingabe?.click()}>
      <span class="grid size-9 shrink-0 place-items-center rounded-xl bg-accent-soft text-accent"><Upload size={18} /></span>
      <span class="flex-1 text-[16px] text-accent">Bild hochladen</span>
    </button>
    {#if wahl !== 'keins'}
      <button class="zeile" disabled={arbeitet} onclick={() => setzen('', { body: { logo: 'keins' } })}>
        <KategorieAvatar {kategorie} groesse={36} />
        <span class="flex-1 text-[16px]">Symbol der Kategorie zeigen</span>
      </button>
    {/if}
    {#if wahl}
      <button class="zeile" disabled={arbeitet} onclick={() => setzen('', { body: { logo: '' } })}>
        <span class="flex-1 text-[16px]">Wieder automatisch</span>
      </button>
    {/if}
  </div>
  <input bind:this={eingabe} type="file" accept="image/*" class="hidden" onchange={hochladen} tabindex="-1" aria-hidden="true" />
</Sheet>

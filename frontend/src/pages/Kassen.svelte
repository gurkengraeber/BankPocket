<script lang="ts">
  import { ChevronRight, Plus, Users } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Header from '../components/Header.svelte';
  import Info from '../components/Info.svelte';
  import Laden from '../components/Laden.svelte';
  import MitgliederWahl from '../components/MitgliederWahl.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { kasseWechseln } from '../lib/kasse';
  import { fehler } from '../lib/store.svelte';

  let daten = $state<any>(null);
  let neuOffen = $state(false);
  let name = $state('');
  let mitglieder = $state<number[]>([]);
  let arbeitet = $state(false);

  onMount(() => api('/kassen').then((d) => (daten = d)).catch(fehler));

  async function anlegen(e: SubmitEvent) {
    e.preventDefault();
    arbeitet = true;
    try {
      kasseWechseln((await api('/kassen', { body: { name, mitglieder } })).nr);
    } catch (err) {
      fehler(err);
      arbeitet = false;
    }
  }
</script>

<div class="px-4">
  <Header titel="Gemeinsame Kassen" zurueckZu="#/einstellungen" />
  {#if !daten}
    <Laden />
  {:else}
    {#if daten.kassen.length}
      <div class="karte overflow-hidden">
        {#each daten.kassen as k (k.nr)}
          <a class="zeile" href="#/kasse/{k.nr}">
            <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text"><Users size={21} /></span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[17px]">{k.name}</span>
              <span class="block truncate text-[13px] text-muted">{k.mitglieder.map((m: any) => m.name || 'Du').join(', ')}</span>
            </span>
            <ChevronRight size={20} class="text-faint" />
          </a>
        {/each}
      </div>
    {:else}
      <p class="px-1 text-[15px] leading-relaxed text-muted">
        In einer gemeinsamen Kasse sehen und bearbeiten alle Mitglieder dieselben Konten, Verträge, Budgets und Regeln. Deine eigenen Konten bleiben privat.
      </p>
    {/if}
    <button class="knopf-primaer mt-4 w-full" onclick={() => (neuOffen = true)}><Plus size={18} /> Gemeinsame Kasse anlegen</button>
  {/if}
</div>

<Sheet bind:offen={neuOffen} titel="Gemeinsame Kasse anlegen">
  <form class="space-y-4" onsubmit={anlegen}>
    <div>
      <label class="label" for="kasse-name">Name</label>
      <input id="kasse-name" class="feld" maxlength="40" placeholder="z. B. Haushalt" autocomplete="off" bind:value={name} />
    </div>
    <div>
      <div class="mb-1.5 flex items-center justify-between text-sm font-medium text-muted">
        Mitglieder
        <Info label="Was Mitglieder dürfen" text="Mitglieder sehen alles in dieser Kasse und dürfen alles ändern. Aufnehmen, entfernen und auflösen kannst nur du." />
      </div>
      {#if daten?.personen.length}
        <MitgliederWahl personen={daten.personen} bind:gewaehlt={mitglieder} />
      {:else}
        <p class="text-[14px] text-muted">Noch hat niemand sonst einen Zugang. Wer BankPocket betreibt, lädt Personen in den Einstellungen ein.</p>
      {/if}
    </div>
    <button class="knopf-primaer w-full" disabled={arbeitet || !name.trim()}>Anlegen</button>
  </form>
</Sheet>

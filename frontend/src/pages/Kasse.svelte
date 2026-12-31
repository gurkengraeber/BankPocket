<script lang="ts">
  import { UserPlus } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Header from '../components/Header.svelte';
  import Laden from '../components/Laden.svelte';
  import MitgliederWahl from '../components/MitgliederWahl.svelte';
  import PersonAvatar from '../components/PersonAvatar.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { kasseNr, kasseWechseln } from '../lib/kasse';
  import { gehe } from '../lib/router.svelte';
  import { auth, fehler, toast } from '../lib/store.svelte';

  let { nr }: { nr: number } = $props();
  let k = $state<any>(null);
  let personen = $state<{ id: number; name: string }[]>([]);
  let name = $state('');
  let neu = $state<number[]>([]);
  let neuOffen = $state(false);
  let arbeitet = $state(false);

  const frei = $derived(personen.filter((p) => !k?.mitglieder.some((m: any) => m.id === p.id)));

  async function laden() {
    const d = await api('/kassen');
    personen = d.personen;
    k = d.kassen.find((x: any) => x.nr === nr);
    if (!k) return gehe('/kassen');
    name = k.name;
  }
  onMount(() => laden().catch(fehler));

  async function machen(fn: () => Promise<unknown>) {
    arbeitet = true;
    try {
      await fn();
    } catch (e) {
      fehler(e);
    } finally {
      arbeitet = false;
    }
  }

  const umbenennen = () =>
    machen(async () => {
      await api(`/kassen/${nr}`, { method: 'PATCH', body: { name } });
      auth.kassen = (await api('/auth')).kassen;
      await laden();
      toast('Gespeichert');
    });

  const aufnehmen = () =>
    machen(async () => {
      for (const id of neu) await api(`/kassen/${nr}/mitglieder`, { body: { person_id: id } });
      neu = [];
      neuOffen = false;
      await laden();
    });

  const entfernen = (m: any) =>
    confirm(`${m.name} aus „${k.name}“ entfernen? Der Zugriff endet sofort. Konten aus dem Bankzugang von ${m.name} bleiben mit ihren Buchungen, werden aber nicht mehr aktualisiert.`) &&
    machen(async () => {
      await api(`/kassen/${nr}/mitglieder/${m.id}`, { method: 'DELETE' });
      await laden();
    });

  // Danach neu laden: Diese Kasse gibt es für mich nicht mehr
  const weg = () => kasseWechseln(kasseNr() === nr ? null : kasseNr());

  function verlassen() {
    if (!confirm(`„${k.name}“ verlassen? Deine Konten laufen dann wieder privat, mit einer Kopie ihrer Buchungen. In der Kasse bleiben sie stehen.`)) return;
    machen(async () => {
      await api(`/kassen/${nr}/mitglieder/${auth.person!.id}`, { method: 'DELETE' });
      weg();
    });
  }

  const frageAufloesen = () =>
    `„${k.name}“ für alle auflösen? Zugeordnete Konten laufen mit ihren Buchungen wieder privat. Die Daten der Kasse bleiben auf dem Server im Ordner data/kassen/${nr}.entfernt.`;

  function aufloesen() {
    if (!confirm(frageAufloesen())) return;
    machen(async () => {
      await api(`/kassen/${nr}`, { method: 'DELETE' });
      weg();
    });
  }
</script>

<div class="px-4">
  <Header titel={k?.name ?? 'Kasse'} zurueckZu="#/kassen" />
  {#if !k}
    <Laden />
  {:else}
    {#if k.verwalten}
      <form class="flex gap-2" onsubmit={(e) => { e.preventDefault(); umbenennen(); }}>
        <input class="feld min-w-0 flex-1" maxlength="40" aria-label="Name der Kasse" autocomplete="off" bind:value={name} />
        <button class="knopf-sekundaer shrink-0" disabled={arbeitet || !name.trim() || name.trim() === k.name}>Umbenennen</button>
      </form>
    {/if}
    <h2 class="abschnitt">Mitglieder</h2>
    <div class="karte overflow-hidden">
      {#each k.mitglieder as m (m.id)}
        <div class="zeile">
          <PersonAvatar id={m.id} name={m.name} bild={m.bild} />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[17px]">{m.name || 'Du'}</span>
            {#if m.verwaltet}<span class="text-[13px] text-muted">Verwaltet die Kasse</span>{/if}
          </span>
          {#if k.verwalten && m.id !== auth.person?.id}
            <button class="py-2 text-[15px] font-medium text-neg" disabled={arbeitet} onclick={() => entfernen(m)}>Entfernen</button>
          {/if}
        </div>
      {/each}
    </div>
    {#if k.verwalten && frei.length}
      <button class="knopf-akzent mt-3 w-full" onclick={() => (neuOffen = true)}><UserPlus size={18} /> Mitglied aufnehmen</button>
    {/if}
    <div class="mt-8 space-y-3">
      {#if kasseNr() !== nr}
        <button class="knopf-primaer w-full" onclick={() => kasseWechseln(nr)}>Kasse öffnen</button>
      {/if}
      {#if k.mitglieder.length > 1}
        <button class="knopf-sekundaer w-full" disabled={arbeitet} onclick={verlassen}>Kasse verlassen</button>
      {/if}
      {#if k.verwalten}
        <button class="knopf-gefahr w-full" disabled={arbeitet} onclick={aufloesen}>Kasse auflösen</button>
      {/if}
    </div>
  {/if}
</div>

<Sheet bind:offen={neuOffen} titel="Mitglied aufnehmen">
  <MitgliederWahl personen={frei} bind:gewaehlt={neu} />
  <p class="mt-3 px-1 text-[13px] leading-relaxed text-muted">Mitglieder sehen alle bisherigen und künftigen Buchungen dieser Kasse.</p>
  <button class="knopf-primaer mt-4 w-full" disabled={arbeitet || !neu.length} onclick={aufnehmen}>Aufnehmen</button>
</Sheet>

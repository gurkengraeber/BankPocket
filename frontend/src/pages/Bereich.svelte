<script lang="ts">
  import { ChevronRight, Pencil } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Amount from '../components/Amount.svelte';
  import Auswahl from '../components/Auswahl.svelte';
  import BereichSheet from '../components/BereichSheet.svelte';
  import BuchungDetail from '../components/BuchungDetail.svelte';
  import BuchungZeile from '../components/BuchungZeile.svelte';
  import Header from '../components/Header.svelte';
  import IconKnopf from '../components/IconKnopf.svelte';
  import Info from '../components/Info.svelte';
  import KategorieAvatar from '../components/KategorieAvatar.svelte';
  import Laden from '../components/Laden.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { datum, euro, monatName } from '../lib/format';
  import { gehe } from '../lib/router.svelte';
  import { fehler, merker, toast } from '../lib/store.svelte';

  let { id }: { id: number } = $props();

  let b = $state<any>(null);
  let aendernOffen = $state(false);
  let monat = $state<string | null>(null);
  let belegeOffen = $state(false);
  let belege = $state<any[] | null>(null);
  let filter = $state<any>(null); // nur ein Posten des Monats
  let detailId = $state<number | null>(null);
  let detailOffen = $state(false);

  const max = $derived(Math.max(1, ...(b?.monate ?? []).map((m: any) => Math.abs(Number(m.summe)))));

  // Schnitt über die letzten 3, 6 oder 12 vollen Monate – die Wahl gilt für alle Bereiche
  let fenster = $state(Number(merker.lesen('bp_bereichfenster') ?? 6));
  function fensterWaehlen(n: number) {
    fenster = n;
    merker.schreiben('bp_bereichfenster', String(n));
    laden();
  }
  const imFenster = (m: string) => !!b?.von && m >= b.von && m !== b.monate[b.monate.length - 1].monat;

  async function laden() {
    try {
      b = await api(`/bereiche/${id}?fenster=${fenster}`);
    } catch (e) {
      fehler(e);
    }
  }

  async function belegeLaden() {
    try {
      const p = new URLSearchParams(filter ? { kategorie: filter.name, fenster: String(fenster) } : { monat: monat! });
      belege = (await api(`/bereiche/${id}/buchungen?${p}`)).buchungen;
    } catch (e) {
      fehler(e);
    }
  }

  function monatZeigen(m: string) {
    monat = m;
    filter = null;
    belege = null;
    belegeOffen = true;
    belegeLaden();
  }

  // Posten „Kategorie“: die einzelnen Buchungen der letzten zwölf Monate dahinter
  function postenZeigen(p: any) {
    filter = p;
    monat = null;
    belege = null;
    belegeOffen = true;
    belegeLaden();
  }

  async function loeschen() {
    if (!confirm(`Bereich „${b.name}“ löschen? Buchungen und Verträge bleiben unverändert.`)) return;
    await api(`/bereiche/${id}`, { method: 'DELETE' }).catch(fehler);
    toast('Bereich gelöscht');
    gehe('/analysen');
  }

  onMount(laden);
</script>

<div class="px-4">
  <Header titel={b ? `${b.emoji} ${b.name}` : 'Bereich'} zurueckZu="#/analysen">
    {#snippet aktionen()}
      <IconKnopf label="Bereich ändern" onclick={() => (aendernOffen = true)}><Pencil size={20} /></IconKnopf>
    {/snippet}
  </Header>

  {#if !b}
    <Laden />
  {:else}
    <section class="karte p-5">
      <div class="flex flex-wrap items-center gap-2 text-[14px] text-muted">
        Schnitt über
        <Auswahl optionen={[[3, '3'], [6, '6'], [12, '12']]} bind:wert={fenster} onwahl={fensterWaehlen} />
        Monate
        <Info text="Es zählen nur volle Monate, blasse sind nicht im Schnitt. Bei geteilten Verträgen zählt dein Anteil, seltenere Zahlungen sind auf den Monat umgelegt." />
      </div>
      <div class="mt-2 flex flex-wrap items-baseline gap-x-2">
        <Amount wert={b.schnitt} klasse="text-[34px] font-bold tracking-tight" />
        <span class="text-[15px] text-muted">im Monat</span>
      </div>
      <p class="mt-1 flex flex-wrap gap-x-4 text-[14px] text-muted">
        <span><Amount wert={b.jahr} kurz /> im Jahr</span>
        {#if Number(b.fix_monatlich) > 0}<span>davon <Amount wert={b.fix_monatlich} /> Verträge im Monat</span>{/if}
        {#if b.zeitraum < b.fenster}<span>erst {b.zeitraum} {b.zeitraum === 1 ? 'Monat' : 'Monate'} Daten</span>{/if}
      </p>

      <div class="mt-5 flex h-32 items-end gap-1">
        {#each b.monate as m (m.monat)}
          <button class="flex h-full flex-1 items-end justify-center rounded-lg active:bg-card-hi {imFenster(m.monat) ? '' : 'opacity-40'}" onclick={() => monatZeigen(m.monat)} aria-label="{monatName(m.monat)}: {euro(m.summe)}">
            <span class="w-2.5 {Number(m.summe) < 0 ? 'bg-pos' : 'bg-accent'}" style="height: {Math.max(3, (Math.abs(Number(m.summe)) / max) * 100)}%"></span>
          </button>
        {/each}
      </div>
      <div class="mt-1 flex gap-1">
        {#each b.monate as m (m.monat)}<span class="flex-1 text-center text-[10px] font-medium text-muted">{monatName(m.monat, true).slice(0, 3)}</span>{/each}
      </div>
      <p class="mt-3 text-center text-[13px] text-muted">Monat antippen, um die Buchungen zu sehen</p>
    </section>

    <h2 class="abschnitt">Zusammensetzung</h2>
    <div class="karte overflow-hidden">
      {#each b.posten as p (p.art + p.name)}
        <svelte:element this={p.art === 'vertrag' ? 'a' : 'button'} class="zeile" href={p.art === 'vertrag' ? `#/vertrag/${p.id}` : undefined} onclick={p.art === 'vertrag' ? undefined : () => postenZeigen(p)} role={p.art === 'vertrag' ? undefined : 'button'}>
          <KategorieAvatar kategorie={p.kategorie} groesse={38} />
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[16px]">{p.name}</span>
            <span class="block truncate text-[13px] text-muted">{p.art === 'vertrag' ? 'Vertrag' : 'Kategorie'}</span>
          </span>
          <Amount wert={p.schnitt} klasse="shrink-0 text-[16px] font-medium" />
          <ChevronRight size={18} class="shrink-0 text-faint" />
        </svelte:element>
      {:else}
        <div class="p-6 text-center text-[15px] text-muted">Noch keine Buchungen in diesem Bereich.</div>
      {/each}
    </div>

    <button class="knopf-gefahr mt-8 w-full" onclick={loeschen}>Bereich löschen</button>
  {/if}
</div>

<BereichSheet bind:offen={aendernOffen} bereich={b} ongespeichert={laden} />

<Sheet bind:offen={belegeOffen} titel={filter ? `${filter.name}, letzte ${b?.zeitraum} Monate` : monat ? `${b?.name}, ${monatName(monat)}` : ''}>
  {#if !belege}
    <Laden form="liste" />
  {:else if !belege.length}
    <p class="py-8 text-center text-[15px] text-muted">Keine Buchungen.</p>
  {:else}
    <div class="karte overflow-hidden">
      {#each belege as x (x.id)}
        <BuchungZeile b={x} {...(filter ? { tag: datum(x.datum) } : {})} dazu={x.kategorie} onclick={() => { detailId = x.id; detailOffen = true; }} />
      {/each}
    </div>
  {/if}
</Sheet>
<BuchungDetail bind:offen={detailOffen} id={detailId} ongeaendert={() => { laden(); belegeLaden(); }} />

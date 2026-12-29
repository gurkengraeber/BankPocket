<script lang="ts">
  import { CalendarClock, ChevronRight, Pencil, Phone, Plus } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Amount from '../components/Amount.svelte';
  import Header from '../components/Header.svelte';
  import IconKnopf from '../components/IconKnopf.svelte';
  import Info from '../components/Info.svelte';
  import KategorieAvatar from '../components/KategorieAvatar.svelte';
  import Laden from '../components/Laden.svelte';
  import VersicherungSheet from '../components/VersicherungSheet.svelte';
  import VertragNeu from '../components/VertragNeu.svelte';
  import { api } from '../lib/api';
  import { datum, euro, inTagen, TURNUS } from '../lib/format';
  import { querySetzen, route } from '../lib/router.svelte';
  import { fehler } from '../lib/store.svelte';
  import { kontaktLink, VERSICHERT, VERWALTUNG_KURZ } from '../lib/versicherung';

  let daten = $state<any>(null);
  let neuOffen = $state(false);
  let artNeu = $state('');
  let detail = $state<any>(null);
  let detailOffen = $state(false);
  const filter = $derived(route.query.get('verwaltung') ?? 'alle'); // nach Verwaltung: alle | direkt | makler | … | offen

  async function laden() {
    try {
      daten = await api('/versicherungen');
    } catch (e) {
      fehler(e);
    }
  }

  const alle = $derived(daten?.vertraege ?? []);
  // Verwaltungswege, die vorkommen – die Filterknöpfe
  const wege = $derived<string[]>([...new Set<string>(alle.map((c: any) => c.verwaltet_ueber || 'offen'))]);
  const sichtbar = $derived(alle.filter((c: any) => filter === 'alle' || (c.verwaltet_ueber || 'offen') === filter));
  const verwaltung = (c: any) => (c.verwaltet_ueber ? [VERWALTUNG_KURZ[c.verwaltet_ueber], c.verwaltet_name].filter(Boolean).join(' ') : '');

  function oeffnen(c: any) {
    detail = c;
    detailOffen = true;
  }
  onMount(laden);
</script>

<div class="px-4">
  <Header titel="Versicherungen">
    {#snippet aktionen()}
      <IconKnopf label="Versicherung hinzufügen" onclick={() => { artNeu = ''; neuOffen = true; }}><Plus size={24} /></IconKnopf>
    {/snippet}
  </Header>

  {#if !daten}
    <Laden />
  {:else}
    {#if alle.length}
    <section class="karte p-5">
      <div class="flex flex-wrap items-baseline gap-x-2">
        <Amount wert={daten.monatlich} klasse="text-[34px] font-bold tracking-tight" />
        <span class="text-[15px] text-muted">im Monat</span>
        <span class="ml-2 text-[15px] text-muted"><Amount wert={daten.jaehrlich} kurz /> im Jahr</span>
      </div>
      {#if daten.naechste_kuendigung}
        {@const k = daten.naechste_kuendigung}
        <a href="#/vertrag/{k.id}" class="mt-4 flex items-center gap-2.5 text-[14px] {k.tage <= 30 ? 'rounded-2xl bg-warn-soft px-3.5 py-2.5 text-warn' : ''}">
          <CalendarClock size={18} class="shrink-0" />
          <span class="min-w-0 flex-1">{k.name} kündbar bis <b class="font-semibold">{datum(k.kuendigen_bis)}</b> ({inTagen(k.kuendigen_bis)})</span>
          <ChevronRight size={16} class="shrink-0" />
        </a>
      {/if}
    </section>
    {/if}

    {#if wege.length > 1}
      <div class="-mx-4 mt-4 flex gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none]">
        {#each ['alle', ...wege] as w (w)}
          <button class="shrink-0 rounded-full px-3.5 py-2 text-[14px] font-semibold {filter === w ? 'bg-accent text-accent-ink' : 'bg-card text-muted'}" aria-pressed={filter === w} onclick={() => querySetzen({ verwaltung: w === 'alle' ? null : w })}>
            {w === 'alle' ? 'Alle' : w === 'offen' ? 'Ohne Angabe' : VERWALTUNG_KURZ[w]}
          </button>
        {/each}
      </div>
    {/if}

    <div class="mt-4 space-y-2.5 lg:grid lg:grid-cols-2 lg:gap-3 lg:space-y-0">
      {#each sichtbar as c (c.id)}
        <article class="karte overflow-hidden">
          <a class="flex items-center gap-3 px-4 pb-1.5 pt-3.5 active:bg-card-hi" href="#/vertrag/{c.id}">
            <KategorieAvatar kategorie={c.kategorie} logo={c.logo} groesse={40} />
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[16px] font-semibold">{c.arten.length ? c.arten.join(' + ') : c.name}</span>
              <span class="block truncate text-[13px] text-muted">
                {[c.arten.length ? c.name : '', c.turnus !== 'monatlich' ? `${TURNUS[c.turnus].toLowerCase()} ${euro(Math.abs(Number(c.mein_betrag)), { kurz: true })}` : '', c.anteil_prozent < 100 ? `dein Anteil ${c.anteil_prozent} %` : ''].filter(Boolean).join(', ')}
              </span>
            </span>
            <span class="shrink-0 text-right">
              <Amount wert={c.monatlich} klasse="block text-[16px] font-semibold" />
              <span class="block text-[11px] text-muted">im Monat</span>
            </span>
          </a>
          <div class="flex items-end gap-2 pb-3 pl-[68px] pr-2 text-[13px]">
            <div class="flex min-w-0 flex-1 flex-wrap gap-x-4 gap-y-1 py-1.5 text-muted">
              {#if verwaltung(c)}<span>{verwaltung(c)}</span>{/if}
              {#if c.gekuendigt_zum}<span>gekündigt zum {datum(c.gekuendigt_zum)}</span>
              {:else if c.kuendigung?.kuendigen_bis && !c.kuendigung.verpasst}<span class={c.kuendigung.tage <= 30 ? 'font-semibold text-warn' : ''}>kündbar bis {datum(c.kuendigung.kuendigen_bis)}</span>
              {:else if c.kuendigung?.jederzeit}<span>jederzeit kündbar</span>{/if}
              {#if c.versichert}<span>{VERSICHERT[c.versichert]}</span>{/if}
              {#if c.selbstbeteiligung !== null}<span>{Number(c.selbstbeteiligung) ? `${euro(c.selbstbeteiligung, { kurz: true })} Selbstbeteiligung` : 'ohne Selbstbeteiligung'}</span>{/if}
              {#if kontaktLink(c.kontakt)}
                <a class="inline-flex items-center gap-1 font-semibold text-accent" href={kontaktLink(c.kontakt)} target="_blank" rel="noreferrer"><Phone size={13} />Schaden melden</a>
              {/if}
              {#if !c.art_eingetragen || !verwaltung(c)}<button class="font-semibold text-accent" onclick={() => oeffnen(c)}>Angaben ergänzen</button>{/if}
            </div>
            <button class="grid size-9 shrink-0 place-items-center rounded-full text-accent active:bg-card-hi" onclick={() => oeffnen(c)} aria-label="Angaben zu {c.name} bearbeiten"><Pencil size={16} /></button>
          </div>
        </article>
      {:else}
        <div class="karte p-6 text-center text-[15px] text-muted">
          {alle.length ? 'Keine Versicherung mit dieser Verwaltung.' : 'Hier siehst du Kosten und Kündigungstermine deiner Versicherungen. Bestätige erkannte unter Verträge oder trag eine selbst ein.'}
        </div>
      {/each}
    </div>

    {#if daten.nicht_erfasst.length}
      <h2 class="abschnitt">Nicht erfasst<Info text="Übliche Versicherungen, die BankPocket in deinen Verträgen nicht findet, etwa weil sie über den Arbeitgeber laufen. Das ist eine Merkliste, keine Empfehlung." /></h2>
      <div class="karte p-4">
        <div class="flex flex-wrap gap-2">
          {#each daten.nicht_erfasst as a (a)}
            <button class="pill bg-card-hi text-muted active:bg-accent-soft active:text-accent" onclick={() => { artNeu = a; neuOffen = true; }}><Plus size={14} />{a}</button>
          {/each}
        </div>
      </div>
    {/if}
  {/if}
</div>

<VertragNeu bind:offen={neuOffen} ongespeichert={laden} kategorieVorgabe="Versicherung" artVorgabe={artNeu} />
<VersicherungSheet bind:offen={detailOffen} vertrag={detail} arten={daten?.arten ?? []} ongespeichert={laden} />

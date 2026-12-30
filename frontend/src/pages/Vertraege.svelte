<script lang="ts">
  import { ArrowUpDown, CalendarDays, ChevronRight, Hourglass, Plus, TrendingDown, TrendingUp, X } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import { slide } from 'svelte/transition';
  import Amount from '../components/Amount.svelte';
  import Auswahl from '../components/Auswahl.svelte';
  import BereichSheet from '../components/BereichSheet.svelte';
  import Header from '../components/Header.svelte';
  import IconKnopf from '../components/IconKnopf.svelte';
  import Info from '../components/Info.svelte';
  import KategorieAvatar from '../components/KategorieAvatar.svelte';
  import KategorieTorte from '../components/KategorieTorte.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { TORTENFARBEN } from '../lib/kategorien';
  import Laden from '../components/Laden.svelte';
  import VertragNeu from '../components/VertragNeu.svelte';
  import { api } from '../lib/api';
  import { jeKasse } from '../lib/kasse';
  import { euro, inTagen, TURNUS } from '../lib/format';
  import { gehe } from '../lib/router.svelte';
  import { fehler, merker, toast } from '../lib/store.svelte';

  // Gruppiert wird nach Zeitraum (monatlich, jährlich …) oder nach Bereich (Wohnung, Auto …),
  // sortiert wird nur innerhalb der Gruppe
  type Gruppierung = 'zeitraum' | 'bereich';
  type Sortierung = 'betrag' | 'faelligkeit';
  const SORT_TEXT: Record<Sortierung, string> = { betrag: 'Betrag', faelligkeit: 'Fälligkeit' };

  let daten = $state<any>(null);
  let sortierung = $state<Sortierung>(merker.lesen('bp_sort') === 'faelligkeit' ? 'faelligkeit' : 'betrag');
  let gruppierung = $state<Gruppierung>(merker.lesen('bp_gruppe') === 'bereich' ? 'bereich' : 'zeitraum');
  let bereichNeuOffen = $state(false);
  let inaktivOffen = $state(false);
  let neuOffen = $state(false);
  let ausgeblendet = $state<Record<string, boolean>>(JSON.parse(merker.lesen(jeKasse('bp_warn_aus')) ?? '{}'));

  async function laden() {
    try {
      daten = await api('/contracts');
    } catch (e) {
      fehler(e);
    }
  }

  function sortWechseln() {
    sortierung = sortierung === 'betrag' ? 'faelligkeit' : 'betrag';
    merker.schreiben('bp_sort', sortierung);
  }

  function sortiert(liste: any[]) {
    const kopie = [...liste];
    if (sortierung === 'betrag') return kopie.sort((a, b) => Number(b.monatlich) - Number(a.monatlich));
    return kopie.sort((a, b) => a.naechste_faelligkeit.localeCompare(b.naechste_faelligkeit));
  }

  // Nach Bereich: Was in keinem Bereich steckt, folgt darunter wie gewohnt nach Zeitraum
  const jeVertrag = $derived(new Map<number, any>((daten ? [...daten.ausgaben, ...daten.einnahmen] : []).flatMap((s: any) => s.vertraege.map((c: any) => [c.id, c]))));
  const gruppen = $derived((daten?.bereiche ?? []).map((b: any) => ({ ...b, vertraege: b.vertraege.map((id: number) => jeVertrag.get(id)).filter(Boolean) })));
  const zugeordnet = $derived(new Set<number>((daten?.bereiche ?? []).flatMap((b: any) => b.vertraege)));
  function ohneBereich(sektionen: any[]) {
    if (gruppierung === 'zeitraum') return sektionen;
    return sektionen
      .map((s) => ({ ...s, vertraege: s.vertraege.filter((c: any) => !zugeordnet.has(c.id)) }))
      .filter((s) => s.vertraege.length)
      .map((s) => ({ ...s, summe: s.vertraege.filter((c: any) => !c.nicht_beruecksichtigt).reduce((n: number, c: any) => n + Math.abs(Number(c.mein_betrag)), 0) }));
  }

  async function bereichAnlegen(vorlage: any) {
    try {
      await api('/bereiche', { body: vorlage });
      toast(`Bereich „${vorlage.name}“ angelegt`);
      laden();
    } catch (e) {
      fehler(e);
    }
  }

  async function entfernen(c: any) {
    if (!confirm(`„${c.name}“ entfernen? BankPocket erkennt ihn dann nicht erneut.`)) return;
    try {
      await api(`/contracts/${c.id}`, { method: 'DELETE' });
      toast('Vertrag entfernt');
      laden();
    } catch (e) {
      fehler(e);
    }
  }

  // Erkannte Verträge sind zunächst Vorschläge: „Ja“ übernimmt sie, „Nein“ entfernt sie dauerhaft
  async function antworten(c: any, ja: boolean) {
    try {
      if (ja) await api(`/contracts/${c.id}/bestaetigen`, { method: 'POST' });
      else await api(`/contracts/${c.id}`, { method: 'DELETE' });
      toast(ja ? 'Als Vertrag übernommen' : 'Kein Vertrag – wird nicht mehr vorgeschlagen');
      laden();
    } catch (e) {
      fehler(e);
    }
  }

  function warnungAus(c: any) {
    ausgeblendet[`${c.id}|${c.naechste_faelligkeit}`] = true;
    merker.schreiben(jeKasse('bp_warn_aus'), JSON.stringify(ausgeblendet));
  }

  // Analyse der Verträge: Was kommt im Schnitt pro Monat rein, was ist durch Verträge und Sparpläne gebunden,
  // was bleibt frei – und wie verteilen sich die Verträge auf Kategorien.
  let aufteilungOffen = $state(false);
  let offeneKategorie = $state<string | null>(null);
  const FREI = 'Frei verfügbar';
  const bilanz = $derived.by(() => {
    if (!daten) return null;
    const einnahmen = daten.einnahmen.flatMap((s: any) => s.vertraege).filter((c: any) => !c.nicht_beruecksichtigt).reduce((n: number, c: any) => n + Number(c.monatlich), 0);
    const vertraege = Number(daten.ausgaben_monatlich);
    const sparen = Number(daten.sparen_monatlich);
    const anteil = (x: number) => (einnahmen > 0 ? Math.round((x / einnahmen) * 100) : null);
    return { einnahmen, vertraege, sparen, frei: einnahmen - vertraege - sparen, anteilVertraege: anteil(vertraege), anteilSparen: anteil(sparen) };
  });
  const aufteilung = $derived.by(() => {
    if (!daten || !bilanz) return [];
    const vertraege = [...daten.ausgaben, ...daten.sparen].flatMap((s: any) => s.vertraege).filter((c: any) => !c.nicht_beruecksichtigt);
    const gebunden = vertraege.reduce((n: number, c: any) => n + Number(c.monatlich), 0);
    // Bezugsgröße ist das Einkommen – so zeigt die Torte auch, was frei bleibt. Ohne erkanntes Einkommen
    // (oder wenn die Verträge es übersteigen) teilen sich nur die Verträge den Kreis.
    const basis = bilanz.frei > 0 ? bilanz.einnahmen : gebunden;
    const gruppen = new Map<string, any[]>();
    for (const c of vertraege) gruppen.set(c.kategorie, [...(gruppen.get(c.kategorie) ?? []), c]);
    const stuecke: any[] = [...gruppen.entries()]
      .map(([kategorie, liste]) => {
        const summe = liste.reduce((n, c) => n + Number(c.monatlich), 0);
        return { kategorie, summe, anteil: basis ? summe / basis : 0,
          vertraege: liste.sort((a, b) => Number(b.monatlich) - Number(a.monatlich)) };
      })
      .sort((a, b) => b.summe - a.summe)
      .map((k, i) => ({ ...k, farbe: TORTENFARBEN[i % TORTENFARBEN.length] }));
    if (bilanz.frei > 0) stuecke.push({ kategorie: FREI, summe: bilanz.frei, anteil: bilanz.frei / basis, vertraege: [], farbe: 'var(--color-spur)' });
    return stuecke;
  });

  const ausgaben = $derived(daten ? daten.ausgaben.flatMap((s: any) => s.vertraege) : []);
  const einnahmen = $derived(daten ? daten.einnahmen.flatMap((s: any) => s.vertraege) : []);

  onMount(laden);
</script>

<!-- jeMonat: auf den Monat umgerechnet, damit die Zeilen eines Bereichs zu seiner Summe passen -->
{#snippet zeile(c: any, jeMonat = false)}
  <div
    class="zeile cursor-pointer !flex-col !items-stretch !gap-0"
    role="link"
    tabindex="0"
    onclick={() => gehe(`/vertrag/${c.id}`)}
    onkeydown={(e) => e.key === 'Enter' && gehe(`/vertrag/${c.id}`)}
  >
    <div class="flex items-center gap-3.5">
      <KategorieAvatar kategorie={c.kategorie} logo={c.logo} />
      <div class="min-w-0 flex-1">
        <div class="truncate text-[17px]">{c.name}</div>
        <div class="truncate text-[14px] text-muted">
          {sortierung === 'faelligkeit' ? inTagen(c.naechste_faelligkeit) : c.nicht_beruecksichtigt ? 'Nicht berücksichtigt' : c.anteil_prozent < 100 ? `Dein Anteil ${c.anteil_prozent} %` : c.kategorie}
        </div>
      </div>
      <div class="text-right">
        <Amount wert={Math.abs(Number(jeMonat ? c.monatlich : c.mein_betrag))} farbig={c.typ === 'einnahme'} vorzeichen={jeMonat && c.typ === 'einnahme'} klasse="text-[17px] font-medium" />
        {#if jeMonat && c.turnus !== 'monatlich'}
          <div class="text-[13px] text-muted">{TURNUS[c.turnus]} <Amount wert={Math.abs(Number(c.mein_betrag))} /></div>
        {:else if c.turnus !== 'jaehrlich'}
          <div class="text-[13px] text-muted"><Amount wert={Math.abs(Number(c.jaehrlich))} /> im Jahr</div>
        {/if}
      </div>
    </div>
    {#if (c.betrag_gestiegen || c.betrag_gesunken) && c.status !== 'ueberfaellig'}
      <!-- gut (grün): Kosten sinken, Einnahmen oder Sparrate steigen – sonst Warnfarbe -->
      {@const gut = c.typ === 'einnahme' || c.sparen ? c.betrag_gestiegen : c.betrag_gesunken}
      <div class="mt-2 pl-[58px]">
        <span class="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[12px] font-medium {gut ? 'bg-accent-soft text-pos' : 'bg-warn-soft text-warn'}">
          {#if c.betrag_gestiegen}<TrendingUp size={13} />{:else}<TrendingDown size={13} />{/if}
          {c.typ === 'einnahme' || c.sparen
            ? (c.betrag_gestiegen ? 'Gestiegen' : 'Gesunken')
            : (c.betrag_gestiegen ? 'Teurer geworden' : 'Günstiger geworden')}, vorher {euro(Math.abs(Number(c.vorheriger_betrag)))}
        </span>
      </div>
    {/if}
    {#if c.status === 'ueberfaellig' && !ausgeblendet[`${c.id}|${c.naechste_faelligkeit}`]}
      <div class="mt-3 flex items-center gap-2">
        <span class="mr-auto flex items-center gap-1.5 whitespace-nowrap text-[14px] font-medium text-warn">
          <Hourglass size={16} /> {c.tage_ueberfaellig} Tage überfällig
        </span>
        <button class="pill-accent whitespace-nowrap !py-1.5 text-[13px]" onclick={(e) => { e.stopPropagation(); entfernen(c); }}>Vertrag entfernen</button>
        <button
          class="grid size-7 shrink-0 place-items-center rounded-full bg-card-hi text-muted"
          onclick={(e) => { e.stopPropagation(); warnungAus(c); }}
          aria-label="Hinweis ausblenden"><X size={15} /></button
        >
      </div>
    {/if}
  </div>
{/snippet}

{#snippet sektionen(liste: any[])}
  {#each liste as s (s.turnus)}
    <div class="flex items-baseline justify-between gap-3 px-1 pb-2.5 pt-6 text-[15px] text-muted">
      <h3 class="font-semibold">{TURNUS[s.turnus]}</h3>
      <Amount wert={s.summe} />
    </div>
    <div class="karte overflow-hidden">
      {#each sortiert(s.vertraege) as c (c.id)}{@render zeile(c)}{/each}
    </div>
  {/each}
{/snippet}

{#snippet bereiche()}
  {#each gruppen as b (b.id)}
    <a class="flex items-baseline justify-between gap-3 px-1 pb-2.5 pt-6" href="#/bereich/{b.id}">
      <h3 class="flex min-w-0 items-center gap-1 text-[17px] font-semibold"><span class="truncate">{b.emoji} {b.name}</span><ChevronRight size={18} class="shrink-0 text-faint" /></h3>
      <span class="shrink-0 text-[14px] text-muted"><Amount wert={b.monatlich} klasse="text-[17px] font-semibold text-text" /> im Monat</span>
    </a>
    <div class="karte overflow-hidden">
      {#each sortiert(b.vertraege) as c (c.id)}{@render zeile(c, true)}{:else}
        <div class="p-4 text-center text-[15px] text-muted">Noch keine Verträge in diesem Bereich.</div>
      {/each}
    </div>
  {/each}
  <div class="flex flex-wrap items-center gap-2 pt-5">
    {#each daten.bereich_vorlagen as v (v.name)}
      <button class="pill-accent" onclick={() => bereichAnlegen(v)}><Plus size={15} />{v.emoji} {v.name}</button>
    {/each}
    <button class="pill-accent" onclick={() => (bereichNeuOffen = true)}><Plus size={15} />Eigener Bereich</button>
    <Info text="Ein Bereich bündelt Verträge und Kategorien zu einem Thema. Die Summe ist auf den Monat umgerechnet, bei geteilten Verträgen zählt dein Anteil. Einnahmen im Bereich mindern die Kosten." />
  </div>
{/snippet}

<div class="px-4">
  <Header titel="Verträge">
    {#snippet aktionen()}
      <IconKnopf label="Kalender" href="#/kalender"><CalendarDays size={22} /></IconKnopf>
      <IconKnopf label="Vertrag hinzufügen" onclick={() => (neuOffen = true)}><Plus size={24} /></IconKnopf>
    {/snippet}
  </Header>

  {#if !daten}
    <Laden />
  {:else}
    {@const fest = Number(daten.ausgaben_monatlich) + Number(daten.sparen_monatlich)}
    <button class="karte block w-full p-5 text-left active:bg-card-hi" onclick={() => (aufteilungOffen = true)} disabled={!aufteilung.length}>
      <div class="flex items-center justify-between text-[15px]">
        <span class="font-semibold">Feste Ausgaben im Monat</span>
        {#if aufteilung.length}<span class="flex items-center gap-0.5 font-medium text-accent">Aufteilung<ChevronRight size={18} /></span>{/if}
      </div>
      <Amount wert={fest} klasse="mt-2 block text-[34px] font-bold tracking-tight" />
      <div class="mt-1 flex flex-wrap gap-x-4 text-[14px] text-muted">
        <span><Amount wert={fest * 12} /> im Jahr</span>
        {#if Number(daten.sparen_monatlich) > 0}<span>davon <Amount wert={daten.sparen_monatlich} /> Sparpläne im Monat</span>{/if}
      </div>
    </button>

    {#if daten.vorschlaege.length}
      <h2 class="abschnitt !pb-1">Erkannte Verträge bestätigen</h2>
      <p class="px-1 pb-3 text-[14px] text-muted">Sie zählen erst mit, wenn du sie bestätigst.</p>
      <div class="karte overflow-hidden lg:grid lg:grid-cols-2">
        {#each daten.vorschlaege as c (c.id)}
          <div class="zeile !flex-col !items-stretch !gap-3 lg:!border-t-0">
            <a class="flex items-center gap-3.5" href="#/vertrag/{c.id}">
              <KategorieAvatar kategorie={c.kategorie} logo={c.logo} />
              <div class="min-w-0 flex-1">
                <div class="truncate text-[17px]">{c.name}</div>
                <div class="angaben text-[14px] text-muted">
                  <span>{TURNUS[c.turnus]}</span><span>{c.vorkommen} Zahlungen</span>
                  {#if c.sicherheit < 55}<span class="text-warn">unsicher</span>{/if}
                </div>
              </div>
              <Amount wert={Math.abs(Number(c.mein_betrag))} farbig={c.typ === 'einnahme'} klasse="text-[17px] font-medium" />
            </a>
            <div class="grid grid-cols-2 gap-2">
              <button class="knopf-sekundaer !py-2.5" onclick={() => antworten(c, false)}>Nein</button>
              <button class="knopf-akzent !py-2.5" onclick={() => antworten(c, true)}>Ja, Vertrag</button>
            </div>
          </div>
        {/each}
      </div>
    {/if}

    {#if ausgaben.length || einnahmen.length || daten.sparen.length}
      <div class="mt-5 flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <Auswahl optionen={[['zeitraum', 'Nach Zeitraum'], ['bereich', 'Nach Bereich']]} bind:wert={gruppierung} onwahl={(g) => merker.schreiben('bp_gruppe', g)} />
        <button class="ml-auto flex items-center gap-1.5 px-1 py-1 text-[14px] text-muted" onclick={sortWechseln}>
          Sortiert nach <b class="font-semibold text-accent">{SORT_TEXT[sortierung]}</b><ArrowUpDown size={15} class="text-accent" />
        </button>
      </div>
      <!-- Am PC: links alles, was abgeht (Verträge, darunter Sparpläne), rechts nur das Einkommen -->
      <div class="lg:grid lg:grid-cols-2 lg:items-start lg:gap-x-8">
        <div>
          {#if gruppierung === 'bereich'}
            {@render bereiche()}
            {#if gruppen.length && ohneBereich(daten.ausgaben).length}<h2 class="abschnitt mt-4 !pb-0">Ohne Bereich</h2>{/if}
          {/if}
          {@render sektionen(ohneBereich(daten.ausgaben))}
          {#if daten.sparen.length}
            <h2 class="abschnitt mt-4 !pb-0">Sparen</h2>
            {@render sektionen(daten.sparen)}
          {/if}
        </div>
        {#if ohneBereich(daten.einnahmen).length}
          <div>
            <h2 class="abschnitt mt-4 !pb-0 lg:mt-0">Einnahmen</h2>
            {@render sektionen(ohneBereich(daten.einnahmen))}
          </div>
        {/if}
      </div>
    {:else}
      <div class="karte mt-4 p-6 text-center text-[15px] text-muted">
        Noch keine Verträge. BankPocket erkennt Abos, Miete, Versicherungen und Gehalt aus deinen Buchungen und legt sie
        dir hier zur Bestätigung vor.
      </div>
    {/if}

    <div class="karte mt-8 overflow-hidden">
      <button class="zeile" onclick={() => (neuOffen = true)}>
        <span class="flex-1 text-[17px] text-accent">Vertrag hinzufügen</span><ChevronRight size={20} class="text-accent" />
      </button>
      {#if daten.inaktiv.length}
        <button class="zeile" onclick={() => (inaktivOffen = !inaktivOffen)} aria-expanded={inaktivOffen}>
          <span class="flex-1 text-[17px] text-accent">Inaktive Verträge ({daten.inaktiv.length})</span>
          <ChevronRight size={20} class="text-accent transition-transform {inaktivOffen ? 'rotate-90' : ''}" />
        </button>
      {/if}
      {#if inaktivOffen}
        <div transition:slide={{ duration: 180 }}>
          {#each daten.inaktiv as c (c.id)}
            <a class="zeile opacity-60" href="#/vertrag/{c.id}">
              <KategorieAvatar kategorie={c.kategorie} logo={c.logo} groesse={36} />
              <span class="flex-1 truncate text-[16px]">{c.name}</span>
              <Amount wert={Math.abs(Number(c.mein_betrag))} klasse="text-[15px]" />
            </a>
          {/each}
        </div>
      {/if}
    </div>
  {/if}
</div>

<VertragNeu bind:offen={neuOffen} ongespeichert={laden} />
<BereichSheet bind:offen={bereichNeuOffen} ongespeichert={laden} />

<Sheet bind:offen={aufteilungOffen} titel="Aufteilung im Monat">
  {#if daten && bilanz && aufteilung.length}
    <div class="karte divide-y divide-line text-[16px]">
      <div class="flex items-center justify-between px-4 py-3">
        <span>Einnahmen</span><Amount wert={bilanz.einnahmen} farbig klasse="font-medium" />
      </div>
      <div class="flex items-center justify-between gap-2 px-4 py-3">
        <span class="flex items-center gap-2">Verträge
          {#if bilanz.anteilVertraege !== null}<span class="text-[13px] text-muted">{bilanz.anteilVertraege} %</span>{/if}
        </span>
        <Amount wert={-bilanz.vertraege} vorzeichen klasse="font-medium" />
      </div>
      <div class="flex items-center justify-between gap-2 px-4 py-3">
        <span class="flex items-center gap-2">Sparen
          {#if bilanz.anteilSparen !== null}<span class="text-[13px] text-muted">{bilanz.anteilSparen} %</span>{/if}
        </span>
        <Amount wert={-bilanz.sparen} vorzeichen klasse="font-medium" />
      </div>
      <div class="flex items-center justify-between px-4 py-3.5 font-bold">
        <span>{FREI}</span>
        <span class={bilanz.frei < 0 ? 'text-neg' : 'text-pos'}><Amount wert={bilanz.frei} vorzeichen={bilanz.frei < 0} /></span>
      </div>
    </div>
    {#if !bilanz.einnahmen}
      <p class="mt-2 px-1 text-[13px] text-muted">Bestätige deinen Gehaltseingang, um zu sehen, was frei bleibt.</p>
    {/if}

    <h3 class="px-1 pb-3 pt-6 text-[17px] font-semibold">Verträge nach Kategorie<Info text="Jährliche, vierteljährliche und wöchentliche Verträge sind auf den Monat umgerechnet." /></h3>
    <KategorieTorte
      stuecke={aufteilung}
      titel={bilanz.frei > 0 ? FREI : 'Verträge'}
      gesamt={bilanz.frei > 0 ? bilanz.frei : bilanz.vertraege + bilanz.sparen}
      bind:wahl={offeneKategorie}
    />
    <div class="karte mt-4 overflow-hidden">
      {#each aufteilung as k (k.kategorie)}
        <button class="zeile" disabled={!k.vertraege.length} onclick={() => (offeneKategorie = offeneKategorie === k.kategorie ? null : k.kategorie)} aria-expanded={offeneKategorie === k.kategorie}>
          <span class="size-3 shrink-0" style="background: {k.farbe}"></span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[16px]">{k.kategorie}</span>
            <span class="block text-[12px] text-muted">
              {Math.round(k.anteil * 100)} %{bilanz.frei > 0 ? ' vom Einkommen' : ''}
            </span>
          </span>
          <Amount wert={k.kategorie === FREI ? k.summe : -k.summe} vorzeichen={k.kategorie !== FREI} klasse="text-[16px] font-medium" />
          {#if k.vertraege.length}
            <ChevronRight size={18} class="shrink-0 text-faint transition-transform {offeneKategorie === k.kategorie ? 'rotate-90' : ''}" />
          {:else}<span class="w-[18px] shrink-0"></span>{/if}
        </button>
        {#if offeneKategorie === k.kategorie && k.vertraege.length}
          <div class="bg-card-hi/50" transition:slide={{ duration: 160 }}>
            {#each k.vertraege as c (c.id)}
              <a class="flex items-center gap-3 px-4 py-2.5 pl-8" href="#/vertrag/{c.id}" onclick={() => (aufteilungOffen = false)}>
                <span class="min-w-0 flex-1 truncate text-[14px]">{c.name}</span>
                <span class="text-[12px] text-muted">{TURNUS[c.turnus]}</span>
                <Amount wert={c.monatlich} klasse="text-[14px]" />
              </a>
            {/each}
          </div>
        {/if}
      {/each}
    </div>
  {/if}
</Sheet>

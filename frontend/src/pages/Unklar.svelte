<script lang="ts">
  import { ArrowRightLeft, Check, ChevronDown, ChevronRight, EyeOff } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Amount from '../components/Amount.svelte';
  import BuchungDetail from '../components/BuchungDetail.svelte';
  import Header from '../components/Header.svelte';
  import Info from '../components/Info.svelte';
  import KategorieWahl from '../components/KategorieWahl.svelte';
  import Laden from '../components/Laden.svelte';
  import { api } from '../lib/api';
  import { datum } from '../lib/format';
  import { kategorieNeu, kategorienLaden } from '../lib/kategorieNeu';
  import { emoji } from '../lib/kategorien';
  import { fehler, toast } from '../lib/store.svelte';

  let daten = $state<any>(null);
  let kategorien = $state<{ ausgabe: string[]; einnahme: string[] } | null>(null);
  let merken = $state<Record<string, boolean>>({});

  let aufgeklappt = $state<Record<string, boolean>>({});
  let ausgeblendetOffen = $state(false);
  let detailOffen = $state(false);
  let detailId = $state<number | null>(null);

  // Am Händler festgemacht: bleibt gleich, wenn eine einzelne Buchung aus der Gruppe eingeordnet wird
  const schluessel = (g: any) => `${g.typ}|${g.waehrung}|${g.haendler.toLowerCase() || `#${g.ids[0]}`}`;

  // Vorschläge aus früheren Korrekturen zuerst, danach die meistgenutzten Kategorien
  const auswahl = (g: any): string[] => [...new Set<string>([...g.vorschlaege, ...daten.haeufig[g.typ]])].slice(0, 8);

  function detail(id: number) {
    detailId = id;
    detailOffen = true;
  }

  // Bei nur einer Buchung gibt es nichts aufzuklappen – dann direkt zu ihren Angaben
  function antippen(g: any) {
    if (g.anzahl === 1) detail(g.ids[0]);
    else aufgeklappt[schluessel(g)] = !aufgeklappt[schluessel(g)];
  }

  async function laden() {
    try {
      [daten, kategorien] = await Promise.all([api('/unklar'), kategorienLaden()]);
    } catch (e) {
      fehler(e);
    }
  }

  async function zuordnen(g: any, body: Record<string, unknown>, meldung: string) {
    try {
      const r = await api('/unklar', { body: { ids: g.ids, haendler: g.haendler, merken: merken[schluessel(g)] ?? g.haendler.length >= 3, ...body } });
      daten.gruppen = daten.gruppen.filter((x: any) => x !== g);
      toast(meldung);
      // Eine gemerkte Regel kann weitere Gruppen miterledigt haben
      if (r.offen !== daten.gruppen.reduce((n: number, x: any) => n + x.anzahl, 0)) laden();
      else daten.anzahl = r.offen;
    } catch (e) {
      fehler(e);
    }
  }

  // Nach diesem Empfänger nicht mehr fragen – oder doch wieder
  async function ausblenden(haendler: string, ausgeblendet: boolean) {
    try {
      await api('/unklar/ausblenden', { body: { haendler, ausgeblendet } });
      toast(ausgeblendet ? `${haendler} ausgeblendet` : `${haendler} wieder eingeblendet`);
      await laden();
    } catch (e) {
      fehler(e);
    }
  }

  // Unsichere Umbuchungen: gehören Abgang und Zugang zusammen?
  async function paarAntwort(p: any, ja: boolean) {
    try {
      await api(ja ? '/umbuchungen' : '/umbuchungen/ablehnen', { body: { a: p.abgang.id, b: p.zugang.id } });
      toast(ja ? 'Als Umbuchung verbunden' : 'Wird nicht mehr vorgeschlagen');
      laden();
    } catch (e) {
      fehler(e);
    }
  }

  // Aus der CSV-Datei und vom Abruf: dieselbe Buchung mit anderem Text oder zwei verschiedene?
  async function doppeltAntwort(p: any, gleich: boolean) {
    try {
      await api(`/buchungen/${p.abgerufen.id}/doppelt`, { body: { gleich } });
      toast(gleich ? 'Zählt nur noch einmal' : 'Beide bleiben stehen');
      laden();
    } catch (e) {
      fehler(e);
    }
  }

  async function neueKategorie(g: any, name: string) {
    try {
      kategorien = await kategorieNeu(name, g.typ);
      await zuordnen(g, { kategorie: name }, `${g.haendler || 'Buchung'} → ${name}`);
    } catch (e) {
      fehler(e);
    }
  }

  onMount(laden);
</script>

<div class="px-4">
  <Header titel="Unklare Buchungen" gross={false} zurueckZu="#/analysen" />

  {#if !daten || !kategorien}
    <Laden form="liste" />
  {:else if !daten.gruppen.length && !daten.umbuchungen.length && !daten.doppelte.length}
    <div class="karte mt-6 p-8 text-center">
      <div class="mx-auto grid size-14 place-items-center rounded-full bg-accent-soft text-accent"><Check size={28} /></div>
      <div class="mt-4 text-[18px] font-semibold">Alles eingeordnet</div>
      <p class="mt-1 text-[14px] text-muted">{daten.ausgeblendet.length ? 'Offen sind nur noch ausgeblendete Empfänger.' : 'Es gibt keine Buchungen ohne Kategorie.'}</p>
    </div>
  {:else}
    {#if daten.doppelte.length}
      <h2 class="abschnitt !pt-3">Doppelte Buchungen?<Info text="Der Abruf hat eine Buchung geliefert, die am selben Tag mit demselben Betrag schon aus einer CSV-Datei da ist, aber anders heißt. Bis du antwortest, zählen beide." /></h2>
      <div class="mb-6 space-y-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-4 lg:space-y-0">
        {#each daten.doppelte as p (p.abgerufen.id)}
          <div class="karte p-4">
            {#each [[p.datei, 'CSV-Datei'], [p.abgerufen, 'Abruf']] as [t, herkunft] (t.id)}
              <button class="flex w-full items-center gap-3 py-1.5 text-left" onclick={() => detail(t.id)}>
                <span class="min-w-0 flex-1">
                  <span class="block truncate text-[16px]">{t.gegenpartei || t.verwendungszweck || 'Ohne Namen'}</span>
                  <span class="block truncate text-[13px] text-muted">{herkunft}, {datum(t.datum)}{t.gegenpartei && t.verwendungszweck ? `, ${t.verwendungszweck}` : ''}</span>
                </span>
                <Amount wert={t.betrag} waehrung={t.waehrung} vorzeichen farbig klasse="text-[16px] font-medium" />
                <ChevronRight size={18} class="shrink-0 text-faint" />
              </button>
            {/each}
            <div class="mt-3 grid grid-cols-2 gap-2">
              <button class="knopf-sekundaer !py-2.5" onclick={() => doppeltAntwort(p, false)}>Nein, zwei</button>
              <button class="knopf-akzent !py-2.5" onclick={() => doppeltAntwort(p, true)}>Ja, dieselbe</button>
            </div>
          </div>
        {/each}
      </div>
    {/if}

    {#if daten.umbuchungen.length}
      <h2 class="abschnitt !pt-3">Mögliche Umbuchungen<Info text="Gleicher Betrag, einmal raus und einmal rein auf zwei deiner Konten. Eine Umbuchung zählt weder als Ausgabe noch als Einnahme." /></h2>
      <div class="mb-6 space-y-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-4 lg:space-y-0">
        {#each daten.umbuchungen as p (p.abgang.id)}
          <div class="karte p-4">
            {#each [p.abgang, p.zugang] as t (t.id)}
              <button class="flex w-full items-center gap-3 py-1.5 text-left" onclick={() => detail(t.id)}>
                <span class="min-w-0 flex-1">
                  <span class="block truncate text-[16px]">{t.konto_name}</span>
                  <span class="block truncate text-[13px] text-muted">{datum(t.datum)}{t.gegenpartei ? `, ${t.gegenpartei}` : ''}</span>
                </span>
                <Amount wert={t.betrag} waehrung={t.waehrung} vorzeichen farbig klasse="text-[16px] font-medium" />
                <ChevronRight size={18} class="shrink-0 text-faint" />
              </button>
            {/each}
            <div class="mt-3 grid grid-cols-2 gap-2">
              <button class="knopf-sekundaer !py-2.5" onclick={() => paarAntwort(p, false)}>Nein</button>
              <button class="knopf-akzent !py-2.5" onclick={() => paarAntwort(p, true)}>Ja, Umbuchung</button>
            </div>
          </div>
        {/each}
      </div>
    {/if}

    {#if daten.gruppen.length}
    <p class="mb-4 mt-3 text-[15px] text-muted">Wähle je Händler eine Kategorie.<Info label="Woher die Vorschläge kommen" text="Farbig sind Vorschläge. BankPocket leitet sie auf deinem Server aus dem Namen und deinen früheren Korrekturen ab, sie können danebenliegen." /></p>
    <div class="space-y-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-4 lg:space-y-0">
      {#each daten.gruppen as g (schluessel(g))}
        <div class="karte p-4">
          <button class="flex w-full items-start gap-3 text-left" onclick={() => antippen(g)} aria-expanded={g.anzahl === 1 ? undefined : !!aufgeklappt[schluessel(g)]}>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[17px] font-semibold">{g.haendler || 'Ohne Namen'}</span>
              <span class="mt-0.5 block text-[13px] text-muted">
                {g.anzahl === 1 ? datum(g.letzte) : `${g.anzahl} Buchungen, zuletzt ${datum(g.letzte)}`}
              </span>
              {#if g.zweck || g.art}<span class="mt-0.5 block truncate text-[13px] text-muted">{g.zweck || g.art}</span>{/if}
            </span>
            <Amount wert={g.summe} waehrung={g.waehrung} vorzeichen farbig klasse="text-[17px] font-semibold" />
            {#if g.anzahl === 1}
              <ChevronRight size={18} class="mt-1 shrink-0 text-faint" />
            {:else}
              <ChevronDown size={18} class="mt-1 shrink-0 text-faint transition-transform duration-200 {aufgeklappt[schluessel(g)] ? 'rotate-180' : ''}" />
            {/if}
          </button>
          {#if g.anzahl > 1 && aufgeklappt[schluessel(g)]}
            <div class="mt-3 max-h-80 divide-y divide-line overflow-y-auto rounded-2xl bg-card-hi">
              {#each g.buchungen as b (b.id)}
                <button class="flex w-full items-center gap-3 px-3 py-2.5 text-left" onclick={() => detail(b.id)}>
                  <span class="min-w-0 flex-1">
                    <span class="angaben text-[15px]"><span>{datum(b.datum)}</span><span class="text-muted">{b.konto_name}</span></span>
                    {#if b.text}<span class="block truncate text-[13px] text-muted">{b.text}</span>{/if}
                  </span>
                  <Amount wert={b.betrag} waehrung={g.waehrung} vorzeichen farbig klasse="shrink-0 text-[15px] font-medium" />
                  <ChevronRight size={16} class="shrink-0 text-faint" />
                </button>
              {/each}
            </div>
          {/if}
          <div class="mt-3 flex flex-wrap gap-1.5">
            {#each auswahl(g) as k (k)}
              <button class="pill active:brightness-95 {g.vorschlaege.includes(k) ? 'bg-accent-soft text-accent' : 'bg-card-hi'}" onclick={() => zuordnen(g, { kategorie: k }, `${g.haendler || 'Buchung'} → ${k}`)}>
                {emoji(k)} {k}
              </button>
            {/each}
          </div>
          <div class="mt-2">
            <KategorieWahl
              id="k-{schluessel(g)}"
              wert={null}
              optionen={kategorien[g.typ as 'ausgabe' | 'einnahme']}
              platzhalter="Andere Kategorie"
              onwahl={(k) => zuordnen(g, { kategorie: k }, `${g.haendler || 'Buchung'} → ${k}`)}
              onneu={(name) => neueKategorie(g, name)}
            />
          </div>
          <div class="mt-3 flex flex-wrap items-center justify-between gap-2 text-[13px]">
            {#if g.haendler.length >= 3}
              <label class="flex items-center gap-2 text-muted">
                <input type="checkbox" class="size-4 accent-[var(--color-accent)]" checked={merken[schluessel(g)] ?? true} onchange={(e) => (merken[schluessel(g)] = e.currentTarget.checked)} />
                Für diesen Händler merken
              </label>
            {:else}<span></span>{/if}
            <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
              <button class="flex items-center gap-1.5 font-medium text-accent" onclick={() => zuordnen(g, { umbuchung: true }, 'Als Umbuchung markiert')}>
                <ArrowRightLeft size={14} /> Ist eine Umbuchung
              </button>
              {#if g.haendler}
                <button class="flex items-center gap-1.5 font-medium text-muted" onclick={() => ausblenden(g.haendler, true)}>
                  <EyeOff size={14} /> Ausblenden
                </button>
              {/if}
            </div>
          </div>
        </div>
      {/each}
    </div>
    {/if}
  {/if}

  {#if daten?.ausgeblendet.length}
    <div class="karte mt-6 overflow-hidden">
      <button class="zeile" onclick={() => (ausgeblendetOffen = !ausgeblendetOffen)} aria-expanded={ausgeblendetOffen}>
        <span class="flex-1 text-[17px] text-accent">Ausgeblendete Empfänger ({daten.ausgeblendet.length})</span>
        <ChevronRight size={20} class="text-accent transition-transform {ausgeblendetOffen ? 'rotate-90' : ''}" />
      </button>
      {#if ausgeblendetOffen}
        {#each daten.ausgeblendet as a (a.haendler)}
          <div class="zeile">
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[16px]">{a.haendler}</span>
              <span class="block text-[13px] text-muted">{a.anzahl} {a.anzahl === 1 ? 'Buchung' : 'Buchungen'} ohne Kategorie</span>
            </span>
            <button class="shrink-0 text-[14px] font-medium text-accent" onclick={() => ausblenden(a.haendler, false)}>Einblenden</button>
          </div>
        {/each}
      {/if}
    </div>
  {/if}
</div>

<BuchungDetail bind:offen={detailOffen} id={detailId} ongeaendert={laden} />

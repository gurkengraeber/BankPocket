<script lang="ts">
  import { Bell, ChevronDown, ChevronRight, Eye, EyeOff, Inbox, Landmark, PenLine, Plus, RefreshCw, Settings, TriangleAlert } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import { slide } from 'svelte/transition';
  import AbrufStatus from '../components/AbrufStatus.svelte';
  import Amount from '../components/Amount.svelte';
  import Badge from '../components/Badge.svelte';
  import BankAvatar from '../components/BankAvatar.svelte';
  import BuchungNeu from '../components/BuchungNeu.svelte';
  import StandNeu from '../components/StandNeu.svelte';
  import BudgetRing from '../components/BudgetRing.svelte';
  import Fremdwaehrungen from '../components/Fremdwaehrungen.svelte';
  import Header from '../components/Header.svelte';
  import IconKnopf from '../components/IconKnopf.svelte';
  import KategorieAvatar from '../components/KategorieAvatar.svelte';
  import Laden from '../components/Laden.svelte';
  import Sheet from '../components/Sheet.svelte';
  import Startbildschirm from '../components/Startbildschirm.svelte';
  import VermoegenChart from '../components/VermoegenChart.svelte';
  import { api } from '../lib/api';
  import { datumKurz, monatName, zeitpunkt } from '../lib/format';
  import { gehe } from '../lib/router.svelte';
  import { fehler, kasse, merker, toast, ui, versteckenUmschalten } from '../lib/store.svelte';

  let daten = $state<any>(null);
  let zu = $state<Record<string, boolean>>(JSON.parse(merker.lesen('bp_zu') ?? '{}'));
  // Ausgeblendete Konten (zählen nicht zur Summe) erscheinen erst nach einem Tipp auf den Link ganz unten
  let alleZeigen = $state(false);
  const sichtbar = (g: any) => (alleZeigen ? g.konten : g.konten.filter((k: any) => k.aktiv));
  const ausgeblendet = $derived((daten?.gruppen ?? []).reduce((n: number, g: any) => n + g.konten.filter((k: any) => !k.aktiv).length, 0));
  let laeuft = $state(false);
  let aktiveFreigabe = $state<any>(null);
  let sheetOffen = $state(false);
  let buchungKonto = $state<{ id: number; name: string; saldo?: number | null } | null>(null);
  let buchungOffen = $state(false);
  let standOffen = $state(false);
  let timer: ReturnType<typeof setInterval> | undefined;

  // Am PC wird die Übersicht ausführlicher: Vermögensverlauf und die nächsten Zahlungen kommen dazu
  const breitMedia = window.matchMedia('(min-width: 1024px)');
  let breit = $state(breitMedia.matches);
  let kennzahlen = $state<any>(null);

  const mitVerlauf = $derived(breit && kennzahlen?.vermoegen.punkte.length > 1);

  async function kennzahlenLaden() {
    if (!breit) return;
    try {
      const [vermoegen, kalender] = await Promise.all([api('/analysen/vermoegen?tage=30'), api('/kalender?tage=21')]);
      kennzahlen = { vermoegen, termine: kalender.tage.flatMap((t: any) => t.eintraege).slice(0, 6) };
    } catch {
      kennzahlen = null; // Beiwerk – die Übersicht funktioniert auch ohne
    }
  }

  async function laden() {
    try {
      daten = await api('/uebersicht');
      kennzahlenLaden();
      if (daten.verbindungen.some((v: any) => v.laeuft) && !timer) beobachten();
    } catch (e) {
      fehler(e);
    }
  }

  async function aktualisieren() {
    if (laeuft) return;
    try {
      const r = await api('/aktualisieren', { method: 'POST' });
      if (!r.gestartet.length) {
        toast(kasse()?.gemeinsam && !daten?.verbindungen.length ? 'Diese Konten kommen aus dem Bankzugang anderer Mitglieder und aktualisieren sich von selbst.' : daten?.verbindungen.length ? 'Bitte zuerst die markierten Verbindungen prüfen.' : 'Verbinde zuerst eine Bank.');
        return;
      }
      beobachten();
    } catch (e) {
      fehler(e);
    }
  }

  function beobachten() {
    laeuft = true;
    clearInterval(timer);
    timer = setInterval(async () => {
      try {
        // Nur die Verbindungen dieser Übersicht: Eine gemeinsame Kasse geht der Rest der eigenen nichts an
        const eigene = new Set(daten?.verbindungen.map((v: any) => v.id));
        const vs = (await api('/verbindungen', { kasse: daten?.abruf_kasse })).filter((v: any) => eigene.has(v.id));
        const aktiv = vs.filter((v: any) => v.live?.laeuft);
        const wartet = aktiv.find((v: any) => ['freigabe', 'tan', 'auswahl'].includes(v.live.phase));
        aktiveFreigabe = wartet ?? null;
        sheetOffen = !!wartet;
        if (!aktiv.length) {
          clearInterval(timer);
          timer = undefined;
          laeuft = false;
          await laden();
          // Auch ein unvollständiger oder übersprungener Abruf ist nicht aktuell
          const offen = vs.find((v: any) => v.live?.phase === 'fehler') ?? vs.find((v: any) => v.status !== 'ok');
          if (offen) toast(`${offen.name}: ${offen.meldung || offen.live?.text || 'nicht aktuell'}`, 'fehler');
          else toast('Alles aktuell');
        }
      } catch (e) {
        clearInterval(timer);
        timer = undefined;
        laeuft = false;
      }
    }, 1200);
  }

  function umschalten(name: string) {
    zu[name] = !zu[name];
    merker.schreiben('bp_zu', JSON.stringify(zu));
  }

  function veraltet(k: any) {
    return k.stand && Date.now() - new Date(k.stand).getTime() > 6 * 3600 * 1000;
  }

  onMount(() => {
    laden();
    const wechsel = () => {
      breit = breitMedia.matches;
      kennzahlenLaden();
    };
    breitMedia.addEventListener('change', wechsel);
    return () => {
      clearInterval(timer);
      breitMedia.removeEventListener('change', wechsel);
    };
  });
</script>

<div class="px-4">
  <Header titel="Übersicht">
    {#snippet aktionen()}
      <IconKnopf label={ui.versteckt ? 'Beträge anzeigen' : 'Beträge ausblenden'} onclick={versteckenUmschalten}>
        {#if ui.versteckt}<EyeOff size={22} />{:else}<Eye size={22} />{/if}
      </IconKnopf>
      <IconKnopf label="Hinweise" href="#/hinweise" badge={daten?.hinweise_ungelesen ?? 0}><Bell size={22} /></IconKnopf>
      <IconKnopf label="Einstellungen" href="#/einstellungen"><Settings size={22} /></IconKnopf>
    {/snippet}
  </Header>

  {#if !daten}
    <Laden />
  {:else}
    {#each daten.banner as b (b.link + b.art)}
      <a
        href={b.link}
        class="mb-3 flex items-center gap-3 rounded-2xl px-4 py-3.5 {['freigabe_noetig', 'auswahl_noetig', 'unvollstaendig'].includes(b.art)
          ? 'bg-warn-soft text-warn'
          : 'bg-neg-soft text-neg'}"
      >
        <TriangleAlert size={20} class="shrink-0" />
        <span class="flex-1 text-[14px] leading-snug"><b class="block font-semibold">{b.titel}</b>{b.text}</span>
        <ChevronRight size={18} class="shrink-0" />
      </a>
    {/each}

    <!-- Am PC: Konten links, Gehalt und Budgets rechts. Auf dem Handy untereinander wie gehabt. -->
    <div class="lg:grid lg:grid-cols-2 lg:items-start lg:gap-x-8">
    <div class="lg:order-2">
    {#if daten.gehalt}
      {@const g = daten.gehalt}
      <a class="karte block w-full p-5 text-left" href="#/gehalt">
        <div class="flex items-center justify-between text-[15px]">
          <span class="font-semibold">Frei verfügbar</span>
          <span class="flex items-center gap-1 {g.verspaetet ? 'text-warn' : 'text-muted'}">
            {g.verspaetet ? 'Gehalt überfällig' : g.tage === 0 ? 'Gehalt heute erwartet' : `${g.tage} ${g.tage === 1 ? 'Tag' : 'Tage'} bis zum Gehalt`}
            <ChevronRight size={18} />
          </span>
        </div>
        <Amount wert={g.verfuegbar} klasse="mt-3 block text-[34px] font-bold tracking-tight" />
        <div class="mt-4 h-2 overflow-hidden rounded-full bg-spur">
          <div class="h-full rounded-full bg-accent transition-[width] duration-700" style="width: {Math.round(g.anteil * 100)}%"></div>
        </div>
        {#if g.pro_tag || g.prognose !== null}
          <div class="mt-4 grid grid-cols-2 gap-3">
            {#if g.pro_tag}
              <div>
                <div class="text-[13px] text-muted">Pro Tag</div>
                <div class="mt-0.5 text-[17px] font-semibold"><Amount wert={g.pro_tag} /></div>
              </div>
            {/if}
            {#if g.prognose !== null}
              <div>
                <div class="text-[13px] text-muted">Prognose für {datumKurz(g.datum)}</div>
                <div class="mt-0.5 text-[17px] font-semibold {Number(g.prognose) < 0 ? 'text-neg' : ''}"><Amount wert={g.prognose} /></div>
              </div>
            {/if}
          </div>
        {/if}
      </a>
    {:else if kasse()?.gemeinsam}
      {#if !daten.gruppen.some((g: any) => g.konten.length)}
        <p class="px-1 text-[15px] leading-relaxed text-muted">Hier ist noch nichts. Füge das erste Konto hinzu, dann sehen es alle Mitglieder.</p>
      {/if}
    {:else if !daten.verbindungen.length}
      <a href="#/verbinden" class="karte block p-5">
        <div class="flex items-center gap-4">
          <span class="grid size-12 shrink-0 place-items-center rounded-2xl bg-accent-soft text-accent"><Landmark size={24} /></span>
          <div class="flex-1">
            <div class="text-[17px] font-semibold">Bank verbinden</div>
            <div class="mt-0.5 text-[14px] text-muted">Umsätze und Kontostände kommen danach automatisch.</div>
          </div>
          <ChevronRight size={20} class="text-accent" />
        </div>
      </a>
    {/if}

    {#if (daten.verbindungen.length || (kasse()?.gemeinsam && daten.gruppen.some((g: any) => g.konten.length)) || daten.budgets.length) && !ui.budgetsAus}
      <div class="karte mt-3 p-5">
        <div class="flex items-center justify-between">
          <span class="text-[17px] font-semibold">Budgets</span>
          <a href="#/budgets" class="flex items-center gap-0.5 text-[15px] font-medium text-accent">
            {daten.budgets.length ? 'Alle anzeigen' : 'Einrichten'}<ChevronRight size={18} />
          </a>
        </div>
        <div class="-mx-1 mt-4 flex gap-3 overflow-x-auto px-1 pb-1">
          {#each daten.budgets as b (b.id)}
            <a href="#/budgets" aria-label="Budget {b.kategorie}"><BudgetRing kategorie={b.kategorie} anteil={b.anteil} status={b.status} /></a>
          {/each}
          <a href="#/budgets?neu=1" class="grid size-[58px] shrink-0 place-items-center rounded-full bg-card-hi text-accent" aria-label="Budget anlegen">
            <Plus size={26} />
          </a>
        </div>
      </div>
    {/if}

    {#if breit && kennzahlen}
      {#if mitVerlauf}
        <a href="#/analysen" class="karte mt-3 block p-5">
          <div class="flex items-center justify-between">
            <span class="text-[17px] font-semibold">Vermögen</span>
            <ChevronRight size={18} class="text-accent" />
          </div>
          <div class="mt-1 flex flex-wrap items-baseline gap-x-3">
            <Amount wert={daten.gesamtsumme} klasse="text-[26px] font-bold tracking-tight" />
            <Fremdwaehrungen liste={daten.fremd} klasse="order-last w-full" />
            <span class="text-[14px] {Number(kennzahlen.vermoegen.veraenderung) < 0 ? 'text-neg' : 'text-pos'}"><Amount wert={kennzahlen.vermoegen.veraenderung} vorzeichen /> in 30 Tagen</span>
          </div>
          <div class="mt-3"><VermoegenChart punkte={kennzahlen.vermoegen.punkte} hoehe={170} /></div>
        </a>
      {/if}
      {#if kennzahlen.termine.length}
        <div class="karte mt-3 overflow-hidden">
          <a href="#/kalender" class="flex items-center justify-between px-5 pb-2 pt-5">
            <span class="text-[17px] font-semibold">Nächste Zahlungen</span>
            <span class="flex items-center gap-0.5 text-[15px] font-medium text-accent">Kalender<ChevronRight size={18} /></span>
          </a>
          {#each kennzahlen.termine as t (t.id + t.datum)}
            <a class="zeile" href="#/vertrag/{t.id}">
              <KategorieAvatar kategorie={t.kategorie} groesse={36} />
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[15px]">{t.name}</span>
                <span class="text-[13px] {t.ueberfaellig ? 'text-warn' : 'text-muted'}">{t.ueberfaellig ? 'überfällig seit ' : ''}{datumKurz(t.datum)}</span>
              </span>
              <Amount wert={t.betrag} vorzeichen farbig klasse="text-[15px] font-medium" />
            </a>
          {/each}
        </div>
      {/if}
    {/if}
    </div>
    <div class="lg:order-1 lg:-mt-7">
    {#each daten.gruppen.filter((g: any) => sichtbar(g).length) as g (g.name)}
      <section>
        <button class="abschnitt flex w-full items-center justify-between" onclick={() => umschalten(g.name)} aria-expanded={!zu[g.name]}>
          <span>{g.name}</span>
          <span class="flex items-center gap-2">
            {#if zu[g.name]}<Amount wert={g.summe} klasse="text-[17px] font-medium" />{/if}
            <ChevronDown size={24} class="text-accent transition-transform duration-200 {zu[g.name] ? '-rotate-90' : ''}" />
          </span>
        </button>
        {#if !zu[g.name]}
          <div class="karte overflow-hidden" transition:slide={{ duration: 200 }}>
            <a class="zeile" href="#/gruppe/{encodeURIComponent(g.name)}">
              <span class="relative grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text">
                <Inbox size={22} />
              </span>
              <span class="flex-1 text-[17px]">Alle Buchungen</span>
              <span class="text-right"><Amount wert={g.summe} klasse="text-[17px] font-medium" /><Fremdwaehrungen liste={g.fremd} /></span>
            </a>
            {#each sichtbar(g) as k (k.id)}
              <div
                class="zeile cursor-pointer"
                role="link"
                tabindex="0"
                onclick={() => gehe(`/konto/${k.id}`)}
                onkeydown={(e) => e.key === 'Enter' && gehe(`/konto/${k.id}`)}
              >
                <span class="relative">
                  <BankAvatar quelle={k.quelle} name={k.name} />
                  {#if k.ungesehen && k.aktiv}<Badge n={k.ungesehen} />{/if}
                </span>
                <div class="min-w-0 flex-1">
                  <div class="truncate text-[17px] {k.aktiv ? '' : 'text-muted'}">{k.name}</div>
                  {#if k.aktiv && !k.manuell && veraltet(k)}
                    <div class="truncate text-[13px] text-warn">Stand: {zeitpunkt(k.stand)}</div>
                  {/if}
                  {#if k.manuell && k.aktiv && k.typ === 'virtuell'}
                    <button
                      class="pill-accent mt-2 !px-2.5 !py-1 text-[13px]"
                      onclick={(e) => { e.stopPropagation(); buchungKonto = k; standOffen = true; }}
                    >
                      <PenLine size={16} /> Stand eintragen
                    </button>
                  {:else if k.manuell && k.aktiv}
                    <button
                      class="pill-accent mt-2 !px-2.5 !py-1 text-[13px]"
                      onclick={(e) => { e.stopPropagation(); buchungKonto = k; buchungOffen = true; }}
                    >
                      <Plus size={16} /> Buchung hinzufügen
                    </button>
                  {:else if ['freigabe_noetig', 'pin_falsch', 'gesperrt', 'auswahl_noetig'].includes(k.verbindung_status)}
                    <span class="mt-1.5 inline-flex items-center gap-1.5 rounded-lg bg-warn-soft px-2 py-1 text-[12px] text-warn">
                      <TriangleAlert size={12} /> Abruf pausiert
                    </span>
                  {/if}
                </div>
                {#if !k.aktiv}
                  <span class="text-[14px] text-muted">Ausgeblendet</span>
                {:else}
                  <Amount wert={k.saldo} waehrung={k.waehrung} klasse="text-[17px] font-medium" />
                {/if}
              </div>
            {/each}
          </div>
        {/if}
      </section>
    {/each}

    {#if !mitVerlauf && daten.gruppen.some((g: any) => g.konten.length)}
      <div class="karte mt-7 overflow-hidden">
        <div class="zeile">
          <span class="flex-1 text-[17px] font-semibold">Gesamtsumme</span>
          <span class="text-right"><Amount wert={daten.gesamtsumme} klasse="text-[17px] font-semibold" /><Fremdwaehrungen liste={daten.fremd} info /></span>
        </div>
      </div>
    {/if}
    {#if ausgeblendet}
      <button class="mt-4 w-full px-1 text-center text-[14px] font-medium text-accent" onclick={() => (alleZeigen = !alleZeigen)}>
        {alleZeigen ? 'Ausgeblendete Konten verbergen' : `${ausgeblendet} ausgeblendete${ausgeblendet === 1 ? 's Konto' : ' Konten'} anzeigen`}
      </button>
    {/if}

    </div>
    </div>

    <div class="mt-7 flex flex-col items-center gap-3">
      <a href="#/konto-neu" class="pill-accent !rounded-2xl !px-5 !py-3 text-[16px] font-semibold"><Plus size={20} /> Konto hinzufügen</a>
    </div>
    <Startbildschirm hinweis />

    <button class="mx-auto mt-6 flex items-center gap-2 py-2 text-[15px] text-muted" onclick={aktualisieren} disabled={laeuft}>
      <RefreshCw size={17} class={laeuft ? 'animate-spin text-accent' : ''} />
      {#if laeuft}Aktualisiere …{:else}<b class="font-semibold text-text">Aktualisieren</b> {zeitpunkt(daten.letzte_aktualisierung)}{/if}
    </button>
  {/if}
</div>

<Sheet bind:offen={sheetOffen}>
  {#if aktiveFreigabe}<AbrufStatus v={aktiveFreigabe} />{/if}
</Sheet>

<BuchungNeu bind:offen={buchungOffen} konto={buchungKonto} ongespeichert={laden} />
<StandNeu bind:offen={standOffen} konto={buchungKonto} ongespeichert={laden} />

<script lang="ts">
  import { ChevronRight, EyeOff, RotateCcw } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Amount from '../components/Amount.svelte';
  import BuchungDetail from '../components/BuchungDetail.svelte';
  import BuchungZeile from '../components/BuchungZeile.svelte';
  import Header from '../components/Header.svelte';
  import Info from '../components/Info.svelte';
  import KategorieAvatar from '../components/KategorieAvatar.svelte';
  import Laden from '../components/Laden.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { datumKurz, euro } from '../lib/format';
  import { fehler, toast } from '../lib/store.svelte';

  const ZEILEN: [string, string, number][] = [['einnahmen', 'Einnahmen', 1], ['vertraege', 'Verträge', -1], ['sparen', 'Sparen', -1], ['sonstige', 'Sonstige Ausgaben', -1]];
  const TITEL: Record<string, string> = { einnahmen: 'Einnahmen', vertraege: 'Verträge', sparen: 'Sparen', sonstige: 'Sonstige Ausgaben', ausgeschlossen: 'Nicht berücksichtigt' };

  let g = $state<any>(null);
  let leer = $state(false);
  let art = $state('sonstige');
  let listeOffen = $state(false);
  let liste = $state<any>(null);
  let detailId = $state<number | null>(null);
  let detailOffen = $state(false);

  async function laden() {
    try {
      g = await api('/gehalt');
    } catch {
      leer = true;
    }
  }

  async function listeLaden() {
    try {
      liste = await api(`/gehalt/buchungen?art=${art}`);
    } catch (e) {
      fehler(e);
    }
  }

  function zeigen(a: string) {
    art = a;
    liste = null;
    listeOffen = true;
    listeLaden();
  }

  // „Nicht berücksichtigen“: Die Buchung bleibt, zählt aber nicht bei „frei verfügbar“ (z. B. Auslagen für andere)
  async function ausschliessen(b: any, wert: boolean) {
    try {
      await api(`/buchungen/${b.id}`, { method: 'PATCH', body: { ausgeschlossen: wert } });
      toast(wert ? 'Wird nicht mehr berücksichtigt' : 'Zählt wieder mit');
      await Promise.all([laden(), listeLaden()]);
    } catch (e) {
      fehler(e);
    }
  }

  let verlaufWahl = $state<string | null>(null);
  const verlaufMonat = $derived(g?.verlauf.find((v: any) => v.start === verlaufWahl) ?? null);
  const verlaufMax = $derived(Math.max(1, ...(g?.verlauf ?? []).map((v: any) => Math.abs(Number(v.frei)))));
  onMount(laden);
</script>

<div class="px-4">
  <Header titel="Aktueller Monat" zurueckZu="#/" />

  {#if leer}
    <p class="karte p-6 text-center text-[15px] text-muted">Bestätige unter Verträge deinen Gehaltseingang, um zu sehen, was bis zum nächsten Gehalt frei bleibt.</p>
  {:else if !g}
    <Laden />
  {:else}
    <section class="karte p-5">
      <div class="text-[15px] font-semibold">Frei verfügbar</div>
      <Amount wert={g.verfuegbar} klasse="mt-1 block text-[36px] font-bold tracking-tight {Number(g.verfuegbar) < 0 ? 'text-neg' : ''}" />
      <div class="mt-0.5 text-[15px] text-muted">
        {g.verspaetet ? 'Das Gehalt ist noch nicht da' : g.tage === 0 ? 'Gehalt heute erwartet' : `Nächstes Gehalt am ${datumKurz(g.datum)}, in ${g.tage} ${g.tage === 1 ? 'Tag' : 'Tagen'}`}
      </div>
      {#if g.pro_tag || g.prognose !== null}
        <div class="mt-5 grid grid-cols-2 gap-3">
          {#if g.pro_tag}
            <div>
              <div class="text-[13px] text-muted">Pro Tag</div>
              <Amount wert={g.pro_tag} klasse="text-[17px] font-semibold" />
            </div>
          {/if}
          {#if g.prognose !== null}
            <div>
              <div class="text-[13px] text-muted">Prognose für {datumKurz(g.datum)}<Info text={`Du gibst im Alltag etwa ${euro(g.tempo_pro_tag)} am Tag aus (Schnitt der letzten drei Monate). Bleibt es dabei, ist das am ${datumKurz(g.datum)} noch übrig.${g.rhythmus ? ` Dein Gehalt kommt ${g.rhythmus}.` : ''}`} /></div>
              <Amount wert={g.prognose} klasse="text-[17px] font-semibold {Number(g.prognose) < 0 ? 'text-neg' : ''}" />
            </div>
          {/if}
        </div>
      {/if}
    </section>

    <h2 class="abschnitt">Seit {datumKurz(g.start)}</h2>
    <div class="karte divide-y divide-line overflow-hidden text-[16px]">
      {#each ZEILEN as [schluessel, label, vz] (schluessel)}
        <button class="flex w-full items-center justify-between gap-3 px-4 py-4 text-left active:bg-card-hi" onclick={() => zeigen(schluessel)}>
          <span class="min-w-0">
            {label}
            {#if Number(g.offen[schluessel] ?? 0) > 0}
              <span class="block text-[13px] text-muted">davon {euro(g.offen[schluessel])} noch erwartet</span>
            {/if}
          </span>
          <span class="flex shrink-0 items-center gap-1.5">
            <Amount wert={vz * Number(g.detail[schluessel])} klasse={vz > 0 ? 'text-pos' : ''} />
            <ChevronRight size={18} class="text-faint" />
          </span>
        </button>
      {/each}
    </div>

    {#if g.ausgeschlossen}
      <button class="karte mt-4 w-full px-5 py-4 text-left text-[16px] font-medium text-accent active:bg-card-hi" onclick={() => zeigen('ausgeschlossen')}>
        {g.ausgeschlossen} {g.ausgeschlossen === 1 ? 'Buchung' : 'Buchungen'} nicht berücksichtigt
      </button>
    {/if}

    {#if g.verlauf.length}
      <h2 class="abschnitt">Übrig in früheren Monaten<Info text="Einnahmen minus alle Ausgaben, jeweils von Gehalt zu Gehalt." /></h2>
      <div class="karte p-5">
        <div class="flex h-36 items-stretch gap-2">
          {#each g.verlauf as v (v.start)}
            {@const hoehe = Math.max(4, (Math.abs(Number(v.frei)) / verlaufMax) * 100)}
            <button class="flex flex-1 flex-col rounded-lg text-center {verlaufWahl === v.start ? 'bg-card-hi' : ''}" onclick={() => (verlaufWahl = verlaufWahl === v.start ? null : v.start)}>
              <span class="flex flex-1 items-end justify-center">
                {#if Number(v.frei) >= 0}<span class="w-4 bg-pos" style="height: {hoehe}%"></span>{/if}
              </span>
              <span class="h-px bg-line"></span>
              <span class="flex flex-1 items-start justify-center">
                {#if Number(v.frei) < 0}<span class="w-4 bg-neg" style="height: {hoehe}%"></span>{/if}
              </span>
              <span class="mt-1 text-[11px] font-semibold {Number(v.frei) < 0 ? 'text-neg' : 'text-pos'}">{euro(v.frei, { kurz: true })}</span>
              <span class="text-[10px] text-muted">ab {datumKurz(v.start)}</span>
            </button>
          {/each}
        </div>
        {#if verlaufMonat}
          <p class="mt-3 text-center text-[13px] text-muted">
            <b class="font-semibold text-text">{datumKurz(verlaufMonat.start)} – {datumKurz(verlaufMonat.ende)}</b>: {euro(verlaufMonat.einnahmen, { kurz: true })} Einnahmen, {euro(verlaufMonat.ausgaben, { kurz: true })} Ausgaben
          </p>
        {:else}
          <p class="mt-3 text-center text-[13px] text-muted">Monat antippen für Einnahmen und Ausgaben</p>
        {/if}
      </div>
    {/if}
  {/if}
</div>

<Sheet bind:offen={listeOffen} titel={TITEL[art]}>
  {#if !liste}
    <Laden form="liste" />
  {:else}
    {#if liste.offen.length}
      <div class="label">Noch erwartet bis {datumKurz(g.datum)}</div>
      <div class="karte mb-4 overflow-hidden">
        {#each liste.offen as p (`${p.id}|${p.datum}|${p.name}`)}
          <a class="zeile" href="#/vertrag/{p.id}">
            <KategorieAvatar kategorie={p.kategorie} groesse={40} />
            <span class="min-w-0 flex-1"><span class="block truncate text-[16px]">{p.name}</span><span class="block text-[13px] text-muted">{datumKurz(p.datum)}</span></span>
            <Amount wert={art === 'einnahmen' ? p.betrag : -p.betrag} vorzeichen farbig klasse="text-[16px] font-medium" />
          </a>
        {/each}
      </div>
      <div class="label">Schon gebucht</div>
    {/if}
    {#if liste.buchungen.length}
      <div class="karte overflow-hidden">
        {#each liste.buchungen as b (b.id)}
          <div class="flex items-center">
            <BuchungZeile {b} klasse="min-w-0 flex-1 !pr-1" onclick={() => { detailId = b.id; detailOffen = true; }} />
            <button
              class="grid size-11 shrink-0 place-items-center text-muted active:text-accent"
              onclick={() => ausschliessen(b, art !== 'ausgeschlossen')}
              aria-label={art === 'ausgeschlossen' ? 'Wieder berücksichtigen' : 'Nicht berücksichtigen'}
            >
              {#if art === 'ausgeschlossen'}<RotateCcw size={18} />{:else}<EyeOff size={18} />{/if}
            </button>
          </div>
        {/each}
      </div>
      <p class="mt-3 text-[13px] text-muted">
        {art === 'ausgeschlossen' ? 'Der Pfeil nimmt eine Buchung wieder in die Rechnung auf.' : 'Das durchgestrichene Auge nimmt eine Buchung aus der Rechnung.'}
      </p>
    {:else if !liste.offen.length}
      <p class="py-8 text-center text-[15px] text-muted">Keine Buchungen.</p>
    {/if}
  {/if}
</Sheet>
<BuchungDetail bind:offen={detailOffen} id={detailId} ongeaendert={() => { laden(); listeLaden(); }} />

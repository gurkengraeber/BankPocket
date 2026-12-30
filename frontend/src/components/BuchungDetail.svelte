<script lang="ts">
  import { ArrowRightLeft, ChevronRight, Pencil, X } from '@lucide/svelte';
  import { api } from '../lib/api';
  import { datum, euro, regelGeloescht, TURNUS } from '../lib/format';
  import { kategorieNeu, kategorienLaden } from '../lib/kategorieNeu';
  import { emoji } from '../lib/kategorien';
  import { fehler, toast } from '../lib/store.svelte';
  import Amount from './Amount.svelte';
  import DatumFeld from './DatumFeld.svelte';
  import Info from './Info.svelte';
  import KategorieAvatar from './KategorieAvatar.svelte';
  import Auswahl from './Auswahl.svelte';
  import KategorieWahl from './KategorieWahl.svelte';
  import Laden from './Laden.svelte';
  import LogoSheet from './LogoSheet.svelte';
  import Schalter from './Schalter.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false), id, ongeaendert }: { offen: boolean; id: number | null; ongeaendert?: () => void } = $props();

  let b = $state<any>(null);
  const fremd = $derived((b?.waehrung ?? 'EUR') !== 'EUR'); // zählt nirgends mit, darum fallen die Schalter dafür weg
  let kategorien = $state<{ ausgabe: string[]; einnahme: string[] } | null>(null);
  let merkenVorschlag = $state<string | null>(null);
  let vertraege = $state<any[] | null>(null);
  let vertragWahl = $state('');
  let neuerTurnus = $state('monatlich');
  let notiz = $state('');
  let tagEingabe = $state('');
  let erkennt = $state(false);
  let logoOffen = $state(false);
  let gegenKandidaten = $state<any[] | null>(null);

  async function gegenSuchen() {
    try {
      gegenKandidaten = await api(`/buchungen/${b.id}/gegenbuchungen`);
    } catch (e) {
      fehler(e);
    }
  }

  async function gegenWaehlen(k: any) {
    try {
      b = { ...b, ...(await api('/umbuchungen', { body: { a: b.id, b: k.id } })) };
      gegenKandidaten = null;
      toast('Gegenbuchung verbunden');
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  async function gegenLoesen() {
    try {
      await api(`/umbuchungen/${b.id}`, { method: 'DELETE' });
      b = { ...b, gegenbuchung: null, gegenbuchung_id: null };
      toast('Gegenbuchung gelöst');
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  async function erkennen() {
    erkennt = true;
    try {
      const r = await api(`/buchungen/${b.id}/erkennen`, { method: 'POST' });
      b = { ...b, ...r };
      toast(r.erkannt ? `Erkannt: ${r.erkannt}` : 'Die KI konnte diese Buchung nicht einordnen.', r.erkannt ? 'ok' : 'fehler');
      if (r.erkannt) ongeaendert?.();
    } catch (e) {
      fehler(e);
    } finally {
      erkennt = false;
    }
  }
  let eDatum = $state('');
  let eText = $state('');
  let eBetrag = $state('');
  let alleTags = $state<{ tag: string; anzahl: number }[]>([]);
  const HERKUNFT: Record<string, string> = {
    manuell: 'Von dir gewählt',
    regel: 'Automatisch erkannt',
    ki: 'Von der KI eingeordnet',
    gelernt: 'Aus deinen Korrekturen gelernt',
    standard: 'Nicht erkannt',
  };

  $effect(() => {
    if (offen && id) {
      b = null;
      merkenVorschlag = null;
      vertragWahl = '';
      gegenKandidaten = null;
      tagEingabe = '';
      api('/tags').then((t) => (alleTags = t)).catch(() => {});
      api(`/buchungen/${id}`).then((d) => { b = d; notiz = d.notiz; felderFuellen(); }).catch(fehler);
      if (!kategorien) kategorienLaden().then((k) => (kategorien = k));
    }
  });

  async function merken() {
    try {
      const r = await api('/regeln', {
        body: { stichwort: b.haendler, kategorie: merkenVorschlag, typ: b.betrag > 0 ? 'einnahme' : 'ausgabe' },
      });
      toast(`Gemerkt – ${r.geaendert} ${r.geaendert === 1 ? 'Buchung' : 'Buchungen'} eingeordnet`);
      merkenVorschlag = null;
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  // „Nicht berücksichtigen“ dauerhaft: alle Buchungen dieser Gegenpartei, auf Wunsch nur in genau dieser Höhe
  async function immerWeglassen(nurBetrag: boolean) {
    try {
      const r = await api('/ausschluesse', { body: { buchung_id: b.id, nur_betrag: nurBetrag } });
      toast(r.geaendert ? `Gemerkt – ${r.geaendert} weitere ${r.geaendert === 1 ? 'Buchung zählt' : 'Buchungen zählen'} nicht mehr mit` : 'Gemerkt');
      b = await api(`/buchungen/${b.id}`);
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  async function regelLoeschen() {
    try {
      const r = await api(`/ausschluesse/${b.ausschluss_regel.id}`, { method: 'DELETE' });
      toast(regelGeloescht(r.zaehlt_wieder));
      b = await api(`/buchungen/${b.id}`);
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  async function aendern(felder: Record<string, unknown>, meldung?: string) {
    try {
      b = { ...b, ...(await api(`/buchungen/${b.id}`, { method: 'PATCH', body: felder })) };
      if (meldung) toast(meldung);
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  // Selbst eingetragene Buchungen: Datum, Text und Betrag lassen sich nachträglich ändern
  function felderFuellen() {
    eDatum = b.datum;
    eText = b.gegenpartei;
    eBetrag = Math.abs(Number(b.betrag)).toFixed(2).replace('.', ',');
  }

  async function eigeneSpeichern(e: SubmitEvent) {
    e.preventDefault();
    const zahl = Number(eBetrag.replace(/\./g, '').replace(',', '.'));
    if (!(zahl > 0) || !eDatum) return;
    await aendern({ datum: eDatum, gegenpartei: eText, betrag: (Number(b.betrag) < 0 ? -zahl : zahl).toFixed(2) }, 'Buchung geändert');
    felderFuellen();
  }

  async function eigeneLoeschen() {
    if (!confirm('Diese Buchung löschen?')) return;
    try {
      await api(`/buchungen/${b.id}`, { method: 'DELETE' });
      toast('Buchung gelöscht');
      offen = false;
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  // Kategorie, die es noch nicht gibt: anlegen und der Buchung gleich geben
  async function kategorieAnlegen(name: string) {
    try {
      kategorien = await kategorieNeu(name, b.betrag > 0 && !b.rueckzahlung ? 'einnahme' : 'ausgabe');
      await kategorieSetzen(name);
      toast(`Kategorie „${name}“ angelegt – das Emoji änderst du unter Kategorien und Regeln`);
    } catch (err) {
      fehler(err);
    }
  }

  async function tagDazu(tag: string) {
    const neu = tag.trim().replace(/^#/, '');
    tagEingabe = '';
    if (neu && !b.tags.some((t: string) => t.toLowerCase() === neu.toLowerCase())) await aendern({ tags: [...b.tags, neu] });
  }

  const tagVorschlaege = $derived(
    alleTags
      .map((t) => t.tag)
      .filter((t) => !b?.tags.includes(t) && t.toLowerCase().includes(tagEingabe.trim().replace(/^#/, '').toLowerCase()))
      .slice(0, 6),
  );

  async function vertraegeLaden() {
    if (vertraege) return;
    try {
      const d = await api('/contracts');
      vertraege = [...d.ausgaben, ...d.einnahmen].flatMap((s: any) => s.vertraege).concat(d.vorschlaege)
        .filter((c: any) => (c.typ === 'einnahme') === b.betrag > 0)
        .sort((x: any, y: any) => x.name.localeCompare(y.name));
    } catch (e) {
      fehler(e);
    }
  }

  async function vertragZuordnen() {
    if (vertragWahl === 'neu') {
      try {
        b = { ...b, ...(await api(`/buchungen/${b.id}/vertrag`, { body: { turnus: neuerTurnus } })) };
        toast('Vertrag angelegt');
        vertraege = null;
        ongeaendert?.();
      } catch (e) {
        fehler(e);
      }
    } else if (vertragWahl) await aendern({ contract_id: Number(vertragWahl) }, 'Vertrag zugeordnet');
    vertragWahl = '';
  }

  async function logoGeaendert() {
    try {
      const { logo, logo_wahl } = await api(`/buchungen/${b.id}`);
      b = { ...b, logo, logo_wahl };
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }

  async function kategorieSetzen(k: string) {
    try {
      b = { ...b, ...(await api(`/buchungen/${b.id}`, { method: 'PATCH', body: { kategorie: k } })) };
      merkenVorschlag = b.haendler ? k : null;
      ongeaendert?.();
    } catch (e) {
      fehler(e);
    }
  }
</script>

<Sheet bind:offen>
  {#if b}
    <div class="flex flex-col items-center pb-2 text-center">
      {#if b.intern || !b.haendler}
        <KategorieAvatar kategorie={b.intern ? 'Umbuchung' : b.kategorie} logo={b.logo} groesse={60} rund />
      {:else}
        <button class="relative" onclick={() => (logoOffen = true)} aria-label="Logo ändern">
          <KategorieAvatar kategorie={b.kategorie} logo={b.logo} groesse={60} rund />
          <span class="absolute -bottom-1 -right-1 grid size-7 place-items-center rounded-full border-2 border-sheet bg-card-hi text-muted"><Pencil size={12} /></span>
        </button>
      {/if}
      <div class="mt-3 text-[17px] font-semibold">{b.gegenpartei || b.buchungstext || 'Buchung'}</div>
      <Amount wert={b.betrag} waehrung={b.waehrung} vorzeichen farbig klasse="mt-1 text-[34px] font-bold tracking-tight" />
      {#if fremd}<div class="mt-1 text-[14px] text-muted">Andere Währung, zählt in keiner Auswertung mit</div>{/if}
      <div class="mt-1 flex gap-3 text-[14px] text-muted"><span>{datum(b.datum)}</span><span>{b.konto_name}</span></div>
      {#if b.mein_betrag}
        <div class="mt-1 text-[14px] text-muted">Dein Anteil {euro(Math.abs(Number(b.mein_betrag)))}</div>
      {/if}
    </div>

    {#if kategorien && !b.intern}
      <label class="label mt-5" for="b-kat">Kategorie</label>
      <KategorieWahl
        id="b-kat"
        wert={b.kategorie}
        optionen={b.betrag > 0 && !b.rueckzahlung ? kategorien.einnahme : kategorien.ausgabe}
        onwahl={kategorieSetzen}
        onneu={kategorieAnlegen}
      />
      <div class="mt-2 flex items-center">
        <button class="pill-accent" disabled={erkennt} onclick={erkennen}>
          {erkennt ? 'Erkenne …' : 'Von der KI erkennen lassen'}
        </button>
        <Info label="Was dabei an die KI geht" text="Diese Buchung geht an die KI aus deinen Einstellungen: Name der Gegenseite, gekürzter Verwendungszweck und deine Kategorien. Bei einer Überweisung kann das auch ein privater Name sein. IBAN und Betrag bleiben auf deinem Server." />
      </div>
      {#if !merkenVorschlag && HERKUNFT[b.kategorie_quelle]}
        <p class="mt-2 px-1 text-[13px] text-muted">{HERKUNFT[b.kategorie_quelle]}</p>
      {/if}
      {#if merkenVorschlag}
        <div class="mt-3 flex items-center gap-3 rounded-2xl bg-card p-3 text-[14px]">
          <span class="flex-1">Alle Buchungen von „{b.haendler}“ künftig als <b>{merkenVorschlag}</b> einordnen?</span>
          <button class="knopf-akzent !px-3.5 !py-2 text-[14px]" onclick={merken}>Merken</button>
        </div>
      {/if}
    {/if}

    <div class="karte mt-5 divide-y divide-line text-[15px]">
      {#if b.verwendungszweck}
        <div class="px-4 py-3"><div class="text-[13px] text-muted">Verwendungszweck</div><div class="mt-0.5 break-words">{b.verwendungszweck}</div></div>
      {/if}
      {#if b.buchungstext}<div class="flex justify-between px-4 py-3"><span class="text-muted">Art</span><span>{b.buchungstext}</span></div>{/if}
      {#if b.iban_gegenpartei}<div class="flex justify-between gap-4 px-4 py-3"><span class="text-muted">IBAN</span><span class="truncate font-mono text-[13px]">{b.iban_gegenpartei}</span></div>{/if}
      {#if b.glaeubiger_id}<div class="flex justify-between gap-4 px-4 py-3"><span class="text-muted">Gläubiger-ID</span><span class="truncate font-mono text-[13px]">{b.glaeubiger_id}</span></div>{/if}
      {#if b.mandatsreferenz}<div class="flex justify-between gap-4 px-4 py-3"><span class="text-muted">Mandat</span><span class="truncate font-mono text-[13px]">{b.mandatsreferenz}</span></div>{/if}
    </div>

    {#if b.bearbeitbar}
      <form class="karte mt-4 space-y-3 p-4" onsubmit={eigeneSpeichern}>
        <div class="grid grid-cols-2 gap-2">
          <div><label class="label" for="e-datum">Datum</label><DatumFeld id="e-datum" bind:wert={eDatum} /></div>
          <div><label class="label" for="e-betrag">Betrag (€)</label><input id="e-betrag" class="feld" inputmode="decimal" bind:value={eBetrag} /></div>
        </div>
        <div><label class="label" for="e-text">Beschreibung</label><input id="e-text" class="feld" bind:value={eText} /></div>
        <div class="flex gap-2">
          <button class="knopf-primaer flex-1">Speichern</button>
          <button type="button" class="knopf-gefahr" onclick={eigeneLoeschen}>Löschen</button>
        </div>
      </form>
    {/if}

    <div class="karte mt-4 divide-y divide-line text-[15px]">
      <button class="flex w-full items-center gap-3 px-4 py-3 text-left" onclick={() => aendern({ intern: !b.intern })} aria-pressed={b.intern}>
        <span class="flex-1">
          <span class="block">Umbuchung</span>
          <span class="block text-[13px] text-muted">Zählt nicht als Einnahme oder Ausgabe</span>
        </span>
        <Schalter an={b.intern} />
      </button>

      {#if !b.intern && !fremd}
        <button class="flex w-full items-center gap-3 px-4 py-3 text-left" onclick={() => aendern({ ausgeschlossen: !b.ausgeschlossen })} aria-pressed={b.ausgeschlossen}>
          <span class="flex-1">
            <span class="block">Nicht berücksichtigen</span>
            <span class="block text-[13px] text-muted">Zählt in keiner Auswertung mit</span>
          </span>
          <Schalter an={b.ausgeschlossen} />
        </button>
        {#if b.ausschluss_regel}
          <div class="flex items-center gap-3 px-4 py-3">
            <span class="min-w-0 flex-1">
              <span class="block">Gilt auch künftig</span>
              <span class="block break-words text-[13px] text-muted">{b.betrag > 0 ? 'Von' : 'An'} „{b.ausschluss_regel.name}“, {b.ausschluss_regel.betrag === null ? 'jeder Betrag' : `nur ${euro(b.ausschluss_regel.betrag, { waehrung: b.waehrung })}`}</span>
            </span>
            <button class="shrink-0 text-[14px] font-medium text-accent" onclick={regelLoeschen}>Regel löschen</button>
          </div>
        {:else if b.ausgeschlossen && b.ausschluss_moeglich}
          <div class="px-4 py-3">
            <span class="break-words">Alles {b.betrag > 0 ? 'von' : 'an'} „{b.haendler}“ künftig nicht berücksichtigen?</span>
            <Info label="Was die Regel macht" text="Gilt für vorhandene und neue Buchungen. Einzelne kannst du danach wieder mitzählen lassen. Alle Regeln stehen unter „Kategorien und Regeln“." />
            <div class="mt-2 flex flex-wrap gap-2">
              <button class="pill-accent" onclick={() => immerWeglassen(false)}>Jeden Betrag</button>
              <button class="pill-accent" onclick={() => immerWeglassen(true)}>Nur {euro(Math.abs(Number(b.betrag)), { waehrung: b.waehrung })}</button>
            </div>
          </div>
        {/if}
      {/if}

      {#if !b.intern && !fremd && Number(b.betrag) > 0}
        <button class="flex w-full items-center gap-3 px-4 py-3 text-left" onclick={() => aendern({ rueckzahlung: !b.rueckzahlung }, b.rueckzahlung ? 'Zählt wieder als Einnahme' : 'Als Rückzahlung markiert – jetzt die Kategorie der Ausgabe wählen')} aria-pressed={b.rueckzahlung}>
          <span class="flex-1">
            <span class="block">Rückzahlung</span>
            <span class="block text-[13px] text-muted">Mindert die Ausgaben der gewählten Kategorie</span>
          </span>
          <Schalter an={b.rueckzahlung} />
        </button>
      {/if}

      {#if !b.intern && !fremd}
        <div class="px-4 py-3">
          <div class="flex items-center gap-3">
            <span class="flex-1">Steuerliste<span class="block text-[13px] text-muted">{b.steuer ? 'Steht darin' : 'Steht nicht darin'}</span></span>
          </div>
          <div class="mt-2">
            <Auswahl optionen={[['', 'Automatisch'], ['ja', 'Aufnehmen'], ['nein', 'Weglassen']]} wert={b.steuer_wahl} onwahl={(w) => aendern({ steuer: w })} />
          </div>
        </div>
      {/if}

      {#if b.intern}
        <div class="px-4 py-3">
          <div class="text-[13px] text-muted">Gegenbuchung auf dem anderen Konto</div>
          {#if b.gegenbuchung}
            <div class="mt-2 flex items-center gap-3">
              <div class="flex min-w-0 flex-1 items-center gap-3 rounded-2xl bg-card-hi px-3 py-2.5">
                <span class="min-w-0 flex-1">
                  <span class="block truncate">{b.gegenbuchung.konto_name}</span>
                  <span class="block truncate text-[13px] text-muted">{datum(b.gegenbuchung.datum)}{b.gegenbuchung.gegenpartei ? `, ${b.gegenbuchung.gegenpartei}` : ''}</span>
                </span>
                <Amount wert={b.gegenbuchung.betrag} waehrung={b.gegenbuchung.waehrung} vorzeichen klasse="shrink-0" />
              </div>
              <button class="text-[14px] font-medium text-accent" onclick={gegenLoesen}>Lösen</button>
            </div>
          {:else if gegenKandidaten === null}
            <button class="pill-accent mt-2" onclick={gegenSuchen}><ArrowRightLeft size={15} /> Gegenbuchung wählen</button>
          {:else if !gegenKandidaten.length}
            <p class="mt-2 text-[13px] text-muted">
              Keine Buchung mit demselben Betrag in Gegenrichtung gefunden (fünf Tage davor bis danach).
            </p>
          {:else}
            <div class="mt-2 space-y-1.5">
              {#each gegenKandidaten as k (k.id)}
                <button class="flex w-full items-center gap-3 rounded-2xl bg-card-hi px-3 py-2.5 text-left" onclick={() => gegenWaehlen(k)}>
                  <span class="min-w-0 flex-1">
                    <span class="block truncate">{k.konto_name}</span>
                    <span class="block truncate text-[13px] text-muted">{datum(k.datum)}{k.gegenpartei ? `, ${k.gegenpartei}` : ''}</span>
                  </span>
                  <Amount wert={k.betrag} waehrung={k.waehrung} vorzeichen klasse="shrink-0" />
                </button>
              {/each}
            </div>
          {/if}
        </div>
      {/if}

      {#if !fremd || b.vertrag}
      <div class="px-4 py-3">
        <div class="text-[13px] text-muted">Zugehöriger Vertrag</div>
        {#if b.vertrag}
          <div class="mt-2 flex items-center gap-3">
            <a href="#/vertrag/{b.vertrag.id}" class="flex min-w-0 flex-1 items-center gap-3 rounded-2xl bg-card-hi px-3 py-2.5" onclick={() => (offen = false)}>
              <KategorieAvatar kategorie={b.vertrag.kategorie} groesse={36} />
              <span class="min-w-0 flex-1">
                <span class="block truncate">{b.vertrag.name}</span>
                <span class="block text-[13px] text-muted">{TURNUS[b.vertrag.turnus]}, {euro(Math.abs(Number(b.vertrag.betrag)))}</span>
              </span>
              <ChevronRight size={18} class="shrink-0 text-faint" />
            </a>
            <button class="text-[14px] font-medium text-accent" onclick={() => aendern({ contract_id: null }, 'Zuordnung gelöst')}>Lösen</button>
          </div>
        {:else}
          <select class="feld mt-2 appearance-none" bind:value={vertragWahl} onfocus={vertraegeLaden} onchange={() => vertragWahl !== 'neu' && vertragZuordnen()}>
            <option value="">Keinem Vertrag zugeordnet</option>
            <option value="neu">Neuen Vertrag aus dieser Buchung anlegen</option>
            {#each vertraege ?? [] as c (c.id)}
              <option value={String(c.id)}>{c.name} ({euro(Math.abs(Number(c.betrag)))})</option>
            {/each}
          </select>
          {#if vertragWahl === 'neu'}
            <div class="mt-2 flex gap-2">
              <select class="feld appearance-none" bind:value={neuerTurnus} aria-label="Rhythmus">
                {#each Object.entries(TURNUS) as [wert, label] (wert)}<option value={wert}>{label}</option>{/each}
              </select>
              <button class="knopf-primaer shrink-0" onclick={vertragZuordnen}>Anlegen</button>
            </div>
          {/if}
        {/if}
      </div>
      {/if}

      <div class="px-4 py-3">
        <label class="text-[13px] text-muted" for="b-tag">Tags</label>
        <div class="mt-2 flex flex-wrap items-center gap-1.5">
          {#each b.tags as tag (tag)}
            <span class="pill bg-accent-soft text-accent">
              #{tag}
              <button aria-label="Tag {tag} entfernen" onclick={() => aendern({ tags: b.tags.filter((t: string) => t !== tag) })}><X size={14} /></button>
            </span>
          {/each}
          <form class="min-w-24 flex-1" onsubmit={(e) => { e.preventDefault(); tagDazu(tagEingabe); }}>
            <input
              id="b-tag"
              class="w-full bg-transparent py-1 outline-none placeholder:text-faint"
              placeholder={b.tags.length ? 'Weiterer Tag' : 'Tag hinzufügen, z. B. Urlaub'}
              autocapitalize="off"
              maxlength="30"
              bind:value={tagEingabe}
            />
          </form>
        </div>
        {#if tagVorschlaege.length}
          <div class="mt-2 flex flex-wrap gap-1.5">
            {#each tagVorschlaege as tag (tag)}
              <button class="pill bg-card-hi text-muted" onclick={() => tagDazu(tag)}>#{tag}</button>
            {/each}
          </div>
        {/if}
      </div>

      <div class="px-4 py-3">
        <label class="text-[13px] text-muted" for="b-notiz">Notiz</label>
        <textarea
          id="b-notiz"
          class="mt-1 block w-full resize-none bg-transparent outline-none placeholder:text-faint"
          rows="2"
          placeholder="Notiz hinzufügen"
          bind:value={notiz}
          onblur={() => notiz.trim() !== b.notiz && aendern({ notiz }, 'Notiz gespeichert')}
        ></textarea>
      </div>
    </div>
  {:else}
    <Laden form="detail" zeilen={2} />
  {/if}
</Sheet>

{#if b}
  <LogoSheet bind:offen={logoOffen} art="buchung" id={b.id} name={b.haendler} kategorie={b.kategorie} wahl={b.logo_wahl} ongeaendert={logoGeaendert} />
{/if}

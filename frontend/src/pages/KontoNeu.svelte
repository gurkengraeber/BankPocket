<script lang="ts">
  import { ChevronRight, PenLine, Search, Upload } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Amount from '../components/Amount.svelte';
  import BankAvatar from '../components/BankAvatar.svelte';
  import KontoZuordnen from '../components/KontoZuordnen.svelte';
  import Header from '../components/Header.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { datum } from '../lib/format';
  import { gehe, route } from '../lib/router.svelte';
  import { fehler, kasse, toast } from '../lib/store.svelte';

  const GRUPPEN: [string, string][] = [
    ['Tägliche Konten', 'giro'],
    ['Sparkonten', 'spar'],
    ['Crypto', 'krypto'],
    ['Virtuell', 'virtuell'],
  ];

  // Meistgenutzte Quellen: [Kachel, Name, Ziel auf der Verbinden-Seite]
  const BELIEBT: [string, string, string][] = [
    ['sparkasse', 'Sparkasse', '?q=Sparkasse%20'],
    ['volksbank', 'Volksbank', '?q=Volksbank%20'],
    ['ing', 'ING', '?bank=ing'],
    ['dkb', 'DKB', '?q=12030000'],
    ['comdirect', 'comdirect', '?q=20041155'],
    ['consorsbank', 'Consorsbank', '?bank=consorsbank'],
    ['trade_republic', 'Trade Republic', '?quelle=trade_republic'],
    ['norwegian', 'Bank Norwegian', '?quelle=enablebanking'],
    ['n26', 'N26', '?quelle=enablebanking&bank=n26'],
    ['revolut', 'Revolut', '?quelle=enablebanking&bank=revolut'],
    ['commerzbank', 'Commerzbank', '?quelle=enablebanking&bank=commerzbank'],
    ['santander', 'Santander', '?quelle=enablebanking&bank=santander'],
    ['bunq', 'bunq', '?quelle=enablebanking&bank=bunq'],
    ['wise', 'Wise', '?quelle=enablebanking&bank=wise'],
    ['paypal', 'PayPal', '?quelle=enablebanking&bank=paypal'],
    ['binance', 'Binance', '?quelle=binance'],
  ];

  let manuellOffen = $state(false);
  let splitwiseOffen = $state(false);
  let csvOffen = $state(route.query.get('csv') === '1');
  let name = $state('');
  let gruppe = $state('Tägliche Konten');
  let konten = $state<any[]>([]);
  let csvKonto = $state<number | 'neu'>('neu');
  let csvName = $state('');
  let trenner = $state(';');
  let datei = $state<FileList | null>(null);
  let laeuft = $state(false);
  // Zeilen, die schon da sein könnten: gleiches Datum, gleicher Betrag, aber anderer Text
  let unsicher = $state<any[]>([]);
  let unsicherOffen = $state(false);
  let gewaehlt = $state<Record<string, boolean>>({});
  // Wertpapiere einer Depotübersicht ohne Stückzahl oder Wert
  let unlesbar = $state<string[]>([]);
  let unlesbarOffen = $state(false);
  let importZiel = $state<number | null>(null);
  const auswahl = $derived(unsicher.filter((u) => gewaehlt[u.kennung]).map((u) => u.kennung));

  async function manuellAnlegen(e: SubmitEvent) {
    e.preventDefault();
    try {
      const typ = GRUPPEN.find(([g]) => g === gruppe)![1];
      await api('/accounts', { body: { name, quelle: 'manuell', typ, gruppe } });
      toast('Konto angelegt');
      gehe('/');
    } catch (err) {
      fehler(err);
    }
  }

  // Die Splitwise-API gibt es nur mit Pro-Zugang – darum ein manuelles Konto, bei dem man den Stand einträgt
  async function splitwiseAnlegen() {
    try {
      const d = await api('/accounts');
      const da = d.gruppen.flatMap((g: any) => g.konten).find((k: any) => k.manuell && k.name.toLowerCase() === 'splitwise');
      const id = da?.id ?? (await api('/accounts', { body: { name: 'Splitwise', quelle: 'manuell', typ: 'virtuell', gruppe: 'Virtuell' } })).id;
      gehe(`/konto/${id}?stand=1`);
    } catch (err) {
      fehler(err);
    }
  }

  // PayPal ohne Enable Banking: CSV-Export der Aktivitäten importieren
  function paypalOeffnen() {
    const da = konten.find((k) => k.quelle === 'paypal' && !k.connection_id);
    csvKonto = da?.id ?? 'neu';
    csvName = 'PayPal';
    trenner = ',';
    csvOffen = true;
  }

  function hochladen(id: number, uebernehmen: string[] = [], unvollstaendig = false) {
    const form = new FormData();
    form.append('file', datei![0]);
    if (uebernehmen.length) form.append('uebernehmen', uebernehmen.join(','));
    if (unvollstaendig) form.append('unvollstaendig', 'true');
    return api(`/accounts/${id}/import?delimiter=${encodeURIComponent(trenner)}`, { form });
  }

  async function unsichereUebernehmen() {
    if (importZiel === null) return;
    laeuft = true;
    try {
      if (auswahl.length) {
        const r = await hochladen(importZiel, auswahl);
        toast(`${r.importiert} ${r.importiert === 1 ? 'Buchung' : 'Buchungen'} ergänzt`);
      }
      gehe(`/konto/${importZiel}`);
    } catch (err) {
      fehler(err);
    } finally {
      laeuft = false;
    }
  }

  async function importieren(unvollstaendig = false) {
    if (!datei?.length) return;
    laeuft = true;
    try {
      let id: number;
      if (csvKonto !== 'neu') id = csvKonto;
      else {
        const n = csvName.toLowerCase();
        const quelle = ['paypal', 'norwegian', 'n26', 'revolut', 'commerzbank', 'santander', 'bunq', 'wise'].find((k) => n.includes(k)) ?? 'csv';
        const typ = quelle === 'norwegian' ? 'kreditkarte' : 'giro';
        id = (await api('/accounts', { body: { name: csvName, quelle, typ, gruppe: 'Tägliche Konten' } })).id;
      }
      const r = await hochladen(id, [], unvollstaendig);
      if (r.unlesbar?.length) {
        if (csvKonto === 'neu') await api(`/accounts/${id}`, { method: 'DELETE' }); // noch leer, bei „Trotzdem“ neu
        unlesbar = r.unlesbar;
        csvOffen = false;
        unlesbarOffen = true;
        return;
      }
      toast(r.depot ? `Depot mit ${r.importiert} Positionen importiert` : `${r.importiert} Buchungen importiert${r.duplikate ? `, ${r.duplikate} schon vorhanden` : ''}`);
      if (r.unsicher?.length) {
        importZiel = id;
        unsicher = r.unsicher;
        gewaehlt = {};
        csvOffen = false;
        unsicherOffen = true;
      } else gehe(`/konto/${id}`);
    } catch (err) {
      fehler(err);
    } finally {
      laeuft = false;
    }
  }

  onMount(() => {
    api('/accounts')
      .then((d) => (konten = d.gruppen.flatMap((g: any) => g.konten).filter((k: any) => !k.manuell && (!k.connection_id || ['giro', 'spar', 'kreditkarte'].includes(k.typ)))))
      .catch(fehler);
  });
</script>

<div class="px-4">
  <Header titel="Konto hinzufügen" gross={false} zurueckZu="#/" />

  {#if kasse()?.gemeinsam}
    <KontoZuordnen />
  {:else}
  <h2 class="abschnitt !pt-3">Automatisch abrufen</h2>
  <div class="grid grid-cols-3 gap-2 sm:grid-cols-4">
    {#each BELIEBT as [quelle, name, ziel] (name)}
      <a class="karte flex flex-col items-center gap-2 px-2 py-3.5 text-center active:bg-card-hi" href="#/verbinden{ziel}">
        <BankAvatar {quelle} {name} />
        <span class="text-[13px] font-medium leading-tight">{name}</span>
      </a>
    {/each}
  </div>
  <div class="karte mt-2 overflow-hidden">
    <a class="zeile" href="#/verbinden">
      <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text"><Search size={21} /></span>
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Andere Bank suchen</span>
        <span class="text-[13px] text-muted">Nach Name, Ort, BLZ oder IBAN</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </a>
  </div>

  {/if}

  <h2 class="abschnitt">Selbst eintragen</h2>
  <div class="karte overflow-hidden">
    <button class="zeile" onclick={() => (manuellOffen = true)}>
      <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text"><PenLine size={21} /></span>
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Manuelles Konto</span>
        <span class="text-[13px] text-muted">Bargeld, Kautionen, Schulden, Wallets</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </button>
    <button class="zeile" onclick={() => (splitwiseOffen = true)}>
      <BankAvatar quelle="splitwise" name="Splitwise" />
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Splitwise</span>
        <span class="text-[13px] text-muted">Was du bekommst oder schuldest</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </button>
    <button class="zeile" onclick={paypalOeffnen}>
      <BankAvatar quelle="paypal" name="PayPal" />
      <span class="flex-1">
        <span class="block text-[17px] font-medium">PayPal per CSV</span>
        <span class="text-[13px] text-muted">Ohne Enable Banking: Aktivitäten bei PayPal herunterladen und hier importieren</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </button>
    <button class="zeile" onclick={() => (csvOffen = true)}>
      <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text"><Upload size={21} /></span>
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Kontoauszug importieren</span>
        <span class="text-[13px] text-muted">CSV-Export vom Konto oder eine Depotübersicht</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </button>
  </div>
</div>

<Sheet bind:offen={splitwiseOffen} titel="Splitwise">
  <div class="karte overflow-hidden">
    <button class="zeile" onclick={splitwiseAnlegen}>
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Stand selbst eintragen</span>
        <span class="text-[13px] text-muted">Geht ohne Splitwise Pro</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </button>
    {#if !kasse()?.gemeinsam}
    <a class="zeile" href="#/verbinden?quelle=splitwise">
      <span class="flex-1">
        <span class="block text-[17px] font-medium">Automatisch abrufen</span>
        <span class="text-[13px] text-muted">Braucht Splitwise Pro</span>
      </span>
      <ChevronRight size={20} class="text-faint" />
    </a>
    {/if}
  </div>
</Sheet>

<Sheet bind:offen={manuellOffen} titel="Manuelles Konto">
  <form class="space-y-4" onsubmit={manuellAnlegen}>
    <div><label class="label" for="m-name">Name</label><input id="m-name" class="feld" placeholder="z. B. Bargeld" bind:value={name} /></div>
    <div>
      <label class="label" for="m-gruppe">Gruppe</label>
      <select id="m-gruppe" class="feld appearance-none" bind:value={gruppe}>
        {#each GRUPPEN as [g] (g)}<option value={g}>{g}</option>{/each}
      </select>
    </div>
    <button class="knopf-primaer w-full" disabled={!name}>Anlegen</button>
  </form>
</Sheet>

<Sheet bind:offen={csvOffen} titel="Kontoauszug importieren">
  <form class="space-y-4" onsubmit={(e) => { e.preventDefault(); importieren(); }}>
    <div>
      <label class="label" for="c-konto">In welches Konto?</label>
      <select id="c-konto" class="feld appearance-none" bind:value={csvKonto}>
        <option value="neu">Neues Konto anlegen …</option>
        {#each konten as k (k.id)}<option value={k.id}>{k.name}{k.iban_ende ? ` (…${k.iban_ende})` : ''}</option>{/each}
      </select>
    </div>
    {#if csvKonto === 'neu'}
      <div><label class="label" for="c-name">Name des Kontos</label><input id="c-name" class="feld" placeholder="z. B. Norwegian Kreditkarte" bind:value={csvName} /></div>
    {/if}
    <div>
      <label class="label" for="c-datei">CSV-Datei</label>
      <input id="c-datei" class="feld file:mr-3 file:rounded-lg file:border-0 file:bg-card-hi file:px-3 file:py-1.5 file:text-text" type="file" accept=".csv,text/csv" bind:files={datei} />
    </div>
    <div>
      <label class="label" for="c-trenner">Trennzeichen</label>
      <select id="c-trenner" class="feld appearance-none" bind:value={trenner}>
        <option value=";">Semikolon ( ; ) – deutsche Banken</option>
        <option value=",">Komma ( , )</option>
      </select>
    </div>
    <button class="knopf-primaer w-full" disabled={!datei?.length || (csvKonto === 'neu' && !csvName) || laeuft}>Importieren</button>
  </form>
</Sheet>

<Sheet bind:offen={unlesbarOffen} titel="Depotübersicht unvollständig">
  <p class="-mt-2 text-[14px] leading-relaxed text-muted">
    Bei {unlesbar.length === 1 ? 'diesem Wertpapier' : 'diesen Wertpapieren'} fehlt in der Datei die Stückzahl oder der Wert, oder
    die Währung ist eine andere als beim Rest. Es wurde noch nichts geändert. Importierst du trotzdem, {unlesbar.length === 1 ? 'fehlt es' : 'fehlen sie'} im Bestand.
  </p>
  <div class="karte mt-4 divide-y divide-line overflow-hidden">
    {#each unlesbar as name, i (i)}<div class="break-words px-4 py-3.5 text-[16px]">{name}</div>{/each}
  </div>
  <div class="mt-5 space-y-3">
    <button class="knopf-primaer w-full" onclick={() => (unlesbarOffen = false)}>Nicht importieren</button>
    <button class="knopf-sekundaer w-full" disabled={laeuft} onclick={() => importieren(true)}>Trotzdem importieren</button>
  </div>
</Sheet>

<Sheet bind:offen={unsicherOffen} titel="Schon vorhanden?">
  <p class="-mt-2 text-[14px] leading-relaxed text-muted">
    Im Konto gibt es am selben Tag schon Buchungen über denselben Betrag. Wähle aus, was trotzdem dazukommen soll.
  </p>
  <div class="karte mt-4 divide-y divide-line overflow-hidden">
    {#each unsicher as u (u.kennung)}
      <label class="flex items-start gap-3 px-4 py-3.5">
        <input type="checkbox" class="mt-1 size-5 shrink-0 accent-[var(--color-accent)]" bind:checked={gewaehlt[u.kennung]} />
        <span class="min-w-0 flex-1">
          <span class="block break-words text-[16px] font-medium">{u.gegenpartei || u.verwendungszweck || 'Ohne Namen'}</span>
          {#if u.gegenpartei && u.verwendungszweck}<span class="block break-words text-[13px] text-muted">{u.verwendungszweck}</span>{/if}
          {#each [u.vorhanden, ...u.weitere] as v, i (i)}
            <span class="mt-1 block break-words text-[13px] text-muted">
              {i ? 'Oder' : 'Vorhanden'}: {[v.gegenpartei, v.verwendungszweck].filter(Boolean).join(', ') || 'ohne Namen'}
            </span>
          {/each}
        </span>
        <span class="shrink-0 text-right">
          <Amount wert={u.betrag} waehrung={u.waehrung} klasse="block text-[16px] font-medium" />
          <span class="text-[13px] text-muted">{datum(u.datum)}</span>
        </span>
      </label>
    {/each}
  </div>
  <button class="knopf-primaer mt-5 w-full" disabled={laeuft} onclick={unsichereUebernehmen}>
    {auswahl.length ? `${auswahl.length} übernehmen` : 'Keine übernehmen'}
  </button>
</Sheet>

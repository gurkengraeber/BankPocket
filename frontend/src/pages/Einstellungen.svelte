<script lang="ts">
  import { ChevronRight, LogOut, Plus } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import BankAvatar from '../components/BankAvatar.svelte';
  import CodeSheet from '../components/CodeSheet.svelte';
  import Header from '../components/Header.svelte';
  import Info from '../components/Info.svelte';
  import PasswortAendern from '../components/PasswortAendern.svelte';
  import PersonAvatar from '../components/PersonAvatar.svelte';
  import ProfilSheet from '../components/ProfilSheet.svelte';
  import Schalter from '../components/Schalter.svelte';
  import SperreSheet from '../components/SperreSheet.svelte';
  import Startbildschirm from '../components/Startbildschirm.svelte';
  import { api } from '../lib/api';
  import { zeitpunkt } from '../lib/format';
  import { inApp } from '../lib/app';
  import { pushAktivieren, pushDeaktivieren, pushZustand, type PushZustand } from '../lib/push';
  import { abgemeldet } from '../lib/sitzung';
  import { SPERRZEITEN } from '../lib/sperre';
  import { auth, budgetsUmschalten, fehler, kasse, toast, ui, versteckenUmschalten } from '../lib/store.svelte';
  import { thema, themaSetzen, type Thema } from '../lib/thema.svelte';

  const STATUS: Record<string, [string, string]> = {
    ok: ['Aktiv', 'text-muted'],
    neu: ['Bereit', 'text-muted'],
    laeuft: ['Aktualisiert …', 'text-muted'],
    unvollstaendig: ['Abruf unvollständig', 'text-warn'],
    fehler: ['Fehler', 'text-neg'],
    freigabe_noetig: ['Freigabe nötig', 'text-warn'],
    auswahl_noetig: ['Auswahl nötig', 'text-warn'],
    pin_falsch: ['Zugang prüfen', 'text-neg'],
    gesperrt: ['Gesperrt', 'text-neg'],
  };

  let verbindungen = $state<any[]>([]);
  let einst = $state<any>(null);
  let stand = $state<{ version: string; gestartet: string } | null>(null);
  let push = $state<PushZustand | 'pruefe'>('pruefe');
  let pushArbeitet = $state(false);
  let ki = $state<any>(null);
  let kiSchluessel = $state('');
  let kiEigene = $state(false); // eigener Dienst statt Mistral
  let kiAdresse = $state('');
  let kiModell = $state('');
  let kiArbeitet = $state(false);
  let kiBearbeiten = $state(false);
  let kiOffen = $state<boolean | null>(null);
  const kiSichtbar = $derived(kiOffen ?? !!ki?.letzte_meldung); // eingeklappt, außer die KI meldet einen Fehler
  let eigeneNamen = $state('');
  let namenArbeitet = $state(false);

  async function namenSpeichern(e: SubmitEvent) {
    e.preventDefault();
    namenArbeitet = true;
    try {
      const r = await api('/einstellungen/eigene-namen', { method: 'PUT', body: { namen: eigeneNamen } });
      eigeneNamen = r.eigene_namen;
      toast(r.neu_markiert ? `${r.neu_markiert} Buchungen als Umbuchung markiert`
        : r.zurueckgenommen ? `${r.zurueckgenommen} Buchungen zählen wieder normal` : 'Gespeichert');
    } catch (err) {
      fehler(err);
    } finally {
      namenArbeitet = false;
    }
  }

  async function onlineUmschalten(was: 'logos' | 'kurse') {
    try {
      einst[was] = (await api(`/einstellungen/${was}`, { method: 'PUT', body: { an: !einst[was] } }))[was];
    } catch (err) {
      fehler(err);
    }
  }

  async function lernenUmschalten() {
    try {
      einst.lernen = (await api('/einstellungen/lernen', { method: 'PUT', body: { an: !einst.lernen } })).lernen;
      ki = await api('/ki');
    } catch (err) {
      fehler(err);
    }
  }

  async function kiSpeichern(body: Record<string, unknown>) {
    kiArbeitet = true;
    try {
      ki = await api('/ki', { method: 'PUT', body });
      kiSchluessel = '';
      kiBearbeiten = false;
    } catch (e) {
      fehler(e);
    } finally {
      kiArbeitet = false;
    }
  }

  function kiFormular() {
    kiEigene = !!ki.adresse;
    kiAdresse = ki.adresse ?? '';
    kiModell = ki.modell;
    kiSchluessel = '';
    kiBearbeiten = true;
  }

  // Ein gespeicherter Schlüssel bleibt, solange der Dienst derselbe ist. An einen anderen geht er nie.
  const kiSchluesselBleibt = $derived(!!ki?.schluessel_gesetzt && (kiEigene ? kiAdresse.trim() === ki.adresse : !ki.adresse));

  function kiAbsenden(e: SubmitEvent) {
    e.preventDefault();
    kiSpeichern({
      adresse: kiEigene ? kiAdresse : '', modell: kiModell,
      ...(kiSchluessel ? { schluessel: kiSchluessel } : {}), // leer: der gespeicherte bleibt
      ...(ki.eingerichtet ? {} : { aktiv: true }),
    });
  }

  async function kiEinordnen() {
    kiArbeitet = true;
    try {
      ki = await api('/ki/einordnen', { method: 'POST' });
      toast(ki.neu_eingeordnet ? `${ki.neu_eingeordnet} Händler eingeordnet` : 'Nichts Neues zum Einordnen');
    } catch (e) {
      fehler(e);
    } finally {
      kiArbeitet = false;
    }
  }

  async function kiVergessen() {
    if (!confirm('Alle Einordnungen der KI verwerfen? Deine eigenen Regeln bleiben.')) return;
    await api('/ki/ergebnisse', { method: 'DELETE' }).catch(fehler);
    ki = await api('/ki');
  }

  async function pushUmschalten() {
    pushArbeitet = true;
    try {
      if (push === 'an') await pushDeaktivieren();
      else await pushAktivieren();
      push = await pushZustand();
      toast(push === 'an' ? 'Push-Benachrichtigungen aktiv' : 'Push-Benachrichtigungen aus');
    } catch (e) {
      fehler(e);
      push = await pushZustand();
    } finally {
      pushArbeitet = false;
    }
  }

  async function pushTest() {
    try {
      const r = await api('/push/test', { method: 'POST' });
      toast(r.gesendet ? 'Test gesendet – gleich sollte eine Benachrichtigung kommen' : 'Kein Gerät angemeldet', r.gesendet ? 'ok' : 'fehler');
    } catch (e) {
      fehler(e);
    }
  }

  async function abmelden() {
    await abgemeldet(() => api('/logout', { method: 'POST' })).catch(fehler);
  }

  let passwortOffen = $state(false);
  let profilOffen = $state(false);
  let codeOffen = $state(false);
  let sperreOffen = $state(false);
  let sichert = $state(false);
  async function jetztSichern() {
    sichert = true;
    try {
      einst.sicherung = await api('/sicherung', { method: 'POST' });
      if (einst.sicherung.fehler) fehler(einst.sicherung.fehler);
      else toast('Sicherung geschrieben');
    } catch (e) {
      fehler(e);
    }
    sichert = false;
  }

  onMount(async () => {
    api('/verbindungen').then((v) => (verbindungen = v)).catch(fehler);
    api('/einstellungen').then((e) => ((einst = e), (eigeneNamen = e.eigene_namen ?? ''))).catch(fehler);
    api('/ki').then((k) => (ki = k)).catch(fehler);
    api('/health').then((h) => (stand = h)).catch(() => {});
    push = await pushZustand();
  });
</script>

<div class="px-4">
  <Header titel="Einstellungen" zurueckZu="#/" />

  {#if auth.aktiv && auth.person}
    <div class="karte overflow-hidden">
      <button class="zeile" onclick={() => (profilOffen = true)}>
        <PersonAvatar id={auth.person.id} name={auth.person.name} bild={auth.person.bild} groesse={52} />
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[17px] font-semibold">{auth.person.name || 'Dein Profil'}</span>
          <span class="text-[13px] text-muted">Name und Bild</span>
        </span>
        <ChevronRight size={20} class="text-faint" />
      </button>
    </div>
    <ProfilSheet bind:offen={profilOffen} />
  {/if}

  {#if kasse()?.gemeinsam}
    <p class="mt-5 px-1 text-[14px] leading-relaxed text-muted">
      KI, Umbuchungen, Kategorien und Regeln gelten hier für „{kasse()?.name}“ und alle Mitglieder. Deine Bankverbindungen findest du in deiner eigenen Kasse.
    </p>
  {:else}
  <h2 class="abschnitt {auth.aktiv && auth.person ? '' : '!pt-2'}">Bankverbindungen</h2>
  <div class="karte overflow-hidden">
    {#each verbindungen as v (v.id)}
      {@const [label, farbe] = STATUS[v.status] ?? [v.status, 'text-muted']}
      <a class="zeile" href="#/verbindung/{v.id}">
        <BankAvatar quelle={v.bank} name={v.name} />
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[17px]">{v.name}</span>
          <span class="text-[13px] {farbe}">{v.status === 'ok' ? `Abgerufen: ${zeitpunkt(v.letzter_erfolg)}` : label}</span>
        </span>
        <ChevronRight size={20} class="text-faint" />
      </a>
    {/each}
    <a class="zeile" href="#/konto-neu">
      <span class="grid size-11 place-items-center rounded-[14px] bg-accent-soft text-accent"><Plus size={22} /></span>
      <span class="flex-1 text-[17px] text-accent">Bank verbinden</span>
    </a>
  </div>

  {/if}

  <h2 class="abschnitt">Darstellung</h2>
  <div class="grid grid-cols-3 gap-1 rounded-2xl bg-card p-1">
    {#each [['auto', 'Automatisch'], ['hell', 'Hell'], ['dunkel', 'Dunkel']] as [wert, label] (wert)}
      <button
        class="rounded-xl py-2.5 text-[15px] font-semibold transition-colors {thema.wahl === wert ? 'bg-card-hi text-text' : 'text-muted'}"
        aria-pressed={thema.wahl === wert}
        onclick={() => themaSetzen(wert as Thema)}>{label}</button
      >
    {/each}
  </div>

  <div class="karte mt-3 overflow-hidden">
    <button class="zeile" onclick={versteckenUmschalten} aria-pressed={ui.versteckt}>
      <span class="flex-1 text-[17px]">Beträge ausblenden</span>
      <Schalter an={ui.versteckt} />
    </button>
    <button class="zeile" onclick={budgetsUmschalten} aria-pressed={!ui.budgetsAus}>
      <span class="flex-1 text-[17px]">Budgets in der Übersicht zeigen</span>
      <Schalter an={!ui.budgetsAus} />
    </button>
  </div>
  <Startbildschirm klasse="mt-3 w-full justify-center" />

  {#if einst && einst.logos !== null}
    <h2 class="abschnitt">Datenschutz</h2>
    <div class="karte overflow-hidden">
      <div class="zeile">
        <label class="flex-1 text-[17px]" for="e-logos">Logos online holen</label>
        <Info label="Was bei Logos rausgeht" text="Der Server fragt einmal je Anbieter bei Google nach dem Logo, ersatzweise bei DuckDuckGo. Daran lässt sich ablesen, welche Anbieter bei dir vorkommen. Ausgeschaltet bleiben schon geholte Logos sichtbar, sonst erscheint das Symbol der Kategorie. Eigene Logos lädst du hoch, indem du in einer Buchung oder einem Vertrag auf das Symbol tippst." />
        <button id="e-logos" class="flex" onclick={() => onlineUmschalten('logos')} aria-pressed={einst.logos}><Schalter an={einst.logos} /></button>
      </div>
      <div class="zeile">
        <label class="flex-1 text-[17px]" for="e-kurse">Kursverläufe bei Trade Republic holen</label>
        <Info label="Was bei Kursverläufen rausgeht" text="Manche Banken liefern für dein Depot nur den heutigen Kurs. Ist Trade Republic verbunden, fragt der Server dort nach dem Verlauf. Trade Republic sieht dabei, welche Wertpapiere du woanders hast, aber nicht wie viele. Ausgeschaltet beginnt der Verlauf dieser Depots mit dem ersten Abruf." />
        <button id="e-kurse" class="flex" onclick={() => onlineUmschalten('kurse')} aria-pressed={einst.kurse}><Schalter an={einst.kurse} /></button>
      </div>
    </div>
  {/if}

  <h2 class="abschnitt">Benachrichtigungen</h2>
  <div class="karte p-4">
    <div class="text-[15px] font-semibold">Push aufs Handy</div>
    <p class="mt-1 text-[13px] text-muted">Bei Freigaben, neuen Verträgen, Preiserhöhungen und überfälligen Zahlungen.</p>
    {#if push === 'nicht_moeglich'}
      <p class="mt-4 rounded-xl bg-card-hi p-3 text-[13px] leading-relaxed text-muted">
        Push braucht HTTPS. Wie du es einrichtest, steht in der README unter Tailscale.
      </p>
    {:else if push === 'blockiert'}
      <p class="mt-4 rounded-xl bg-warn-soft p-3 text-[13px] text-warn">Benachrichtigungen sind blockiert. Erlaube sie in den {inApp ? 'Android-Einstellungen der App' : 'Website-Einstellungen deines Browsers'}.</p>
    {:else if push !== 'pruefe'}
      <div class="mt-4 flex gap-2">
        <button class="{push === 'an' ? 'knopf-sekundaer' : 'knopf-akzent'} flex-1 !py-3" disabled={pushArbeitet} onclick={pushUmschalten}>
          {push === 'an' ? 'Deaktivieren' : 'Aktivieren'}
        </button>
        {#if push === 'an'}<button class="knopf-sekundaer flex-1 !py-3" onclick={pushTest}>Test senden</button>{/if}
      </div>
    {/if}
  </div>

  <h2 class="abschnitt">Automatische Abrufe</h2>
  <div class="karte p-4 text-[15px]">
    {#if einst}
      {#if einst.automatisch}
        <div>Täglich um {einst.abrufzeiten.join(', ')} Uhr</div>
      {:else}
        <div class="text-warn">Automatische Abrufe sind ausgeschaltet.</div>
      {/if}
    {/if}
    {#if einst && !einst.produkt_id_gesetzt}
      <p class="mt-3 text-[13px] leading-relaxed text-warn">
        Ohne FinTS-Produkt-ID lassen sich keine Banken abrufen. Trag sie in der .env als BANKPOCKET_FINTS_PRODUCT_ID ein.
      </p>
    {/if}
  </div>

  {#if einst?.sicherung}
  {@const b = einst.sicherung}
  <h2 class="abschnitt">Sicherung</h2>
  <div class="karte p-4 text-[15px]">
      <div class="font-semibold">{b.zuletzt ? `Zuletzt gesichert: ${zeitpunkt(b.zuletzt)}` : 'Noch keine Sicherung'}</div>
      {#if b.zuletzt}
        <p class="mt-1 text-[13px] text-muted">{b.verschluesselt ? 'Verschlüsselt' : 'Unverschlüsselt'}{b.hochgeladen ? ` und nach ${b.ziel} hochgeladen` : ', nur auf dem Server'}</p>
      {/if}
      {#if b.fehler}
        <p class="mt-1 text-[13px] text-warn">Letzter Versuch fehlgeschlagen: {b.fehler}</p>
      {:else if b.ohne_db_schluessel}
        <p class="mt-1 text-[13px] leading-relaxed text-warn">
          Der Schlüssel deiner Datenbank ist nicht in der Sicherung. Trag BANKPOCKET_BACKUP_PASSWORT in der .env ein oder bewahre die Schlüsseldatei selbst getrennt auf.
        </p>
      {:else if !b.passwort_gesetzt || !b.ziel}
        <p class="mt-1 text-[13px] leading-relaxed text-muted">
          Für eine verschlüsselte Kopie in der Cloud trag in der .env BANKPOCKET_BACKUP_PASSWORT und BANKPOCKET_BACKUP_ZIEL ein.
        </p>
      {/if}
    <button class="knopf-sekundaer mt-4 w-full !py-3" disabled={sichert} onclick={jetztSichern}>{sichert ? 'Sichere …' : 'Jetzt sichern'}</button>
  </div>
  {/if}

  {#if einst}
    <h2 class="abschnitt">Kategorien</h2>
    <div class="karte overflow-hidden">
      <div class="zeile">
        <label class="flex-1 text-[17px]" for="e-lernen">Aus Korrekturen lernen</label>
        <Info label="Wie das Lernen funktioniert" text="Hast du einen Händler schon eingeordnet, erkennt BankPocket ihn auch in anderer Schreibweise. Für neue Händler macht es unter „Unklare Buchungen“ Vorschläge. Alles bleibt auf deinem Server, eine KI ist nicht nötig." />
        <button id="e-lernen" class="flex" onclick={lernenUmschalten} aria-pressed={einst.lernen}><Schalter an={einst.lernen} /></button>
      </div>
    </div>
  {/if}

  <h2 class="abschnitt">Kategorien mit KI (optional)</h2>
  <div class="karte overflow-hidden">
    <button class="zeile" onclick={() => (kiOffen = !kiSichtbar)} aria-expanded={kiSichtbar}>
      <span class="min-w-0 flex-1">
        <span class="block text-[17px]">{ki?.eingerichtet ? 'KI-Dienst' : 'KI-Dienst einrichten'}</span>
        <span class="block text-[13px] text-muted">{ki?.eingerichtet ? (ki.aktiv ? 'Ordnet nach jedem Abruf ein' : 'Eingerichtet, automatisch aus') : 'BankPocket ordnet auch ohne ein'}</span>
      </span>
      <ChevronRight size={20} class="text-faint transition-transform {kiSichtbar ? 'rotate-90' : ''}" />
    </button>
    {#if kiSichtbar}
    <div class="p-4 pt-2">
    <div class="flex items-center justify-between gap-2 text-[15px] font-semibold">
      KI ordnet unbekannte Händler ein
      <Info label="Was an die KI geht" text="Gesendet werden nur Händlername und gekürzter Verwendungszweck, ohne IBAN, Beträge, Nummern und deinen Namen aus „Umbuchungen“. Schreibt ein Händler andere Namen in den Verwendungszweck, können sie mitgehen. Überweisungen an Privatpersonen bleiben auf deinem Server, bei Firmen geht nur der Name raus. Ausnahme: „Von der KI erkennen lassen“ schickt genau diese eine Buchung, auch mit privatem Namen. Jeder Händler wird einmal gefragt." />
    </div>
    {#if ki}
      {#if ki.eingerichtet && !kiBearbeiten}
        <button class="zeile -mx-4 mt-2 w-[calc(100%+2rem)] !px-4" disabled={kiArbeitet} onclick={() => kiSpeichern({ aktiv: !ki.aktiv })}>
          <span class="flex-1 text-[15px]">Nach jedem Abruf automatisch</span>
          <Schalter an={ki.aktiv} />
        </button>
        {#if ki.letzte_meldung}
          <p class="mt-2 rounded-xl bg-warn-soft p-3 text-[13px] text-warn">{ki.letzte_meldung}</p>
        {/if}
        <div class="mt-3 flex items-center gap-3">
          <div class="flex min-w-0 flex-1 flex-wrap gap-x-3 break-all text-[13px] text-muted"><span>{ki.adresse ?? 'Mistral'}</span><span>{ki.modell}</span></div>
          <button class="shrink-0 py-1 text-[14px] font-medium text-accent" disabled={kiArbeitet} onclick={kiFormular}>Ändern</button>
        </div>
        <div class="mt-1 text-[13px] text-muted">{ki.offen ? `${ki.offen} Händler offen` : 'Alle Händler eingeordnet'}</div>
        <div class="mt-3 flex gap-2">
          <button class="knopf-akzent flex-1 !py-3" disabled={kiArbeitet || !ki.offen} onclick={kiEinordnen}>
            {kiArbeitet ? 'Ordnet ein …' : 'Jetzt einordnen'}
          </button>
          <button class="knopf-sekundaer !py-3" disabled={kiArbeitet} onclick={() => kiSpeichern({ adresse: '', modell: '', schluessel: '', aktiv: false })}>KI entfernen</button>
        </div>
        {#if ki.eingeordnet}
          <button class="mt-3 text-[13px] font-medium text-accent" onclick={kiVergessen}>KI-Einordnungen zurücksetzen</button>
        {/if}
      {:else}
        <form class="mt-4 space-y-3" onsubmit={kiAbsenden}>
          <div>
            <label class="label" for="ki-dienst">Dienst</label>
            <select id="ki-dienst" class="feld" value={kiEigene ? 'eigene' : 'mistral'} onchange={(e) => { kiEigene = e.currentTarget.value === 'eigene'; kiSchluessel = ''; kiModell = kiEigene === !!ki.adresse && ki.eingerichtet ? ki.modell : ''; }}>
              <option value="mistral">Mistral</option>
              <option value="eigene">Eigener Dienst (OpenAI-kompatibel)</option>
            </select>
          </div>
          {#if kiEigene}
            <div>
              <label class="label" for="ki-adresse">Adresse</label>
              <input id="ki-adresse" class="feld" type="url" placeholder="http://192.168.1.10:11434/v1" autocomplete="off" spellcheck="false" bind:value={kiAdresse} />
            </div>
          {/if}
          {#if kiEigene || ki.eingerichtet}
            <div>
              <label class="label" for="ki-modell">Modell</label>
              <input id="ki-modell" class="feld" placeholder={kiEigene ? 'Name, wie ihn der Dienst nennt' : 'Leer für das Standardmodell'} autocomplete="off" autocapitalize="off" spellcheck="false" bind:value={kiModell} />
            </div>
          {/if}
          <div>
            <label class="label" for="ki-key">{kiEigene ? 'API-Schlüssel (falls nötig)' : 'API-Schlüssel von console.mistral.ai'}</label>
            <input id="ki-key" class="feld" type="password" autocomplete="off" spellcheck="false" placeholder={kiSchluesselBleibt ? 'Gespeichert, leer lassen zum Behalten' : ''} bind:value={kiSchluessel} />
          </div>
          <div class="flex gap-2">
            <button class="knopf-akzent flex-1 !py-3" disabled={(kiEigene ? !kiAdresse.trim() || !kiModell.trim() : !kiSchluessel && !kiSchluesselBleibt) || kiArbeitet}>Speichern</button>
            {#if ki.eingerichtet}<button type="button" class="knopf-sekundaer !py-3" onclick={() => (kiBearbeiten = false)}>Abbrechen</button>{/if}
          </div>
          <p class="text-[13px] leading-relaxed text-muted">
            Der Schlüssel wird verschlüsselt auf deinem Server gespeichert.
            {kiEigene ? 'Händlernamen und Verwendungszwecke gehen an diese Adresse. Nutze http:// nur im eigenen Netz.' : 'Kostet meist unter 10 Cent im Monat.'}
          </p>
        </form>
      {/if}
    {/if}
    </div>
    {/if}
  </div>

  <h2 class="abschnitt">Umbuchungen</h2>
  <form class="karte space-y-3 p-4" onsubmit={namenSpeichern}>
    <div>
      <div class="mb-1.5 flex items-center justify-between gap-2">
        <label class="text-sm font-medium text-muted" for="e-namen">Dein Name, wie er bei Überweisungen steht</label>
        <Info text="Buchungen mit diesem Namen zählen als Umbuchung zwischen deinen Konten, nicht als Einnahme oder Ausgabe. Löschst du den Namen, zählen sie wieder normal. Was du an einer Buchung selbst festgelegt hast, bleibt." />
      </div>
      <input id="e-namen" class="feld" placeholder="Max Mustermann, M. Mustermann" autocomplete="off" bind:value={eigeneNamen} />
    </div>
    <button class="knopf-akzent w-full !py-3" disabled={namenArbeitet}>Namen speichern</button>
  </form>

  <h2 class="abschnitt">Konten und Buchungen</h2>
  <div class="karte overflow-hidden">
    {#if auth.name_noetig || auth.kassen.length > 1}
      <a class="zeile" href="#/kassen">
        <span class="flex-1 text-[17px]">Gemeinsame Kassen</span>
        <ChevronRight size={20} class="text-faint" />
      </a>
    {/if}
    <a class="zeile" href="#/konten-sortieren">
      <span class="flex-1 text-[17px]">Konten sortieren</span>
      <ChevronRight size={20} class="text-faint" />
    </a>
    <a class="zeile" href="#/kategorien">
      <span class="flex-1 text-[17px]">Kategorien und Regeln</span>
      <ChevronRight size={20} class="text-faint" />
    </a>
    <a class="zeile" href="#/unklar">
      <span class="flex-1 text-[17px]">Unklare Buchungen zuordnen</span>
      <ChevronRight size={20} class="text-faint" />
    </a>
    <a class="zeile" href="#/konto-neu?csv=1">
      <span class="flex-1 text-[17px]">Kontoauszug importieren (CSV)</span>
      <ChevronRight size={20} class="text-faint" />
    </a>
  </div>

  {#if auth.aktiv}
    <h2 class="abschnitt">Anmeldung</h2>
    <div class="karte overflow-hidden">
      {#if auth.person?.betreiber}
        <a class="zeile" href="#/personen">
          <span class="flex-1 text-[17px]">Personen</span>
          <ChevronRight size={20} class="text-faint" />
        </a>
      {/if}
      <button class="zeile" onclick={() => (sperreOffen = true)}>
        <span class="flex-1 text-[17px]">Automatisch sperren</span>
        <span class="text-[15px] text-muted">{SPERRZEITEN.find(([m]) => m === auth.sperre.minuten)?.[1]}</span>
        <ChevronRight size={20} class="text-faint" />
      </button>
      <button class="zeile" onclick={() => (passwortOffen = true)}>
        <span class="flex-1 text-[17px]">Passwort ändern</span>
        <ChevronRight size={20} class="text-faint" />
      </button>
      <button class="zeile" onclick={() => (codeOffen = true)}>
        <span class="min-w-0 flex-1">
          <span class="block text-[17px]">Wiederherstellungscode</span>
          {#if !auth.person?.wiederherstellung}<span class="text-[13px] text-warn">Noch keiner, hilft bei vergessenem Passwort</span>{/if}
        </span>
        <ChevronRight size={20} class="text-faint" />
      </button>
    </div>
    <PasswortAendern bind:offen={passwortOffen} />
    <SperreSheet bind:offen={sperreOffen} />
    <CodeSheet bind:offen={codeOffen} />
    <button class="knopf-sekundaer mt-8 w-full" onclick={abmelden}><LogOut size={18} /> Abmelden</button>
  {/if}
  {#if stand?.version && stand.version !== 'entwicklung'}
    <p class="mt-8 text-center text-[13px] text-muted">Version {stand.version}{#if stand.gestartet !== stand.version} (Neustart steht aus){/if}</p>
  {/if}
</div>

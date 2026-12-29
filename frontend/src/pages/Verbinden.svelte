<script lang="ts">
  import { ChevronRight, ExternalLink, Eye, EyeOff, FileKey, Search, ShieldCheck } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import BankAvatar from '../components/BankAvatar.svelte';
  import Header from '../components/Header.svelte';
  import RueckkehrHinweis from '../components/RueckkehrHinweis.svelte';
  import { api } from '../lib/api';
  import { EB_ANWENDUNGEN, rueckkehrAdresse, rueckkehrEingetragen } from '../lib/enablebanking';
  import { gehe, route } from '../lib/router.svelte';
  import { fehler } from '../lib/store.svelte';

  type Quelle = {
    name: string;
    login: string | null;
    loginPlatzhalter?: string;
    loginModus?: 'tel' | 'text';
    pin: string;
    pinModus?: 'numeric' | 'text';
    pinMehrzeilig?: boolean;
    redirect?: boolean;
    anleitung: string[];
    hinweis: string;
  };

  // Banken über Enable Banking (Kürzel wie im Backend)
  const EB_BANKEN: Record<string, string> = { norwegian: 'Bank Norwegian', consorsbank: 'Consorsbank', n26: 'N26', revolut: 'Revolut',
    commerzbank: 'Commerzbank', santander: 'Santander', bunq: 'bunq', wise: 'Wise', paypal: 'PayPal' };
  const ebBank = EB_BANKEN[route.query.get('bank') ?? ''] ? route.query.get('bank')! : 'norwegian';
  const EB_NAME = EB_BANKEN[ebBank];
  // Anleitung, wenn Enable Banking schon für eine andere Bank eingerichtet ist (Zugangsdaten werden mitgenutzt)
  const EB_WEITERE = [
    'Öffne Enable Banking und melde dich an.',
    `Tippe bei deiner Anwendung auf „Link accounts“ und verknüpfe dein Konto bei ${EB_NAME} (Deutschland). Ohne diesen Schritt findet BankPocket kein Konto.`,
    `Komm hierher zurück und tippe auf „Verbinden“. ${EB_NAME} fragt dich dann noch einmal, diesmal für BankPocket.`,
  ];

  const QUELLEN: Record<string, Quelle> = {
    trade_republic: {
      name: 'Trade Republic',
      login: 'Handynummer mit Ländervorwahl (+49 …)',
      loginPlatzhalter: '+49 170 1234567',
      loginModus: 'tel',
      pin: 'PIN (4 Ziffern)',
      pinModus: 'numeric',
      anleitung: [],
      hinweis:
        'Trade Republic verlangt die Handynummer mit Ländervorwahl, z. B. +49 170 1234567. Gleich bestätigst du die Anmeldung in der Trade-Republic-App oder gibst den Code aus deiner Authenticator-App ein. Trade Republic hat keine offizielle Schnittstelle – BankPocket nutzt dieselbe wie die Web-App (über pytr). Das kann gelegentlich brechen, wenn Trade Republic etwas ändert.',
    },
    binance: {
      name: 'Binance',
      login: 'API-Key',
      pin: 'Secret Key',
      anleitung: [
        'In der Binance-App oder auf binance.com: Profil → API-Verwaltung → API erstellen („System generated“).',
        'Nur „Lesen“ (Enable Reading) aktiv lassen – Handel und Auszahlungen ausschalten.',
        'Optional: Zugriff auf die IP deines Heimanschlusses beschränken.',
        'API-Key und Secret Key hier einfügen.',
      ],
      hinweis: 'Mit einem reinen Lese-Schlüssel kann BankPocket nichts handeln oder auszahlen – nur Guthaben ansehen.',
    },
    enablebanking: {
      name: EB_NAME,
      login: 'Application-ID',
      pin: 'Privater Schlüssel (.pem)',
      pinMehrzeilig: true,
      redirect: true,
      anleitung: [
        'Öffne Enable Banking, melde dich kostenlos an und lege unter „API applications“ eine neue Anwendung für „Production“ an.',
        'Trage dort als Redirect-URL die Adresse ein, die weiter unten steht. Beim Anlegen lädt dein Browser eine Datei mit der Endung .pem herunter. Das ist dein Schlüssel.',
        `Tippe bei der Anwendung auf „Activate by linking accounts“ und verknüpfe dein Konto bei ${EB_NAME} (Deutschland). Ohne diesen Schritt findet BankPocket kein Konto.`,
        `Trage hier die Application-ID ein, wähle die .pem-Datei aus und tippe auf „Verbinden“. ${EB_NAME} fragt dich dann noch einmal, diesmal für BankPocket.`,
      ],
      hinweis:
        `Enable Banking ist ein zugelassener Kontoinformationsdienst. Die Freigabe wiederholst du je nach Bank alle 90 bis 180 Tage. BankPocket kann nur lesen.`,
    },
    splitwise: {
      name: 'Splitwise',
      login: null,
      pin: 'API-Schlüssel',
      anleitung: [
        'Am Computer secure.splitwise.com/apps öffnen und anmelden.',
        '„Register your application“ – Name und Adresse sind egal, z. B. „BankPocket“ und http://localhost.',
        'Den „API key“ kopieren und hier einfügen.',
      ],
      hinweis: 'Der API-Zugang funktioniert nur mit Splitwise Pro. Ohne Pro: zurück und „Splitwise“ wählen – dort trägst du den Stand selbst ein. BankPocket liest nur, wer wem was schuldet, und deine geteilten Ausgaben.',
    },
  };
  const LOGIN_LABEL: Record<string, string> = {
    ing: 'Zugangsnummer',
    consorsbank: 'Kontonummer mit 001 am Ende',
    sparkasse: 'Anmeldename oder Legitimations-ID',
    volksbank: 'VR-NetKey oder Alias',
    dkb: 'Anmeldename',
    comdirect: 'Zugangsnummer',
  };
  // Name der App, in der die Bank den Zugriff freigeben lässt
  const FREIGABE_APP: Record<string, string> = {
    ing: 'ING-App',
    consorsbank: 'SecurePlus-App',
    sparkasse: 'S-pushTAN-App',
    volksbank: 'SecureGo-plus-App',
    dkb: 'DKB-App',
    comdirect: 'comdirect-App',
  };
  const SCHNELLWAHL = [
    { label: 'Sparkasse', q: 'Sparkasse ' },
    { label: 'Volksbank & Raiffeisenbank', q: 'Volksbank ' },
    { label: 'DKB', q: '12030000' },
    { label: 'comdirect', q: '20041155' },
    { label: 'Postbank', q: 'Postbank ' },
  ];

  const vorwahl = route.query.get('quelle');
  let banken = $state<any[]>([]);
  let bank = $state<any>(vorwahl && QUELLEN[vorwahl] ? { id: vorwahl, name: QUELLEN[vorwahl].name, art: vorwahl } : null);
  let login = $state('');
  let pin = $state('');
  let blz = $state('');
  let url = $state('');
  let zeigen = $state(false);
  let ebVorhanden = $state(false);
  let ebRueckkehrFehlt = $state(false);
  // Enable Banking nimmt nur https – ohne HTTPS führt der Rückweg über die Weiterleitungsseite
  const redirectUrl = rueckkehrAdresse();
  let sendet = $state(false);
  let suche = $state('');
  let treffer = $state<any[]>([]);
  let sucheFeld = $state<HTMLInputElement>();
  let timer: ReturnType<typeof setTimeout>;

  function suchen(q: string) {
    suche = q;
    clearTimeout(timer);
    if (q.trim().length < 2) {
      treffer = [];
      return;
    }
    timer = setTimeout(async () => {
      try {
        const r = await api(`/banken/suche?q=${encodeURIComponent(q)}`);
        if (q === suche) treffer = r;
      } catch (err) {
        fehler(err);
      }
    }, 200);
  }

  function schnellwahl(q: string) {
    suchen(q);
    sucheFeld?.focus();
  }

  function waehlen(t: any) {
    bank = { id: 'andere', familie: t.familie, name: t.name, blz: t.blz, ort: t.ort };
  }

  const quelle = $derived(bank?.art ? QUELLEN[bank.art] : null);
  const familie = $derived(bank?.familie ?? bank?.id);
  // Enable Banking schon eingerichtet? Dann braucht es weder Application-ID noch Schlüssel
  const mitnutzen = $derived(bank?.art === 'enablebanking' && ebVorhanden);
  const bereit = $derived(mitnutzen || (!!pin && (quelle ? !quelle.login || !!login : !!login)));

  // Schlüsseldatei von Enable Banking einlesen, damit niemand sie öffnen und den Inhalt kopieren muss
  async function schluesselLesen(e: Event & { currentTarget: HTMLInputElement }) {
    const feld = e.currentTarget;
    const datei = feld.files?.[0];
    if (!datei) return;
    const text = datei.size < 20_000 ? await datei.text() : '';
    if (text.includes('PRIVATE KEY')) pin = text;
    else fehler(new Error('Das ist nicht die Schlüsseldatei. Sie endet auf .pem und liegt meist unter „Downloads“.'));
    feld.value = ''; // dieselbe Datei lässt sich danach noch einmal wählen
  }

  async function verbinden(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    try {
      const body = bank.art
        ? { art: bank.art, bank: bank.art === 'enablebanking' ? ebBank : undefined, login: mitnutzen ? '' : login, pin: mitnutzen ? '' : pin }
        : bank.blz
          ? { art: 'fints', bank: 'andere', login, pin, blz: bank.blz, name: bank.name }
          : { art: 'fints', bank: bank.id, login, pin, blz: blz || undefined, url: url || undefined };
      const r = await api('/verbindungen', { body });
      pin = '';
      gehe(`/verbindung/${r.id}?neu=1`);
    } catch (err) {
      fehler(err);
    } finally {
      sendet = false;
    }
  }

  onMount(() => {
    // Einstieg über die Kacheln auf „Konto hinzufügen“: Bank direkt wählen oder die Suche vorbelegen
    const q = route.query.get('q');
    if (q) schnellwahl(q);
    api('/banken')
      .then((b) => {
        banken = b;
        bank ??= b.find((x: any) => x.id === route.query.get('bank')) ?? null;
      })
      .catch(fehler);
    if (vorwahl === 'enablebanking')
      api('/verbindungen')
        .then((v) => {
          const eb = v.filter((x: any) => x.art === 'enablebanking');
          ebVorhanden = eb.length > 0;
          ebRueckkehrFehlt = ebVorhanden && !eb.some(rueckkehrEingetragen);
        })
        .catch(fehler);
  });
</script>

<div class="px-4">
  <Header titel={quelle ? `${quelle.name} verbinden` : 'Bank verbinden'} gross={false} zurueckZu="#/konto-neu" />

  {#if !bank}
    <div class="relative mb-3 mt-3">
      <Search size={20} class="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-faint" />
      <input
        bind:this={sucheFeld}
        class="feld pl-12"
        placeholder="Name, Ort, BLZ oder IBAN"
        autocapitalize="off"
        spellcheck="false"
        autocomplete="off"
        value={suche}
        oninput={(e) => suchen(e.currentTarget.value)}
      />
    </div>

    {#if suche.trim().length >= 2}
      {#if treffer.length}
        <div class="karte overflow-hidden">
          {#each treffer as t (t.blz)}
            <button class="zeile" onclick={() => waehlen(t)}>
              <BankAvatar quelle={t.familie} name={t.name} />
              <span class="min-w-0 flex-1">
                <span class="block truncate text-[17px]">{t.name}</span>
                <span class="text-[13px] text-muted">{t.ort ? `${t.ort}, ` : ''}BLZ {t.blz}</span>
              </span>
              <ChevronRight size={20} class="text-faint" />
            </button>
          {/each}
        </div>
      {:else}
        <p class="px-1 py-3 text-[14px] text-muted">Keine Bank gefunden. Die BLZ steht in deiner IBAN an Stelle 5–12.</p>
      {/if}
    {:else}
      <div class="mb-5 flex flex-wrap gap-2">
        {#each SCHNELLWAHL as w (w.label)}
          <button class="rounded-full bg-card px-3.5 py-2 text-[14px] font-medium" onclick={() => schnellwahl(w.q)}>{w.label}</button>
        {/each}
      </div>
      <div class="karte overflow-hidden">
        {#each banken as b (b.id)}
          <button class="zeile" onclick={() => (bank = b)}>
            <BankAvatar quelle={b.id} name={b.name} />
            <span class="flex-1"><span class="block text-[17px]">{b.name}</span><span class="text-[13px] text-muted">BLZ {b.blz}</span></span>
            <ChevronRight size={20} class="text-faint" />
          </button>
        {/each}
      </div>
    {/if}
    <button class="mt-4 px-1 text-left text-[14px] font-medium text-accent" onclick={() => (bank = { id: 'andere', name: 'Andere Bank' })}>
      Bank nicht dabei? Mit BLZ und FinTS-Adresse verbinden
    </button>
  {:else}
    <div class="mb-6 mt-3 flex items-center gap-4">
      <BankAvatar quelle={bank.art === 'enablebanking' ? ebBank : (bank.art ?? familie)} name={bank.name} groesse={56} />
      <div class="min-w-0">
        <div class="text-[24px] font-bold leading-tight tracking-tight">{bank.name}</div>
        {#if bank.art}
          <a href="#/konto-neu" class="text-[14px] font-medium text-accent">Andere Quelle wählen</a>
        {:else}
          <button class="text-[14px] font-medium text-accent" onclick={() => (bank = null)}>Andere Bank wählen</button>
        {/if}
      </div>
    </div>

    {#if quelle?.anleitung.length}
      <ol class="karte mb-3 space-y-2.5 p-4 text-[14px] leading-relaxed text-muted">
        {#each mitnutzen ? EB_WEITERE : quelle.anleitung as schritt, i (i)}
          <li class="flex gap-3"><span class="grid size-6 shrink-0 place-items-center rounded-full bg-accent-soft text-[12px] font-bold text-accent">{i + 1}</span><span>{schritt}</span></li>
        {/each}
      </ol>
      {#if quelle.redirect}
        <a class="knopf-sekundaer mb-5 w-full" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer">
          <ExternalLink size={18} />Enable Banking öffnen
        </a>
      {/if}
    {/if}

    {#if mitnutzen && ebRueckkehrFehlt}
      <div class="karte mb-5 p-4">
        <h2 class="mb-2 text-[17px] font-semibold">Freigabe ohne Kopieren</h2>
        <RueckkehrHinweis />
      </div>
    {/if}

    <form class="space-y-4" onsubmit={verbinden} autocomplete="off">
      {#if bank.id === 'andere' && !bank.blz}
        <div><label class="label" for="v-blz">Bankleitzahl</label><input id="v-blz" class="feld" inputmode="numeric" bind:value={blz} /></div>
        <div>
          <label class="label" for="v-url">FinTS-Adresse</label>
          <input id="v-url" class="feld" placeholder="https://…" autocapitalize="off" spellcheck="false" bind:value={url} />
        </div>
      {/if}
      {#if !mitnutzen && (!quelle || quelle.login)}
        <div>
          <label class="label" for="v-login">{quelle?.login ?? LOGIN_LABEL[familie] ?? 'Anmeldename / Kundennummer'}</label>
          <input
            id="v-login"
            class="feld"
            type={quelle?.loginModus === 'tel' ? 'tel' : 'text'}
            placeholder={quelle?.loginPlatzhalter ?? ''}
            autocapitalize="off"
            spellcheck="false"
            autocomplete="off"
            bind:value={login}
          />
        </div>
      {/if}
      {#if quelle?.redirect && !mitnutzen}
        <div>
          <span class="label">Redirect-URL (bei Enable Banking eintragen)</span>
          <div class="feld select-all break-all text-[14px]">{redirectUrl}</div>
        </div>
      {/if}
      {#if !mitnutzen}
      <div>
        <label class="label" for="v-pin">{quelle?.pin ?? 'PIN'}</label>
        {#if quelle?.pinMehrzeilig}
          <label class="knopf-sekundaer mb-2 w-full cursor-pointer focus-within:outline-2 focus-within:outline-accent">
            <FileKey size={18} />{pin.includes('PRIVATE KEY') ? 'Schlüssel eingelesen' : '.pem-Datei auswählen'}
            <input class="sr-only" type="file" onchange={schluesselLesen} />
          </label>
          <textarea id="v-pin" class="feld min-h-24 font-mono text-[12px]" autocomplete="off" spellcheck="false" placeholder="oder den Inhalt der Datei hier einfügen" bind:value={pin}></textarea>
        {:else}
        <div class="relative">
          <input
            id="v-pin"
            class="feld pr-12"
            type={zeigen ? 'text' : 'password'}
            inputmode={quelle?.pinModus === 'numeric' ? 'numeric' : undefined}
            autocomplete="off"
            spellcheck="false"
            bind:value={pin}
          />
          <button type="button" class="absolute right-2 top-1/2 grid size-10 -translate-y-1/2 place-items-center text-muted" onclick={() => (zeigen = !zeigen)} aria-label="Eingabe zeigen">
            {#if zeigen}<EyeOff size={20} />{:else}<Eye size={20} />{/if}
          </button>
        </div>
        {/if}
      </div>
      {/if}
      <div class="flex gap-3 rounded-2xl bg-card p-4 text-[13px] leading-relaxed text-muted">
        <ShieldCheck size={22} class="shrink-0 text-accent" />
        <p>
          {#if quelle}{quelle.hinweis} Deine Zugangsdaten werden verschlüsselt auf deinem Server gespeichert.
          {:else}Deine Zugangsdaten werden verschlüsselt auf deinem Server gespeichert und nur an {bank.name} gesendet.
            Gleich bestätigst du den Zugriff einmal in deiner {FREIGABE_APP[familie] ?? 'Banking-App'} – danach etwa alle 90 Tage erneut.{/if}
        </p>
      </div>
      <button class="knopf-primaer w-full" disabled={!bereit || sendet}>Verbinden</button>
    </form>
  {/if}
</div>

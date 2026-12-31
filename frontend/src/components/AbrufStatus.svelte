<script lang="ts">
  import { CircleAlert, CircleCheck, ExternalLink, LoaderCircle, Smartphone } from '@lucide/svelte';
  import { api } from '../lib/api';
  import { EB_ANWENDUNGEN } from '../lib/enablebanking';
  import { fehler } from '../lib/store.svelte';
  import Amount from './Amount.svelte';
  import RueckkehrHinweis from './RueckkehrHinweis.svelte';

  let { v, onschliessen }: { v: any; onschliessen?: () => void } = $props();

  let tan = $state('');
  let rueckkehr = $state('');
  let sendet = $state(false);
  const live = $derived(v.live ?? { phase: 'start', text: '' });
  const app = $derived(
    v.bank === 'ing' ? 'ING-App' : v.bank === 'consorsbank' ? 'SecurePlus-App' : v.art === 'trade_republic' ? 'Trade-Republic-App' : 'Banking-App',
  );
  const istLogin = $derived(v.art === 'trade_republic');

  // Ohne HTTPS leitet die Bank auf https://localhost zurück: Dort läuft nichts, die Adresse muss von Hand herüber
  const vonHand = $derived(String(live.redirect ?? '').startsWith('https://localhost/'));
  const ADRESSE_FERTIG = /[?&](code|error)=[^&\s]/;
  // Ein nackter Code ist erlaubt, eine Adresse ohne Code nicht (oft wird nur „localhost“ kopiert)
  const unvollstaendig = $derived(/localhost|:\/\/|\s\S/i.test(rueckkehr.trim()) && !ADRESSE_FERTIG.test(rueckkehr));

  async function adresseSenden() {
    if (sendet) return;
    const code = rueckkehr.trim();
    if (await senden({ code })) rueckkehr = '';
  }

  async function senden(daten: Record<string, unknown>) {
    sendet = true;
    try {
      await api(`/verbindungen/${v.id}/eingabe`, { body: daten, kasse: v.kasse });
      return true;
    } catch (e) {
      fehler(e);
      return false;
    } finally {
      sendet = false;
    }
  }

  async function abbrechen() {
    await api(`/verbindungen/${v.id}/abbrechen`, { method: 'POST', kasse: v.kasse }).catch(fehler);
  }
</script>

{#snippet nummer(n: number)}
  <span class="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft text-[14px] font-bold text-accent">{n}</span>
{/snippet}

{#snippet einfuegen()}
  <form onsubmit={(e) => { e.preventDefault(); adresseSenden(); }}>
    <input
      id="rueckkehr"
      class="feld mt-3"
      placeholder="https://localhost/…"
      autocapitalize="off"
      autocomplete="off"
      spellcheck="false"
      aria-describedby={unvollstaendig ? 'rueckkehr-fehler' : undefined}
      bind:value={rueckkehr}
      onpaste={() => setTimeout(() => ADRESSE_FERTIG.test(rueckkehr) && adresseSenden())}
    />
    {#if unvollstaendig}
      <p id="rueckkehr-fehler" class="mt-2 text-[14px] leading-relaxed text-neg" role="alert">
        Das ist nicht die ganze Adresse. Sie ist sehr lang und enthält „code=“. Öffne die Fehlerseite noch einmal und kopiere alles aus der Adresszeile.
      </p>
    {/if}
    <button class="knopf-sekundaer mt-3 w-full" disabled={!rueckkehr.trim() || unvollstaendig || sendet}>Weiter</button>
  </form>
{/snippet}

<div class="flex flex-col items-center px-2 py-4 text-center">
  {#if live.phase === 'freigabe'}
    <span class="mb-6 mt-4 grid size-20 place-items-center rounded-full bg-accent-soft text-accent"><Smartphone size={38} /></span>
    <h2 class="text-[24px] font-bold tracking-tight">{istLogin ? 'Anmeldung bestätigen' : `Freigabe in der ${app}`}</h2>
    <p class="mt-3 max-w-sm text-[15px] text-muted">{live.text}</p>
    <p class="mt-4 max-w-sm text-[13px] text-muted">
      {istLogin
        ? `Öffne die ${app} und bestätige die Anmeldung von BankPocket.`
        : `${v.name} fragt, ob BankPocket deine Umsätze lesen darf.`}
    </p>
    {#if live.manuell_bestaetigen}
      <button class="knopf-primaer mt-7 w-full" disabled={sendet} onclick={() => senden({ bestaetigt: true })}>
        Ich habe freigegeben
      </button>
    {/if}
    <button class="mt-5 text-[15px] font-medium text-muted" onclick={abbrechen}>Abbrechen</button>
  {:else if live.phase === 'link'}
    <h2 class="text-[24px] font-bold tracking-tight">Zugriff bei {v.name} freigeben</h2>
    {#if live.falsche_adresse}
      <p class="mt-4 w-full rounded-2xl bg-warn-soft p-4 text-left text-[14px] leading-relaxed text-warn" role="alert">{live.text}</p>
    {/if}
    <ol class="mt-6 w-full space-y-7 text-left">
      {#if !v.letzter_erfolg}
        <li class="flex gap-3">
          {@render nummer(1)}
          <div class="min-w-0 flex-1">
            <h3 class="text-[17px] font-semibold">Konto bei Enable Banking verknüpfen</h3>
            <p class="mt-1 text-[14px] leading-relaxed text-muted">
              Schon erledigt? Dann weiter mit Schritt 2. Sonst tippe dort bei deiner Anwendung auf „Link accounts“ und wähle {v.name}.
            </p>
            <a class="mt-1 inline-flex items-center gap-1.5 py-2 text-[15px] font-medium text-accent" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer">
              <ExternalLink size={16} />Enable Banking öffnen
            </a>
          </div>
        </li>
      {/if}
      <li class="flex gap-3">
        {@render nummer(v.letzter_erfolg ? 1 : 2)}
        <div class="min-w-0 flex-1">
          <h3 class="text-[17px] font-semibold">Bei {v.name} bestätigen</h3>
          <p class="mt-1 text-[14px] leading-relaxed text-muted">
            Es öffnet sich ein neues Fenster. Melde dich an und erlaube den Zugriff.{vonHand ? '' : ' Danach geht es hier von selbst weiter.'}
          </p>
          <!-- nur echte https-Adressen der Bank öffnen -->
          <a class="knopf-primaer mt-3 w-full" href={String(live.url).startsWith('https://') ? live.url : undefined} target="_blank" rel="noopener noreferrer">
            <ExternalLink size={18} />Freigabe öffnen
          </a>
        </div>
      </li>
      {#if vonHand}
        <li class="flex gap-3">
          {@render nummer(v.letzter_erfolg ? 2 : 3)}
          <div class="min-w-0 flex-1">
            <h3 class="text-[17px] font-semibold">Adresse der Fehlerseite kopieren</h3>
            <p class="mt-1 text-[14px] leading-relaxed text-muted">
              Zum Schluss steht dort „Seite nicht erreichbar“. Das ist richtig so, die Freigabe ist trotzdem angekommen. Tippe
              im Browser in die Adresszeile und kopiere die ganze Adresse:
            </p>
            <div class="mt-3 truncate rounded-full bg-card-hi px-4 py-2.5 text-[14px]" aria-label="Beispiel für die Adresse">
              <span class="font-medium">https://localhost</span><span class="text-muted">/api/enablebanking/callback?state=…</span>
            </div>
          </div>
        </li>
        <li class="flex gap-3">
          {@render nummer(v.letzter_erfolg ? 3 : 4)}
          <div class="min-w-0 flex-1">
            <h3 class="text-[17px] font-semibold"><label for="rueckkehr">Hier einfügen</label></h3>
            <p class="mt-1 text-[14px] leading-relaxed text-muted">Komm zu BankPocket zurück, halte das Feld gedrückt und tippe auf „Einfügen“.</p>
            {@render einfuegen()}
          </div>
        </li>
      {/if}
    </ol>
    {#if vonHand}
      <RueckkehrHinweis id={v.id} klasse="mt-8 w-full" />
    {:else}
      <details class="mt-6 w-full text-left">
        <summary class="cursor-pointer py-2 text-[15px] font-medium text-accent">Es geht nicht von selbst weiter?</summary>
        <label for="rueckkehr" class="mt-1 block text-[14px] leading-relaxed text-muted">
          Kopiere die ganze Adresse der Seite, auf der du gelandet bist, und füge sie hier ein.
        </label>
        {@render einfuegen()}
      </details>
    {/if}
    <button class="mt-6 py-2 text-[15px] font-medium text-muted" onclick={abbrechen}>Abbrechen</button>
  {:else if live.phase === 'tan'}
    <h2 class="text-[24px] font-bold tracking-tight">{istLogin ? 'Code eingeben' : 'TAN eingeben'}</h2>
    <p class="mt-3 max-w-sm text-[15px] text-muted">{live.text}</p>
    {#if live.bild}<img src={live.bild} alt="TAN-Grafik" class="mt-5 w-56 rounded-xl bg-white p-2" />{/if}
    <form class="mt-6 w-full" onsubmit={(e) => { e.preventDefault(); senden({ tan }); }}>
      <input class="feld text-center text-2xl tracking-[0.3em]" inputmode="numeric" autocomplete="one-time-code" bind:value={tan} placeholder="TAN" />
      <button class="knopf-primaer mt-4 w-full" disabled={!tan || sendet}>Bestätigen</button>
    </form>
    <button class="mt-5 text-[15px] font-medium text-muted" onclick={abbrechen}>Abbrechen</button>
  {:else if live.phase === 'auswahl'}
    <h2 class="text-[24px] font-bold tracking-tight">{live.text}</h2>
    <div class="karte mt-6 w-full overflow-hidden">
      {#each live.optionen ?? [] as o (o.id)}
        <button class="zeile justify-between" disabled={sendet} onclick={() => senden({ [live.feld ?? 'tan_verfahren']: o.id })}>
          <span class="text-[17px]">{o.name}</span>
        </button>
      {/each}
    </div>
    <button class="mt-5 text-[15px] font-medium text-muted" onclick={abbrechen}>Abbrechen</button>
  {:else if live.phase === 'fertig'}
    {#if live.status === 'unvollstaendig'}
      <span class="mb-5 mt-4 grid size-20 place-items-center rounded-full bg-warn-soft text-warn"><CircleAlert size={44} /></span>
      <h2 class="text-[24px] font-bold tracking-tight">Nicht alles geladen</h2>
      <p class="mt-2 max-w-sm text-[15px] text-muted">{live.text} Der nächste Abruf versucht es wieder.</p>
    {:else}
      <span class="mb-5 mt-4 grid size-20 place-items-center rounded-full bg-accent-soft text-accent"><CircleCheck size={44} /></span>
      <h2 class="text-[24px] font-bold tracking-tight">Alles aktuell</h2>
      <p class="mt-2 text-[15px] text-muted">{live.text}</p>
    {/if}
    {#if live.konten?.length}
      <div class="karte mt-6 w-full overflow-hidden text-left">
        {#each live.konten as k (k.id)}
          <div class="zeile">
            <div class="min-w-0 flex-1">
              <div class="truncate text-[17px]">{k.name}</div>
              <div class="text-[13px] text-muted">{k.gruppe}{k.neu ? ' (neu)' : ''}</div>
            </div>
            <Amount wert={k.saldo} waehrung={k.waehrung} farbig klasse="text-[17px] font-medium" />
          </div>
        {/each}
      </div>
    {/if}
    {#if onschliessen}<button class="knopf-primaer mt-7 w-full" onclick={onschliessen}>Fertig</button>{/if}
  {:else if live.phase === 'fehler'}
    <span class="mb-5 mt-4 grid size-20 place-items-center rounded-full bg-neg-soft text-neg"><CircleAlert size={44} /></span>
    <h2 class="text-[24px] font-bold tracking-tight">Das hat nicht geklappt</h2>
    <p class="mt-3 max-w-sm text-[15px] text-muted">{live.text}</p>
    {#if v.art === 'enablebanking' && String(live.text).includes('Link accounts')}
      <a class="knopf-primaer mt-7 w-full" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer">
        <ExternalLink size={18} />Enable Banking öffnen
      </a>
    {/if}
    {#if onschliessen}<button class="knopf-sekundaer mt-3 w-full" onclick={onschliessen}>Schließen</button>{/if}
  {:else}
    <LoaderCircle class="mb-5 mt-8 animate-spin text-accent" size={44} />
    <p class="text-[17px] font-medium">{live.text || 'Verbinde …'}</p>
    <p class="mt-2 text-[13px] text-muted">{v.name}</p>
  {/if}
</div>

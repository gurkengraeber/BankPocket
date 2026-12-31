<script lang="ts">
  import { Check } from '@lucide/svelte';
  import BildWahl from '../components/BildWahl.svelte';
  import CodeZeigen from '../components/CodeZeigen.svelte';
  import Info from '../components/Info.svelte';
  import PasswortFeld from '../components/PasswortFeld.svelte';
  import { api } from '../lib/api';
  import { bildHochladen } from '../lib/bild';
  import { angemeldet } from '../lib/sitzung';
  import { auth, fehler } from '../lib/store.svelte';

  const WAHL: [boolean, string, string][] = [
    [false, 'Automatisch', 'Dein Server holt Logos bei Google oder DuckDuckGo.'],
    [true, 'Hoher Datenschutz', 'Der Server fragt dort nicht an. Logos fügst du selbst hinzu.'],
  ];

  let datenschutz = $state<boolean | null>(null); // bewusst nichts vorausgewählt
  let code = $state('');
  let name = $state('');
  let passwort = $state('');
  let bild = $state<Blob | null | undefined>(undefined);
  let meldung = $state('');
  let sendet = $state(false);
  let wiederherstellung = $state('');

  async function einrichten(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      const r = await api('/einrichten', { body: { code, name, passwort, hoher_datenschutz: datenschutz } });
      if (bild) await bildHochladen(bild).catch(fehler); // das Bild lässt sich später nachholen
      wiederherstellung = r.wiederherstellungscode;
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<div class="mx-auto flex min-h-dvh max-w-sm flex-col justify-center px-6 py-10">
  {#if wiederherstellung}
    <h1 class="mb-3 text-[26px] font-bold tracking-tight">Wiederherstellungscode</h1>
    <CodeZeigen code={wiederherstellung} weiter={() => angemeldet(name.trim())} />
  {:else}
    <h1 class="text-center text-[30px] font-bold tracking-tight">Willkommen</h1>
    <p class="mb-7 mt-1 text-center text-[15px] text-muted">Richte BankPocket für dich ein.</p>
    <BildWahl {name} bind:neu={bild} />
    <form class="mt-5 space-y-4" onsubmit={einrichten}>
      <div>
        <label class="label" for="r-name">Dein Name</label>
        <input id="r-name" class="feld" maxlength="60" autocomplete="username" autocapitalize="words" spellcheck="false" bind:value={name} />
      </div>
      <PasswortFeld id="r-passwort" label="Passwort (mindestens 10 Zeichen)" neu bind:wert={passwort} />
      <div>
        <div class="mb-1.5 flex items-center justify-between gap-2">
          <span id="r-logos" class="text-sm font-medium text-muted">Logos von Anbietern und Banken</span>
          <Info label="Was die Wahl bedeutet" text="Bei „Automatisch“ geht je Anbieter einmal seine Internetadresse raus. Daran lässt sich ablesen, welche Anbieter bei dir vorkommen, aber keine Beträge. „Hoher Datenschutz“ schaltet auch die Frage nach Kursverläufen deiner anderen Depots bei Trade Republic aus. Banken, KI, Push und Sicherung in der Cloud nutzt BankPocket in beiden Fällen nur, wenn du sie einrichtest. Ändern kannst du es später unter Einstellungen → Datenschutz." />
        </div>
        <div class="karte overflow-hidden" role="radiogroup" aria-labelledby="r-logos">
          {#each WAHL as [wert, titel, text] (wert)}
            <button type="button" class="zeile" role="radio" aria-checked={datenschutz === wert} onclick={() => (datenschutz = wert)}>
              <span class="min-w-0 flex-1 text-left">
                <span class="block text-[16px]">{titel}</span>
                <span class="block text-[13px] text-muted">{text}</span>
              </span>
              <span class="grid size-6 shrink-0 place-items-center rounded-full {datenschutz === wert ? 'bg-accent text-accent-ink' : 'border border-line'}">
                {#if datenschutz === wert}<Check size={15} strokeWidth={3} />{/if}
              </span>
            </button>
          {/each}
        </div>
      </div>
      {#if auth.einrichtungscode_noetig}
        <div>
          <label class="label" for="r-code">Einrichtungscode</label>
          <input id="r-code" class="feld" placeholder="XXXX-XXXX-XXXX" autocomplete="off" autocapitalize="characters" spellcheck="false" bind:value={code} />
          <p class="mt-2 px-1 text-[13px] leading-relaxed text-muted">
            Er steht auf dem Server im Ordner von BankPocket in <code class="text-text">data/einrichtungscode.txt</code> und im Protokoll. So kann nur
            einrichten, wer Zugang zum Server hat.
          </p>
        </div>
      {/if}
      {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
      <button class="knopf-primaer w-full" disabled={!name.trim() || passwort.length < 10 || datenschutz === null || (auth.einrichtungscode_noetig && !code.trim()) || sendet}>Einrichten</button>
    </form>
  {/if}
</div>

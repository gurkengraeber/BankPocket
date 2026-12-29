<script lang="ts">
  import BildWahl from '../components/BildWahl.svelte';
  import CodeZeigen from '../components/CodeZeigen.svelte';
  import PasswortFeld from '../components/PasswortFeld.svelte';
  import { api } from '../lib/api';
  import { bildHochladen } from '../lib/bild';
  import { angemeldet } from '../lib/sitzung';
  import { auth, fehler } from '../lib/store.svelte';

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
      const r = await api('/einrichten', { body: { code, name, passwort } });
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
      <button class="knopf-primaer w-full" disabled={!name.trim() || passwort.length < 10 || (auth.einrichtungscode_noetig && !code.trim()) || sendet}>Einrichten</button>
    </form>
  {/if}
</div>

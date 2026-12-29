<script lang="ts">
  import CodeZeigen from '../components/CodeZeigen.svelte';
  import PasswortFeld from '../components/PasswortFeld.svelte';
  import { api } from '../lib/api';
  import { angemeldet } from '../lib/sitzung';

  let code = $state('');
  let passwort = $state('');
  let meldung = $state('');
  let sendet = $state(false);
  let neu = $state<{ wiederherstellungscode: string; name: string } | null>(null);

  async function speichern(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      neu = await api('/passwort-vergessen', { body: { code, passwort } });
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<div class="mx-auto flex min-h-dvh max-w-sm flex-col justify-center px-6 py-10">
  {#if neu}
    <h1 class="mb-3 text-[26px] font-bold tracking-tight">Passwort geändert</h1>
    <p class="mb-3 text-[15px] leading-relaxed">Der benutzte Code gilt nicht mehr. Hier ist dein neuer.</p>
    <CodeZeigen code={neu.wiederherstellungscode} weiter={() => angemeldet(neu!.name)} />
  {:else}
    <h1 class="mb-6 text-[26px] font-bold tracking-tight">Passwort vergessen</h1>
    <form class="space-y-4" onsubmit={speichern}>
      <div>
        <label class="label" for="v-code">Wiederherstellungscode</label>
        <input id="v-code" class="feld" placeholder="XXXX-XXXX-XXXX-XXXX-XXXX" autocomplete="off" autocapitalize="characters" spellcheck="false" bind:value={code} />
      </div>
      <PasswortFeld id="v-passwort" label="Neues Passwort (mindestens 10 Zeichen)" neu bind:wert={passwort} />
      {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
      <button class="knopf-primaer w-full" disabled={!code.trim() || passwort.length < 10 || sendet}>Passwort speichern</button>
    </form>
    <a class="knopf-sekundaer mt-3 w-full" href="#/">Zurück zur Anmeldung</a>
    <details class="mt-6 text-[14px] leading-relaxed text-muted">
      <summary class="cursor-pointer py-2 font-medium text-accent">Ich habe keinen Code</summary>
      <p class="mt-1">Betreibt jemand anderes diesen Server? Lass dir einen neuen Link schicken, unter Einstellungen, Personen.</p>
      <p class="mt-3">Ist es dein Server, setz das Passwort dort im Ordner von BankPocket. Deine Daten bleiben erhalten.</p>
      <p class="mt-3">Mit Docker:</p>
      <pre class="mt-1 overflow-x-auto rounded-xl bg-card p-3 text-[12px] text-text">docker compose exec -u bankpocket bankpocket python -m bankpocket.passwort</pre>
      <p class="mt-3">Ohne Docker, als der Benutzer, unter dem BankPocket läuft:</p>
      <pre class="mt-1 overflow-x-auto rounded-xl bg-card p-3 text-[12px] text-text">set -a; . ./.env; set +a
BANKPOCKET_DATA_DIR=$PWD/data .venv/bin/python -m bankpocket.passwort</pre>
    </details>
  {/if}
</div>

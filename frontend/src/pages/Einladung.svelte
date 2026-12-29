<script lang="ts">
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { angemeldet } from '../lib/sitzung';
  import { auth } from '../lib/store.svelte';

  let { token }: { token: string } = $props();
  let stand = $state<{ gueltig: boolean; name: string | null } | null>(null);
  let passwort = $state('');
  let meldung = $state('');
  let sendet = $state(false);

  onMount(async () => {
    try {
      stand = await api('/einladung/pruefen', { body: { token } });
    } catch (e) {
      stand = { gueltig: false, name: null };
      if ((e as any)?.status === 0) meldung = (e as Error).message;
    }
  });

  async function annehmen(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      await api('/einladung/annehmen', { body: { token, passwort } });
      await angemeldet(stand?.name ?? '');
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
      sendet = false;
    }
  }
</script>

<div class="mx-auto flex min-h-dvh max-w-sm flex-col items-center justify-center px-6 pb-16">
  <img src="/icon.svg" alt="" class="size-20 rounded-[24px]" />
  {#if stand?.gueltig}
    <h1 class="mt-5 text-center text-[30px] font-bold tracking-tight">Hallo {stand.name}</h1>
    <p class="mt-2 text-center text-[15px] text-muted">Wähle ein Passwort für BankPocket.</p>
    {#if auth.angemeldet}
      <p class="mt-4 w-full rounded-xl bg-warn-soft p-3 text-[14px] text-warn">
        In diesem Browser ist {auth.person?.name || 'schon jemand'} angemeldet. Wenn du weitermachst, wird gewechselt.
      </p>
    {/if}
    <form class="mt-8 w-full space-y-4" onsubmit={annehmen}>
      <input type="text" autocomplete="username" value={stand.name} class="hidden" readonly tabindex="-1" aria-hidden="true" />
      <div>
        <label class="label" for="e-passwort">Passwort (mindestens 10 Zeichen)</label>
        <input id="e-passwort" class="feld" type="password" autocomplete="new-password" bind:value={passwort} />
      </div>
      {#if meldung}<p class="px-1 text-[14px] text-neg">{meldung}</p>{/if}
      <button class="knopf-primaer w-full" disabled={passwort.length < 10 || sendet}>Loslegen</button>
    </form>
    <p class="mt-6 text-[13px] leading-relaxed text-muted">
      Andere Personen sehen deine Konten in der App nicht. Wer diesen Server betreibt, kann technisch aber alles lesen, auch gespeicherte
      Bankzugänge. Nutze BankPocket hier nur, wenn du dieser Person vertraust.
    </p>
  {:else if stand}
    <h1 class="mt-5 text-center text-[26px] font-bold tracking-tight">{meldung ? 'Keine Verbindung' : 'Dieser Link gilt nicht mehr'}</h1>
    <p class="mt-2 text-center text-[15px] text-muted">
      {meldung || 'Einladungen gelten einmal und 24 Stunden lang. Lass dir einen neuen Link schicken.'}
    </p>
    <a class="knopf-sekundaer mt-8 w-full" href="#/">Zur Anmeldung</a>
  {/if}
</div>

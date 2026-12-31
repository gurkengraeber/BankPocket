<script lang="ts">
  import { api } from '../lib/api';
  import { angemeldet } from '../lib/sitzung';
  import { auth, merker } from '../lib/store.svelte';

  const gemerkt = merker.lesen('bp_name') ?? '';
  let name = $state(gemerkt);
  let passwort = $state('');
  let meldung = $state('');
  let sendet = $state(false);

  async function anmelden(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      const r = await api('/login', { body: { name, passwort } });
      await angemeldet(r.name);
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<div class="mx-auto flex min-h-dvh max-w-sm flex-col items-center justify-center px-6 pb-16">
  <img src="/icon.svg" alt="" class="size-20 rounded-[24px]" />
  <!-- Wer allein ist, braucht keinen Namen einzugeben. Der Gruß kommt aus diesem Browser, nicht vom Server. -->
  <h1 class="mt-5 max-w-full truncate text-[30px] font-bold tracking-tight">{gemerkt && !auth.name_noetig ? `Hallo ${gemerkt}` : 'BankPocket'}</h1>
  <form class="mt-10 w-full space-y-4" onsubmit={anmelden}>
    {#if auth.name_noetig}
      <input class="feld" placeholder="Name" aria-label="Name" autocomplete="username" autocapitalize="words" spellcheck="false" bind:value={name} />
    {:else}
      <input type="text" autocomplete="username" value={gemerkt} class="hidden" readonly tabindex="-1" aria-hidden="true" />
    {/if}
    <input class="feld" type="password" placeholder="Passwort" aria-label="Passwort" autocomplete="current-password" bind:value={passwort} />
    {#if meldung}<p class="px-1 text-[14px] text-neg">{meldung}</p>{/if}
    <button class="knopf-primaer w-full" disabled={!passwort || (auth.name_noetig && !name.trim()) || sendet}>Anmelden</button>
  </form>
  <a class="mt-4 px-4 py-2 text-[15px] font-medium text-accent" href="#/passwort-vergessen">Passwort vergessen?</a>
</div>

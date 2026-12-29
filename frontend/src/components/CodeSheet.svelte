<script lang="ts">
  import { api } from '../lib/api';
  import { auth } from '../lib/store.svelte';
  import CodeZeigen from './CodeZeigen.svelte';
  import PasswortFeld from './PasswortFeld.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false) }: { offen: boolean } = $props();
  let passwort = $state('');
  let code = $state('');
  let meldung = $state('');
  let sendet = $state(false);

  $effect(() => {
    if (!offen) passwort = code = meldung = '';
  });

  async function erstellen(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      code = (await api('/wiederherstellungscode', { body: { passwort } })).wiederherstellungscode;
      auth.person!.wiederherstellung = true;
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<Sheet bind:offen titel="Wiederherstellungscode">
  {#if code}
    <CodeZeigen {code} weiter={() => (offen = false)} />
  {:else}
    <p class="mb-4 text-[15px] leading-relaxed text-muted">
      {auth.person?.wiederherstellung
        ? 'Du hast schon einen Code. Erstellst du einen neuen, gilt der alte nicht mehr.'
        : 'Mit dem Code setzt du auf der Anmeldeseite ein neues Passwort, falls du deines vergisst.'}
    </p>
    <form class="space-y-4" onsubmit={erstellen}>
      <input type="text" autocomplete="username" value={auth.person?.name ?? ''} class="hidden" readonly tabindex="-1" aria-hidden="true" />
      <PasswortFeld id="wc-passwort" label="Dein Passwort zur Bestätigung" bind:wert={passwort} />
      {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
      <button class="knopf-primaer w-full" disabled={!passwort || sendet}>Code erstellen</button>
    </form>
  {/if}
</Sheet>

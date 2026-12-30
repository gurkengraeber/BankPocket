<script lang="ts">
  import { api } from '../lib/api';
  import { abgemeldet } from '../lib/sitzung';
  import { auth, merker } from '../lib/store.svelte';

  let { entsperrt }: { entsperrt: () => Promise<unknown> } = $props();
  const name = merker.lesen('bp_name') ?? '';
  let passwortStatt = $state(false);
  const mitPin = $derived(auth.sperre.pin && !passwortStatt);
  let eingabe = $state('');
  let meldung = $state('');
  let sendet = $state(false);
  let feld = $state<HTMLInputElement>();

  $effect(() => {
    void mitPin;
    feld?.focus();
  });

  async function entsperren(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      await api('/entsperren', { body: mitPin ? { pin: eingabe } : { passwort: eingabe } });
      await entsperrt();
    } catch (err) {
      eingabe = '';
      meldung = err instanceof Error ? err.message : String(err);
      if (mitPin) {
        // Nach zu vielen Versuchen gilt die PIN nicht mehr
        const pin = await api('/auth').then((a) => a.sperre.pin).catch(() => true);
        if (!pin) {
          auth.sperre.pin = false;
          meldung = 'Zu viele falsche PINs. Bitte gib dein Passwort ein.';
        }
      }
    } finally {
      sendet = false;
    }
  }

  const abmelden = () => abgemeldet(() => api('/logout', { method: 'POST' })).catch((e) => (meldung = e.message));
</script>

<div class="mx-auto flex min-h-dvh max-w-sm flex-col items-center justify-center px-6 pb-16">
  <img src="/icon.svg" alt="" class="size-20 rounded-[24px]" />
  <h1 class="mt-5 max-w-full truncate text-[30px] font-bold tracking-tight">{name ? `Hallo ${name}` : 'BankPocket'}</h1>
  <p class="mt-1 text-[15px] text-muted">BankPocket ist gesperrt</p>
  <form class="mt-10 w-full space-y-4" onsubmit={entsperren}>
    {#key mitPin}
      {#if mitPin}
        <input bind:this={feld} class="feld text-center !text-[22px] tracking-[0.3em] placeholder:tracking-normal" type="password" inputmode="numeric"
          maxlength="8" placeholder="PIN" aria-label="PIN" autocomplete="off" bind:value={eingabe} />
      {:else}
        <input type="text" autocomplete="username" value={name} class="hidden" readonly tabindex="-1" aria-hidden="true" />
        <input bind:this={feld} class="feld" type="password" placeholder="Passwort" aria-label="Passwort" autocomplete="current-password" bind:value={eingabe} />
      {/if}
    {/key}
    {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
    <button class="knopf-primaer w-full" disabled={!eingabe || sendet}>Entsperren</button>
  </form>
  <div class="mt-4 flex flex-wrap justify-center">
    {#if auth.sperre.pin}
      <button class="px-4 py-2 text-[15px] font-medium text-accent" onclick={() => { passwortStatt = !passwortStatt; eingabe = meldung = ''; }}>
        {passwortStatt ? 'PIN eingeben' : 'Passwort eingeben'}
      </button>
    {/if}
    <button class="px-4 py-2 text-[15px] font-medium text-accent" onclick={abmelden}>Abmelden</button>
  </div>
</div>

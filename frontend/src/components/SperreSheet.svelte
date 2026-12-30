<script lang="ts">
  import { api } from '../lib/api';
  import { SPERRZEITEN, sperren } from '../lib/sperre';
  import { auth, fehler, toast } from '../lib/store.svelte';
  import Auswahl from './Auswahl.svelte';
  import Info from './Info.svelte';
  import PasswortFeld from './PasswortFeld.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false) }: { offen: boolean } = $props();
  let minuten = $state(0);
  let pin = $state('');
  let passwort = $state('');
  let meldung = $state('');
  let sendet = $state(false);

  $effect(() => {
    if (offen) minuten = auth.sperre.minuten;
    else pin = passwort = meldung = '';
  });

  async function zeitSpeichern(m: number) {
    try {
      auth.sperre.minuten = (await api('/sperre', { method: 'PUT', body: { minuten: m } })).minuten;
    } catch (e) {
      fehler(e);
    }
    minuten = auth.sperre.minuten;
  }

  async function pinSpeichern(neu: string | null) {
    sendet = true;
    meldung = '';
    try {
      auth.sperre.pin = (await api('/pin', { method: 'PUT', body: { pin: neu, passwort } })).pin;
      pin = passwort = '';
      toast(neu ? 'PIN gespeichert' : 'PIN entfernt');
    } catch (e) {
      meldung = e instanceof Error ? e.message : String(e);
    } finally {
      sendet = false;
    }
  }
</script>

<Sheet bind:offen titel="Automatisch sperren">
  <div class="mb-2 flex items-center justify-between gap-2">
    <span class="text-sm font-medium text-muted">Wenn du BankPocket so lange nicht benutzt</span>
    <Info text="Gilt für alle deine Geräte. Du bleibst angemeldet und entsperrst mit PIN oder Passwort. Abrufe laufen weiter, und Push-Nachrichten kommen auch bei gesperrter App an." />
  </div>
  <Auswahl optionen={SPERRZEITEN} bind:wert={minuten} onwahl={zeitSpeichern} />

  {#if auth.sperre.minuten}
    <form class="mt-7 space-y-4" onsubmit={(e) => { e.preventDefault(); pinSpeichern(pin); }}>
      <div>
        <h3 class="text-[17px] font-semibold">{auth.sperre.pin ? 'PIN ändern' : 'Mit PIN entsperren'}</h3>
        {#if !auth.sperre.pin}<p class="mt-1 text-[13px] text-muted">Ohne PIN entsperrst du mit deinem Passwort.</p>{/if}
      </div>
      <div>
        <label class="label" for="sp-pin">{auth.sperre.pin ? 'Neue PIN' : 'PIN'} (4 bis 8 Ziffern)</label>
        <input id="sp-pin" class="feld" type="password" inputmode="numeric" maxlength="8" autocomplete="off" bind:value={pin} />
      </div>
      <input type="text" autocomplete="username" value={auth.person?.name ?? ''} class="hidden" readonly tabindex="-1" aria-hidden="true" />
      <PasswortFeld id="sp-passwort" label="Dein Passwort zur Bestätigung" bind:wert={passwort} />
      {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
      <button class="knopf-primaer w-full" disabled={!/^[0-9]{4,8}$/.test(pin) || !passwort || sendet}>PIN speichern</button>
      {#if auth.sperre.pin}
        <button type="button" class="knopf-sekundaer w-full" disabled={!passwort || sendet} onclick={() => pinSpeichern(null)}>PIN entfernen</button>
      {/if}
    </form>
    <button class="knopf-sekundaer mt-3 w-full" onclick={sperren}>Jetzt sperren</button>
  {/if}
</Sheet>

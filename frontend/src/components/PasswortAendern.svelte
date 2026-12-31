<script lang="ts">
  import { api } from '../lib/api';
  import { pushAbgleichen } from '../lib/push';
  import { auth, toast } from '../lib/store.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false) }: { offen: boolean } = $props();
  let alt = $state('');
  let neu = $state('');
  let meldung = $state('');
  let sendet = $state(false);

  async function speichern(e: SubmitEvent) {
    e.preventDefault();
    sendet = true;
    meldung = '';
    try {
      await api('/passwort', { method: 'PUT', body: { alt, neu } });
      await pushAbgleichen().catch(() => {}); // der Server hat alle Push-Geräte abgemeldet, dieses bleibt an
      alt = neu = '';
      offen = false;
      toast('Passwort geändert, andere Geräte sind abgemeldet');
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<Sheet bind:offen titel="Passwort ändern">
  <form class="space-y-4" onsubmit={speichern}>
    <input type="text" autocomplete="username" value={auth.person?.name ?? ''} class="hidden" readonly tabindex="-1" aria-hidden="true" />
    <div>
      <label class="label" for="pw-alt">Bisheriges Passwort</label>
      <input id="pw-alt" class="feld" type="password" autocomplete="current-password" bind:value={alt} />
    </div>
    <div>
      <label class="label" for="pw-neu">Neues Passwort (mindestens 10 Zeichen)</label>
      <input id="pw-neu" class="feld" type="password" autocomplete="new-password" bind:value={neu} />
    </div>
    {#if meldung}<p class="px-1 text-[14px] text-neg">{meldung}</p>{/if}
    <button class="knopf-primaer w-full" disabled={!alt || neu.length < 10 || sendet}>Speichern</button>
  </form>
</Sheet>

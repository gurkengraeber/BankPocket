<script lang="ts">
  import { api } from '../lib/api';
  import { bildHochladen } from '../lib/bild';
  import { auth, merker, toast } from '../lib/store.svelte';
  import BildWahl from './BildWahl.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false) }: { offen: boolean } = $props();
  let name = $state('');
  let bild = $state<Blob | null | undefined>(undefined);
  let meldung = $state('');
  let sendet = $state(false);

  $effect(() => {
    if (!offen) return;
    name = auth.person?.name ?? '';
    bild = undefined;
    meldung = '';
  });

  async function speichern(e: SubmitEvent) {
    e.preventDefault();
    const ich = auth.person!;
    sendet = true;
    meldung = '';
    try {
      if (name.trim() !== ich.name) {
        ich.name = (await api('/profil', { method: 'PUT', body: { name } })).name;
        merker.schreiben('bp_name', ich.name);
      }
      if (bild) ich.bild = await bildHochladen(bild);
      else if (bild === null) {
        await api('/profil/bild', { method: 'DELETE' });
        ich.bild = null;
      }
      offen = false;
      toast('Profil gespeichert');
    } catch (err) {
      meldung = err instanceof Error ? err.message : String(err);
    } finally {
      sendet = false;
    }
  }
</script>

<Sheet bind:offen titel="Profil">
  <BildWahl id={auth.person?.id} {name} bild={auth.person?.bild} bind:neu={bild} />
  <form class="mt-4 space-y-4" onsubmit={speichern}>
    <div>
      <label class="label" for="pr-name">Name</label>
      <input id="pr-name" class="feld" maxlength="60" autocomplete="off" autocapitalize="words" spellcheck="false" bind:value={name} />
      {#if auth.name_noetig}<p class="mt-2 px-1 text-[13px] text-muted">Mit diesem Namen meldest du dich an.</p>{/if}
    </div>
    {#if meldung}<p class="px-1 text-[14px] text-neg" role="alert">{meldung}</p>{/if}
    <button class="knopf-primaer w-full" disabled={!name.trim() || sendet}>Speichern</button>
  </form>
</Sheet>

<script lang="ts">
  import { Camera } from '@lucide/svelte';
  import { alsAdresse, zuschneiden } from '../lib/bild';
  import { fehler } from '../lib/store.svelte';
  import PersonAvatar from './PersonAvatar.svelte';

  // neu: gewähltes Bild (Blob), null = Bild entfernen, undefined = unverändert
  let { id = 0, name = '', bild = null, neu = $bindable(undefined) }:
    { id?: number; name?: string; bild?: string | null; neu?: Blob | null } = $props();
  let eingabe: HTMLInputElement;
  let vorschau = $state<string | null>(null);
  const vorhanden = $derived(neu === undefined ? !!bild : neu !== null);

  async function gewaehlt() {
    const datei = eingabe.files?.[0];
    eingabe.value = ''; // dasselbe Bild soll sich noch einmal wählen lassen
    if (!datei) return;
    try {
      const klein = await zuschneiden(datei);
      vorschau = await alsAdresse(klein);
      neu = klein;
    } catch (e) {
      fehler(e);
    }
  }
</script>

<div class="flex flex-col items-center gap-1">
  <button type="button" class="relative rounded-full" onclick={() => eingabe.click()} aria-label={vorhanden ? 'Bild ändern' : 'Bild wählen'}>
    <PersonAvatar {id} {name} bild={vorhanden ? bild : null} vorschau={neu ? vorschau : null} groesse={96} />
    <span class="absolute -bottom-1 -right-1 grid size-9 place-items-center rounded-full border-2 border-bg bg-card-hi text-text"><Camera size={17} /></span>
  </button>
  <input bind:this={eingabe} type="file" accept="image/*" class="hidden" onchange={gewaehlt} tabindex="-1" aria-hidden="true" />
  {#if vorhanden}
    <button type="button" class="px-3 py-2 text-[13px] font-medium text-muted" onclick={() => (neu = bild ? null : undefined)}>Bild entfernen</button>
  {/if}
</div>

<script lang="ts">
  import { Check, Copy } from '@lucide/svelte';
  import { fehler } from '../lib/store.svelte';

  let { adresse, label = 'Adresse' }: { adresse: string; label?: string } = $props();
  let feld = $state<HTMLInputElement>();
  let kopiert = $state(false);

  function kopieren() {
    // navigator.clipboard gibt es nur mit HTTPS – im Heimnetz fehlt das meist
    feld?.select();
    feld?.setSelectionRange(0, adresse.length);
    if (document.execCommand('copy')) {
      kopiert = true;
      feld?.blur();
    } else fehler(new Error('Kopieren geht hier nicht. Halte die Adresse gedrückt und tippe auf „Kopieren“.'));
  }
</script>

<input bind:this={feld} class="feld mt-3 text-[14px]" readonly value={adresse} aria-label={label} />
<button type="button" class="knopf-sekundaer mt-2 w-full" onclick={kopieren}>
  {#if kopiert}<Check size={18} />Kopiert{:else}<Copy size={18} />Adresse kopieren{/if}
</button>

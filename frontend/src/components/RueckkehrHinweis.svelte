<script lang="ts">
  import { Check, Copy, ExternalLink } from '@lucide/svelte';
  import { EB_ANWENDUNGEN, rueckkehrAdresse } from '../lib/enablebanking';
  import { fehler } from '../lib/store.svelte';

  // Zeigt, was bei Enable Banking einzutragen ist, damit es nach der Freigabe von selbst zurück zu BankPocket geht
  let { klasse = '' }: { klasse?: string } = $props();
  const adresse = rueckkehrAdresse();
  let feld = $state<HTMLInputElement>();
  let kopiert = $state(false);

  function kopieren() {
    // navigator.clipboard gibt es nur mit HTTPS – gerade hier fehlt das meist
    feld?.select();
    feld?.setSelectionRange(0, adresse.length);
    if (document.execCommand('copy')) {
      kopiert = true;
      setTimeout(() => (kopiert = false), 2500);
    } else fehler(new Error('Kopieren geht hier nicht. Halte die Adresse gedrückt und tippe auf „Kopieren“.'));
  }
</script>

<div class={klasse}>
  <ol class="list-decimal space-y-1 pl-5 text-[14px] leading-relaxed text-muted">
    <li>Kopiere diese Adresse.</li>
    <li>Öffne Enable Banking und tippe links vor dem Namen deiner Anwendung auf ⋮ und dann auf „Edit“.</li>
    <li>Füge sie im zweiten Feld von oben in einer neuen Zeile ein. Was dort schon steht, bleibt stehen.</li>
    <li>Tippe auf „Save“. BankPocket merkt es beim nächsten Abruf.</li>
  </ol>
  <input bind:this={feld} class="feld mt-3 text-[14px]" readonly value={adresse} aria-label="Redirect-URL" />
  <div class="mt-3 flex flex-wrap gap-2">
    <button type="button" class="knopf-sekundaer flex-1 whitespace-nowrap" onclick={kopieren}>
      {#if kopiert}<Check size={18} />Kopiert{:else}<Copy size={18} />Kopieren{/if}
    </button>
    <a class="knopf-sekundaer flex-1 whitespace-nowrap" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer">
      <ExternalLink size={18} />Enable Banking
    </a>
  </div>
</div>

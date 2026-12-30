<script lang="ts">
  import type { Fremd } from '../lib/format';
  import Amount from './Amount.svelte';
  import Info from './Info.svelte';

  // Was unter einer Euro-Summe in anderen Währungen daneben liegt
  let { liste, info = false, klasse = '' }: { liste?: Fremd; info?: boolean; klasse?: string } = $props();
</script>

{#if liste?.length}
  <span class="block text-[13px] font-normal text-muted {klasse}">
    dazu {#each liste as f, i (f.waehrung)}{i ? ', ' : ''}<Amount wert={f.summe} waehrung={f.waehrung} />{/each}{#if info}<Info label="Warum andere Währungen extra stehen" text="BankPocket rechnet nichts um. Beträge in anderen Währungen zählen deshalb in keiner Summe und keiner Auswertung mit." />{/if}
  </span>
{/if}

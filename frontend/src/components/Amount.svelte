<script lang="ts">
  import { euro } from '../lib/format';
  import { ui } from '../lib/store.svelte';

  let {
    wert,
    vorzeichen = false,
    farbig = false,
    kurz = false,
    klasse = '',
    waehrung = 'EUR',
  }: { wert: number | string | null | undefined; vorzeichen?: boolean; farbig?: boolean; kurz?: boolean; klasse?: string; waehrung?: string } =
    $props();

  const n = $derived(Number(wert ?? 0));
</script>

<span
  class="whitespace-nowrap tabular-nums {klasse} {farbig && n > 0 ? 'text-pos' : ''} {ui.versteckt ? 'versteckt' : ''}"
  aria-label={ui.versteckt ? 'Betrag ausgeblendet' : undefined}
>
  {ui.versteckt ? euro(0, { waehrung, kurz }).replace('0', '0.000') : euro(wert, { vorzeichen, kurz, waehrung })}
</span>

<script lang="ts">
  import { datumKurz, euro } from '../lib/format';
  import Amount from './Amount.svelte';
  import KategorieAvatar from './KategorieAvatar.svelte';

  // Eine Buchung in den Listen hinter einer Zahl (Analysen, Sparen, Gehalt, Bereiche)
  let { b, onclick, tag = datumKurz(b.datum), dazu = b.konto_name, klasse = '' }: { b: any; onclick: () => void; tag?: string; dazu?: string; klasse?: string } = $props();
</script>

<button class="zeile {klasse}" {onclick}>
  <KategorieAvatar kategorie={b.kategorie} logo={b.logo} groesse={40} rund />
  <span class="min-w-0 flex-1">
    <span class="block truncate text-[16px]">{b.gegenpartei || b.verwendungszweck || b.buchungstext || 'Buchung'}</span>
    <span class="angaben text-[13px] text-muted">
      <span>{tag}</span><span>{b.mein_betrag ? `dein Anteil ${euro(Math.abs(Number(b.mein_betrag)))}` : dazu}</span>
    </span>
  </span>
  <Amount wert={b.betrag} waehrung={b.waehrung} vorzeichen farbig klasse="text-[16px] font-medium" />
</button>

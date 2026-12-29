<script lang="ts">
  import { ExternalLink } from '@lucide/svelte';
  import { EB_ANWENDUNGEN, rueckkehrAdresse } from '../lib/enablebanking';
  import AdresseKopieren from './AdresseKopieren.svelte';
  import EbBild from './EbBild.svelte';
  import Schritt from './Schritt.svelte';

  // Erste Einrichtung bei Enable Banking. Die Beschriftungen in Anführungszeichen stehen dort genau so (Stand 12/2026).
  let { bank }: { bank: string } = $props();
  const adresse = rueckkehrAdresse();
</script>

<ol class="karte mb-6 space-y-7 p-4">
  <Schritt nr={1} titel="Adresse kopieren">
    Du brauchst sie gleich bei Enable Banking.
    <AdresseKopieren {adresse} label="Redirect-URL" />
  </Schritt>
  <Schritt nr={2} titel="Kostenlos anmelden und Anwendung anlegen">
    Wähle „Production“ und „Generate in the browser“. Als Namen trägst du „BankPocket“ ein, bei „Allowed redirect URLs“ die
    kopierte Adresse. Dann „Register“.
    <EbBild was="neu" {adresse} />
    <a class="knopf-sekundaer mt-3 w-full" href={EB_ANWENDUNGEN} target="_blank" rel="noopener noreferrer">
      <ExternalLink size={18} />Enable Banking öffnen
    </a>
    <p class="mt-3">Dabei lädt dein Browser eine Datei herunter, die auf .pem endet. Das ist dein Schlüssel.</p>
  </Schritt>
  <Schritt nr={3} titel="{bank} verknüpfen">
    Tippe bei der neuen Anwendung auf „Activate by linking accounts“ und melde dich bei {bank} (Deutschland) an. Ohne diesen
    Schritt findet BankPocket kein Konto.
  </Schritt>
  <Schritt nr={4} titel="Hier eintragen">
    Die Application-ID ist die lange Nummer in Klammern hinter dem Namen „BankPocket“. {bank} fragt dich danach noch einmal,
    diesmal für BankPocket.
  </Schritt>
</ol>

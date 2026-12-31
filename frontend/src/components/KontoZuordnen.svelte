<script lang="ts">
  import { Check, ChevronRight } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import { api } from '../lib/api';
  import { kasseNr } from '../lib/kasse';
  import { gehe } from '../lib/router.svelte';
  import { auth, fehler, kasse } from '../lib/store.svelte';
  import BankAvatar from './BankAvatar.svelte';
  import Sheet from './Sheet.svelte';

  // In einer gemeinsamen Kasse: Konten aus dem eigenen Bankzugang hierher liefern lassen
  let konten = $state<any[] | null>(null);
  let k = $state<any>(null);
  let offen = $state(false);
  let verlauf = $state('mitnehmen');
  let arbeitet = $state(false);
  const privat = $derived(auth.kassen.find((x) => !x.gemeinsam));

  const WAHL = [
    ['mitnehmen', 'Mitnehmen', 'Mit Kategorien, Notizen und Verträgen. Alle Mitglieder sehen sie.'],
    ['behalten', 'Privat behalten', 'Nur du siehst sie, und sie zählen weiter in deinen Auswertungen.'],
    ['loeschen', 'Löschen', 'Mit deinen Kategorien und Notizen. Das lässt sich nicht rückgängig machen.'],
  ];

  onMount(() => api('/kassen/auswahl').then((d) => (konten = d)).catch(fehler));

  async function zuordnen() {
    arbeitet = true;
    try {
      await api(`/kassen/${kasseNr()}/konten`, { body: { konto_id: k.id, verlauf } });
      offen = false;
      gehe('/'); // die Übersicht zeigt den laufenden Abruf
    } catch (e) {
      fehler(e);
    } finally {
      arbeitet = false;
    }
  }
</script>

<h2 class="abschnitt !pt-3">Aus deinem Bankzugang</h2>
{#if konten?.length}
  <div class="karte overflow-hidden">
    {#each konten as konto (konto.id)}
      <button class="zeile" onclick={() => ((k = konto), (verlauf = 'mitnehmen'), (offen = true))}>
        <BankAvatar quelle={konto.quelle} name={konto.name} />
        <span class="min-w-0 flex-1">
          <span class="block truncate text-[17px] font-medium">{konto.name}</span>
          {#if konto.iban_ende}<span class="text-[13px] text-muted">IBAN endet auf {konto.iban_ende}</span>{/if}
        </span>
        <ChevronRight size={20} class="text-faint" />
      </button>
    {/each}
  </div>
{/if}
{#if konten}
  <p class="mt-3 px-1 text-[14px] leading-relaxed text-muted">
    {konten.length ? 'Fehlt ein Konto?' : 'Hier ist noch kein Konto von dir.'} Verbinde die Bank zuerst in deiner eigenen Kasse, dein Zugang bleibt dort.
    <a class="font-medium text-accent" href="/?kasse={privat?.nr}#/konto-neu">Bank verbinden</a>
  </p>
{/if}

<Sheet bind:offen titel="„{k?.name}“ gemeinsam führen">
  {#if k}
    <p class="text-[15px] leading-relaxed text-muted">
      Neue Umsätze dieses Kontos kommen künftig nach „{kasse()?.name}“, alle Mitglieder sehen sie. In deiner eigenen Kasse wird das Konto ausgeblendet.
    </p>
    {#if k.buchungen}
      <h3 class="label mt-5">{k.buchungen === 1 ? '1 bisherige Buchung' : `${k.buchungen.toLocaleString('de-DE')} bisherige Buchungen`}</h3>
      <div class="karte overflow-hidden" role="radiogroup" aria-label="Bisherige Buchungen">
        {#each WAHL as [wert, titel, text] (wert)}
          <button type="button" class="zeile" role="radio" aria-checked={verlauf === wert} onclick={() => (verlauf = wert)}>
            <span class="min-w-0 flex-1 text-left">
              <span class="block text-[16px]">{titel}</span>
              <span class="block text-[13px] {wert === 'loeschen' && verlauf === wert ? 'text-warn' : 'text-muted'}">{text}</span>
            </span>
            <span class="grid size-6 shrink-0 place-items-center rounded-full {verlauf === wert ? 'bg-accent text-accent-ink' : 'border border-line'}">
              {#if verlauf === wert}<Check size={15} strokeWidth={3} />{/if}
            </span>
          </button>
        {/each}
      </div>
    {/if}
    <button class="knopf-primaer mt-4 w-full" disabled={arbeitet} onclick={zuordnen}>Gemeinsam führen</button>
  {/if}
</Sheet>

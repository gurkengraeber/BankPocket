<script lang="ts">
  import { onMount } from 'svelte';
  import TabBar from './components/TabBar.svelte';
  import Toast from './components/Toast.svelte';
  import { api } from './lib/api';
  import { inApp } from './lib/app';
  import { kasseFestlegen, kasseNr, kasseWechseln } from './lib/kasse';
  import { kategorienMerken } from './lib/kategorien';
  import { pushAbgleichen } from './lib/push';
  import { route } from './lib/router.svelte';
  import { nutzungBeobachten, nutzungNeu } from './lib/sperre';
  import { auth } from './lib/store.svelte';
  import Analysen from './pages/Analysen.svelte';
  import Bereich from './pages/Bereich.svelte';
  import Einrichten from './pages/Einrichten.svelte';
  import PasswortVergessen from './pages/PasswortVergessen.svelte';
  import Einladung from './pages/Einladung.svelte';
  import Gehalt from './pages/Gehalt.svelte';
  import Personen from './pages/Personen.svelte';
  import Sparen from './pages/Sparen.svelte';
  import Versicherungen from './pages/Versicherungen.svelte';
  import Buchungen from './pages/Buchungen.svelte';
  import Budgets from './pages/Budgets.svelte';
  import Einstellungen from './pages/Einstellungen.svelte';
  import Hinweise from './pages/Hinweise.svelte';
  import Kalender from './pages/Kalender.svelte';
  import Kasse from './pages/Kasse.svelte';
  import Kassen from './pages/Kassen.svelte';
  import Kategorien from './pages/Kategorien.svelte';
  import KontenSortieren from './pages/KontenSortieren.svelte';
  import KontoNeu from './pages/KontoNeu.svelte';
  import Login from './pages/Login.svelte';
  import Sperre from './pages/Sperre.svelte';
  import Uebersicht from './pages/Uebersicht.svelte';
  import Unklar from './pages/Unklar.svelte';
  import Verbinden from './pages/Verbinden.svelte';
  import Verbindung from './pages/Verbindung.svelte';
  import VertragDetail from './pages/VertragDetail.svelte';
  import Vertraege from './pages/Vertraege.svelte';

  /** Beim Öffnen und nach dem Entsperren */
  async function laden() {
    const neu = await api('/auth');
    if (!neu.sperre.gesperrt) {
      kasseFestlegen(neu.kassen);
      nutzungNeu();
      try {
        if (!neu.aktiv || neu.angemeldet) kategorienMerken(await api('/kategorien'));
      } catch {
        neu.angemeldet = false;
      }
    }
    Object.assign(auth, neu);
  }

  onMount(async () => {
    try {
      await laden();
    } catch {
      auth.angemeldet = false;
    }
    auth.geprueft = true;
    nutzungBeobachten(laden);
    // In der Android-App kann der Push-Dienst dem Handy inzwischen eine neue Adresse gegeben haben
    if (inApp && (!auth.aktiv || auth.angemeldet) && !auth.sperre.gesperrt) pushAbgleichen().catch(() => {});
    // Klick auf eine Push-Benachrichtigung: der Service Worker schickt das Ziel
    navigator.serviceWorker?.addEventListener('message', (e) => {
      if (typeof e.data?.navigate !== 'string') return;
      const ziel = e.data.navigate || '#/';
      if (e.data.kasse && e.data.kasse !== kasseNr()) kasseWechseln(e.data.kasse, ziel);
      else location.hash = ziel;
    });
  });

  const seite = $derived(route.teile[0] ?? '');
  const tab = $derived(seite === 'versicherungen' ? 'versicherungen' : ['vertraege', 'vertrag', 'kalender'].includes(seite) ? 'vertraege' : ['analysen', 'unklar', 'bereich'].includes(seite) ? 'analysen' : seite === 'sparen' ? 'sparen' : 'uebersicht');
  const ohneTabs = $derived(['verbinden', 'verbindung', 'konto-neu'].includes(seite));
  // Am PC nutzen diese Seiten die volle Breite mit Kacheln nebeneinander; alle anderen bleiben eine schmale Spalte
  const breit = $derived(['', 'vertraege', 'analysen', 'unklar', 'sparen', 'versicherungen'].includes(seite));
</script>

{#if !auth.geprueft}
  <div class="grid min-h-dvh place-items-center"><img src="/icon.svg" alt="" class="size-16 animate-pulse rounded-2xl" /></div>
{:else if seite === 'einladung'}
  <Einladung token={route.teile[1] ?? ''} />
{:else if auth.aktiv && !auth.passwort_gesetzt}
  <Einrichten />
{:else if auth.aktiv && !auth.angemeldet && seite === 'passwort-vergessen'}
  <PasswortVergessen />
{:else if auth.aktiv && !auth.angemeldet}
  <Login />
{:else if auth.aktiv && auth.sperre.gesperrt}
  <Sperre entsperrt={laden} />
{:else}
  <div class="lg:pl-60">
  <main class="mx-auto min-h-dvh max-w-[480px] pb-32 lg:pb-12 lg:pt-4 {breit ? 'lg:max-w-[1080px]' : 'lg:max-w-[600px]'}">
    {#key route.pfad}
      {#if seite === 'vertraege'}<Vertraege />
      {:else if seite === 'vertrag'}<VertragDetail id={Number(route.teile[1])} />
      {:else if seite === 'analysen'}<Analysen />
      {:else if seite === 'sparen'}<Sparen />
      {:else if seite === 'gehalt'}<Gehalt />
      {:else if seite === 'bereich'}<Bereich id={Number(route.teile[1])} />
      {:else if seite === 'versicherungen'}<Versicherungen />
      {:else if seite === 'konto'}<Buchungen konto={Number(route.teile[1])} />
      {:else if seite === 'gruppe'}<Buchungen gruppe={route.teile[1]} />
      {:else if seite === 'verbinden'}<Verbinden />
      {:else if seite === 'verbindung'}<Verbindung id={Number(route.teile[1])} neu={route.query.get('neu') === '1'} />
      {:else if seite === 'einstellungen'}<Einstellungen />
      {:else if seite === 'personen'}<Personen />
      {:else if seite === 'kassen'}<Kassen />
      {:else if seite === 'kasse'}<Kasse nr={Number(route.teile[1])} />
      {:else if seite === 'hinweise'}<Hinweise />
      {:else if seite === 'budgets'}<Budgets />
      {:else if seite === 'kalender'}<Kalender />
      {:else if seite === 'kategorien'}<Kategorien />
      {:else if seite === 'unklar'}<Unklar />
      {:else if seite === 'konten-sortieren'}<KontenSortieren />
      {:else if seite === 'konto-neu'}<KontoNeu />
      {:else}<Uebersicht />{/if}
    {/key}
  </main>
  </div>
  <TabBar aktiv={tab} nurBreit={ohneTabs} />
{/if}
<Toast />

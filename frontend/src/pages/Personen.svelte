<script lang="ts">
  import { Copy, Share2, UserPlus } from '@lucide/svelte';
  import { onMount } from 'svelte';
  import Header from '../components/Header.svelte';
  import Info from '../components/Info.svelte';
  import Laden from '../components/Laden.svelte';
  import Sheet from '../components/Sheet.svelte';
  import { api } from '../lib/api';
  import { zeitpunkt } from '../lib/format';
  import { auth, fehler, toast } from '../lib/store.svelte';

  type Person = { id: number; name: string; betreiber: boolean; aktiv: boolean; einladung_bis: string | null };
  let daten = $state<{ moeglich: boolean; personen: Person[] } | null>(null);
  let neuOffen = $state(false);
  let name = $state('');
  let eigenerName = $state('');
  let arbeitet = $state(false);
  let gewaehlt = $state<Person | null>(null);
  let personOffen = $state(false);
  let link = $state<{ name: string; url: string } | null>(null);
  let linkOffen = $state(false);

  const ich = $derived(daten?.personen.find((p) => p.betreiber));

  async function laden() {
    daten = await api('/personen');
  }
  onMount(() => laden().catch(fehler));

  function linkZeigen(fuer: string, token: string) {
    // Der Token steht hinter dem #: So landet er nicht in Protokollen von Servern
    link = { name: fuer, url: `${location.origin}/#/einladung/${token}` };
    neuOffen = personOffen = false;
    linkOffen = true;
  }

  async function machen(fn: () => Promise<void>) {
    arbeitet = true;
    try {
      await fn();
      await laden();
    } catch (e) {
      fehler(e);
    } finally {
      arbeitet = false;
    }
  }

  const anlegen = () =>
    machen(async () => {
      const r = await api('/personen', { body: { name, eigener_name: eigenerName || null } });
      if (auth.person && !auth.person.name) auth.person.name = eigenerName.trim();
      linkZeigen(name.trim(), r.token);
      name = eigenerName = '';
    });

  const neuerLink = (p: Person) =>
    machen(async () => {
      linkZeigen(p.name, (await api(`/personen/${p.id}/einladung`, { method: 'POST' })).token);
    });

  function entfernen(p: Person) {
    const frage = p.aktiv
      ? `${p.name} entfernen? Die Anmeldung wird gelöscht und Abrufe enden. Die Daten bleiben auf dem Server im Ordner data/kassen, bis du sie dort löschst.`
      : `Einladung für ${p.name} zurückziehen?`;
    if (!confirm(frage)) return;
    machen(async () => {
      await api(`/personen/${p.id}`, { method: 'DELETE' });
      personOffen = false;
      toast(p.aktiv ? `${p.name} entfernt` : 'Einladung zurückgezogen');
    });
  }

  async function kopieren() {
    try {
      await navigator.clipboard.writeText(link!.url);
      toast('Link kopiert');
    } catch {
      // ohne HTTPS gibt es keine Zwischenablage: Link markieren, damit man ihn selbst kopieren kann
      document.querySelector<HTMLInputElement>('#einladungslink')?.select();
      toast('Link ist markiert, bitte selbst kopieren');
    }
  }
</script>

<div class="px-4">
  <Header titel="Personen" zurueckZu="#/einstellungen" />
  {#if !daten}
    <Laden />
  {:else}
    <div class="karte overflow-hidden">
      {#each daten.personen as p (p.id)}
        {#snippet inhalt()}
          <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-[17px] font-semibold text-muted">
            {(p.name || 'Du').slice(0, 1).toUpperCase()}
          </span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[17px]">{p.name || 'Du'}</span>
            <span class="text-[13px] {p.aktiv || p.einladung_bis ? 'text-muted' : 'text-warn'}">
              {p.betreiber ? 'Betreibt diesen Server' : p.einladung_bis ? `Link gilt bis ${zeitpunkt(p.einladung_bis)}` : p.aktiv ? 'Hat eigene Konten' : 'Einladung abgelaufen'}
            </span>
          </span>
        {/snippet}
        {#if p.betreiber}
          <div class="zeile">{@render inhalt()}</div>
        {:else}
          <button class="zeile" onclick={() => ((gewaehlt = p), (personOffen = true))}>{@render inhalt()}</button>
        {/if}
      {/each}
    </div>
    {#if daten.moeglich}
      <button class="knopf-primaer mt-4 w-full" onclick={() => (neuOffen = true)}><UserPlus size={18} /> Person einladen</button>
      <p class="mt-4 flex items-center justify-between gap-2 px-1 text-[13px] text-muted">
        Jede Person sieht nur ihre eigenen Konten.
        <Info label="Was du als Betreiber sehen kannst" text="In der App bleiben die Kassen getrennt. Auf dem Server liegen aber alle Datenbanken und Schlüssel, du könntest sie dort lesen. Das steht auch auf der Einladungsseite." />
      </p>
    {:else}
      <p class="mt-4 px-1 text-[14px] text-muted">Weitere Personen brauchen eine Anmeldung. Sie ist in der .env mit BANKPOCKET_AUTH=aus ausgeschaltet.</p>
    {/if}
  {/if}
</div>

<Sheet bind:offen={neuOffen} titel="Person einladen">
  <form class="space-y-4" onsubmit={(e) => { e.preventDefault(); anlegen(); }}>
    <div>
      <label class="label" for="p-name">Name der Person</label>
      <input id="p-name" class="feld" maxlength="60" autocomplete="off" bind:value={name} />
    </div>
    {#if ich && !ich.name}
      <div>
        <label class="label" for="p-eigener">Dein Name, damit meldest du dich künftig an</label>
        <input id="p-eigener" class="feld" maxlength="60" autocomplete="off" bind:value={eigenerName} />
      </div>
    {/if}
    <button class="knopf-primaer w-full" disabled={arbeitet || !name.trim() || (!!ich && !ich.name && !eigenerName.trim())}>Link erstellen</button>
  </form>
</Sheet>

<Sheet bind:offen={personOffen} titel={gewaehlt?.name ?? ''}>
  {#if gewaehlt}
    {@const p = gewaehlt}
    <div class="space-y-3">
      <button class="knopf-sekundaer w-full" disabled={arbeitet} onclick={() => neuerLink(p)}>{p.aktiv ? 'Passwort vergessen: neuer Link' : 'Neuen Link erstellen'}</button>
      <button class="knopf-sekundaer w-full !text-neg" disabled={arbeitet} onclick={() => entfernen(p)}>{p.aktiv ? 'Person entfernen' : 'Einladung zurückziehen'}</button>
    </div>
  {/if}
</Sheet>

<Sheet bind:offen={linkOffen} titel="Link für {link?.name ?? ''}">
  {#if link}
    <p class="text-[15px] text-muted">Er gilt einmal und 24 Stunden lang. Schick ihn nur {link.name}.</p>
    <input id="einladungslink" class="feld mt-4 !text-[14px]" readonly aria-label="Einladungslink" value={link.url} onfocus={(e) => e.currentTarget.select()} />
    <div class="mt-4 flex gap-2">
      {#if 'share' in navigator}
        <button class="knopf-sekundaer flex-1" onclick={() => navigator.share({ title: 'BankPocket', url: link!.url }).catch(() => {})}><Share2 size={18} /> Teilen</button>
      {/if}
      <button class="knopf-primaer flex-1" onclick={kopieren}><Copy size={18} /> Kopieren</button>
    </div>
    <p class="mt-4 text-[13px] leading-relaxed text-muted">{link.name} muss diese Adresse erreichen können, also im selben WLAN oder über Tailscale.</p>
  {/if}
</Sheet>

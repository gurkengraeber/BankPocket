<script lang="ts">
  import { EllipsisVertical } from '@lucide/svelte';

  // Nachgezeichnete Ausschnitte der Seite von Enable Banking (in deren Farben, daher immer hell). Was anzutippen oder
  // auszufüllen ist, hat einen kräftigen Rahmen.
  let { was, adresse = '' }: { was: 'menue' | 'felder' | 'neu'; adresse?: string } = $props();
  const kurz = $derived(adresse.replace('https://', ''));
  const TEXT = {
    menue: 'Bild: Die drei Punkte stehen links vor dem Namen BankPocket, im Menü steht Edit.',
    felder: 'Bild: Die neue Adresse steht im zweiten Feld unter der alten, darunter der Knopf Save.',
    neu: 'Bild: Production ist gewählt, darunter die Felder für Name und Redirect-URL und der Knopf Register.',
  };
</script>

{#snippet hier(text: string)}
  <span class="inline-block rounded-md bg-[#1a5238] px-3 py-1.5 font-medium text-white outline-3 outline-offset-2 outline-[#1f5fd0]">{text}</span>
{/snippet}

<div role="img" aria-label={TEXT[was]} class="mt-3 select-none overflow-hidden rounded-xl border border-line bg-white p-3 text-[12px] leading-snug text-[#333]">
  {#if was === 'menue'}
    <div class="flex items-center gap-2">
      <span class="grid size-8 shrink-0 place-items-center rounded-md outline-3 outline-[#1f5fd0]"><EllipsisVertical size={18} /></span>
      <span class="text-[15px] font-bold">BankPocket</span>
      <span class="min-w-0 truncate text-[#777]">(1a2b…)</span>
      <span class="ml-auto rounded bg-[#8bc53f] px-1.5 py-0.5 text-[11px] font-bold">Active</span>
    </div>
    <div class="ml-4 mt-3 w-28 rounded-md border border-[#ddd] p-1.5 shadow-md">
      <span class="block rounded px-2 py-1 font-medium outline-3 outline-[#1f5fd0]">Edit</span>
    </div>
  {:else if was === 'felder'}
    <div class="rounded-md border border-[#ddd] px-2.5 py-2">BankPocket</div>
    <div class="mt-3 space-y-1 rounded-md px-2.5 py-2 outline-3 outline-[#1f5fd0]">
      <div class="truncate text-[#777]">https://localhost/api/…</div>
      <div class="truncate font-bold">https://{kurz}</div>
    </div>
    <div class="mt-3 truncate rounded-md border border-[#ddd] px-2.5 py-2 text-[#999]">Allowed widget origins (one per line)</div>
    <div class="mb-1 mt-3">{@render hier('Save')}</div>
  {:else}
    <div class="flex gap-4">
      <span class="text-[#777]">○ Sandbox</span>
      <span class="rounded px-1 font-bold outline-3 outline-offset-2 outline-[#1f5fd0]">● Production</span>
    </div>
    <div class="mt-3 truncate font-bold">● Generate in the browser …</div>
    <div class="mt-3 rounded-md border border-[#ddd] px-2.5 py-2 font-bold">BankPocket</div>
    <div class="mt-3 truncate rounded-md px-2.5 py-2 font-bold outline-3 outline-[#1f5fd0]">https://{kurz}</div>
    <div class="mb-1 mt-3">{@render hier('Register')}</div>
  {/if}
</div>

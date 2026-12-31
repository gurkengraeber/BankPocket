<script lang="ts">
  import { Check } from '@lucide/svelte';
  import PersonAvatar from './PersonAvatar.svelte';

  let { personen, gewaehlt = $bindable([]) }: { personen: { id: number; name: string }[]; gewaehlt: number[] } = $props();
  const umschalten = (id: number) => (gewaehlt = gewaehlt.includes(id) ? gewaehlt.filter((x) => x !== id) : [...gewaehlt, id]);
</script>

<div class="karte overflow-hidden">
  {#each personen as p (p.id)}
    <button type="button" class="zeile" aria-pressed={gewaehlt.includes(p.id)} onclick={() => umschalten(p.id)}>
      <PersonAvatar id={p.id} name={p.name} />
      <span class="min-w-0 flex-1 truncate text-[17px]">{p.name}</span>
      <span class="grid size-6 place-items-center rounded-full {gewaehlt.includes(p.id) ? 'bg-accent text-accent-ink' : 'border border-line'}">
        {#if gewaehlt.includes(p.id)}<Check size={15} strokeWidth={3} />{/if}
      </span>
    </button>
  {/each}
</div>

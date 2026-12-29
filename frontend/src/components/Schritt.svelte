<script lang="ts">
  import type { Snippet } from 'svelte';

  // Ein Schritt einer Anleitung: Nummer, was zu tun ist, darunter Bild oder Knopf
  let { nr, titel, children }: { nr: number; titel: string; children: Snippet } = $props();
</script>

<li class="flex gap-3">
  <span class="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft text-[14px] font-bold text-accent">{nr}</span>
  <div class="min-w-0 flex-1 text-[14px] leading-relaxed text-muted">
    <h3 class="mb-1 text-[17px] font-semibold leading-snug text-text">{titel}</h3>
    {@render children()}
  </div>
</li>

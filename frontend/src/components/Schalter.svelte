<script lang="ts">
  // Nur das Aussehen: Der Knopf darum herum trägt Beschriftung, Klick und aria-pressed
  let { an }: { an: boolean } = $props();
</script>

<span class="relative h-7 w-12 shrink-0 rounded-full transition-colors {an ? 'bg-accent' : 'bg-spur'}">
  <span class="absolute top-0.5 size-6 rounded-full bg-white shadow transition-all {an ? 'left-[22px]' : 'left-0.5'}"></span>
</span>

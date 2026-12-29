<script lang="ts">
  import { User } from '@lucide/svelte';

  // Profilbild, sonst der Anfangsbuchstabe. vorschau: ein gerade gewähltes, noch nicht gespeichertes Bild
  let { id = 0, name = '', bild = null, vorschau = null, groesse = 44 }:
    { id?: number; name?: string; bild?: string | null; vorschau?: string | null; groesse?: number } = $props();
  const adresse = $derived(vorschau ?? (bild ? `/api/personen/${id}/bild?v=${bild}` : null));
</script>

{#if adresse}
  <img src={adresse} alt="" class="shrink-0 rounded-full object-cover" style="width:{groesse}px;height:{groesse}px" />
{:else}
  <span
    class="grid shrink-0 place-items-center rounded-full bg-card-hi font-semibold text-muted"
    style="width:{groesse}px;height:{groesse}px;font-size:{groesse * 0.4}px"
    aria-hidden="true"
  >
    {#if name.trim()}{name.trim().slice(0, 1).toUpperCase()}{:else}<User size={groesse * 0.45} />{/if}
  </span>
{/if}

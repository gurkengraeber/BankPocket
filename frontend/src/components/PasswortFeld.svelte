<script lang="ts">
  import { Eye, EyeOff } from '@lucide/svelte';

  let { wert = $bindable(''), id, label, neu = false }: { wert: string; id: string; label: string; neu?: boolean } = $props();
  let sichtbar = $state(false);
</script>

<div>
  <label class="label" for={id}>{label}</label>
  <div class="relative">
    <input {id} class="feld !pr-14" type={sichtbar ? 'text' : 'password'} autocomplete={neu ? 'new-password' : 'current-password'}
      autocapitalize="off" spellcheck="false" bind:value={wert} />
    <button type="button" class="absolute inset-y-0 right-1 grid w-12 place-items-center text-muted" onclick={() => (sichtbar = !sichtbar)}
      aria-label={sichtbar ? 'Passwort verbergen' : 'Passwort anzeigen'}>
      {#if sichtbar}<EyeOff size={20} />{:else}<Eye size={20} />{/if}
    </button>
  </div>
</div>

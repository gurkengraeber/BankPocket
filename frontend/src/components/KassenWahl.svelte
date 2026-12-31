<script lang="ts">
  import { Check, Settings, User, Users } from '@lucide/svelte';
  import { kasseWechseln } from '../lib/kasse';
  import { auth, kasse } from '../lib/store.svelte';
  import Sheet from './Sheet.svelte';

  let { offen = $bindable(false) }: { offen: boolean } = $props();
</script>

<Sheet bind:offen titel="Kasse wechseln">
  <div class="karte overflow-hidden">
    {#each auth.kassen as k (k.nr)}
      <button class="zeile" aria-current={k.nr === kasse()?.nr} onclick={() => (k.nr === kasse()?.nr ? (offen = false) : kasseWechseln(k.nr))}>
        <span class="grid size-11 shrink-0 place-items-center rounded-[14px] bg-card-hi text-text">
          {#if k.gemeinsam}<Users size={21} />{:else}<User size={21} />{/if}
        </span>
        <span class="min-w-0 flex-1 truncate text-[17px]">{k.name}</span>
        {#if k.nr === kasse()?.nr}<Check size={20} class="text-accent" />{/if}
      </button>
    {/each}
  </div>
  <a class="knopf-sekundaer mt-4 w-full" href="#/kassen" onclick={() => (offen = false)}><Settings size={18} /> Gemeinsame Kassen verwalten</a>
</Sheet>

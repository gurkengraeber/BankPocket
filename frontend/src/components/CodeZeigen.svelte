<script lang="ts">
  import { Copy, Download } from '@lucide/svelte';
  import { toast } from '../lib/store.svelte';

  // Der Wiederherstellungscode wird nur dieses eine Mal gezeigt
  let { code, weiter, knopf = 'Ich habe den Code gespeichert' }: { code: string; weiter: () => void; knopf?: string } = $props();
  let feld: HTMLElement;

  async function kopieren() {
    try {
      await navigator.clipboard.writeText(code);
      toast('Code kopiert');
    } catch {
      // ohne HTTPS gibt es keine Zwischenablage
      getSelection()?.selectAllChildren(feld);
      toast('Code ist markiert, bitte selbst kopieren');
    }
  }

  function sichern() {
    const a = document.createElement('a');
    a.href = `data:text/plain;charset=utf-8,${encodeURIComponent(`BankPocket Wiederherstellungscode\n${code}\n\nAuf der Anmeldeseite unter „Passwort vergessen?“ eingeben. Er gilt einmal.\n`)}`;
    a.download = 'bankpocket-wiederherstellungscode.txt';
    a.click();
  }
</script>

<p class="text-[15px] leading-relaxed text-muted">
  Damit setzt du ein neues Passwort, falls du deines vergisst. Der Code wird nur jetzt angezeigt. Bewahre ihn an einem sicheren Ort auf.
</p>
<div bind:this={feld} class="mt-4 rounded-2xl bg-card-hi px-3 py-4 text-center font-mono text-[17px] font-semibold tracking-wide">{code}</div>
<div class="mt-3 flex gap-2">
  <button type="button" class="knopf-sekundaer flex-1" onclick={kopieren}><Copy size={18} /> Kopieren</button>
  <button type="button" class="knopf-sekundaer flex-1" onclick={sichern}><Download size={18} /> Als Datei</button>
</div>
<button type="button" class="knopf-primaer mt-6 w-full" onclick={weiter}>{knopf}</button>

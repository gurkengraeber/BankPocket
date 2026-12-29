<script lang="ts">
  import { Info } from '@lucide/svelte';

  // Nebensächliche Erklärung hinter einem i: antippen zeigt sie, ein Tipp daneben oder Scrollen schließt sie
  let { text, label = 'Erklärung' }: { text: string; label?: string } = $props();
  const id = $props.id();
  let knopf = $state<HTMLButtonElement>();
  let blase = $state<HTMLDivElement>();
  let offen = $state(false);
  let lage = $state('');

  function vorher(e: ToggleEvent) {
    if (e.newState !== 'open' || !knopf) return;
    const r = knopf.getBoundingClientRect();
    const breite = Math.min(320, window.innerWidth - 32);
    const links = Math.min(Math.max(16, r.left + r.width / 2 - breite / 2), window.innerWidth - breite - 16);
    // in der unteren Hälfte nach oben aufklappen, damit nichts aus dem Bild ragt
    const hoehe = r.top > window.innerHeight / 2 ? `bottom:${window.innerHeight - r.top + 4}px` : `top:${r.bottom + 4}px`;
    lage = `width:${breite}px;left:${links}px;${hoehe}`;
  }

  $effect(() => {
    if (!offen) return;
    const zu = () => blase?.hidePopover();
    window.addEventListener('scroll', zu, { capture: true, passive: true });
    return () => window.removeEventListener('scroll', zu, { capture: true });
  });
</script>

<button bind:this={knopf} type="button" popovertarget={id} class="-my-2 inline-grid size-9 shrink-0 place-items-center rounded-full align-middle text-muted active:bg-card-hi" aria-label={label}>
  <Info size={17} />
</button>
<div
  bind:this={blase}
  {id}
  popover="auto"
  class="fixed inset-auto m-0 rounded-2xl bg-text px-4 py-3 text-left text-[14px] font-normal leading-relaxed tracking-normal text-bg"
  style={lage}
  onbeforetoggle={vorher}
  ontoggle={(e) => (offen = e.newState === 'open')}
>
  {text}
</div>

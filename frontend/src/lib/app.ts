// Die Android-App (Ordner android/) zeigt diese Oberfläche an und stellt ihr window.BankPocketApp bereit. Darüber läuft,
// was ein eingebetteter Browser nicht kann: Push. Gegenstück: befehl() in MainActivity.kt.

type Bruecke = { postMessage(text: string): void; onmessage: ((e: { data: string }) => void) | null };
type Abo = { endpoint: string; keys: { p256dh: string; auth: string } };
type Antwort = { id: number; fehler: string | null; erlaubt: boolean; abo: Abo | null };

const bruecke: Bruecke | undefined = (window as any).BankPocketApp;
export const inApp = !!bruecke;

let letzte = 0;
const offen = new Map<number, (a: Antwort) => void>();
if (bruecke) {
  bruecke.onmessage = (e) => {
    const a: Antwort = JSON.parse(e.data);
    offen.get(a.id)?.(a);
    offen.delete(a.id);
  };
}

export async function appBefehl(befehl: 'push-stand' | 'push-an' | 'push-aus', vapid?: string): Promise<Antwort> {
  const id = ++letzte;
  const a = await new Promise<Antwort>((fertig) => {
    offen.set(id, fertig);
    bruecke!.postMessage(JSON.stringify({ id, befehl, vapid }));
  });
  if (a.fehler) throw new Error(a.fehler);
  return a;
}

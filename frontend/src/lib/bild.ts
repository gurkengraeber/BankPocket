import { api } from './api';

const KANTE = 320;

/** Foto quadratisch zuschneiden und verkleinern. So verlässt auch kein Aufnahmeort (EXIF) das Gerät. */
export async function zuschneiden(datei: File): Promise<Blob> {
  const bild = await createImageBitmap(datei).catch(() => {
    throw new Error('Dieses Bild lässt sich nicht öffnen. Nimm am besten ein JPEG oder PNG.');
  });
  const seite = Math.min(bild.width, bild.height);
  const leinwand = document.createElement('canvas');
  leinwand.width = leinwand.height = KANTE;
  const stift = leinwand.getContext('2d')!;
  stift.fillStyle = '#fff'; // JPEG kennt keine Durchsicht
  stift.fillRect(0, 0, KANTE, KANTE);
  stift.drawImage(bild, (bild.width - seite) / 2, (bild.height - seite) / 2, seite, seite, 0, 0, KANTE, KANTE);
  bild.close();
  return new Promise((fertig, fehler) =>
    leinwand.toBlob((b) => (b ? fertig(b) : fehler(new Error('Dieses Bild lässt sich nicht verkleinern.'))), 'image/jpeg', 0.85));
}

/** Logo verkleinern, ohne etwas abzuschneiden. PNG, damit Durchsichtiges durchsichtig bleibt. */
export async function logoVerkleinern(datei: File): Promise<Blob> {
  const bild = await createImageBitmap(datei).catch(() => {
    throw new Error('Dieses Bild lässt sich nicht öffnen. Nimm am besten ein PNG oder JPEG.');
  });
  const faktor = Math.min(1, 192 / Math.max(bild.width, bild.height));
  const leinwand = document.createElement('canvas');
  leinwand.width = Math.max(1, Math.round(bild.width * faktor));
  leinwand.height = Math.max(1, Math.round(bild.height * faktor));
  leinwand.getContext('2d')!.drawImage(bild, 0, 0, leinwand.width, leinwand.height);
  bild.close();
  return new Promise((fertig, fehler) =>
    leinwand.toBlob((b) => (b ? fertig(b) : fehler(new Error('Dieses Bild lässt sich nicht verkleinern.'))), 'image/png'));
}

/** Als data:-Adresse, weil die Sicherheitsregeln der Seite (CSP) keine blob:-Bilder zulassen. */
export function alsAdresse(b: Blob): Promise<string> {
  return new Promise((fertig, fehler) => {
    const leser = new FileReader();
    leser.onload = () => fertig(leser.result as string);
    leser.onerror = () => fehler(leser.error);
    leser.readAsDataURL(b);
  });
}

export async function bildHochladen(b: Blob): Promise<string> {
  const form = new FormData();
  form.append('datei', b, 'bild.jpg');
  return (await api('/profil/bild', { method: 'PUT', form })).bild;
}

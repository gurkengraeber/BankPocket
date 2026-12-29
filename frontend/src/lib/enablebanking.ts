export const EB_ANWENDUNGEN = 'https://enablebanking.com/cp/applications';
/** Leitet nach der Freigabe zu einem BankPocket ohne HTTPS weiter (docs/webseite/rueckkehr, WEITERLEITUNG im Backend). */
export const WEITERLEITUNG = 'https://gurkengraeber.github.io/BankPocket/rueckkehr/';

/** Diese Redirect-URL muss bei Enable Banking stehen, damit es nach der Freigabe von selbst weitergeht (nimmt nur https). */
export const rueckkehrAdresse = () =>
  location.protocol === 'https:' ? `${location.origin}/api/enablebanking/callback` : WEITERLEITUNG;

/** Steht sie dort schon? BankPocket fragt bei jedem Abruf nach; vor dem ersten ist es unbekannt (null). */
export const rueckkehrEingetragen = (v: { redirect_urls?: string[] | null }) =>
  !!v.redirect_urls?.some((u) => u.replace(/\/$/, '') === rueckkehrAdresse().replace(/\/$/, ''));

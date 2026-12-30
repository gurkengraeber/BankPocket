# Buchungen und Kategorien

## Wie BankPocket einordnet

Alles läuft auf deinem Server, eine KI brauchst du nicht:

1. **Deine Regeln und Korrekturen** haben immer Vorrang.
2. **Ähnliche Händler**, die du schon eingeordnet hast, erkennt BankPocket auch mit Filialnummer oder Ort im Namen.
3. **Die Händlerliste** kennt rund 2.700 Marken und viele Stichworte.
4. **Eine KI** hilft bei unbekannten Händlern, [wenn du sie einrichtest](#kategorien-mit-ki).

## Unklare Buchungen

*Einstellungen → Unklare Buchungen zuordnen*. Du wählst je Händler einmal eine Kategorie. Farbig sind Vorschläge.

- Ein Tipp auf den Händler zeigt die Buchungen dahinter.
- *Ausblenden* fragt nach diesem Empfänger nicht mehr. In den Auswertungen zählt er weiter mit.
- Unter „Mögliche Umbuchungen“ fragt BankPocket, ob zwei Buchungen zusammengehören.

## Eine Buchung ändern

Tippe auf eine Buchung, um Kategorie, Tags, Notiz oder den Vertrag zu ändern. Suchen kannst du nach Text, Kategorie und Tag.

Ein Tipp auf das Logo öffnet *Logo ändern*: Anbieter suchen, Internetadresse angeben, ein Bild hochladen oder das Symbol der
Kategorie zeigen. Die Wahl gilt für alle Buchungen dieses Empfängers.

## Umbuchungen

Überweisungen zwischen deinen eigenen Konten zählen weder als Ausgabe noch als Einnahme. BankPocket erkennt sie, wenn beide
Konten verbunden sind. Für die übrigen trägst du unter *Einstellungen → Umbuchungen* deinen Namen ein oder schaltest an der Buchung
*Umbuchung* ein.

## Rückzahlungen und Auslagen

| Fall | Schalter an der Buchung | Wirkung |
|---|---|---|
| Der Laden erstattet dir Geld, oder jemand zahlt seinen Teil | *Rückzahlung* und Kategorie wählen | Der Eingang mindert die Ausgaben der Kategorie |
| Du legst etwas aus und bekommst alles zurück | *Nicht berücksichtigen*, bei beiden Buchungen | Beide zählen nirgends mit |
| Der Anbieter eines Vertrags erstattet etwas | auf der Vertragsseite *Rückzahlung eintragen*, dann *Nein, nur diese* | Der Vertrag kostet entsprechend weniger |
| Jemand zahlt regelmäßig seinen Teil eines Vertrags | auf der Vertragsseite *Rückzahlung eintragen*, dann [*Ja, regelmäßig*](Verträge-und-Versicherungen#geteilte-verträge) | Am Vertrag steht dein Anteil, neue Eingänge kommen von selbst dazu |

### Dauerhaft nicht berücksichtigen

Soll Geld von jemandem nirgends mitzählen, zum Beispiel weil du beim Vertrag schon einen festen Anteil gewählt hast? Schalte bei einer der Buchungen *Nicht berücksichtigen* ein und wähle
darunter *Jeden Betrag* oder nur genau diesen. Das gilt dann für vorhandene und neue Buchungen von derselben Person oder Firma. Einzelne
kannst du wieder mitzählen lassen. Die Regel löschst du an der Buchung oder unter *Kategorien und Regeln*.

## Eigene Kategorien und Regeln

*Einstellungen → Kategorien und Regeln*:

- Eigene Kategorien anlegen, umbenennen und löschen
- Symbole ändern, auch bei den eingebauten
- **Unterkategorien** anlegen, zum Beispiel „Bäcker“ unter „Lebensmittel“. Sie zählen bei der Oberkategorie mit
- **Regeln** pflegen: Ein Stichwort führt immer zur selben Kategorie, auch bei vorhandenen Buchungen

## Kategorien mit KI

Die KI ist freiwillig. Sie nimmt dir bei unbekannten Händlern Arbeit ab und beantwortet
[Fragen zu deinen Buchungen](Analysen-und-Sparen#frage-zu-deinen-buchungen).

**Mistral:** Hinterlege unter *Einstellungen → Kategorien mit KI* einen API-Schlüssel von console.mistral.ai. Der erste Lauf kostet
wenige Cent, danach sind es meist unter 10 Cent im Monat.

**Eigene oder lokale KI:** Wähle „Eigener Dienst (OpenAI-kompatibel)“ und trage Adresse und Modell ein, für Ollama im Heimnetz zum
Beispiel `http://192.168.1.10:11434/v1`. Läuft BankPocket in Docker, nimm die Adresse des Rechners und nicht `localhost`. Kleine
Modelle ordnen ungenauer ein.

**Was gesendet wird:** Händlername, gekürzter Verwendungszweck und die Liste deiner Kategorien. IBAN, Beträge und Kontostände
bleiben bei dir, Überweisungen an Privatpersonen auch. Ausnahme: *Von der KI erkennen lassen* an einer Buchung schickt genau diese
eine, auch mit privatem Namen. Nennt ein Händler im Verwendungszweck andere Namen, können sie mitgehen. Wer das nicht will, nimmt eine lokale KI.

# Funktionen im Detail

Was BankPocket wie rechnet und wo du es findest – zum Nachschlagen. Einrichtung und Betrieb stehen in der
[README](../README.md).

- **Konten ausblenden**: Konto öffnen → „Konto bearbeiten“ → „Konto ausblenden“. Das Konto verschwindet aus der
  Übersicht und zählt nicht mehr zur Summe; Buchungen und Abrufe bleiben. Zurück über „ausgeblendete Konten
  anzeigen“ ganz unten in der Übersicht. Löschen dagegen nimmt alle Buchungen des Kontos mit – und damit die
  Verträge, die daran hingen.
- **Andere Währungen**: Konten und Buchungen in Dollar, Pfund oder Franken stehen in ihrer Währung da. Neben der Summe steht
  „dazu 100,00 $“. In Summen, Auswertungen, Budgets und Verträgen zählt nur Euro, umgerechnet wird nicht. Ein CSV-Konto
  übernimmt die Währung der Datei. Stehen mehrere darin, behält jede Buchung ihre eigene.
- **Was kostet ein Vertrag im Jahr?** In der Vertragsliste steht unter dem Betrag der aufs Jahr gerechnete Wert.
  Die Vertragsseite zeigt beides: „Im Jahr“ (aktueller Betrag, hochgerechnet) und „Gezahlt in 12 Monaten“
  (tatsächlich gebucht); neben „Zahlungen“ steht die Summe aller zugeordneten Zahlungen.
- **Kursverlauf im Depot**: ING und Consorsbank nennen nur den heutigen Kurs. Ist Trade Republic verbunden, holt
  dessen Abruf den Jahresverlauf für die Wertpapiere der anderen Depots mit – soweit Trade Republic sie kennt.
- **Wenn die Bank ablehnt**: Bei Banken über FinTS steht hinter der Fehlermeldung die „Meldung der Bank“ mit deren
  Fehlernummer und Text.
- **Abruf unvollständig**: Eine Bank über FinTS hat nur einen Teil geliefert, etwa den Kontostand, aber keine Umsätze.
  Was fehlt, steht in der Übersicht und auf der Seite der Verbindung. Der nächste Abruf versucht es wieder.
- **„Schon vorhanden?“ beim CSV-Import**: Gibt es im Konto am selben Tag schon eine Buchung über denselben Betrag und ist
  nicht klar, ob es dieselbe ist, wählst du aus, was dazukommt. Ohne Auswahl bleibt alles, wie es ist. Darunter steht jede
  vorhandene, die es sein könnte. Unterscheiden sich Währung oder Mandatsreferenz, sind es zwei Buchungen.
- **„Doppelte Buchungen?“ unter „Unklare Buchungen“**: Holt ein Abruf Umsätze, die du schon per CSV geladen hast, oder führst
  du zwei Konten zusammen, verbindet BankPocket nur eindeutige Paare. Ist nicht klar, ob es dieselbe Buchung ist, fragt es nach.
  „Ja, dieselbe“ behält die schon vorhandene mit Kategorie und Notiz, „Nein, zwei“ lässt beide stehen oder fragt nach der
  nächsten, die es sein könnte. Bis zur Antwort zählen beide.
- **„Depotübersicht unvollständig“**: Fehlt in der CSV-Datei bei einem Wertpapier Stückzahl oder Wert, wird erst nach deiner
  Bestätigung importiert, denn die Datei ersetzt den Bestand. Ein Depot behält seine Währung: Eine Datei in einer anderen
  wird abgelehnt.
- **Zum Startbildschirm**: Auf dem Handy erscheint in der Übersicht unten ein kleiner Hinweis (einmal wegtippen,
  dann bleibt er weg), der Knopf steht weiter in den Einstellungen. Ohne HTTPS legt der Browser nur eine
  Verknüpfung an; als echte App (eigenes Fenster, Push) lässt sich BankPocket erst über HTTPS installieren.
- **Aktueller Monat** (Gehaltskarte in der Übersicht antippen): der Gehaltsmonat vom letzten bis zum nächsten
  Gehalt in vier Zeilen – Einnahmen, Verträge, Sparen, sonstige Ausgaben – und was frei verfügbar bleibt. Bei
  Verträgen und Sparplänen zählt auch, was bis zum Gehalt noch abgeht; jede Zeile führt zu den Buchungen. Das
  durchgestrichene Auge nimmt eine Buchung aus der Rechnung („nicht berücksichtigt“, z. B. Auslagen). Darunter
  „Übrig in früheren Monaten“: was in den Gehaltsmonaten davor übrig blieb.
- **„Prognose für …“**: Frei verfügbar minus dein übliches Tempo bis zum nächsten Gehalt. Das Tempo sind die
  Ausgaben der letzten 90 Tage ohne Verträge und Sparen, abzüglich dessen, was nebenbei hereinkam (Erstattungen,
  Rückzahlungen von Freunden). Ein Minus heißt: Im üblichen Tempo reicht das Gehalt nicht bis zum nächsten.
- **Vertragsdaten und Kündigen**: Auf der Seite eines Vertrags trägst du Art, Laufzeit, Kündigungsfrist,
  Verlängerung, Vertragsnummer und eine Notiz ein. BankPocket rechnet daraus den letzten Kündigungstermin (ist er
  verpasst und der Vertrag verlängert sich, den der nächsten Runde). Mit „An die Kündigung erinnern“ kommt 30, 7 und 1 Tag
  vorher ein Hinweis; ohne Laufzeit (jederzeit kündbar) sofort.
- **Versicherungen** (eigener Reiter, am Handy „Versichert“): alle bestätigten Verträge der Kategorie „Versicherung“
  in einer Liste, jede mit ihren Kosten **pro Monat** – egal ob monatlich oder jährlich abgebucht wird. Oben die
  Summe und der nächste Kündigungstermin. Je Vertrag: die Art (aus den
  30 verbreitetsten, auch mehrere), **verwaltet über** (direkt, Makler, App wie Clark oder Getsafe, Vergleichsportal,
  Arbeitgeber, Bank, Verband – mit Namen), wer versichert ist, Selbstbeteiligung und ein Link „Schaden melden“
  (Telefon oder Adresse). Filtern nach Verwaltungsweg; darunter die Merkliste
  üblicher Versicherungen, die nicht erfasst sind.
- **Geteilte Verträge**: In den Vertragsdaten unter „Wer zahlt?“ deinen Anteil wählen (WG-Miete, Familien-Abo).
  Dann zählt überall nur dein Teil: Vertragsübersicht, Versicherungen, Analysen, Budgets, Sparquote und „frei
  verfügbar“; an der Buchung steht „dein Anteil“. Kommt das Geld der anderen auf dein Konto, ist die regelmäßige Rückzahlung
  (nächster Punkt) einfacher. **Wichtig**, wenn du beim festen Anteil bleibst: Was die anderen dir dafür überweisen, bei der
  Buchung auf „Nicht berücksichtigen“ stellen, auf Wunsch gleich für alle künftigen – sonst zählt es zusätzlich als Einnahme. (Ohne eingetragenen Anteil
  geht es auch andersherum: den Eingang als „Rückzahlung“ in derselben Kategorie markieren.) Wer den Ausgleich über
  Splitwise führt, trägt dort nichts doppelt ein.
- **Regelmäßige Rückzahlung am Vertrag**: Auf der Vertragsseite „Rückzahlung eintragen“, den Eingang antippen und „Ja, regelmäßig“
  wählen. Die Seite zeigt dann Kosten, Rückzahlung und „Dein Anteil“, und überall zählt nur dieser Teil. Erkannt werden frühere
  und künftige Eingänge am Namen und an der Höhe (±10 %); anderes Geld derselben Person bleibt außen vor. Ändert sich der
  Betrag stärker, trägst du den neuen Eingang einmal ein. Mehrere Personen je Vertrag sind möglich. Fehlt eine Rückzahlung, steht das
  am Vertrag und es kommt ein Hinweis; bleibt sie über zwei Monate aus, zählt wieder der volle Betrag. Der Eingang ist dann kein
  eigener Einnahme-Vertrag mehr, und „Wer zahlt?“ entfällt, damit nichts doppelt abgeht. „Nicht mehr zuordnen“ beendet es, die
  bisherigen bleiben beim Vertrag.
- **Eigene Kategorien** gelten für Einnahmen und Ausgaben – „Anna“ für Geld von Anna lässt sich auch einer Zahlung
  an Anna geben.
- **Kosten nach Bereich** (Analysen): Lebensbereiche wie „Wohnung“ oder „Auto“ bündeln Kategorien und einzelne
  Verträge – Miete, Strom, Internet, Rundfunkbeitrag, Hausrat. Die Seite zeigt den Schnitt pro Monat über die letzten 6 Monate – per Knopf auf 3 oder 12 umstellbar – (jährliche
  und vierteljährliche Zahlungen umgelegt, bei geteilten Verträgen dein Anteil), die festen Verträge darin, zwölf
  Monatsbalken bis zu den Buchungen und woraus sich die Summe zusammensetzt. Einnahmen in einer gewählten Kategorie
  oder als einzelner Vertrag (Untermiete) mindern die Kosten. Vorschläge zum Antippen; eigene Bereiche frei zusammenstellbar.
- **Laden**: Das Gerüst einer Seite (Titel, Reiter, Karten) steht sofort; wo Zahlen noch fehlen, liegen graue
  Platzhalter, die leicht pulsieren. Ist am Gerät „Bewegung reduzieren“ eingeschaltet, stehen die
  Platzhalter still.
- **Erklärungen**: Ein kleines i neben einer Überschrift oder Zahl erklärt, wie sie zustande kommt.
- **Reiter und Filter** (Sparen, Analysen, Versicherungen, Buchungen) stehen in der Adresse: Sie bleiben beim Neuladen
  und beim Zurückgehen erhalten.
- **Fenster schließen**: Die von unten kommenden Fenster lassen sich am Griff nach unten wegwischen (im Inhalt
  auch, sobald er ganz oben steht) – oder Griff bzw. Hintergrund antippen.
- **Kategorie beim Eintippen**: Beim Anlegen einer Buchung oder eines Vertrags schlägt BankPocket die Kategorie aus
  dem Text vor („Therapie“ → Gesundheit, „Kaffee“ → Restaurants). Die Kategorieauswahl findet Kategorien auch über Stichworte wie „Arzt“.
- **Kategorien verwalten** (*Einstellungen → Kategorien und Regeln*): Symbol für jede Kategorie per Antippen ändern
  (auch für eingebaute), eigene umbenennen oder löschen, Regeln pflegen und **Unterkategorien** anlegen (eine Ebene,
  z. B. „Bäcker“ unter „Lebensmittel“). In Analysen, Budgets und bei „Frage zu deinen Buchungen“ zählt eine Unterkategorie
  bei ihrer Oberkategorie mit und steht darunter einzeln; in der Auswahl steht sie eingerückt dahinter.
- **Rückzahlung** (Schalter an jedem Geldeingang): Geld kam zurück – eine Erstattung, oder jemand zahlt seinen
  Teil. Der Eingang zählt dann nicht als Einnahme, sondern mindert die Ausgaben der Kategorie, die du dazu wählst
  (in Analysen, Budgets, Bereichen und bei „frei verfügbar“). Gehört das Geld zu einem Vertrag (Erstattung des
  Anbieters), geht es auch von dort: auf der Vertragsseite **„Rückzahlung eintragen“**, den Geldeingang antippen und „Nein, nur diese“.
  Er steht dann bei den Zahlungen des Vertrags und mindert dessen Kosten („Gezahlt in 12 Monaten“, gesamt, „vom Gehalt
  verfügbar“). Der Betrag des Vertrags ist dann, was nach der letzten Zahlung unterm Strich gezahlt wurde (72 € minus
  42,10 € Erstattung = 29,90 €); die nächste Zahlung ohne Rückzahlung setzt ihn wieder auf ihren eigenen Betrag.
  Termin und Rhythmus bleiben unberührt.
- **Betrag von Hand ändern**: Auf der Vertragsseite den Betrag antippen (Stift). Vorschläge zum Antippen: zuletzt
  gezahlt, nach Rückzahlung. Ein eigener Betrag bleibt, auch wenn sich die Abbuchung ändert, bis man ihn über
  „Wieder automatisch erkennen“ zurückgibt. Er zählt überall (Monats- und Jahreskosten, Kalender, Analysen).
- **Rhythmus von Hand ändern**: Auf der Vertragsseite die Zeile „Rhythmus“ antippen und den Rhythmus wählen.
  Er bleibt, auch wenn die Erkennung etwas anderes sieht, bis man ihn über „Wieder automatisch erkennen“ zurückgibt;
  der nächste Termin und die Hochrechnung aufs Jahr richten sich sofort danach.
- **Rhythmuswechsel erkennen**: Kommen die jüngsten Zahlungen sauber in einem anderen Takt (bei Sparplänen reichen
  drei Ausführungen, sonst vier Zahlungen), fragt BankPocket auf der Vertragsseite – und per Hinweis –: „Läuft er
  jetzt jede Woche?“ Übernehmen oder so lassen; wer „so lassen“ sagt, wird dazu nicht erneut gefragt. Ein von Hand
  gesetzter Rhythmus wird nur bei einem so klaren Wechsel infrage gestellt. Bei noch unbestätigten Vorschlägen
  gilt weiter einfach die aktuelle Erkennung.
- **„Ist das derselbe Vertrag?“**: Ist ein bestätigter Vertrag überfällig und kam seitdem eine Buchung, die fast
  genauso aussieht – gleiche IBAN oder Gläubiger-ID, oder ein ähnlicher Name (anderer Bindestrich, Leerzeichen,
  Rechtsform, angehängte Nummer) bei ähnlichem Betrag (±25 %) –, fragt BankPocket nach. „Ja“ ordnet die Buchungen dem
  Vertrag zu, auch künftige in der neuen Schreibweise; „Nein“ merkt sich die Ablehnung. Das alles läuft als feste
  Regeln bei jedem Abgleich mit, ganz ohne KI.
- **Nicht berücksichtigen** (Schalter an jeder Buchung): Die Buchung zählt nirgends mit – weder bei „frei
  verfügbar“ noch in Analysen und Budgets (z. B. Auslagen, die du zurückbekommst). Darunter lässt sich das für alles von
  derselben Person oder Firma festlegen: **„Jeden Betrag“** oder nur genau diesen. Das gilt für vorhandene und neue
  Buchungen, etwa den Mietanteil, den dein Mitbewohner jeden Monat überweist. Ist der Eingang ein Vertrag, zählt er auch in
  der Vertragsübersicht nicht mit und fehlt im Kalender. Einzelne Buchungen kannst du wieder mitzählen lassen. Löschst du
  die Regel (an der Buchung oder unter *Kategorien und Regeln*), zählt wieder mit, was nur ihretwegen fehlte. Eingänge, die
  du als „Rückzahlung“ markiert hast, lässt die Regel in Ruhe.
- **Gekündigt**: Auf der Vertragsseite bei „Schon gekündigt?“ auf „Eintragen“ tippen – der Vertrag endet zum berechneten Termin, es wird
  nicht mehr erinnert, und danach plant BankPocket keine Abbuchung mehr ein. „An die Kündigung erinnern“ meldet sich bei
  Verträgen ohne feste Laufzeit eine Woche vor der nächsten Abbuchung.
- **Eingaben per Knopf**: Vertragsdaten (Art, Anteil, Frist, Laufzeit, Verlängerung) und der Turnus neuer Verträge
  werden angetippt statt getippt; jedes Datumsfeld hat ein Kalendersymbol.
- **Vertragserkennung**: erkennt auch Quartalszahlungen mit streuendem Abstand (von Hand überwiesen) und schon nach
  zwei Zahlungen, wenn es ein Dauerauftrag, eine Lastschrift oder ein bekannter Anbieter mit gleichem Betrag ist;
  Lastschriften mit einem Ausreißer beim Betrag (Einrichtung, Nachzahlung); Jahresbeiträge neben kleinen
  Nachträgen; Vier-Wochen-Rhythmen (Prepaid-Aufladung) samt ausgesetzter Zahlung. Zwei Abos beim selben Anbieter
  bleiben zwei Verträge, auch wenn beide über dasselbe SEPA-Mandat laufen. Ein neues Mandat, eine andere
  Schreibweise, ein neuer Buchungstag oder ein deutlich höherer Preis zerlegen einen Vertrag nicht mehr in zwei
  Teile. Neue Abos fallen schon nach zwei Zahlungen auf (dasselbe Mandat oder bekannter Abo-Anbieter, gleicher
  Betrag). Dazu kommt der Rhythmus „alle 2 Monate“. Wöchentliche oder ähnlich hohe Kartenzahlungen im Alltag
  (Bäcker, Tankstelle, Fahrkarten) gelten nicht als Vertrag, solange du sie nicht bestätigt hast. Ändert die Erkennung den Zuschnitt einer Gruppe, behält ein bestätigter Vertrag seine
  Zahlungen und bleibt aktiv.
- **Verträge** sind „Nach Zeitraum“ gruppiert (monatlich, vierteljährlich, jährlich …) oder „Nach Bereich“ (Wohnung,
  Auto …); sortiert wird innerhalb der Gruppe nach Betrag oder Fälligkeit.
- **Verträge nach Bereich**: Jeder Bereich zeigt, was seine Verträge zusammen im Monat kosten. Seltenere Zahlungen sind
  umgerechnet, bei geteilten Verträgen zählt dein Anteil, Einnahmen darin gehen ab. Es sind dieselben Bereiche wie unter
  „Kosten nach Bereich“ in den Analysen. Zuordnen geht auch auf der Vertragsseite in der Zeile „Bereich“; ein Vertrag
  kann in mehreren stehen. Nimm für Geld von Mitbewohnern entweder den Anteil oder den Eingang im Bereich, nicht beides.
- **Sparen** (eigener Reiter): vier Reiter, jeder mit seiner wichtigsten Zahl oben –
  *Sparquote* (was vom Einkommen übrig bleibt, Schnitt über 3, 6 oder 11 Monate), *Sparpläne* (mit „angelegt je
  Monat“), *Erspartes* (Depots, Sparkonten, Krypto) und *Steuern*. Jede Zahl und jeder Balken führt zu den Buchungen.
- **Jahresansicht**: In den Analysen zwischen „Monat“ und „Jahr“ umschalten – zwölf Monatsbalken, Vergleich zum
  Vorjahr, Kategorien fürs ganze Jahr.
- **Steuern** (im Reiter Sparen): Spenden, Mitgliedsbeiträge, Versicherungen sowie Steuerzahlungen und
  -erstattungen (Finanzamt u. a., am Empfänger erkannt) je Empfänger als Jahressumme – einzelne Buchungen lassen
  sich mit dem Kreuz herausnehmen oder an der Buchung unter „Steuerliste“ ausdrücklich dazunehmen –, fürs
  laufende und das letzte Jahr, antippbar bis zur Buchung (zum Nachschlagen, keine Steuerberatung).
- **Vermögensverlauf je Konto**: Über dem Diagramm in den Analysen von „Alle Konten“ auf ein einzelnes Konto umstellen.
- **Noch fällig im laufenden Monat** (Analysen): Bestätigte Verträge, deren Abbuchung bis zum Monatsende noch aussteht, mit
  Summe. Überfällige zählen mit, Sparpläne nicht, bei geteilten Verträgen nur dein Anteil.
- **Verlauf je Kategorie**: In den Analysen unter den Kategorien – Kategorie wählen, zwölf Monate als Balken mit
  Durchschnitt.
- **Frage zu deinen Buchungen** (Analysen, braucht eine eingerichtete KI): Fragen wie „Wie viel für Restaurants im
  Sommer?“. An die KI gehen nur die Frage, das Datum und die Namen deiner Kategorien; sie übersetzt das in einen
  Auftrag (Summe, Durchschnitt, Verlauf, Rangliste, Vergleich), gerechnet und geantwortet wird auf deinem Server.
  Beträge, Buchungen und Empfänger werden nie gesendet – nenne in der Frage selbst nur, was du preisgeben willst.
- **Analysen**: Die sechs Monatsbalken bleiben beim Wechseln stehen. Ein Stück der Torte antippen zeigt Kategorie
  und Summe in der Mitte, „Buchungen“ darunter öffnet die Liste.
- **Logos**: Buchungen bekannter Anbieter und Läden zeigen deren Logo, alle anderen das Symbol der Kategorie.
  Ein Tipp auf das Logo in einer Buchung oder einem Vertrag öffnet „Logo ändern“: Anbieter suchen, Internetadresse angeben,
  „Bild hochladen“ oder „Symbol der Kategorie zeigen“. In einer Buchung gilt das für alle Buchungen des Empfängers, in einem
  Vertrag für ihn und seine Buchungen. „Wieder automatisch“ nimmt die Wahl zurück.
- **Verträge**: Die Erkennung schlägt nur vor. Unter *Verträge → Erkannte Verträge bestätigen* bestätigst du oder lehnst ab; ein
  abgelehnter Vertrag wird nicht erneut vorgeschlagen. Aus jeder Buchung lässt sich ein eigener Vertrag anlegen,
  der alle Zahlungen derselben Art einsammelt.
- **Überfällig oder doch gezahlt?** Bei einem bestätigten Vertrag zählt jede Zahlung an denselben Empfänger rund
  um den erwarteten Termin – auch mit anderem Betrag (Erhöhung, Gutschrift, Nachzahlung). Weicht der Betrag um
  mehr als 35 % ab, bleibt der erwartete Betrag unverändert. Läuft ein Abo über eine andere Karte oder unter
  anderem Namen weiter, die Buchung einmal von Hand zuordnen – künftige Zahlungen dieser Art kommen dann von selbst.
- **Einnahmen als Verträge**: Gehalt wird auch erkannt, wenn der Betrag schwankt und vom selben Absender
  Spesen kommen – es zählt die größte Zahlung je Monat, erwartet wird die Mitte der letzten drei. Zinsen und
  Dividenden dürfen in der Höhe frei schwanken (erwartet: Mitte der letzten sechs); Verkäufe unter demselben
  Namen zählen nicht mit. Unregelmäßige Eingänge legst du über „Neuen Vertrag aus dieser Buchung anlegen“ an.
- **Depot**: Plus/Minus seit Kauf rechnet mit dem durchschnittlichen Kaufkurs, den Trade Republic je Position
  liefert. Der Wertverlauf einer Position rechnet die Stückzahl aus deinen Käufen zurück (Näherung), der
  Depotwert vor dem ersten Abruf wird zum Kaufpreis angesetzt.
- **Verlauf bei Binance**: Die Kontoseite zeigt, wie sich der Kontostand entwickelt hat (1 Monat bis zum ganzen
  Zeitraum). Jeder Abruf hält den Stand des Tages fest; Lücken der letzten vier Wochen füllt BankPocket aus den
  Tagesständen von Binance, weiter zurück gibt Binance keine heraus. Nachgetragene Tage sind eine Näherung: Für
  Funding- und Earn-Guthaben kennt Binance keine früheren Stände, dort gilt die heutige Menge zum damaligen Kurs.
- **Kreditkarte**: Der Ausgleich der Karte vom Girokonto gilt auf beiden Seiten als Umbuchung, nicht als
  Einnahme oder Ausgabe.
- **Unklare Buchungen**: *Analysen → … Buchungen zuordnen* (oder Einstellungen) – je Händler eine Kategorie
  wählen, BankPocket merkt sie sich. Farbige Vorschläge leitet es auf dem Server aus dem Namen und früheren Korrekturen
  ab. Ein Tipp auf den Händler zeigt die einzelnen Buchungen dahinter, ein Tipp auf
  eine Buchung alle Angaben dazu; dort lässt sie sich auch einzeln einordnen. „Ausblenden“ fragt nach
  einem Empfänger nicht mehr, auch nicht bei künftigen Buchungen; in den Auswertungen zählt er weiter mit, und unten
  auf der Seite holst du ihn zurück. Überweisungen an Privatpersonen gehen bewusst nicht an die KI, bei Firmen nur der Name; im
  Buchungsdetail fragt „Von der KI erkennen lassen“ sie auf Wunsch für genau diese eine Buchung.
- **Aus Korrekturen lernen** (Einstellungen → Kategorien): Einen Händler, den du schon eingeordnet hast, erkennt BankPocket
  auch in anderer Schreibweise, etwa mit Filialnummer oder Ort. Im Buchungsdetail steht dann „Aus deinen Korrekturen
  gelernt“. Hast du ihn verschieden eingeordnet, bleibt die Buchung offen. Eine gelöschte Regel wirkt auch hier nicht weiter.
- **Umbuchungen**: Abgang und Zugang zwischen eigenen Konten (gleicher Betrag, bis fünf Tage Abstand) verbindet
  BankPocket als Gegenbuchungen – sichere Paare von selbst, unsichere fragt es unter „Unklare Buchungen“ ab. Im
  Buchungsdetail lässt sich die Gegenbuchung von Hand wählen oder lösen. Erkannte Händler und Verträge gelten nie
  automatisch als Umbuchung.
- **Verträge im Überblick**: Ein Klick auf die Monatssumme öffnet die Aufteilung: durchschnittliche Einnahmen,
  Verträge und Sparen pro Monat (mit Anteil am Einkommen), was frei verfügbar bleibt, und die Aufteilung nach
  Kategorie als Tortendiagramm. Sparpläne stehen in einem eigenen Abschnitt; steigt oder fällt ein Beitrag gegenüber einem
  zuvor stabilen Betrag, steht das am Vertrag.
- **Logos**: Bekannte Anbieter und Banken zeigen ihr Logo. Der Server holt dafür einmal das Seitensymbol der
  Anbieter-Adresse (Favicon-Dienst von Google, ersatzweise DuckDuckGo) und speichert es in `data/logos/` – nach
  außen geht nur die Adresse des Anbieters, der Browser lädt nur vom eigenen Server. Wer BankPocket betreibt, schaltet das unter *Einstellungen → Datenschutz* mit
  „Logos online holen“ ab. Liste: `bankpocket/logos.py`.
- **Hoher Datenschutz**: Beim Einrichten wählst du „Automatisch“ oder „Hoher Datenschutz“. Letzteres schaltet „Logos online holen“
  und „Kursverläufe bei Trade Republic holen“ aus, für alle Personen. Beides ist später unter *Einstellungen → Datenschutz* einzeln änderbar.
  Banken, KI, Push und Sicherung in der Cloud sind davon unabhängig, die nutzt BankPocket nur, wenn du sie einrichtest.
- **Konten ordnen**: *Einstellungen → Konten sortieren*, dort am Griff ziehen (Reihenfolge je Gruppe). Über den Stift auf der Kontoseite
  lassen sich Name und Gruppe ändern und Konten ohne Bankverbindung löschen.
- **Budgets ausblenden**: *Einstellungen → Budgets in der Übersicht zeigen* (gilt je Gerät).
- **Mehrere Personen**: *Einstellungen → Personen → Person einladen* erstellt einen Link, der einmal und 24 Stunden lang
  gilt. Die eingeladene Person wählt ihr Passwort selbst und beginnt mit einer leeren Übersicht. Konten, Verträge, Regeln,
  Hinweise und Push sind getrennt. Ab der zweiten Person fragt die Anmeldung auch nach dem Namen. „Person entfernen“
  löscht die Anmeldung und beendet die Abrufe; die Daten bleiben auf dem Server in `data/kassen/<Nummer>.entfernt`, bis du
  den Ordner löschst.
- **Gemeinsame Kasse**: *Einstellungen → Gemeinsame Kassen* (ab der zweiten Person). Alle Mitglieder sehen und ändern dort
  dieselben Konten, Verträge, Budgets, Regeln und Kategorien. Oben links auf den Hauptseiten wechselst du zwischen deiner eigenen und
  den gemeinsamen Kassen. Wer die Kasse anlegt, verwaltet sie: Mitglieder aufnehmen und entfernen, umbenennen, auflösen.
  - **Konto zuordnen**: In der gemeinsamen Kasse *Konto hinzufügen* und ein Konto aus deinem Bankzugang wählen. Dein Zugang bleibt
    in deiner eigenen Kasse, nur Umsätze und Kontostand dieses Kontos gehen in die gemeinsame.
    Privat wird das Konto ausgeblendet.
  - **Bisherige Buchungen**: Beim Zuordnen wählst du *Mitnehmen*, *Privat behalten* oder *Löschen*. Mitgenommen werden auch
    Kategorien, Notizen, Schlagworte, Kontostände und die Verträge des Kontos samt deinen Angaben, dazu eigene Kategorien und
    Regeln, die auf diese Buchungen zutreffen. Budgets und Lebensbereiche bleiben privat. Ist das Konto schon zugeordnet, geht es
    später über den Stift im Konto: *Bisherige Buchungen mitnehmen*. Gelöscht wird an der alten Stelle erst, wenn alle Buchungen in
    der gemeinsamen Kasse angekommen sind. Bei *Privat behalten* und *Löschen* steht dort nur, was die Bank nachliefert (meist 90 Tage).
  - **Freigaben** der Bank bekommt nur, wem der Bankzugang gehört. Haben mehrere Mitglieder dasselbe Konto zugeordnet, liefert das
    zuerst zugeordnete; fällt es weg, übernimmt das nächste.
  - **Beitrag**: Überweisungen zwischen deinem eigenen und einem gemeinsamen Konto erkennt BankPocket an der IBAN. Sie zählen
    bei dir als Ausgabe und in der gemeinsamen Kasse als Einnahme in der Kategorie „Beitrag“. Das Geld auf dem gemeinsamen Konto
    zählt nicht zu deiner privaten Gesamtsumme.
  - **Wieder privat führen**: im Konto über den Stift. Deine Kasse bekommt eine Kopie aller Buchungen, in der gemeinsamen bleiben sie
    stehen. Dasselbe passiert, wenn du die Kasse verlässt oder sie aufgelöst wird. Nach dem Auflösen liegen ihre Daten auf dem
    Server in `data/kassen/<Nummer>.entfernt`, bis jemand den Ordner löscht.
- **Profil**: Oben in den *Einstellungen* änderst du deinen Namen und dein Bild. Das Bild verkleinert schon der Browser, es liegt
  nur auf deinem Server.
- **Wiederherstellungscode**: Den ersten bekommst du bei der Einrichtung, einen neuen unter *Einstellungen → Wiederherstellungscode*.
  Mit ihm setzt du auf der Anmeldeseite unter *Passwort vergessen?* ein neues Passwort. Er gilt einmal, danach zeigt BankPocket
  den nächsten.
- **Automatisch sperren**: *Einstellungen → Automatisch sperren* sperrt BankPocket nach 1, 5, 15 oder 60 Minuten ohne Nutzung, auf
  allen Geräten dieser Person. Entsperrt wird mit dem Passwort oder einer PIN aus 4 bis 8 Ziffern. Nach fünf falschen PINs geht nur
  noch das Passwort. *Jetzt sperren* sperrt sofort dieses Gerät. Abrufe laufen weiter, und Push-Nachrichten kommen auch bei
  gesperrter App an.
- **Passwort ändern**: *Einstellungen → Passwort ändern*. Alle anderen Geräte dieser Person werden abgemeldet und
  bekommen keinen Push mehr, bis du dich dort wieder anmeldest.

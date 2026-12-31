package io.github.gurkengraeber.bankpocket

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL

/** Prüft beim Einrichten, ob unter einer Adresse BankPocket läuft. Blockiert, also nie im Hauptthread aufrufen. */
object Server {
    sealed interface Ergebnis {
        data class Gefunden(val adresse: String) : Ergebnis
        data class Fehler(val text: Int) : Ergebnis
    }

    private const val WARTEN_MS = 6000
    private const val ANTWORT_MAX = 10_000

    fun suchen(eingabe: String): Ergebnis {
        val kandidaten = Adresse.kandidaten(eingabe)
        if (kandidaten.isEmpty()) return Ergebnis.Fehler(R.string.fehler_adresse)
        var fehler = R.string.fehler_nicht_erreichbar
        for (adresse in kandidaten) {
            try {
                if (adresse.startsWith("http://") && !imEigenenNetz(adresse)) {
                    return Ergebnis.Fehler(R.string.fehler_nicht_privat)
                }
                if (istBankPocket(adresse)) return Ergebnis.Gefunden(adresse)
                fehler = R.string.fehler_kein_bankpocket
            } catch (_: IOException) {
                // nicht erreichbar oder kein gültiges Zertifikat: nächste Möglichkeit
            }
        }
        return Ergebnis.Fehler(fehler)
    }

    private fun imEigenenNetz(adresse: String) =
        InetAddress.getAllByName(URL(adresse).host).all(Adresse::istPrivat)

    private fun istBankPocket(adresse: String): Boolean {
        val c = URL("$adresse/api/health").openConnection() as HttpURLConnection
        try {
            c.connectTimeout = WARTEN_MS
            c.readTimeout = WARTEN_MS
            c.instanceFollowRedirects = false // sonst gälte die Prüfung einer anderen Adresse
            if (c.responseCode != 200) return false
            val text = c.inputStream.reader().use { r ->
                val puffer = CharArray(ANTWORT_MAX)
                var laenge = 0
                while (laenge < puffer.size) {
                    val n = r.read(puffer, laenge, puffer.size - laenge)
                    if (n < 0) break
                    laenge += n
                }
                String(puffer, 0, laenge)
            }
            val antwort = JSONObject(text)
            return antwort.optBoolean("ok") && antwort.has("gestartet")
        } catch (_: JSONException) {
            return false
        } finally {
            c.disconnect()
        }
    }
}

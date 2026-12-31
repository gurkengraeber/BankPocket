package io.github.gurkengraeber.bankpocket

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.util.Log
import androidx.core.content.edit
import org.json.JSONObject
import org.unifiedpush.android.connector.UnifiedPush

/**
 * Push-Anmeldung dieses Handys. Das Ergebnis sieht aus wie das eines Browsers (Adresse und zwei Schlüssel), der Server
 * verschickt deshalb dieselben verschlüsselten Web-Push-Nachrichten wie sonst. Alles läuft im Hauptthread.
 */
object Push {
    private const val WARTEN_MS = 30_000L
    private val haupt = Handler(Looper.getMainLooper())
    private var wartet: ((String?) -> Unit)? = null
    private val zuSpaet = Runnable { fertig("Der Push-Dienst antwortet nicht. Versuch es später noch einmal.") }

    private fun speicher(c: Context) = c.getSharedPreferences("push", Context.MODE_PRIVATE)

    /** Die Anmeldung in der Form, die /api/push/abo erwartet, oder null */
    fun abo(c: Context): JSONObject? = speicher(c).getString("abo", null)?.let(::JSONObject)

    /** fertig bekommt null, wenn es geklappt hat, sonst eine Meldung */
    fun anmelden(c: Context, vapid: String, fertig: (String?) -> Unit) {
        val dienste = UnifiedPush.getDistributors(c)
        val dienst = UnifiedPush.getSavedDistributor(c)?.takeIf { it in dienste }
            ?: c.packageName.takeIf { it in dienste } // über die Google-Dienste, ohne weitere App
            ?: dienste.firstOrNull()
        if (dienst == null) {
            fertig("Auf diesem Handy fehlt ein Push-Dienst. Ohne Google-Dienste hilft eine App wie ntfy.")
            return
        }
        if (wartet != null) fertig("Abgebrochen.") // eine frühere Anfrage, die noch wartet
        wartet = fertig
        haupt.postDelayed(zuSpaet, WARTEN_MS)
        speicher(c).edit { putString("vapid", vapid) }
        UnifiedPush.saveDistributor(c, dienst)
        try {
            UnifiedPush.register(c, vapid = vapid)
        } catch (_: UnifiedPush.VapidNotValidException) {
            fertig("Der Push-Schlüssel des Servers ist ungültig.")
        }
    }

    /** Beim Start: Der Push-Dienst kann inzwischen eine neue Adresse vergeben haben. */
    fun erneuern(c: Context) {
        val vapid = speicher(c).getString("vapid", null) ?: return
        if (abo(c) != null && UnifiedPush.getAckDistributor(c) != null) UnifiedPush.register(c, vapid = vapid)
    }

    fun abmelden(c: Context) {
        UnifiedPush.unregister(c)
        speicher(c).edit { clear() }
    }

    fun angemeldet(c: Context, adresse: String, p256dh: String, auth: String) = haupt.post {
        val abo = JSONObject().put("endpoint", adresse).put("keys", JSONObject().put("p256dh", p256dh).put("auth", auth))
        speicher(c).edit { putString("abo", abo.toString()) }
        fertig(null)
    }

    fun gescheitert(meldung: String) = haupt.post { fertig(meldung) }

    fun abgemeldet(c: Context) = speicher(c).edit { remove("abo") }

    private fun fertig(meldung: String?) {
        haupt.removeCallbacks(zuSpaet)
        if (meldung != null) Log.w("BankPocket", "Push: $meldung")
        val f = wartet
        wartet = null
        f?.invoke(meldung)
    }
}

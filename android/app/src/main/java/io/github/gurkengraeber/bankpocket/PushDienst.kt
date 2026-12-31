package io.github.gurkengraeber.bankpocket

import android.annotation.SuppressLint
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import org.json.JSONException
import org.json.JSONObject
import org.unifiedpush.android.connector.FailedReason
import org.unifiedpush.android.connector.PushService
import org.unifiedpush.android.connector.data.PushEndpoint
import org.unifiedpush.android.connector.data.PushMessage

/** Nimmt Nachrichten an, auch wenn die App zu ist. Gegenstück zu frontend/public/sw.js. */
class PushDienst : PushService() {
    override fun onNewEndpoint(endpoint: PushEndpoint, instance: String) {
        val schluessel = endpoint.pubKeySet
        if (schluessel == null) Push.gescheitert("Der Push-Dienst unterstützt keine verschlüsselten Nachrichten.")
        else Push.angemeldet(applicationContext, endpoint.url, schluessel.pubKey, schluessel.auth)
    }

    override fun onRegistrationFailed(reason: FailedReason, instance: String) {
        Push.gescheitert(
            when (reason) {
                FailedReason.NETWORK -> "Keine Verbindung zum Push-Dienst. Ist das Internet an?"
                FailedReason.ACTION_REQUIRED -> "Der Push-Dienst ist nicht bereit. Öffne seine App und melde dich dort an."
                else -> "Der Push-Dienst hat die Anmeldung abgelehnt."
            },
        )
    }

    override fun onUnregistered(instance: String) {
        Push.abgemeldet(applicationContext)
    }

    @SuppressLint("MissingPermission") // areNotificationsEnabled prüft die Erlaubnis mit
    override fun onMessage(message: PushMessage, instance: String) {
        if (!message.decrypted) return // nur der eigene Server kennt den Schlüssel
        val daten = try {
            JSONObject(String(message.content))
        } catch (_: JSONException) {
            return
        }
        val melder = NotificationManagerCompat.from(this)
        if (!melder.areNotificationsEnabled()) return
        melder.createNotificationChannel(
            NotificationChannel(KANAL, getString(R.string.kanal), NotificationManager.IMPORTANCE_DEFAULT),
        )
        val tag = daten.optString("tag").ifEmpty { "bankpocket" }
        val oeffnen = Intent(this, MainActivity::class.java)
            .putExtra(MainActivity.ZIEL, daten.optString("link").ifEmpty { "#/hinweise" })
            .putExtra(MainActivity.KASSE, daten.optInt("kasse"))
        val text = daten.optString("text")
        melder.notify(
            tag, 0,
            NotificationCompat.Builder(this, KANAL)
                .setSmallIcon(R.drawable.hinweis)
                .setContentTitle(daten.optString("titel").ifEmpty { "BankPocket" })
                .setContentText(text)
                .setStyle(NotificationCompat.BigTextStyle().bigText(text))
                .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
                .setAutoCancel(true)
                .setContentIntent(
                    PendingIntent.getActivity(
                        this, tag.hashCode(), oeffnen, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
                    ),
                )
                .build(),
        )
    }

    private companion object {
        const val KANAL = "hinweise"
    }
}

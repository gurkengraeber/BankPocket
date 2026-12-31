package io.github.gurkengraeber.bankpocket

import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.view.View
import android.view.ViewGroup
import android.webkit.WebView
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import androidx.test.uiautomator.By
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.Until
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Einmal der ganze Weg gegen einen laufenden Demo-Server ohne HTTPS: Adresse eingeben, Oberfläche sehen, Push einschalten,
 * Testnachricht bekommen. 10.0.2.2 ist aus dem Emulator der Rechner, auf dem er läuft. Der Push-Teil geht über den echten
 * Google-Dienst und braucht Internet.
 */
@RunWith(AndroidJUnit4::class)
class AblaufTest {
    private val instr = InstrumentationRegistry.getInstrumentation()
    private val app: Context = instr.targetContext
    private val handy = UiDevice.getInstance(instr)

    @Test
    fun verbindenUndPush() {
        instr.uiAutomation.grantRuntimePermission(app.packageName, "android.permission.POST_NOTIFICATIONS")
        starten(null)
        val feld = handy.wait(Until.findObject(By.desc("Adresse")), WARTEN)
        assertNotNull("Einrichten erscheint", feld)
        bild("1-einrichten")

        feld.text = "8.8.8.8:1"
        handy.findObject(By.text("Verbinden")).click()
        assertNotNull(
            "öffentliche Adresse ohne HTTPS wird abgelehnt",
            handy.wait(Until.findObject(By.text("Ohne HTTPS geht nur eine Adresse in deinem eigenen Netz.")), WARTEN),
        )

        handy.findObject(By.desc("Adresse")).text = "10.0.2.2:8000"
        handy.findObject(By.text("Verbinden")).click()
        val trotzdem = handy.wait(Until.findObject(By.text(java.util.regex.Pattern.compile("(?i)Trotzdem verbinden"))), WARTEN)
        assertNotNull("Warnung ohne HTTPS", trotzdem)
        bild("2-ohne-https")
        trotzdem.click()
        warteAufJs("Übersicht lädt", "document.querySelectorAll('main a, main button').length > 3")
        bild("3-uebersicht")

        starten("#/einstellungen")
        warteAufJs("Push lässt sich einschalten", "$KNOEPFE.some(b => b.textContent.trim() === 'Aktivieren')")
        js("$KNOEPFE.find(b => b.textContent.trim() === 'Aktivieren').click()")
        warteAufJs("Push ist an", "$KNOEPFE.some(b => b.textContent.trim() === 'Test senden')")
        js("$KNOEPFE.find(b => b.textContent.trim() === 'Test senden').scrollIntoView({block: 'center'})")
        SystemClock.sleep(3000)
        bild("4-push-an")

        js("$KNOEPFE.find(b => b.textContent.trim() === 'Test senden').click()")
        val melder = app.getSystemService(NotificationManager::class.java)
        val ende = SystemClock.uptimeMillis() + 60_000
        while (melder.activeNotifications.isEmpty() && SystemClock.uptimeMillis() < ende) SystemClock.sleep(500)
        assertTrue("Testnachricht kommt an", melder.activeNotifications.isNotEmpty())
        handy.openNotification()
        SystemClock.sleep(2000)
        bild("5-nachricht")
    }

    private fun starten(ziel: String?) {
        val i = Intent(app, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (ziel != null) i.putExtra(MainActivity.ZIEL, ziel).putExtra(MainActivity.KASSE, 1)
        app.startActivity(i)
    }

    private fun bild(name: String) {
        handy.takeScreenshot(File(app.getExternalFilesDir(null), "$name.png"))
    }

    private fun web(): WebView? {
        var fund: WebView? = null
        fun suche(v: View) {
            if (v is WebView) fund = v
            if (v is ViewGroup) for (i in 0 until v.childCount) suche(v.getChildAt(i))
        }
        instr.runOnMainSync {
            val offen: Activity? = ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).firstOrNull()
            offen?.window?.decorView?.let(::suche)
        }
        return fund
    }

    private fun js(code: String): String? {
        val w = web() ?: return null
        val fertig = CountDownLatch(1)
        var ergebnis: String? = null
        instr.runOnMainSync {
            w.evaluateJavascript(code) {
                ergebnis = it
                fertig.countDown()
            }
        }
        fertig.await(10, TimeUnit.SECONDS)
        return ergebnis
    }

    private fun warteAufJs(was: String, bedingung: String) {
        val ende = SystemClock.uptimeMillis() + 60_000
        while (SystemClock.uptimeMillis() < ende) {
            if (js(bedingung) == "true") return
            SystemClock.sleep(500)
        }
        bild("fehler")
        fail("$was: ${js("document.body.innerText")}")
    }

    private companion object {
        const val WARTEN = 30_000L
        const val KNOEPFE = "[...document.querySelectorAll('button')]"
    }
}

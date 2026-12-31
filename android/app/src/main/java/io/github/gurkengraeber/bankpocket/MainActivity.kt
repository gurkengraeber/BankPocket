package io.github.gurkengraeber.bankpocket

import android.Manifest
import android.annotation.SuppressLint
import android.app.AlertDialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.webkit.CookieManager
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebStorage
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.addCallback
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.edit
import androidx.core.net.toUri
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.webkit.JavaScriptReplyProxy
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONException
import org.json.JSONObject
import kotlin.concurrent.thread

/** Zeigt die Oberfläche des eigenen Servers. Alles außer Einrichten und Push kommt von dort. */
class MainActivity : ComponentActivity() {
    private lateinit var rahmen: FrameLayout
    private var web: WebView? = null
    private var nachErlaubnis: ((Boolean) -> Unit)? = null
    private val erlaubnis = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ja ->
        nachErlaubnis?.invoke(ja)
        nachErlaubnis = null
    }

    private val einstellungen by lazy { getSharedPreferences("app", MODE_PRIVATE) }
    private var server: String?
        get() = einstellungen.getString("server", null)
        set(wert) = einstellungen.edit { putString("server", wert) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        rahmen = FrameLayout(this).apply { setBackgroundColor(getColor(R.color.grund)) }
        setContentView(rahmen)
        val hell = resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK != Configuration.UI_MODE_NIGHT_YES
        WindowCompat.getInsetsController(window, rahmen).apply {
            isAppearanceLightStatusBars = hell
            isAppearanceLightNavigationBars = hell
        }
        ViewCompat.setOnApplyWindowInsetsListener(rahmen) { v, alle ->
            val r = alle.getInsets(
                WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.displayCutout() or WindowInsetsCompat.Type.ime(),
            )
            v.setPadding(r.left, r.top, r.right, r.bottom)
            WindowInsetsCompat.CONSUMED
        }
        onBackPressedDispatcher.addCallback(this) {
            val w = web
            if (w != null && w.canGoBack()) w.goBack() else moveTaskToBack(true)
        }

        val adresse = server
        if (adresse == null) {
            einrichtenZeigen()
            return
        }
        Push.erneuern(applicationContext)
        val stand = savedInstanceState?.getBundle("web")
        if (stand == null) oberflaecheZeigen(adresse, ziel(intent))
        else if (webAnlegen(adresse).restoreState(stand) == null) oberflaecheZeigen(adresse, "/")
    }

    /** Tipp auf eine Nachricht, während die App schon offen ist */
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        val adresse = server ?: return
        if (intent.hasExtra(ZIEL)) oberflaecheZeigen(adresse, ziel(intent))
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        web?.let { outState.putBundle("web", Bundle().also(it::saveState)) }
    }

    override fun onStop() {
        super.onStop()
        CookieManager.getInstance().flush()
    }

    override fun onDestroy() {
        web?.destroy()
        super.onDestroy()
    }

    /** Pfad zur Stelle, auf die eine Nachricht zeigt. Auch andere Apps können diese App öffnen: nur Stellen in ihr. */
    private fun ziel(intent: Intent): String {
        val stelle = intent.getStringExtra(ZIEL)?.takeIf { it.startsWith("#/") } ?: return "/"
        val kasse = intent.getIntExtra(KASSE, 0)
        return (if (kasse > 0) "/?kasse=$kasse" else "/") + stelle
    }

    // --- Einrichten ---

    private fun einrichtenZeigen() {
        val feld = EditText(this).apply {
            setHint(R.string.adresse_beispiel)
            contentDescription = getString(R.string.adresse)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
            imeOptions = EditorInfo.IME_ACTION_GO
            setSingleLine()
            setTextColor(getColor(R.color.text))
            setHintTextColor(getColor(R.color.gedaempft))
            setBackgroundResource(R.drawable.eingabe)
            setPadding(dp(16), dp(16), dp(16), dp(16))
        }
        val fehler = text("", 14f, R.color.fehler)
        lateinit var los: TextView
        los = knopf(R.string.verbinden) {
            los.isEnabled = false
            los.setText(R.string.verbindet)
            fehler.text = ""
            val eingabe = feld.text.toString()
            thread {
                val ergebnis = Server.suchen(eingabe)
                runOnUiThread {
                    if (isDestroyed) return@runOnUiThread
                    los.isEnabled = true
                    los.setText(R.string.verbinden)
                    when (ergebnis) {
                        is Server.Ergebnis.Fehler -> fehler.setText(ergebnis.text)
                        is Server.Ergebnis.Gefunden -> verbinden(ergebnis.adresse)
                    }
                }
            }
        }
        feld.setOnEditorActionListener { _, _, _ -> los.performClick() }
        seite(
            text(getString(R.string.einrichten_titel), 24f, R.color.text, fett = true),
            text(getString(R.string.einrichten_text), 16f, R.color.gedaempft),
            feld, fehler, los,
        )
    }

    private fun verbinden(adresse: String) {
        val los = {
            server = adresse
            oberflaecheZeigen(adresse, "/")
        }
        if (adresse.startsWith("https://")) return los()
        AlertDialog.Builder(this)
            .setTitle(R.string.ohne_https_titel)
            .setMessage(R.string.ohne_https_text)
            .setPositiveButton(R.string.trotzdem) { _, _ -> los() }
            .setNegativeButton(R.string.abbrechen, null)
            .show()
    }

    private fun offlineZeigen(adresse: String, zuletzt: String) = seite(
        text(getString(R.string.offline_titel), 24f, R.color.text, fett = true),
        text(getString(R.string.offline_text), 16f, R.color.gedaempft),
        text(adresse, 14f, R.color.gedaempft),
        knopf(R.string.nochmal) { oberflaecheZeigen(adresse, zuletzt.removePrefix(adresse).ifEmpty { "/" }) },
        text(getString(R.string.adresse_aendern), 16f, R.color.akzent).apply {
            gravity = Gravity.CENTER
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setOnClickListener { serverVergessen() }
        },
    )

    /** Anmeldung und Push gehören zum alten Server und gehen den neuen nichts an. */
    private fun serverVergessen() {
        Push.abmelden(applicationContext)
        CookieManager.getInstance().removeAllCookies(null)
        WebStorage.getInstance().deleteAllData()
        server = null
        einrichtenZeigen()
    }

    // --- Oberfläche ---

    private fun oberflaecheZeigen(adresse: String, pfad: String) {
        (web ?: webAnlegen(adresse)).loadUrl(adresse + pfad)
    }

    @SuppressLint("SetJavaScriptEnabled") // geladen wird nur der eigene Server
    private fun webAnlegen(adresse: String): WebView {
        val w = WebView(this)
        w.setBackgroundColor(getColor(R.color.grund))
        w.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            mixedContentMode = WebSettings.MIXED_CONTENT_NEVER_ALLOW
        }
        w.webViewClient = object : WebViewClient() {
            override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                if (Adresse.herkunft(request.url.toString()) == adresse) return false
                draussenOeffnen(request.url)
                return true
            }

            override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                // Später: Der WebView meldet sich hier mitten im Laden und darf dabei nicht entfernt werden
                if (request.isForMainFrame) view.post { if (web === view) offlineZeigen(adresse, request.url.toString()) }
            }
        }
        // Nur die Seiten des eigenen Servers bekommen window.BankPocketApp (Gegenstück: frontend/src/lib/app.ts)
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(w, "BankPocketApp", setOf(adresse)) { _, nachricht, _, hauptseite, antwort ->
                if (hauptseite) befehl(nachricht.data ?: "", antwort)
            }
        }
        zeigen(w)
        web = w
        return w
    }

    private fun draussenOeffnen(url: Uri) {
        if (url.scheme !in setOf("http", "https", "mailto", "tel")) return
        try {
            startActivity(Intent(Intent.ACTION_VIEW, url.toString().toUri()))
        } catch (_: ActivityNotFoundException) {
            // keine App dafür installiert
        }
    }

    // --- Befehle der Oberfläche ---

    private fun befehl(text: String, antwort: JavaScriptReplyProxy) {
        val anfrage = try {
            JSONObject(text)
        } catch (_: JSONException) {
            return
        }
        val c = applicationContext
        fun antworten(fehler: String? = null) = antwort.postMessage(
            JSONObject()
                .put("id", anfrage.optInt("id"))
                .put("fehler", fehler ?: JSONObject.NULL)
                .put("erlaubt", NotificationManagerCompat.from(c).areNotificationsEnabled())
                .put("abo", Push.abo(c) ?: JSONObject.NULL)
                .toString(),
        )
        when (anfrage.optString("befehl")) {
            "push-stand" -> antworten()
            "push-aus" -> {
                Push.abmelden(c)
                antworten()
            }
            "push-an" -> erlaubnisHolen { ja ->
                if (ja) Push.anmelden(c, anfrage.optString("vapid"), ::antworten)
                else antworten("Benachrichtigungen wurden nicht erlaubt.")
            }
            else -> antworten("Dafür ist diese App zu alt.")
        }
    }

    private fun erlaubnisHolen(weiter: (Boolean) -> Unit) {
        val erlaubt = NotificationManagerCompat.from(this).areNotificationsEnabled()
        if (erlaubt || Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return weiter(erlaubt)
        nachErlaubnis = weiter
        erlaubnis.launch(Manifest.permission.POST_NOTIFICATIONS)
    }

    // --- Bausteine ---

    private fun zeigen(v: View) {
        web?.let {
            web = null
            rahmen.removeView(it)
            it.destroy()
        }
        rahmen.removeAllViews()
        rahmen.addView(v, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    private fun seite(vararg teile: View) = zeigen(
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(24), dp(24), dp(24), dp(24))
            for (t in teile) addView(t, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(12) })
        },
    )

    private fun text(inhalt: String, groesse: Float, farbe: Int, fett: Boolean = false) = TextView(this).apply {
        text = inhalt
        textSize = groesse
        setTextColor(getColor(farbe))
        if (fett) setTypeface(typeface, android.graphics.Typeface.BOLD)
    }

    private fun knopf(beschriftung: Int, tipp: () -> Unit) =
        text(getString(beschriftung), 17f, R.color.auf_akzent, fett = true).apply {
            gravity = Gravity.CENTER
            setBackgroundResource(R.drawable.knopf)
            setPadding(dp(16), dp(16), dp(16), dp(16))
            setOnClickListener { tipp() }
        }

    private fun dp(wert: Int) = (wert * resources.displayMetrics.density).toInt()

    companion object {
        const val ZIEL = "ziel"
        const val KASSE = "kasse"
    }
}

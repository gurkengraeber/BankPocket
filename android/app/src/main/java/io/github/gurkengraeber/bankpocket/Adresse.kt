package io.github.gurkengraeber.bankpocket

import java.net.Inet6Address
import java.net.InetAddress
import java.net.URI
import java.net.URISyntaxException

/** Adressen des eigenen Servers. Ohne Android-Klassen, damit es sich ohne Handy testen lässt. */
object Adresse {
    /** Was zur Eingabe passt, beste zuerst: ohne „https://“ davor erst mit HTTPS, dann ohne. Leer: keine Adresse. */
    fun kandidaten(eingabe: String): List<String> {
        val text = eingabe.trim()
        val moeglich = if ("://" in text) listOf(text) else listOf("https://$text", "http://$text")
        return moeglich.mapNotNull(::herkunft)
    }

    /** „https://Host:8000/pfad“ → „https://host:8000“, null bei allem, was keine Webadresse ist */
    fun herkunft(adresse: String): String? {
        val uri = try {
            URI(adresse)
        } catch (_: URISyntaxException) {
            return null
        }
        val schema = uri.scheme?.lowercase()
        val host = uri.host?.lowercase()
        if (schema !in setOf("http", "https") || host.isNullOrEmpty() || uri.userInfo != null || uri.port > 65535) return null
        val standard = if (schema == "https") 443 else 80
        val port = if (uri.port == -1 || uri.port == standard) "" else ":${uri.port}"
        return "$schema://$host$port"
    }

    /** Heimnetz, dieses Gerät oder Tailscale (100.64.0.0/10) */
    fun istPrivat(ip: InetAddress): Boolean {
        val b = ip.address.map { it.toInt() and 0xff }
        return ip.isSiteLocalAddress || ip.isLoopbackAddress || ip.isLinkLocalAddress ||
            (b.size == 4 && b[0] == 100 && b[1] in 64..127) ||
            (ip is Inet6Address && b[0] and 0xfe == 0xfc)
    }
}

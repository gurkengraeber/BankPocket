package io.github.gurkengraeber.bankpocket

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.InetAddress

class AdresseTest {
    @Test
    fun ohneSchemaErstMitHttps() {
        assertEquals(listOf("https://192.168.0.2:8000", "http://192.168.0.2:8000"), Adresse.kandidaten(" 192.168.0.2:8000 "))
        assertEquals(listOf("http://server.local"), Adresse.kandidaten("HTTP://Server.local:80/#/vertraege"))
    }

    @Test
    fun keineWebadresse() {
        for (e in listOf("", "zwei worte", "ftp://server", "javascript:alert(1)", "https://", "https://name:wort@server", "https://server:99999"))
            assertEquals(e, emptyList<String>(), Adresse.kandidaten(e))
    }

    @Test
    fun fremdeHerkunftFaelltAuf() {
        val eigene = "https://server.example"
        assertEquals(eigene, Adresse.herkunft("https://server.example/api/x?y=1#z"))
        for (fremd in listOf("https://server.example.org/", "http://server.example/", "https://server.example:444/", "https://server.example@fremd.example/"))
            assertFalse(fremd, Adresse.herkunft(fremd) == eigene)
    }

    @Test
    fun privateAdressen() {
        for (ip in listOf("10.0.0.1", "172.16.0.1", "192.168.1.1", "127.0.0.1", "100.64.0.1", "100.127.255.1", "fd00::1", "fe80::1", "::1"))
            assertTrue(ip, Adresse.istPrivat(InetAddress.getByName(ip)))
        for (ip in listOf("8.8.8.8", "100.128.0.1", "100.63.0.1", "172.32.0.1", "2001:db8::1"))
            assertFalse(ip, Adresse.istPrivat(InetAddress.getByName(ip)))
    }
}

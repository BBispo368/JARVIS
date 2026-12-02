package dev.breno.jarvis.voice

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class WakeWordTest {
    @Test
    fun `detecta jarvis e separa o comando`() {
        assertEquals("que horas são?", WakeWord.extract("Jarvis, que horas são?"))
        assertEquals("abre o Spotify", WakeWord.extract("ei jarvis abre o Spotify"))
        assertEquals("", WakeWord.extract("Jarvis!"))
        assertEquals("liga a lanterna", WakeWord.extract("Djarvis liga a lanterna"))
        assertEquals("tudo bem", WakeWord.extract("jarves tudo bem"))
    }

    @Test
    fun `ignora frases sem a palavra`() {
        assertNull(WakeWord.extract("que horas são"))
        assertNull(WakeWord.extract("o jardim está bonito"))
        assertNull(WakeWord.extract(""))
    }
}

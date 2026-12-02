package dev.breno.jarvis.voice

import java.text.Normalizer

/** Detecta a palavra de ativação "Jarvis" no texto reconhecido (com as variações comuns do reconhecedor). */
object WakeWord {
    // "jarvis", "jarves", "javis", "djarvis", "jarvas", "giarvis"...
    private val PATTERN = Regex("\\b(?:d?j|gi?)a?r?v[iea]s\\b")

    private fun normalize(text: String) = Normalizer.normalize(text.lowercase(), Normalizer.Form.NFD)
        .replace(Regex("\\p{M}"), "")

    /**
     * null = não falou "Jarvis"; "" = só chamou ("Jarvis!"); senão o comando dito depois
     * ("Jarvis, que horas são" -> "que horas são").
     */
    fun extract(text: String): String? {
        val norm = normalize(text)
        val match = PATTERN.find(norm) ?: return null
        // O texto normalizado tem o mesmo tamanho do original só sem acentos combinados; corta no original
        // pela contagem de palavras para preservar a acentuação do comando.
        val wordsBefore = norm.substring(0, match.range.last + 1).split(Regex("\\s+")).count { it.isNotBlank() }
        val words = text.trim().split(Regex("\\s+"))
        return words.drop(wordsBefore).joinToString(" ").trim().trimStart(',', '.', '!', '?', ':', ';', '-').trim()
    }
}

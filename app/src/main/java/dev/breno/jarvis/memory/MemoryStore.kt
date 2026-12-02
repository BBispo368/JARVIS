package dev.breno.jarvis.memory

import android.content.Context
import dev.breno.jarvis.agent.JarvisTool
import dev.breno.jarvis.agent.Schemas
import dev.breno.jarvis.agent.ToolResult
import org.json.JSONArray
import org.json.JSONObject
import java.text.Normalizer
import java.time.LocalDate

/** Fatos que o Jarvis guarda sobre o Breno (preferências, pessoas, rotina), entre conversas. */
class MemoryStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("jarvis_memory", Context.MODE_PRIVATE)

    data class Fact(val text: String, val date: String)

    @Synchronized
    fun all(): List<Fact> = runCatching {
        val arr = JSONArray(prefs.getString(KEY, "[]"))
        (0 until arr.length()).map { arr.getJSONObject(it).let { o -> Fact(o.getString("t"), o.optString("d")) } }
    }.getOrDefault(emptyList())

    @Synchronized
    fun save(facts: List<Fact>) {
        val arr = JSONArray(facts.map { JSONObject().put("t", it.text).put("d", it.date) })
        prefs.edit().putString(KEY, arr.toString()).apply()
    }

    fun add(text: String): Boolean {
        val facts = all()
        if (facts.any { norm(it.text) == norm(text) }) return false
        save((facts + Fact(text.trim(), LocalDate.now().toString())).takeLast(MAX_FACTS))
        return true
    }

    fun forget(query: String): Int {
        val facts = all()
        val q = norm(query)
        val kept = if (q in setOf("tudo", "todos", "all")) emptyList() else facts.filterNot { norm(it.text).contains(q) }
        save(kept)
        return facts.size - kept.size
    }

    fun clear() = save(emptyList())

    /** Bloco para o system prompt (vazio se não há nada guardado). */
    fun promptBlock(): String {
        val facts = all()
        if (facts.isEmpty()) return ""
        return "O que você sabe sobre o Breno (memória de conversas anteriores):\n" +
            facts.joinToString("\n") { "- ${it.text}" }
    }

    fun tools(): List<JarvisTool> = listOf(
        object : JarvisTool {
            override val name = "memory_save"
            override val label = "Guardando na memória"
            override val description =
                "Guarda um fato duradouro sobre o Breno para lembrar em conversas futuras (preferências, nomes de " +
                    "pessoas próximas, rotina, gostos). Use quando ele contar algo assim ou pedir 'lembra que…'. " +
                    "Uma frase curta em terceira pessoa, ex.: 'O time do Breno é o Flamengo'."
            override val inputSchema = Schemas.obj("fact" to Schemas.string("O fato, em uma frase"))
            override suspend fun execute(input: org.json.JSONObject): ToolResult {
                val fact = input.optString("fact").trim()
                if (fact.isEmpty()) return ToolResult.error("fato vazio")
                return if (add(fact)) ToolResult.ok("Guardado.") else ToolResult.ok("Isso eu já sabia.")
            }
        },
        object : JarvisTool {
            override val name = "memory_forget"
            override val label = "Esquecendo"
            override val description =
                "Apaga da memória os fatos que contêm o texto informado, ou tudo com 'tudo'. Use quando o Breno pedir para esquecer algo."
            override val inputSchema = Schemas.obj("query" to Schemas.string("Parte do fato a esquecer, ou 'tudo'"))
            override suspend fun execute(input: org.json.JSONObject): ToolResult =
                ToolResult.ok("${forget(input.optString("query"))} fato(s) esquecido(s).")
        },
    )

    private companion object {
        const val KEY = "facts"
        const val MAX_FACTS = 100
        fun norm(s: String) = Normalizer.normalize(s.lowercase().trim(), Normalizer.Form.NFD)
            .replace(Regex("\\p{M}"), "")
    }
}

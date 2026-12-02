package dev.breno.jarvis.tools

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.location.LocationManager
import dev.breno.jarvis.agent.JarvisTool
import dev.breno.jarvis.agent.PermissionBroker
import dev.breno.jarvis.agent.Schemas
import dev.breno.jarvis.agent.ToolResult
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.TimeUnit

/** Responde perguntas com informação atual da web (implementado pelo cliente da IA ativa). */
fun interface WebSearcher {
    suspend fun searchAnswer(question: String): String
}

/** Ferramentas de informação da internet (grátis, sem chave). */
class WebTools(
    /** Lat/lon do celular (pede permissão de localização); null se não der. */
    private val locate: suspend () -> Pair<Double, Double>?,
    private val defaultCity: () -> String,
    private val searcher: () -> WebSearcher?,
    private val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS).readTimeout(15, TimeUnit.SECONDS).build(),
    private val urls: Urls = Urls(),
) {
    /** Endereços das APIs (trocáveis nos testes). */
    data class Urls(
        val geocoding: String = "https://geocoding-api.open-meteo.com/v1/search",
        val forecast: String = "https://api.open-meteo.com/v1/forecast",
        val fx: String = "https://api.frankfurter.dev/v1/latest",
        val crypto: String = "https://api.coingecko.com/api/v3/simple/price",
        val news: String = "https://news.google.com/rss",
    )

    private suspend fun getText(url: okhttp3.HttpUrl): String = withContext(Dispatchers.IO) {
        val req = Request.Builder().url(url).header("User-Agent", "Jarvis/1.0 (Android)").build()
        http.newCall(req).execute().use { resp ->
            if (!resp.isSuccessful) throw IOException("HTTP ${resp.code}")
            resp.body.string()
        }
    }

    // ------------------------------------------------------------------ clima

    private data class Place(val name: String, val lat: Double, val lon: Double)

    private suspend fun place(city: String): Place? {
        if (city.isNotBlank()) {
            val url = urls.geocoding.toHttpUrl().newBuilder()
                .addQueryParameter("name", city).addQueryParameter("count", "1")
                .addQueryParameter("language", "pt").build()
            val r = JSONObject(getText(url)).optJSONArray("results")?.optJSONObject(0) ?: return null
            val label = listOfNotNull(r.optString("name"), r.optString("admin1").takeIf { it.isNotBlank() }).joinToString(", ")
            return Place(label, r.getDouble("latitude"), r.getDouble("longitude"))
        }
        return locate()?.let { Place("sua localização", it.first, it.second) }
    }

    internal suspend fun weather(city: String, days: Int): String {
        val p = place(city.ifBlank { defaultCity() })
            ?: return if (city.isBlank() && defaultCity().isBlank())
                "Não sei onde você está: diga a cidade, configure 'Cidade' em Ajustes ou permita a localização."
            else "Não encontrei a cidade '$city'."
        val url = urls.forecast.toHttpUrl().newBuilder()
            .addQueryParameter("latitude", p.lat.toString()).addQueryParameter("longitude", p.lon.toString())
            .addQueryParameter("current", "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,precipitation")
            .addQueryParameter("daily", "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
            .addQueryParameter("timezone", "auto").addQueryParameter("forecast_days", days.coerceIn(1, 7).toString())
            .build()
        return formatWeather(p.name, JSONObject(getText(url)))
    }

    // -------------------------------------------------------------- cotações

    internal suspend fun quotes(symbols: List<String>): String {
        val wanted = symbols.map { it.uppercase(Locale.ROOT) }.ifEmpty { listOf("USD", "EUR", "BTC") }
        val lines = mutableListOf<String>()
        val fiat = wanted.filter { it in FIAT }
        for (code in fiat) {
            runCatching {
                val url = urls.fx.toHttpUrl().newBuilder().addQueryParameter("base", code).addQueryParameter("symbols", "BRL").build()
                val rate = JSONObject(getText(url)).getJSONObject("rates").getDouble("BRL")
                lines += "${FIAT.getValue(code)}: R$ %.2f".format(Locale.forLanguageTag("pt-BR"), rate)
            }.onFailure { lines += "${FIAT.getValue(code)}: indisponível agora" }
        }
        val crypto = wanted.filter { it in CRYPTO }
        if (crypto.isNotEmpty()) {
            runCatching {
                val ids = crypto.joinToString(",") { CRYPTO.getValue(it).first }
                val url = urls.crypto.toHttpUrl().newBuilder().addQueryParameter("ids", ids)
                    .addQueryParameter("vs_currencies", "brl").addQueryParameter("include_24hr_change", "true").build()
                val json = JSONObject(getText(url))
                for (code in crypto) {
                    val (id, label) = CRYPTO.getValue(code)
                    val o = json.optJSONObject(id) ?: continue
                    lines += "$label: R$ %,.2f (%+.1f%% em 24 h)".format(Locale.forLanguageTag("pt-BR"),
                        o.getDouble("brl"), o.optDouble("brl_24h_change", 0.0))
                }
            }.onFailure { lines += "Criptomoedas: indisponível agora" }
        }
        return if (lines.isEmpty()) "Não conheço essas moedas." else lines.joinToString("\n")
    }

    // ---------------------------------------------------------------- notícias

    internal suspend fun news(topic: String): String {
        val base = if (topic.isBlank()) urls.news.toHttpUrl().newBuilder()
        else urls.news.toHttpUrl().newBuilder().addPathSegment("search").addQueryParameter("q", topic)
        val url = base.addQueryParameter("hl", "pt-BR").addQueryParameter("gl", "BR").addQueryParameter("ceid", "BR:pt-419").build()
        val titles = parseRssTitles(getText(url)).take(6)
        if (titles.isEmpty()) return "Não achei notícias${if (topic.isNotBlank()) " sobre $topic" else ""}."
        return (if (topic.isBlank()) "Principais notícias:\n" else "Notícias sobre $topic:\n") + titles.joinToString("\n") { "- $it" }
    }

    // ------------------------------------------------------------------ tools

    val tools: List<JarvisTool> = listOf(
        tool("web_weather", "Vendo o clima",
            "Clima agora e previsão (1 a 7 dias). city \"\" usa a cidade dos Ajustes ou a localização do celular.",
            Schemas.obj("city" to Schemas.string("Cidade ou \"\""), "days" to Schemas.integer("Dias de previsão (1 a 7)"))) {
            weather(it.optString("city"), it.optInt("days", 1))
        },
        tool("web_quotes", "Vendo cotações",
            "Cotação em reais de moedas (USD, EUR, GBP, ARS, JPY, CNY, CAD, CHF) e criptomoedas (BTC, ETH, SOL).",
            QUOTES_SCHEMA) {
            val arr = it.optJSONArray("symbols") ?: JSONArray()
            quotes((0 until arr.length()).map { i -> arr.getString(i) })
        },
        tool("web_news", "Vendo notícias",
            "Manchetes atuais do Google Notícias (Brasil). topic \"\" = principais; ou um tema (ex.: 'Flamengo', 'economia').",
            Schemas.obj("topic" to Schemas.string("Tema ou \"\""))) {
            news(it.optString("topic"))
        },
        tool("web_search", "Pesquisando na web",
            "Pesquisa na internet e devolve uma resposta atual (resultados de jogos, preços, fatos recentes, horários).",
            Schemas.obj("question" to Schemas.string("A pergunta, completa"))) {
            val s = searcher() ?: throw IOException("pesquisa indisponível com a IA atual")
            s.searchAnswer(it.optString("question"))
        },
    )

    private fun tool(name: String, label: String, description: String, schema: JSONObject, run: suspend (JSONObject) -> String) =
        object : JarvisTool {
            override val name = name
            override val label = label
            override val description = description
            override val inputSchema = schema
            override suspend fun execute(input: JSONObject): ToolResult = try {
                ToolResult.ok(run(input))
            } catch (e: IOException) {
                ToolResult.error("sem resposta do serviço: ${e.message}")
            }
        }

    companion object {
        /** Última localização conhecida do celular (rede/GPS), pedindo a permissão se preciso. */
        @SuppressLint("MissingPermission") // pedida pelo broker logo antes
        suspend fun phoneLocation(context: Context, broker: PermissionBroker): Pair<Double, Double>? {
            if (!broker.request(Manifest.permission.ACCESS_COARSE_LOCATION)) return null
            val lm = context.getSystemService(LocationManager::class.java) ?: return null
            return listOf(LocationManager.NETWORK_PROVIDER, LocationManager.PASSIVE_PROVIDER, LocationManager.GPS_PROVIDER)
                .mapNotNull { p -> runCatching { lm.getLastKnownLocation(p) }.getOrNull() }
                .maxByOrNull { it.time }
                ?.let { it.latitude to it.longitude }
        }

        val FIAT = linkedMapOf("USD" to "Dólar", "EUR" to "Euro", "GBP" to "Libra", "ARS" to "Peso argentino",
            "JPY" to "Iene", "CNY" to "Yuan", "CAD" to "Dólar canadense", "CHF" to "Franco suíço")
        val CRYPTO = linkedMapOf("BTC" to ("bitcoin" to "Bitcoin"), "ETH" to ("ethereum" to "Ethereum"),
            "SOL" to ("solana" to "Solana"))

        private val QUOTES_SCHEMA: JSONObject = JSONObject()
            .put("type", "object")
            .put("properties", JSONObject().put("symbols", JSONObject()
                .put("type", "array")
                .put("description", "Códigos das moedas")
                .put("items", JSONObject().put("type", "string").put("enum", JSONArray(FIAT.keys + CRYPTO.keys)))))
            .put("required", JSONArray().put("symbols"))
            .put("additionalProperties", false)

        private val DAY = DateTimeFormatter.ofPattern("EEEE (d/MM)", Locale.forLanguageTag("pt-BR"))

        fun weatherText(code: Int): String = when (code) {
            0 -> "céu limpo"
            1 -> "poucas nuvens"
            2 -> "parcialmente nublado"
            3 -> "nublado"
            45, 48 -> "neblina"
            51, 53, 55 -> "garoa"
            56, 57 -> "garoa congelante"
            61 -> "chuva fraca"
            63 -> "chuva"
            65 -> "chuva forte"
            66, 67 -> "chuva congelante"
            71, 73, 75, 77 -> "neve"
            80 -> "pancadas de chuva fracas"
            81 -> "pancadas de chuva"
            82 -> "pancadas de chuva fortes"
            85, 86 -> "pancadas de neve"
            95 -> "trovoadas"
            96, 99 -> "trovoadas com granizo"
            else -> "tempo indefinido"
        }

        fun formatWeather(place: String, json: JSONObject): String {
            val sb = StringBuilder()
            json.optJSONObject("current")?.let { c ->
                sb.append("Agora em $place: %.0f°C (sensação %.0f°C), %s, vento %.0f km/h.".format(
                    Locale.ROOT, c.optDouble("temperature_2m"), c.optDouble("apparent_temperature"),
                    weatherText(c.optInt("weather_code", -1)), c.optDouble("wind_speed_10m")))
            }
            json.optJSONObject("daily")?.let { d ->
                val times = d.optJSONArray("time") ?: JSONArray()
                for (i in 0 until times.length()) {
                    val day = runCatching { LocalDate.parse(times.getString(i)).format(DAY) }.getOrDefault(times.getString(i))
                    val rain = d.optJSONArray("precipitation_probability_max")?.optInt(i, -1) ?: -1
                    sb.append("\n%s: %s, mín %.0f°C, máx %.0f°C%s".format(Locale.ROOT, day,
                        weatherText(d.optJSONArray("weather_code")?.optInt(i, -1) ?: -1),
                        d.optJSONArray("temperature_2m_min")?.optDouble(i) ?: Double.NaN,
                        d.optJSONArray("temperature_2m_max")?.optDouble(i) ?: Double.NaN,
                        if (rain >= 0) ", $rain% de chance de chuva" else ""))
                }
            }
            return sb.toString().ifBlank { "Sem dados do clima." }
        }

        private val ITEM_TITLE = Regex("<item>.*?<title>(?:<!\\[CDATA\\[)?(.*?)(?:]]>)?</title>", RegexOption.DOT_MATCHES_ALL)

        fun parseRssTitles(xml: String): List<String> = ITEM_TITLE.findAll(xml).map {
            it.groupValues[1].replace("&amp;", "&").replace("&quot;", "\"").replace("&#39;", "'")
                .replace("&lt;", "<").replace("&gt;", ">").trim()
        }.filter { it.isNotEmpty() }.toList()
    }
}

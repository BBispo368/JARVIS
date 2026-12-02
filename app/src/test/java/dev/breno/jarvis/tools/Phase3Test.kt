package dev.breno.jarvis.tools

import com.sun.net.httpserver.HttpServer
import dev.breno.jarvis.agent.ConversationHistory
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.net.InetSocketAddress

class Phase3Test {
    private lateinit var server: HttpServer
    private val routes = mutableMapOf<String, String>()
    private val queries = mutableListOf<String>()

    @Before
    fun setUp() {
        server = HttpServer.create(InetSocketAddress("127.0.0.1", 0), 0)
        server.createContext("/") { ex ->
            queries += ex.requestURI.toString()
            val body = routes.entries.firstOrNull { ex.requestURI.path.startsWith(it.key) }?.value
            val bytes = (body ?: "nope").toByteArray()
            ex.sendResponseHeaders(if (body == null) 404 else 200, bytes.size.toLong())
            ex.responseBody.use { it.write(bytes) }
        }
        server.start()
    }

    @After
    fun tearDown() = server.stop(0)

    private fun base() = "http://127.0.0.1:${server.address.port}"

    private fun web(location: Pair<Double, Double>? = null, city: String = "") = WebTools(
        locate = { location }, defaultCity = { city }, searcher = { null },
        urls = WebTools.Urls(
            geocoding = "${base()}/geo", forecast = "${base()}/forecast", fx = "${base()}/fx",
            crypto = "${base()}/crypto", news = "${base()}/rss",
        ),
    )

    @Test
    fun `clima com cidade usa geocoding e formata em portugues`() = runBlocking {
        routes["/geo"] = """{"results":[{"name":"Campinas","admin1":"São Paulo","latitude":-22.9,"longitude":-47.06}]}"""
        routes["/forecast"] = """{"current":{"temperature_2m":27.6,"apparent_temperature":30.5,"weather_code":63,"wind_speed_10m":15.6},
            "daily":{"time":["2026-12-02"],"weather_code":[95],"temperature_2m_max":[31.2],"temperature_2m_min":[19.8],"precipitation_probability_max":[80]}}"""
        val out = web().weather("Campinas", 1)
        assertTrue(out, out.startsWith("Agora em Campinas, São Paulo: 28°C (sensação 31°C), chuva, vento 16 km/h."))
        assertTrue(out, out.contains("trovoadas, mín 20°C, máx 31°C, 80% de chance de chuva"))
        assertTrue(queries.any { it.contains("latitude=-22.9") && it.contains("forecast_days=1") })
    }

    @Test
    fun `clima sem cidade usa localizacao e sem nada explica`() = runBlocking {
        routes["/forecast"] = """{"current":{"temperature_2m":20,"apparent_temperature":20,"weather_code":0,"wind_speed_10m":5}}"""
        assertTrue(web(location = -23.5 to -46.6).weather("", 1).startsWith("Agora em sua localização: 20°C"))
        assertTrue(web().weather("", 1).contains("Não sei onde você está"))
    }

    @Test
    fun `cotacoes de moeda e cripto`() = runBlocking {
        routes["/fx"] = """{"amount":1.0,"base":"USD","rates":{"BRL":5.5928}}"""
        routes["/crypto"] = """{"bitcoin":{"brl":333448,"brl_24h_change":-1.35}}"""
        val out = web().quotes(listOf("USD", "BTC"))
        assertTrue(out, out.contains("Dólar: R$ 5,59"))
        assertTrue(out, out.contains("Bitcoin: R$ 333.448,00 (-1,4% em 24 h)"))
    }

    @Test
    fun `noticias leem o rss`() = runBlocking {
        routes["/rss"] = """<rss><channel><title>Google Notícias</title>
            <item><title>Flamengo vence &amp; lidera - ge</title></item>
            <item><title><![CDATA[Dólar cai 1% - Valor]]></title></item></channel></rss>"""
        val out = web().news("flamengo")
        assertTrue(out, out.contains("- Flamengo vence & lidera - ge"))
        assertTrue(out, out.contains("- Dólar cai 1% - Valor"))
        assertTrue(queries.last().startsWith("/rss/search?q=flamengo"))
    }

    @Test
    fun `numero do whatsapp ganha codigo do brasil`() {
        assertEquals("5511999998888", ContactTools.whatsappNumber("(11) 99999-8888"))
        assertEquals("5511999998888", ContactTools.whatsappNumber("011 99999-8888"))
        assertEquals("351912345678", ContactTools.whatsappNumber("+351 912 345 678"))
        assertEquals("5511999998888", ContactTools.whatsappNumber("+55 11 99999-8888"))
    }

    @Test
    fun `busca aproximada de nomes`() {
        val names = listOf("Mãe ❤️", "João Silva", "Joana Prado", "Pedro")
        assertEquals(listOf("Mãe ❤️"), fuzzyPick("mae", names) { it })
        assertEquals(listOf("João Silva"), fuzzyPick("joao", names) { it })
        assertEquals(2, fuzzyPick("jo", names) { it }.size)
        assertEquals(listOf("João Silva"), fuzzyPick("joao s", names) { it })
    }

    @Test
    fun `historico salvo e recarregado`() {
        val h = ConversationHistory()
        h.addTurn(listOf(JSONObject().put("role", "user").put("content", "oi"),
            JSONObject().put("role", "assistant").put("content", JSONArray().put(JSONObject().put("type", "text").put("text", "olá")))))
        val copy = ConversationHistory()
        copy.load(JSONArray(h.toJson().toString()))
        assertEquals(1, copy.allTurns().size)
        assertEquals("oi", copy.window().first().getString("content"))
    }
}

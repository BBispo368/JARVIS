package dev.breno.jarvis.tools

import android.Manifest
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.ContentUris
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.media.AudioManager
import android.net.Uri
import android.os.BatteryManager
import android.provider.CalendarContract
import android.provider.ContactsContract
import android.provider.Settings
import dev.breno.jarvis.agent.JarvisTool
import dev.breno.jarvis.agent.PermissionBroker
import dev.breno.jarvis.agent.Schemas
import dev.breno.jarvis.agent.ToolResult
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.text.Normalizer
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale

internal fun norm(s: String) = Normalizer.normalize(s.lowercase(Locale.ROOT).trim(), Normalizer.Form.NFD)
    .replace(Regex("\\p{M}"), "").replace(Regex("[^a-z0-9 ]"), " ").replace(Regex("\\s+"), " ").trim()

/** Melhores nomes para um pedido falado ("mãe" acha "Mãe ❤️"; "joao" acha "João Silva"). */
internal fun <T> fuzzyPick(query: String, items: List<T>, name: (T) -> String): List<T> {
    val q = norm(query)
    if (q.isEmpty()) return emptyList()
    val exact = items.filter { norm(name(it)) == q }
    if (exact.isNotEmpty()) return exact
    val tokens = q.split(" ")
    return items.filter { item ->
        val n = norm(name(item))
        n.startsWith(q) || n.contains(q) || tokens.all { t -> n.split(" ").any { it.startsWith(t) } }
    }.sortedBy { norm(name(it)).length }
}

private suspend fun startActivity(context: Context, intent: Intent): Boolean = withContext(Dispatchers.Main) {
    try {
        context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        true
    } catch (e: ActivityNotFoundException) {
        false
    }
}

private abstract class SimpleTool(
    override val name: String,
    override val label: String,
    override val description: String,
    override val inputSchema: JSONObject,
) : JarvisTool

// ============================================================================ contatos

class ContactTools(private val context: Context, private val broker: PermissionBroker) {
    data class Contact(val name: String, val number: String)

    private suspend fun resolve(query: String): Result<Contact> {
        val digits = query.filter(Char::isDigit)
        if (digits.length >= 8 && digits.length >= query.count { it.isLetter() }) return Result.success(Contact(query, digits))
        if (!broker.request(Manifest.permission.READ_CONTACTS)) {
            return Result.failure(IllegalStateException("sem permissão para ler os contatos"))
        }
        val all = withContext(Dispatchers.IO) { loadContacts() }
        val hits = fuzzyPick(query, all) { it.name }
        val names = hits.map { it.name }.distinct()
        return when {
            hits.isEmpty() -> Result.failure(IllegalStateException("nenhum contato parecido com '$query'"))
            names.size > 1 && norm(names[0]) != norm(query) ->
                Result.failure(IllegalStateException("achei mais de um contato: ${names.take(5).joinToString(", ")}. Pergunte qual."))
            else -> Result.success(hits.first())
        }
    }

    private fun loadContacts(): List<Contact> {
        val out = mutableListOf<Contact>()
        val projection = arrayOf(
            ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME,
            ContactsContract.CommonDataKinds.Phone.NUMBER,
            ContactsContract.CommonDataKinds.Phone.TYPE,
        )
        context.contentResolver.query(
            ContactsContract.CommonDataKinds.Phone.CONTENT_URI, projection, null, null,
            "${ContactsContract.CommonDataKinds.Phone.TYPE} = ${ContactsContract.CommonDataKinds.Phone.TYPE_MOBILE} DESC",
        )?.use { c ->
            while (c.moveToNext()) {
                val name = c.getString(0) ?: continue
                val number = c.getString(1) ?: continue
                out += Contact(name, number)
            }
        }
        return out.distinctBy { it.name to it.number.filter(Char::isDigit) }
    }

    val tools: List<JarvisTool> = listOf(
        object : SimpleTool(
            "phone_call", "Ligando",
            "Liga para um contato do celular (pelo nome) ou número. Se houver mais de um contato parecido, devolve as opções.",
            Schemas.obj("contact" to Schemas.string("Nome do contato ou número")),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val contact = resolve(input.optString("contact")).getOrElse { return ToolResult.error(it.message ?: "erro") }
                val direct = broker.request(Manifest.permission.CALL_PHONE)
                val uri = Uri.parse("tel:" + Uri.encode(contact.number))
                val intent = Intent(if (direct) Intent.ACTION_CALL else Intent.ACTION_DIAL, uri)
                if (!startActivity(context, intent)) return ToolResult.error("não consegui abrir o telefone")
                return ToolResult.ok(if (direct) "Ligando para ${contact.name}." else "Abri o discador com o número de ${contact.name}; toque em ligar.")
            }
        },
        object : SimpleTool(
            "phone_message", "Preparando mensagem",
            "Abre o WhatsApp ou o SMS com a mensagem já escrita para um contato; o Breno só toca em enviar.",
            Schemas.obj(
                "contact" to Schemas.string("Nome do contato ou número"),
                "text" to Schemas.string("Texto da mensagem"),
                "app" to Schemas.string("Aplicativo", listOf("whatsapp", "sms")),
            ),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val contact = resolve(input.optString("contact")).getOrElse { return ToolResult.error(it.message ?: "erro") }
                val text = input.optString("text")
                val ok = if (input.optString("app") == "sms") {
                    startActivity(context, Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + Uri.encode(contact.number)))
                        .putExtra("sms_body", text))
                } else {
                    val url = "https://api.whatsapp.com/send?phone=${whatsappNumber(contact.number)}&text=${Uri.encode(text)}"
                    startActivity(context, Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                }
                return if (ok) ToolResult.ok("Mensagem para ${contact.name} pronta; é só tocar em enviar.")
                else ToolResult.error("não encontrei o aplicativo de mensagens")
            }
        },
    )

    companion object {
        /** WhatsApp quer o número com código do país e sem símbolos (assume Brasil se faltar). */
        fun whatsappNumber(number: String): String {
            var d = number.filter(Char::isDigit)
            if (d.startsWith("00")) d = d.drop(2)
            if (number.trim().startsWith("+")) return d
            if (d.startsWith("0")) d = d.drop(1) // 0XX de operadora/DDD
            return if (d.length in 10..11) "55$d" else d
        }
    }
}

// ============================================================================ agenda

class CalendarTools(private val context: Context, private val broker: PermissionBroker) {
    private val dayFmt = DateTimeFormatter.ofPattern("EEEE, d/MM", Locale.forLanguageTag("pt-BR"))
    private val timeFmt = DateTimeFormatter.ofPattern("HH:mm")

    val tools: List<JarvisTool> = listOf(
        object : SimpleTool(
            "phone_calendar_events", "Olhando a agenda",
            "Lista os compromissos da agenda do celular a partir de uma data (YYYY-MM-DD; \"\" = hoje) por N dias.",
            Schemas.obj("date" to Schemas.string("Data inicial YYYY-MM-DD ou \"\" para hoje"),
                "days" to Schemas.integer("Quantos dias (1 a 14)")),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                if (!broker.request(Manifest.permission.READ_CALENDAR)) return ToolResult.error("sem permissão para ler a agenda")
                val start = input.optString("date").takeIf { it.isNotBlank() }?.let { runCatching { LocalDate.parse(it) }.getOrNull() }
                    ?: LocalDate.now()
                val days = input.optInt("days", 1).coerceIn(1, 14)
                val events = withContext(Dispatchers.IO) { query(start, days) }
                if (events.isEmpty()) return ToolResult.ok("Nenhum compromisso entre ${start.format(dayFmt)} e os próximos $days dia(s).")
                return ToolResult.ok(events.joinToString("\n"))
            }
        },
        object : SimpleTool(
            "phone_calendar_add", "Marcando na agenda",
            "Cria um compromisso na agenda do celular (com lembrete 15 min antes). time \"\" = dia inteiro.",
            Schemas.obj(
                "title" to Schemas.string("Título"),
                "date" to Schemas.string("Data YYYY-MM-DD"),
                "time" to Schemas.string("Hora HH:MM ou \"\" para dia inteiro"),
                "duration_minutes" to Schemas.integer("Duração em minutos (60 se não souber)"),
                "location" to Schemas.string("Local ou \"\""),
            ),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                if (!broker.request(Manifest.permission.READ_CALENDAR, Manifest.permission.WRITE_CALENDAR)) {
                    return ToolResult.error("sem permissão para mexer na agenda")
                }
                val date = runCatching { LocalDate.parse(input.optString("date")) }.getOrElse {
                    return ToolResult.error("data inválida; use YYYY-MM-DD")
                }
                val time = input.optString("time").takeIf { it.isNotBlank() }?.let {
                    runCatching { LocalTime.parse(it.padStart(5, '0')) }.getOrElse { _ -> return ToolResult.error("hora inválida; use HH:MM") }
                }
                val minutes = input.optInt("duration_minutes", 60).coerceIn(5, 24 * 60)
                return withContext(Dispatchers.IO) {
                    insert(input.optString("title").ifBlank { "Compromisso" }, date, time, minutes, input.optString("location"))
                }
            }
        },
    )

    private fun query(start: LocalDate, days: Int): List<String> {
        val zone = ZoneId.systemDefault()
        val begin = start.atStartOfDay(zone).toInstant().toEpochMilli()
        val end = start.plusDays(days.toLong()).atStartOfDay(zone).toInstant().toEpochMilli()
        val uri = CalendarContract.Instances.CONTENT_URI.buildUpon().also {
            ContentUris.appendId(it, begin)
            ContentUris.appendId(it, end)
        }.build()
        val projection = arrayOf(
            CalendarContract.Instances.TITLE, CalendarContract.Instances.BEGIN,
            CalendarContract.Instances.ALL_DAY, CalendarContract.Instances.EVENT_LOCATION,
        )
        val out = mutableListOf<String>()
        context.contentResolver.query(uri, projection, null, null, "${CalendarContract.Instances.BEGIN} ASC")?.use { c ->
            while (c.moveToNext() && out.size < 30) {
                val title = c.getString(0) ?: "(sem título)"
                val allDay = c.getInt(2) == 1
                val whenUtc = java.time.Instant.ofEpochMilli(c.getLong(1))
                val dt = LocalDateTime.ofInstant(whenUtc, if (allDay) ZoneOffset.UTC else zone)
                val loc = c.getString(3)?.takeIf { it.isNotBlank() }?.let { " em $it" }.orEmpty()
                out += "- ${dt.format(dayFmt)} ${if (allDay) "(dia inteiro)" else "às ${dt.format(timeFmt)}"}: $title$loc"
            }
        }
        return out
    }

    private fun insert(title: String, date: LocalDate, time: LocalTime?, minutes: Int, location: String): ToolResult {
        val calId = primaryCalendarId() ?: return ToolResult.error("não achei uma agenda editável no celular")
        val values = ContentValues().apply {
            put(CalendarContract.Events.CALENDAR_ID, calId)
            put(CalendarContract.Events.TITLE, title)
            if (location.isNotBlank()) put(CalendarContract.Events.EVENT_LOCATION, location)
            if (time == null) {
                val utc = date.atStartOfDay(ZoneOffset.UTC).toInstant().toEpochMilli()
                put(CalendarContract.Events.DTSTART, utc)
                put(CalendarContract.Events.DTEND, utc + 24 * 3600_000L)
                put(CalendarContract.Events.ALL_DAY, 1)
                put(CalendarContract.Events.EVENT_TIMEZONE, "UTC")
            } else {
                val zone = ZoneId.systemDefault()
                val startMs = date.atTime(time).atZone(zone).toInstant().toEpochMilli()
                put(CalendarContract.Events.DTSTART, startMs)
                put(CalendarContract.Events.DTEND, startMs + minutes * 60_000L)
                put(CalendarContract.Events.EVENT_TIMEZONE, zone.id)
            }
        }
        val uri = context.contentResolver.insert(CalendarContract.Events.CONTENT_URI, values)
            ?: return ToolResult.error("a agenda recusou o compromisso")
        val reminder = ContentValues().apply {
            put(CalendarContract.Reminders.EVENT_ID, ContentUris.parseId(uri))
            put(CalendarContract.Reminders.MINUTES, 15)
            put(CalendarContract.Reminders.METHOD, CalendarContract.Reminders.METHOD_ALERT)
        }
        runCatching { context.contentResolver.insert(CalendarContract.Reminders.CONTENT_URI, reminder) }
        val whenText = date.format(dayFmt) + (time?.let { " às ${it.format(timeFmt)}" } ?: " (dia inteiro)")
        return ToolResult.ok("Marcado: $title, $whenText.")
    }

    private fun primaryCalendarId(): Long? {
        val projection = arrayOf(CalendarContract.Calendars._ID, CalendarContract.Calendars.IS_PRIMARY)
        val selection = "${CalendarContract.Calendars.VISIBLE} = 1 AND " +
            "${CalendarContract.Calendars.CALENDAR_ACCESS_LEVEL} >= ${CalendarContract.Calendars.CAL_ACCESS_CONTRIBUTOR}"
        var fallback: Long? = null
        context.contentResolver.query(CalendarContract.Calendars.CONTENT_URI, projection, selection, null, null)?.use { c ->
            while (c.moveToNext()) {
                if (c.getInt(1) == 1) return c.getLong(0)
                if (fallback == null) fallback = c.getLong(0)
            }
        }
        return fallback
    }
}

// ============================================================================ aparelho

class DeviceTools(private val context: Context) {
    val tools: List<JarvisTool> = listOf(
        object : SimpleTool(
            "phone_open_app", "Abrindo app no celular",
            "Abre um aplicativo instalado no celular pelo nome (aproximado), ex.: Instagram, Uber, Nubank.",
            Schemas.obj("name" to Schemas.string("Nome do app")),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val pm = context.packageManager
                val launchers = withContext(Dispatchers.IO) {
                    pm.queryIntentActivities(Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)
                        .map { it.loadLabel(pm).toString() to it.activityInfo.packageName }
                        .distinctBy { it.second }
                }
                val hits = fuzzyPick(input.optString("name"), launchers) { it.first }
                val best = hits.firstOrNull() ?: return ToolResult.error("não achei um app parecido com '${input.optString("name")}'")
                val intent = pm.getLaunchIntentForPackage(best.second) ?: return ToolResult.error("não consegui abrir ${best.first}")
                startActivity(context, intent)
                return ToolResult.ok("Abrindo ${best.first}.")
            }
        },
        object : SimpleTool(
            "phone_navigate", "Abrindo o mapa",
            "Abre o Google Maps com rota até um destino (endereço ou nome do lugar).",
            Schemas.obj(
                "destination" to Schemas.string("Destino"),
                "mode" to Schemas.string("Meio de transporte", listOf("driving", "walking", "transit", "bicycling")),
            ),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val dest = input.optString("destination").ifBlank { return ToolResult.error("para onde?") }
                val mode = input.optString("mode").ifBlank { "driving" }
                val uri = Uri.parse("https://www.google.com/maps/dir/?api=1&destination=${Uri.encode(dest)}&travelmode=$mode")
                val maps = Intent(Intent.ACTION_VIEW, uri).setPackage("com.google.android.apps.maps")
                val ok = startActivity(context, maps) || startActivity(context, Intent(Intent.ACTION_VIEW, uri))
                return if (ok) ToolResult.ok("Rota para $dest aberta no mapa.") else ToolResult.error("não achei um app de mapas")
            }
        },
        object : SimpleTool(
            "phone_status", "Vendo o celular",
            "Informa bateria (e se está carregando), modo de som e volume de mídia do celular.",
            Schemas.obj(),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val bm = context.getSystemService(BatteryManager::class.java)
                val level = bm?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: -1
                val status = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
                    ?.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
                val charging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
                val am = context.getSystemService(AudioManager::class.java)
                val ringer = when (am?.ringerMode) {
                    AudioManager.RINGER_MODE_SILENT -> "silencioso"
                    AudioManager.RINGER_MODE_VIBRATE -> "vibrar"
                    else -> "normal"
                }
                val media = am?.let { 100 * it.getStreamVolume(AudioManager.STREAM_MUSIC) / it.getStreamMaxVolume(AudioManager.STREAM_MUSIC).coerceAtLeast(1) }
                return ToolResult.ok("Bateria $level%${if (charging) " (carregando)" else ""}; som $ringer; volume de mídia ${media ?: "?"}%.")
            }
        },
        object : SimpleTool(
            "phone_sound", "Ajustando o som do celular",
            "Muda o modo de som do celular (normal, vibrar, silencioso; 'manter' para não mudar) e/ou o volume de mídia " +
                "(0 a 100; -1 para não mudar).",
            Schemas.obj(
                "mode" to Schemas.string("Modo de som", listOf("normal", "vibrar", "silencioso", "manter")),
                "media_volume" to Schemas.integer("0 a 100, ou -1 para não mudar"),
            ),
        ) {
            override suspend fun execute(input: JSONObject): ToolResult {
                val am = context.getSystemService(AudioManager::class.java) ?: return ToolResult.error("sem acesso ao áudio")
                val done = mutableListOf<String>()
                val vol = input.optInt("media_volume", -1)
                if (vol in 0..100) {
                    val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                    am.setStreamVolume(AudioManager.STREAM_MUSIC, (vol * max + 50) / 100, AudioManager.FLAG_SHOW_UI)
                    done += "volume de mídia em $vol%"
                }
                val mode = when (input.optString("mode")) {
                    "normal" -> AudioManager.RINGER_MODE_NORMAL
                    "vibrar" -> AudioManager.RINGER_MODE_VIBRATE
                    "silencioso" -> AudioManager.RINGER_MODE_SILENT
                    else -> null
                }
                if (mode != null) {
                    val nm = context.getSystemService(NotificationManager::class.java)
                    if (mode == AudioManager.RINGER_MODE_SILENT && nm?.isNotificationPolicyAccessGranted == false) {
                        startActivity(context, Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
                        return ToolResult.error("o Android exige liberar o acesso ao 'Não perturbe' para o Jarvis: abri a tela; " +
                            "ative o Jarvis e peça de novo")
                    }
                    try {
                        am.ringerMode = mode
                        done += "som em ${input.optString("mode")}"
                    } catch (e: SecurityException) {
                        return ToolResult.error("o Android não deixou mudar o modo de som")
                    }
                }
                return if (done.isEmpty()) ToolResult.ok("Nada mudou.") else ToolResult.ok(done.joinToString(" e ").replaceFirstChar { it.uppercase() } + ".")
            }
        },
    )
}

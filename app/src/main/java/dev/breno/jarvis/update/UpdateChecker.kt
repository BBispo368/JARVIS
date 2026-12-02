package dev.breno.jarvis.update

import dev.breno.jarvis.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Versão nova publicada nos Releases do GitHub. */
data class UpdateInfo(val version: String, val apkUrl: String, val page: String)

object UpdateChecker {
    const val REPO = "BBispo368/JARVIS"
    private val http = OkHttpClient.Builder().connectTimeout(8, TimeUnit.SECONDS).readTimeout(10, TimeUnit.SECONDS).build()

    fun parse(version: String): List<Int> =
        version.trim().trimStart('v', 'V').split(".").take(3).map { p -> p.filter(Char::isDigit).toIntOrNull() ?: 0 }
            .let { it + List(3 - it.size) { 0 } }

    fun isNewer(candidate: String, current: String): Boolean {
        val a = parse(candidate)
        val b = parse(current)
        for (i in 0 until 3) if (a[i] != b[i]) return a[i] > b[i]
        return false
    }

    /** Devolve a versão nova, ou null se já está na mais recente (ou se não deu para checar). */
    suspend fun check(currentVersion: String = BuildConfig.VERSION_NAME): UpdateInfo? = withContext(Dispatchers.IO) {
        runCatching {
            val request = Request.Builder()
                .url("https://api.github.com/repos/$REPO/releases/latest")
                .header("Accept", "application/vnd.github+json")
                .build()
            http.newCall(request).execute().use { resp ->
                if (!resp.isSuccessful) return@use null
                val json = JSONObject(resp.body.string())
                val tag = json.optString("tag_name")
                if (!isNewer(tag, currentVersion)) return@use null
                val assets = json.optJSONArray("assets")
                val apk = (0 until (assets?.length() ?: 0))
                    .mapNotNull { assets?.optJSONObject(it) }
                    .firstOrNull { it.optString("name").endsWith(".apk", ignoreCase = true) }
                    ?.optString("browser_download_url")
                    .orEmpty()
                UpdateInfo(tag.trimStart('v', 'V'), apk, json.optString("html_url"))
            }
        }.getOrNull()
    }
}

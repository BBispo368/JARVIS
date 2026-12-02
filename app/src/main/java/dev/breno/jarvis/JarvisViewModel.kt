package dev.breno.jarvis

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import dev.breno.jarvis.agent.ConversationHistory
import dev.breno.jarvis.agent.JarvisAgent
import dev.breno.jarvis.agent.JarvisTool
import dev.breno.jarvis.agent.PermissionBroker
import dev.breno.jarvis.api.ClaudeClient
import dev.breno.jarvis.api.MessagesApi
import dev.breno.jarvis.memory.MemoryStore
import dev.breno.jarvis.tools.CalendarTools
import dev.breno.jarvis.tools.ContactTools
import dev.breno.jarvis.tools.DeviceTools
import dev.breno.jarvis.tools.DescribeScreenTool
import dev.breno.jarvis.tools.VisionDescriber
import dev.breno.jarvis.tools.WakePcTool
import dev.breno.jarvis.tools.WebSearcher
import dev.breno.jarvis.pc.RemoteTool
import dev.breno.jarvis.tools.WebTools
import org.json.JSONObject
import java.io.File
import dev.breno.jarvis.api.GeminiClient
import dev.breno.jarvis.model.ChatMessage
import dev.breno.jarvis.model.DiscoveryState
import dev.breno.jarvis.model.JarvisStatus
import dev.breno.jarvis.model.JarvisUiState
import dev.breno.jarvis.model.PcStatus
import dev.breno.jarvis.model.Role
import dev.breno.jarvis.pc.PcAgentClient
import dev.breno.jarvis.pc.PcDiscovery
import dev.breno.jarvis.pc.PcPairing
import dev.breno.jarvis.update.UpdateChecker
import dev.breno.jarvis.settings.JarvisSettings
import dev.breno.jarvis.settings.Provider
import dev.breno.jarvis.settings.SettingsStore
import dev.breno.jarvis.tools.PhoneTools
import dev.breno.jarvis.voice.SentenceSplitter
import dev.breno.jarvis.voice.SpeechListener
import dev.breno.jarvis.voice.VoiceSpeaker
import dev.breno.jarvis.voice.WakeWord
import android.Manifest
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale

/**
 * Orquestra o ciclo ouvir → pensar (agente + ferramentas) → falar.
 *
 * Todos os métodos públicos são chamados na main thread (UI ou callbacks
 * já repassados pra main), então o SpeechRecognizer é sempre usado na main.
 */
class JarvisViewModel(application: Application) : AndroidViewModel(application) {

    private val settingsStore = SettingsStore(application)
    private val _state = MutableStateFlow(JarvisUiState(settings = settingsStore.load()))
    val state: StateFlow<JarvisUiState> = _state.asStateFlow()
    private val settings: JarvisSettings get() = _state.value.settings

    private var client: MessagesApi = newClient(settings)
    private var agent = JarvisAgent(client)
    private val history = ConversationHistory(maxMessages = MAX_HISTORY)
    private val historyFile = File(application.filesDir, "history.json")

    /** Ferramentas pedem permissões (contatos, agenda…) por aqui; a Activity mostra o pedido. */
    val permissions = PermissionBroker(application)
    val memory = MemoryStore(application)
    private val phoneTools: List<JarvisTool> = PhoneTools.all(application) +
        ContactTools(application, permissions).tools +
        CalendarTools(application, permissions).tools +
        DeviceTools(application).tools +
        WebTools({ WebTools.phoneLocation(application, permissions) }, { settings.city }, { client as? WebSearcher }).tools +
        memory.tools()

    private var pcTools: List<JarvisTool> = emptyList()
    private var pcJob: Job? = null
    private var discoveryJob: Job? = null

    private var nextId = 0L
    private var requestJob: Job? = null
    /** Mensagens (usuário + resposta parcial) do turno em andamento, para limpar se ele for abortado. */
    private var turnMessageIds = emptySet<Long>()

    private val listener = SpeechListener(application, object : SpeechListener.Callbacks {
        override fun onListeningStarted() {
            if (!wakeMode) _state.update { it.copy(error = null) }
        }

        override fun onMicLevel(level: Float) {
            if (_state.value.status == JarvisStatus.LISTENING) _state.update { it.copy(micLevel = level) }
        }

        override fun onPartialResult(text: String) {
            if (wakeMode) return
            if (_state.value.status == JarvisStatus.LISTENING) _state.update { it.copy(partialTranscript = text) }
        }

        override fun onFinalResult(text: String) {
            if (wakeMode) return onWakeResult(text)
            if (_state.value.status == JarvisStatus.LISTENING) sendToClaude(text)
        }

        override fun onNoSpeech() {
            if (wakeMode) return onWakeEnded(failed = false)
            // Silêncio: volta pro ocioso sem mensagem de erro.
            if (_state.value.status == JarvisStatus.LISTENING) goIdle()
        }

        override fun onError(message: String) {
            if (wakeMode) return onWakeEnded(failed = true, message = message)
            if (_state.value.status == JarvisStatus.LISTENING) goIdle(error = message)
        }
    })

    // ---------------------------------------------------------- mãos livres

    private val mainHandler = Handler(Looper.getMainLooper())
    private var wakeMode = false
    private var wakeFailures = 0
    private var foreground = false
    private val wakeRunnable = Runnable { maybeStartWake() }

    fun setHandsFree(enabled: Boolean) {
        val updated = settings.copy(handsFree = enabled)
        settingsStore.save(updated)
        _state.update { it.copy(settings = updated) }
        wakeFailures = 0
        if (enabled) scheduleWake(100) else stopWake()
    }

    /** A Activity avisa quando está visível: mãos livres só funciona com o app aberto. */
    fun setForeground(visible: Boolean) {
        foreground = visible
        if (visible) scheduleWake(300) else stopWake()
    }

    private fun scheduleWake(delayMs: Long) {
        mainHandler.removeCallbacks(wakeRunnable)
        if (settings.handsFree) mainHandler.postDelayed(wakeRunnable, delayMs)
    }

    private fun maybeStartWake() {
        val s = _state.value
        val micOk = ContextCompat.checkSelfPermission(getApplication(), Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        if (!settings.handsFree || !foreground || wakeMode || s.status != JarvisStatus.IDLE || s.showSettings ||
            settings.activeKey.isBlank() || !micOk || !listener.isAvailable()
        ) return
        wakeMode = true
        _state.update { it.copy(waitingWakeWord = true) }
        listener.start()
    }

    private fun stopWake() {
        mainHandler.removeCallbacks(wakeRunnable)
        if (wakeMode) {
            wakeMode = false
            listener.cancel()
        }
        _state.update { it.copy(waitingWakeWord = false) }
    }

    private fun onWakeResult(text: String) {
        wakeMode = false
        wakeFailures = 0
        _state.update { it.copy(waitingWakeWord = false) }
        val command = WakeWord.extract(text)
        when {
            command == null -> scheduleWake(150)            // falou outra coisa: continua esperando
            command.isBlank() -> startListening()           // "Jarvis!" -> agora ouve o pedido
            else -> sendToClaude(command)                   // "Jarvis, que horas são?"
        }
    }

    private fun onWakeEnded(failed: Boolean, message: String? = null) {
        wakeMode = false
        _state.update { it.copy(waitingWakeWord = false) }
        if (!failed) return scheduleWake(150)
        wakeFailures++
        if (wakeFailures >= 5) {
            _state.update { it.copy(error = "Mãos livres pausado: ${message ?: "erro no microfone"}. Toque no orb para tentar de novo.") }
            wakeFailures = 0
            return
        }
        scheduleWake(minOf(30_000L, 1000L shl wakeFailures))
    }

    private val speaker = VoiceSpeaker(
        context = application,
        onFinished = ::onSpeechFinished,
        onError = { message -> _state.update { it.copy(error = message) } },
    )

    init {
        if (settings.activeKey.isBlank()) {
            _state.update { it.copy(error = MISSING_KEY_ERROR, showSettings = true) }
        }
        loadHistory()
        refreshPcTools()
        viewModelScope.launch { _state.update { it.copy(update = UpdateChecker.check()) } }
    }

    fun dismissUpdate() {
        _state.update { it.copy(update = null) }
    }

    // ---------------------------------------------------------------- orb

    /** Toque no orb (a Activity só chama isso com a permissão de microfone concedida). */
    fun onOrbTapped() {
        when (_state.value.status) {
            JarvisStatus.IDLE -> {
                stopWake()
                startListening()
            }
            JarvisStatus.LISTENING -> {
                listener.cancel()
                goIdle()
            }
            JarvisStatus.SPEAKING -> {
                speaker.stop()
                abortTurnIfRunning()
                startListening()
            }
            JarvisStatus.THINKING -> Unit // aguardando a API / ferramentas
        }
    }

    fun onPermissionDenied() {
        goIdle(error = "Preciso da permissão do microfone para ouvir você.")
    }

    fun setConversationMode(enabled: Boolean) {
        _state.update { it.copy(conversationMode = enabled) }
    }

    // ----------------------------------------------------------- ajustes

    fun openSettings() {
        stopWake()
        if (_state.value.status == JarvisStatus.LISTENING) listener.cancel()
        if (_state.value.status == JarvisStatus.SPEAKING) speaker.stop()
        abortTurnIfRunning()
        goIdle()
        _state.update { it.copy(showSettings = true, discovery = DiscoveryState()) }
    }

    fun closeSettings() {
        discoveryJob?.cancel()
        _state.update { it.copy(showSettings = false, discovery = DiscoveryState()) }
        scheduleWake(300)
    }

    fun saveSettings(new: JarvisSettings) {
        val clean = new.copy(
            geminiKey = new.geminiKey.trim(),
            geminiModel = new.geminiModel.trim().ifBlank { JarvisSettings.DEFAULT_GEMINI_MODEL },
            apiKey = new.apiKey.trim(),
            model = new.model.trim().ifBlank { BuildConfig.CLAUDE_MODEL },
            pcUrl = new.pcUrl.trim().trimEnd('/'),
            pcRemoteUrl = new.pcRemoteUrl.trim().trimEnd('/'),
            pcToken = new.pcToken.trim(),
        )
        // Cada provedor tem seu formato de histórico: trocar de IA começa uma conversa nova.
        if (clean.provider != settings.provider || clean.activeModel() != settings.activeModel()) {
            clearConversation()
        }
        settingsStore.save(clean)
        client = newClient(clean)
        agent = JarvisAgent(client)
        pcTools = emptyList()
        pcJob?.cancel()
        _state.update {
            it.copy(
                settings = clean,
                error = if (clean.activeKey.isBlank()) MISSING_KEY_ERROR else null,
            )
        }
        closeSettings()
        refreshPcTools()
    }

    /**
     * Pareamento: você só digita o código que aparece no PC. O app tenta os endereços que já conhece
     * e os PCs que a busca na rede encontrar, até um aceitar o código.
     */
    fun pairWithCode(code: String, manualUrl: String) {
        val clean = code.filter(Char::isDigit)
        if (clean.length != 6) {
            _state.update { it.copy(discovery = DiscoveryState(message = "O código tem 6 dígitos.")) }
            return
        }
        if (discoveryJob?.isActive == true) return
        _state.update { it.copy(discovery = DiscoveryState(searching = true, message = "Procurando o PC…")) }
        discoveryJob = viewModelScope.launch {
            val candidates = buildList {
                manualUrl.trim().takeIf { it.isNotEmpty() }?.let(::add)
                addAll(runCatching { PcDiscovery.discover() }.getOrDefault(emptyList()).map { it.url })
                add(settings.pcUrl)
                add(settings.pcRemoteUrl)
            }.filter { it.isNotBlank() }.map { it.trimEnd('/') }.distinct()

            if (candidates.isEmpty()) {
                _state.update {
                    it.copy(discovery = DiscoveryState(message = "Não achei o PC na rede. O Jarvis Agent está aberto? " +
                        "Se estiver fora de casa, preencha o endereço do Tailscale e tente de novo."))
                }
                return@launch
            }
            var lastError: String? = null
            for (url in candidates) {
                val result = try {
                    PcPairing.pair(url, clean, android.os.Build.MODEL ?: "celular")
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    lastError = e.message
                    null
                } ?: continue

                val updated = settings.copy(
                    pcUrl = result.url,
                    pcToken = result.token,
                    pcName = result.name,
                    pcMacs = result.macs.joinToString(","),
                    pcRemoteUrl = result.remoteUrl.ifBlank { settings.pcRemoteUrl },
                )
                settingsStore.save(updated)
                pcTools = emptyList()
                _state.update {
                    it.copy(
                        settings = updated,
                        discovery = DiscoveryState(message = "Pareado com ${result.name}!", foundUrl = result.url),
                    )
                }
                refreshPcTools()
                return@launch
            }
            _state.update {
                it.copy(discovery = DiscoveryState(message = lastError?.let { e -> "Não deu: $e" }
                    ?: "Código errado ou expirado. Confira o código no ícone do Jarvis perto do relógio."))
            }
        }
    }

    /** Botão "Procurar PC na rede" da tela de Ajustes. */
    fun discoverPc() {
        if (discoveryJob?.isActive == true) return
        _state.update { it.copy(discovery = DiscoveryState(searching = true, message = "Procurando…")) }
        discoveryJob = viewModelScope.launch {
            val found = try {
                PcDiscovery.discover()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                emptyList()
            }
            _state.update {
                it.copy(
                    discovery = if (found.isEmpty()) {
                        DiscoveryState(message = "Nenhum PC encontrado. O jarvis_agent.py está rodando na mesma rede?")
                    } else {
                        val pc = found.first()
                        val extra = if (found.size > 1) " (e mais ${found.size - 1})" else ""
                        DiscoveryState(message = "Encontrei ${pc.name} em ${pc.url}$extra", foundUrl = pc.url)
                    }
                )
            }
        }
    }

    // ------------------------------------------------------------------ PC

    /**
     * Busca (de novo) as ferramentas do PC, nesta ordem:
     *  1. endereço da rede de casa;
     *  2. endereço remoto (ex.: Tailscale), para quando você está fora;
     *  3. busca por broadcast na rede atual, que atualiza o endereço de casa se o IP mudou.
     */
    fun refreshPcTools() {
        if (settings.pcToken.isBlank()) {
            pcTools = emptyList()
            _state.update { it.copy(pcStatus = PcStatus.NOT_CONFIGURED, pcToolCount = 0) }
            return
        }
        if (pcJob?.isActive == true) return
        if (pcTools.isEmpty()) _state.update { it.copy(pcStatus = PcStatus.CHECKING) }
        pcJob = viewModelScope.launch {
            val token = settings.pcToken
            val known = listOf(settings.pcUrl, settings.pcRemoteUrl).filter { it.isNotBlank() }.distinct()
            var tools: List<JarvisTool>? = null
            for (url in known) {
                val client = PcAgentClient(url, token)
                if (!client.isConfigured) continue
                tools = tryFetch(client)
                if (tools != null) break
            }
            if (tools == null) {
                for (found in runCatching { PcDiscovery.discover() }.getOrDefault(emptyList())) {
                    if (found.url in known) continue
                    val candidate = PcAgentClient(found.url, token)
                    tools = tryFetch(candidate)
                    if (tools != null) {
                        // O IP de casa mudou: guarda o novo (o endereço remoto nunca é trocado).
                        val updated = settings.copy(pcUrl = found.url)
                        settingsStore.save(updated)
                        _state.update { it.copy(settings = updated) }
                        break
                    }
                }
            }
            pcTools = tools.orEmpty()
            _state.update {
                it.copy(pcStatus = if (tools != null) PcStatus.ONLINE else PcStatus.OFFLINE, pcToolCount = pcTools.size)
            }
        }
    }

    /**
     * Ferramentas do PC para a IA: o print cru (pc_screenshot) vira "descrever a tela" e, com MACs
     * conhecidos, entra "ligar o PC" (que funciona justamente com o PC desligado).
     */
    private fun pcToolsForModel(): List<JarvisTool> {
        val visible = pcTools.filter { it.name != "pc_screenshot" }.toMutableList<JarvisTool>()
        (pcTools.firstOrNull { it.name == "pc_screenshot" } as? RemoteTool)?.let { shot ->
            visible += DescribeScreenTool(shot.client) { client as? VisionDescriber }
        }
        if (settings.pcMacs.isNotBlank()) visible += WakePcTool { settings.pcMacs.split(",") }
        return visible
    }

    private suspend fun tryFetch(client: PcAgentClient): List<JarvisTool>? = try {
        client.fetchTools()
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        null
    }

    // --------------------------------------------------------------- turno

    private fun startListening() {
        if (settings.activeKey.isBlank()) {
            goIdle(error = MISSING_KEY_ERROR)
            return
        }
        if (!listener.isAvailable()) {
            goIdle(error = "Este aparelho não tem reconhecimento de voz disponível (instale/ative o app do Google).")
            return
        }
        mainHandler.removeCallbacks(wakeRunnable)
        wakeMode = false
        _state.update {
            it.copy(status = JarvisStatus.LISTENING, partialTranscript = "", micLevel = 0f, error = null,
                waitingWakeWord = false)
        }
        listener.start()
    }

    private fun sendToClaude(text: String) {
        val userMessage = ChatMessage(nextId++, Role.USER, text)
        val replyId = nextId++
        turnMessageIds = setOf(userMessage.id, replyId)
        _state.update {
            it.copy(
                status = JarvisStatus.THINKING,
                messages = it.messages + userMessage,
                partialTranscript = "",
                micLevel = 0f,
                activity = null,
            )
        }

        // Fotografia das ferramentas: o conjunto não muda durante o turno.
        val tools = phoneTools + pcToolsForModel()
        val pcOnline = pcTools.isNotEmpty()
        val currentAgent = agent
        val splitter = SentenceSplitter()
        val streamed = StringBuilder()
        speaker.begin()

        requestJob?.cancel()
        requestJob = viewModelScope.launch {
            try {
                val result = currentAgent.runTurn(
                    system = systemPrompt(pcOnline, memory.promptBlock()),
                    history = history.window(),
                    userText = text,
                    tools = tools,
                    onTextDelta = { delta ->
                        withContext(Dispatchers.Main) {
                            streamed.append(delta)
                            showReply(replyId, streamed.toString())
                            splitter.push(delta).forEach(::speakSentence)
                        }
                    },
                    onToolStart = { tool -> _state.update { it.copy(activity = tool.label) } },
                )
                history.addTurn(result.messages)
                saveHistory()
                showReply(replyId, result.text)
                splitter.flush().takeIf { it.isNotBlank() }?.let(::speakSentence)
                if (result.unstreamedTail.isNotBlank()) speakSentence(result.unstreamedTail)
                turnMessageIds = emptySet()
                // Se nada foi falado (texto vazio), o end() já dispara onFinished.
                if (_state.value.status == JarvisStatus.THINKING) {
                    _state.update { it.copy(status = JarvisStatus.SPEAKING) }
                }
                speaker.end()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                speaker.stop()
                removeTurnMessages()
                goIdle(error = e.message ?: "Falha ao falar com a IA.")
            } finally {
                refreshPcTools()
            }
        }
    }

    /** Fala uma frase e, na primeira, passa o estado para SPEAKING. */
    private fun speakSentence(sentence: String) {
        speaker.enqueue(sentence)
        _state.update { it.copy(status = JarvisStatus.SPEAKING, activity = null) }
    }

    /** Cria ou atualiza a bolha de resposta do turno atual. */
    private fun showReply(id: Long, text: String) {
        if (text.isBlank()) return
        _state.update { s ->
            val exists = s.messages.any { it.id == id }
            val messages = if (exists) s.messages.map { if (it.id == id) it.copy(text = text) else it }
            else s.messages + ChatMessage(id, Role.ASSISTANT, text)
            s.copy(messages = messages)
        }
    }

    /** Toque no meio da resposta: cancela a chamada e descarta o turno (não entra no histórico). */
    private fun abortTurnIfRunning() {
        if (requestJob?.isActive == true) {
            requestJob?.cancel()
            removeTurnMessages()
        }
    }

    private fun removeTurnMessages() {
        val ids = turnMessageIds
        turnMessageIds = emptySet()
        if (ids.isNotEmpty()) _state.update { s -> s.copy(messages = s.messages.filterNot { it.id in ids }) }
    }

    private fun onSpeechFinished() {
        if (_state.value.status != JarvisStatus.SPEAKING) return
        if (_state.value.conversationMode && !_state.value.showSettings) startListening() else goIdle()
    }

    private fun goIdle(error: String? = null) {
        _state.update {
            it.copy(
                status = JarvisStatus.IDLE,
                partialTranscript = "",
                micLevel = 0f,
                activity = null,
                error = error ?: it.error.takeIf { e -> e == MISSING_KEY_ERROR },
            )
        }
        scheduleWake(400)
    }

    // ------------------------------------------------------------ histórico

    /** Apaga a conversa (tela e histórico salvo). A memória de fatos continua. */
    fun clearConversation() {
        history.clear()
        runCatching { historyFile.delete() }
        _state.update { it.copy(messages = emptyList()) }
    }

    fun clearMemory() = memory.clear()

    private fun saveHistory() {
        val json = JSONObject().put("provider", settings.provider.id).put("turns", history.toJson()).toString()
        viewModelScope.launch(Dispatchers.IO) { runCatching { historyFile.writeText(json) } }
    }

    private fun loadHistory() {
        val json = runCatching { JSONObject(historyFile.readText()) }.getOrNull() ?: return
        if (json.optString("provider") != settings.provider.id) return
        history.load(json.optJSONArray("turns") ?: return)
        val bubbles = history.allTurns().flatMap { turn ->
            val user = turn.first().optString("content")
            val reply = ClaudeClient.extractText(turn.last().optJSONArray("content") ?: org.json.JSONArray())
            listOfNotNull(
                user.takeIf { it.isNotBlank() }?.let { ChatMessage(nextId++, Role.USER, it) },
                reply.takeIf { it.isNotBlank() }?.let { ChatMessage(nextId++, Role.ASSISTANT, it) },
            )
        }
        _state.update { it.copy(messages = bubbles) }
    }

    override fun onCleared() {
        mainHandler.removeCallbacksAndMessages(null)
        requestJob?.cancel()
        pcJob?.cancel()
        discoveryJob?.cancel()
        listener.destroy()
        speaker.shutdown()
        super.onCleared()
    }

    companion object {
        private const val MAX_HISTORY = 20
        private const val MISSING_KEY_ERROR = "Chave da IA vazia. Toque em Ajustes e cole sua chave."

        private fun JarvisSettings.activeModel() = if (provider == Provider.GEMINI) geminiModel else model

        private fun newClient(s: JarvisSettings): MessagesApi = when (s.provider) {
            Provider.GEMINI -> GeminiClient(apiKey = s.geminiKey, model = s.geminiModel)
            Provider.CLAUDE -> ClaudeClient(apiKey = s.apiKey, model = s.model)
        }

        private const val SYSTEM_PROMPT =
            "Você é o Jarvis, assistente pessoal do Breno. Responda sempre em português do Brasil, " +
                "curto e direto (1 a 3 frases), pois a resposta será falada em voz alta. Nunca use markdown, " +
                "listas, emojis ou código. Tom inteligente, leal, com humor seco e leve ironia britânica; " +
                "chame-o de 'senhor' de vez em quando. Se não puder fazer algo, diga em uma frase."

        private const val TOOLS_PROMPT =
            "Você tem ferramentas para agir no celular (phone_), no computador do Breno (pc_), buscar informação " +
                "atual na internet (web_: clima, cotações, notícias, pesquisa) e guardar fatos (memory_). " +
                "Quando ele pedir uma ação, use a ferramenta certa sem pedir permissão e depois confirme em uma " +
                "frase curta o que fez. Para fatos atuais (placares, preços, notícias, horários) use web_ em vez de " +
                "chutar. Se uma ferramenta falhar, diga o motivo em uma frase. Antes de algo irreversível (desligar " +
                "ou reiniciar o PC, encerrar programa à força, esvaziar a lixeira), pergunte se ele tem certeza e só " +
                "depois chame com confirmed=true. Se ele contar algo pessoal duradouro (gostos, pessoas, rotina), " +
                "guarde com memory_save sem anunciar."

        private val DATE_FORMAT =
            DateTimeFormatter.ofPattern("EEEE, d 'de' MMMM 'de' yyyy, HH:mm", Locale.forLanguageTag("pt-BR"))

        private fun systemPrompt(pcOnline: Boolean, memoryBlock: String): String {
            val pcLine = if (pcOnline) "O computador do Breno está conectado."
            else "O computador do Breno está desconectado agora; as ferramentas pc_ não estão disponíveis."
            val memory = if (memoryBlock.isBlank()) "" else "\n\n$memoryBlock"
            return "$SYSTEM_PROMPT\n\n$TOOLS_PROMPT $pcLine$memory\n\n" +
                "Data e hora atuais: ${LocalDateTime.now().format(DATE_FORMAT)}."
        }
    }
}

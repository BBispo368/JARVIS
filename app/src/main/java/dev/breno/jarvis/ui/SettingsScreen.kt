package dev.breno.jarvis.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import dev.breno.jarvis.model.DiscoveryState
import dev.breno.jarvis.settings.JarvisSettings
import dev.breno.jarvis.settings.Provider
import dev.breno.jarvis.ui.theme.JarvisColors

@Composable
fun SettingsScreen(
    initial: JarvisSettings,
    discovery: DiscoveryState,
    onDiscover: () -> Unit,
    onPair: (code: String, manualUrl: String) -> Unit,
    onSave: (JarvisSettings) -> Unit,
    onCancel: () -> Unit,
    onClearConversation: () -> Unit = {},
    onClearMemory: () -> Unit = {},
    memoryCount: Int = 0,
) {
    var provider by rememberSaveable { mutableStateOf(initial.provider) }
    var geminiKey by rememberSaveable { mutableStateOf(initial.geminiKey) }
    var geminiModel by rememberSaveable { mutableStateOf(initial.geminiModel) }
    var apiKey by rememberSaveable { mutableStateOf(initial.apiKey) }
    var model by rememberSaveable { mutableStateOf(initial.model) }
    var pcUrl by rememberSaveable { mutableStateOf(initial.pcUrl) }
    var pcRemoteUrl by rememberSaveable { mutableStateOf(initial.pcRemoteUrl) }
    var pcToken by rememberSaveable { mutableStateOf(initial.pcToken) }
    var city by rememberSaveable { mutableStateOf(initial.city) }
    var cleared by rememberSaveable { mutableStateOf("") }
    var showSecrets by rememberSaveable { mutableStateOf(false) }
    var showAdvanced by rememberSaveable { mutableStateOf(initial.pcToken.isNotBlank() && initial.pcName.isBlank()) }
    var pairCode by rememberSaveable { mutableStateOf("") }

    // A busca na rede preenche o endereço sozinha.
    LaunchedEffect(discovery.foundUrl) { discovery.foundUrl?.let { pcUrl = it } }
    // Pareou com a tela aberta: puxa o token e os endereços novos (senão o Salvar gravaria os antigos).
    LaunchedEffect(initial.pcToken, initial.pcUrl, initial.pcRemoteUrl) {
        pcToken = initial.pcToken
        pcUrl = initial.pcUrl
        pcRemoteUrl = initial.pcRemoteUrl
    }
    BackHandler(onBack = onCancel)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(JarvisColors.Background)
            .systemBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text("Ajustes", color = JarvisColors.Cyan, fontSize = 22.sp, letterSpacing = 4.sp)

        Section("Inteligência")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Provider.entries.forEach { p ->
                val selected = p == provider
                if (selected) {
                    Button(
                        onClick = { provider = p },
                        colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.Cyan),
                    ) { Text(p.label, color = JarvisColors.Background) }
                } else {
                    OutlinedButton(onClick = { provider = p }) { Text(p.label) }
                }
            }
        }
        when (provider) {
            Provider.GEMINI -> {
                Hint("Crie uma chave grátis em aistudio.google.com/apikey (conta Google, sem cartão).")
                Field("Chave do Gemini", geminiKey, { geminiKey = it }, secret = !showSecrets)
                Field("Modelo do Gemini", geminiModel, { geminiModel = it })
            }
            Provider.CLAUDE -> {
                Hint("Precisa de uma chave da API da Anthropic (console), separada da assinatura do claude.ai.")
                Field("Chave da API do Claude", apiKey, { apiKey = it }, secret = !showSecrets)
                Field("Modelo do Claude", model, { model = it })
            }
        }

        Section("Computador")
        if (initial.pcName.isNotBlank()) Hint("Pareado com: ${initial.pcName}")
        Hint(
            "Parear com o PC: clique no ícone do Jarvis perto do relógio do Windows, veja o código de 6 dígitos " +
                "e digite aqui. Não precisa saber IP nem token."
        )
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            OutlinedTextField(
                value = pairCode,
                onValueChange = { pairCode = it.filter(Char::isDigit).take(6) },
                label = { Text("Código") },
                singleLine = true,
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword),
                colors = fieldColors(),
                modifier = Modifier.weight(1f),
            )
            Button(
                onClick = { onPair(pairCode, pcRemoteUrl) },
                enabled = pairCode.length == 6 && !discovery.searching,
                colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.Cyan),
                modifier = Modifier.padding(top = 8.dp),
            ) { Text(if (discovery.searching) "Pareando…" else "Parear", color = JarvisColors.Background) }
        }
        discovery.message?.let { Hint(it) }
        Hint("Fora de casa: instale o Tailscale no PC e no celular e coloque aqui o endereço dele, ex.: http://meu-pc:8765")
        Field("Endereço do PC fora de casa (Tailscale)", pcRemoteUrl, { pcRemoteUrl = it }, keyboard = KeyboardType.Uri)

        TextButton(onClick = { showAdvanced = !showAdvanced }) {
            Text(if (showAdvanced) "Esconder opções avançadas" else "Opções avançadas do PC", color = JarvisColors.TextMuted)
        }
        if (showAdvanced) {
            Field("Token do PC", pcToken, { pcToken = it }, secret = !showSecrets)
            Field("Endereço do PC em casa", pcUrl, { pcUrl = it }, keyboard = KeyboardType.Uri)
            OutlinedButton(onClick = onDiscover, enabled = !discovery.searching) {
                Text(if (discovery.searching) "Procurando…" else "Procurar PC na rede")
            }
        }

        Section("Celular e conversa")
        Field("Cidade para o clima (vazio = localização do celular)", city, { city = it })
        Hint("O Jarvis lembra $memoryCount fato(s) sobre você e guarda a conversa ao fechar o app.")
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = { onClearConversation(); cleared = "Conversa apagada." }) { Text("Apagar conversa") }
            OutlinedButton(onClick = { onClearMemory(); cleared = "Memória apagada." }) { Text("Esquecer tudo") }
        }
        if (cleared.isNotEmpty()) Hint(cleared)

        TextButton(onClick = { showSecrets = !showSecrets }) {
            Text(if (showSecrets) "Ocultar chaves" else "Mostrar chaves", color = JarvisColors.TextMuted)
        }

        Spacer(Modifier.height(4.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            OutlinedButton(onClick = onCancel) { Text("Cancelar") }
            Button(
                onClick = {
                    // copy(): preserva o que a tela não edita (nome e MACs do PC pareado).
                    onSave(
                        initial.copy(
                            provider = provider,
                            geminiKey = geminiKey,
                            geminiModel = geminiModel,
                            apiKey = apiKey,
                            model = model,
                            pcUrl = pcUrl,
                            pcRemoteUrl = pcRemoteUrl,
                            pcToken = pcToken,
                            city = city,
                        )
                    )
                },
                colors = ButtonDefaults.buttonColors(containerColor = JarvisColors.Cyan),
            ) { Text("Salvar", color = JarvisColors.Background) }
        }
    }
}

@Composable
private fun Section(title: String) {
    Text(title, color = JarvisColors.TextPrimary, fontSize = 15.sp, modifier = Modifier.padding(top = 8.dp))
}

@Composable
private fun Hint(text: String) {
    Text(text, color = JarvisColors.TextMuted, fontSize = 13.sp)
}

@Composable
private fun Field(
    label: String,
    value: String,
    onChange: (String) -> Unit,
    secret: Boolean = false,
    keyboard: KeyboardType = KeyboardType.Text,
) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        singleLine = true,
        visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
        keyboardOptions = KeyboardOptions(
            keyboardType = if (secret) KeyboardType.Password else keyboard,
            autoCorrectEnabled = false,
        ),
        colors = fieldColors(),
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun fieldColors() = OutlinedTextFieldDefaults.colors(
    focusedTextColor = JarvisColors.TextPrimary,
    unfocusedTextColor = JarvisColors.TextPrimary,
    focusedBorderColor = JarvisColors.Cyan,
    focusedLabelColor = JarvisColors.Cyan,
    unfocusedLabelColor = JarvisColors.TextMuted,
    cursorColor = JarvisColors.Cyan,
)

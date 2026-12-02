package dev.breno.jarvis.tools

import dev.breno.jarvis.agent.JarvisTool
import dev.breno.jarvis.agent.Schemas
import dev.breno.jarvis.agent.ToolResult
import dev.breno.jarvis.pc.PcAgentClient
import dev.breno.jarvis.pc.PcDiscovery
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.IOException
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress

/** Descreve uma imagem (implementado pelo cliente da IA ativa). */
fun interface VisionDescriber {
    suspend fun describeImage(prompt: String, mime: String, base64: String): String
}

/** "O que tem na minha tela?": pede o print ao PC e manda para a IA; só o texto volta para a conversa. */
class DescribeScreenTool(
    private val pc: PcAgentClient,
    private val describer: () -> VisionDescriber?,
) : JarvisTool {
    override val name = "pc_describe_screen"
    override val label = "Olhando a tela do PC"
    override val description =
        "Olha a tela do computador agora e responde uma pergunta sobre ela (o que está aberto, ler um texto, " +
            "um erro na tela, etc.)."
    override val inputSchema = Schemas.obj("question" to Schemas.string("O que o Breno quer saber da tela"))

    override suspend fun execute(input: JSONObject): ToolResult {
        val vision = describer() ?: return ToolResult.error("a IA atual não consegue ver imagens")
        val shot = try {
            pc.runRaw("pc_screenshot")
        } catch (e: IOException) {
            return ToolResult.error("não consegui o print do PC: ${e.message}")
        }
        val image = shot.optString("image").ifBlank { return ToolResult.error("o PC não mandou a imagem") }
        val question = input.optString("question").ifBlank { "O que está na tela?" }
        val prompt = "Esta é a tela do computador do Breno agora. Responda em português, de forma objetiva, para ser " +
            "lido em voz alta: $question"
        return ToolResult.ok(vision.describeImage(prompt, shot.optString("mime", "image/jpeg"), image))
    }
}

/** Liga o PC pela rede (Wake-on-LAN), usando os MACs recebidos no pareamento. */
class WakePcTool(private val macs: () -> List<String>) : JarvisTool {
    override val name = "phone_wake_pc"
    override val label = "Ligando o PC"
    override val description =
        "Liga o computador do Breno pela rede (Wake-on-LAN). Só funciona com o celular no mesmo Wi-Fi do PC e com " +
            "o Wake-on-LAN ativado no PC (BIOS e placa de rede)."
    override val inputSchema = Schemas.obj()

    override suspend fun execute(input: JSONObject): ToolResult {
        val list = macs().mapNotNull(::parseMac)
        if (list.isEmpty()) return ToolResult.error("não sei o MAC do PC: pareie de novo em Ajustes")
        val sent = withContext(Dispatchers.IO) {
            val targets = (PcDiscovery.broadcastAddresses() + InetAddress.getByName("255.255.255.255")).distinct()
            var n = 0
            DatagramSocket().use { socket ->
                socket.broadcast = true
                for (mac in list) {
                    val packet = magicPacket(mac)
                    for (target in targets) for (port in intArrayOf(9, 7)) {
                        runCatching { socket.send(DatagramPacket(packet, packet.size, target, port)); n++ }
                    }
                }
            }
            n
        }
        return if (sent > 0) ToolResult.ok("Sinal para ligar o PC enviado. Se o Wake-on-LAN estiver ativo, ele liga em alguns segundos.")
        else ToolResult.error("não consegui enviar o sinal pela rede")
    }

    companion object {
        fun parseMac(text: String): ByteArray? {
            val hex = text.filter { it.isLetterOrDigit() }
            if (hex.length != 12) return null
            return runCatching { ByteArray(6) { i -> hex.substring(i * 2, i * 2 + 2).toInt(16).toByte() } }.getOrNull()
        }

        /** 6 bytes 0xFF seguidos de 16 repetições do MAC. */
        fun magicPacket(mac: ByteArray): ByteArray = ByteArray(6) { 0xFF.toByte() } + (1..16).flatMap { mac.toList() }
    }
}

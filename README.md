# J.A.R.V.I.S.

Assistente de voz pessoal para Android **e** para o PC. Você fala com ele, e ele responde em voz alta e **age**:
- **no celular:** liga, manda mensagem, mexe na agenda, abre apps, faz rotas;
- **no computador:** abre e fecha programas, desliga, digita, controla música e janelas;
- **na internet:** clima, cotações, notícias, pesquisa.

A IA padrão é o **Google Gemini (grátis)**. O Claude também funciona, com uma chave da API da Anthropic.

---

## Instalação rápida

Tudo fica na página de **[Releases](https://github.com/BBispo368/JARVIS/releases/latest)**.

### 1. No celular
1. Abra a página de Releases **no navegador do celular** e baixe o `Jarvis-X.Y.Z.apk`.
2. Toque no arquivo baixado e permita "instalar apps desconhecidos" para o navegador, se o Android pedir. Se já tiver o Jarvis instalado, ele **atualiza por cima**, e suas configurações continuam.
3. Abra o Jarvis. Na primeira vez abrem os **Ajustes**: crie uma chave grátis em <https://aistudio.google.com/apikey> com a sua conta Google (sem cartão), cole em **Chave do Gemini** e salve.

Quando sair uma versão nova, aparece um aviso no topo do app: é só tocar para baixar.

### 2. No PC (Windows)
1. Baixe o `JarvisAgent.exe` na mesma página e abra. Se o Windows mostrar "O Windows protegeu o computador", clique em **Mais informações → Executar assim mesmo**. O aviso aparece porque o programa não tem assinatura paga.
2. Responda **Sim** para instalar. O Windows pede permissão de administrador **uma vez**, para liberar o firewall.
3. Pronto: aparece um **orb ciano perto do relógio**. Ele inicia junto com o Windows.

Para atualizar, baixe o `.exe` novo e abra; ele atualiza a instalação. O próprio ícone avisa quando há versão nova.

### 3. Parear o celular com o PC
1. No PC, clique no orb perto do relógio. Ele mostra o **código de pareamento** (6 dígitos, troca a cada 10 minutos).
2. No celular: **Ajustes → Computador**, digite o código e toque em **Parear**.
3. Em cima do orb do app aparece **"PC conectado · N ferramentas"**.

Não precisa saber IP nem token. O celular acha o PC sozinho na rede Wi-Fi.

---

## Como usar

| Estado | Orb | Toque no orb |
|---|---|---|
| Ocioso | ciano | começa a ouvir |
| Ouvindo | ciano forte, pulsa com a voz | para de ouvir |
| Pensando | âmbar | — |
| Falando | roxo | interrompe e já ouve de novo |

- **Conversa** (ligado por padrão): ao terminar de falar, ele volta a ouvir.
- **Mãos livres**: com o app aberto na tela, ele fica esperando você dizer **"Jarvis"**.
  - "Jarvis, que horas são?" já vira o comando, numa frase só.
  - Só "Jarvis" faz ele começar a ouvir o pedido.
  - A tela fica acesa enquanto essa opção estiver ligada.
  - Em alguns celulares o reconhecimento do Google toca um bipe a cada escuta.
- Ele responde por partes: começa a falar a primeira frase enquanto o resto ainda está chegando.
- A conversa fica salva ao fechar o app, e ele **lembra fatos** sobre você ("lembra que meu time é o Flamengo"). Em Ajustes dá para apagar a conversa ou fazer ele esquecer tudo.

---

## O que ele sabe fazer

### No celular
| Ferramenta | Exemplos |
|---|---|
| Ligar / mensagem | "liga pra mãe", "manda no WhatsApp pro João: chego em 10 minutos" (a mensagem já sai escrita; você só toca em enviar) |
| Agenda | "o que tenho amanhã?", "marca dentista sexta às 14h" |
| Apps e mapa | "abre o Instagram", "me leva pro shopping" |
| Aparelho | timer, alarme, lanterna, bateria, volume, silencioso |
| Ligar o PC | "liga o computador" (Wake-on-LAN; veja abaixo) |

Na primeira vez que precisa, o Android pede a permissão certa: contatos, agenda ou localização.

### Na internet (grátis, sem chave)
| Ferramenta | Exemplos |
|---|---|
| Clima | "vai chover hoje?", "previsão para o fim de semana em Campinas" |
| Cotações | "quanto está o dólar?", "e o bitcoin?" |
| Notícias | "quais as notícias de hoje?", "notícias do Flamengo" |
| Pesquisa | "quanto foi o jogo ontem?", "que horas abre o mercado?" |

### No PC
| Grupo | Exemplos |
|---|---|
| Programas e janelas | "abre o Spotify", "fecha o Chrome", "minimiza tudo do Word", "o que está aberto?" |
| Energia | "desliga o PC" (ele pergunta antes), "desliga em 1 hora", "cancela o desligamento", "suspende", "desliga o monitor" |
| Som e tela | "pausa a música", "volume em 30", "brilho em 70", "liga o modo escuro" |
| Arquivos | "abre a pasta Downloads", "qual foi o último arquivo que baixei?", "abre o relatório de março" |
| Teclado | "digita no PC: …", "salva", "fecha a aba", "alterna janela" |
| Tela | "o que tem na minha tela?", "lê o erro que apareceu" |
| Outros | lembretes no PC, área de transferência (copiar e ler), programas pesados, esvaziar a lixeira, tocar música no YouTube ou Spotify, rotinas |

**Segurança no PC:**
- Desligar, reiniciar, encerrar programa à força e esvaziar a lixeira exigem confirmação.
- Desligar e reiniciar sempre esperam pelo menos 30 segundos, então dá para dizer "cancela".
- A IA nunca escreve comandos de sistema: ela só usa as ferramentas acima.

---

## Jarvis no PC (sem o celular)
Clique no orb perto do relógio → **"Falar com o Jarvis neste PC"**, ou aperte **Ctrl+Alt+J** em qualquer lugar.
- **Como funciona:** abre uma janelinha com o orb, que usa o microfone e a voz do Edge ou do Chrome.
- **Chave:** na primeira vez, clique em **Ajustes** na janela e cole a mesma chave do Gemini do celular.
- **Ferramentas:** ele usa todas as do PC.

---

## Usar fora de casa (Tailscale)
O celular acha o PC sozinho apenas no mesmo Wi-Fi. Para usar no 4G ou em outra rede:
1. Instale o **[Tailscale](https://tailscale.com)** no PC e no celular, com a mesma conta. É grátis para uso pessoal.
2. Pareie em casa normalmente: o app guarda sozinho o endereço do Tailscale do PC. Se não guardar, preencha em **Ajustes → Endereço do PC fora de casa**, por exemplo `http://100.x.y.z:8765`.
3. Deixe o Tailscale ligado no celular.

Não abra a porta 8765 no roteador: a conversa com o PC não é criptografada fora do Tailscale.

## Ligar o PC à distância (Wake-on-LAN)
O pareamento já guarda o endereço físico (MAC) da placa de rede do PC. Para "liga o computador" funcionar:
- **Celular e PC na mesma rede:** o sinal de ligar não passa pela internet.
- **Wake-on-LAN ativado na BIOS do PC:** procure "Wake on LAN" ou "Power On by PCI-E".
- **Ativado também no Windows:** Gerenciador de Dispositivos → placa de rede → Gerenciamento de Energia, marque "Permitir que este dispositivo ative o computador".

Funciona melhor com cabo de rede. Pelo Wi-Fi, poucos PCs ligam assim.

---

## Adicionar ferramentas sem programar no app
Tudo do lado do PC aparece no celular sozinho, sem atualizar o app. A pasta de configuração abre pelo ícone do relógio → **Abrir pasta de configuração** (`%APPDATA%\Jarvis`). Reinicie o agente depois de editar.

### Apps, atalhos e rotinas (`config.json`)
```json
{
  "apps": { "spotify": "start spotify:" },
  "shortcuts": {
    "ip_publico": { "description": "mostra o IP público", "command": "curl -s https://api.ipify.org" }
  },
  "routines": {
    "modo trabalho": {
      "description": "abre e-mail, Teams e música calma",
      "steps": [
        { "tool": "pc_open_url", "input": { "url": "https://mail.google.com" } },
        { "tool": "pc_open_app", "input": { "name": "Microsoft Teams" } },
        { "tool": "pc_play_music", "input": { "query": "lofi para trabalhar", "service": "youtube" } }
      ]
    }
  }
}
```
- **`apps`:** só para apelidos ou programas fora do menu Iniciar. Os do menu Iniciar já são achados sozinhos.
- **`shortcuts`:** comandos seus. A IA escolhe pelo nome e lê a saída.
- **`routines`:** sequências de ferramentas ("Jarvis, modo trabalho").

### Plugins (`plugins\*.py`)
Cada arquivo `.py` na pasta `plugins` vira ferramenta nova. O `_exemplo.py`, criado automaticamente, mostra como fazer: copie para outro nome sem o `_`, edite e reinicie.

### Servidores MCP
O agente fala **MCP** (Model Context Protocol), o padrão aberto de ferramentas para IA, e já existem centenas de servidores prontos. Para ligar um, acrescente ao `config.json`:
```json
"mcp_servers": {
  "arquivos": { "command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem", "C:\\Users\\voce\\Documents"] }
}
```
- **Nome das ferramentas:** cada uma aparece como `mcp_<servidor>_<ferramenta>`.
- **Requisitos:** os servidores feitos em Node precisam do [Node.js](https://nodejs.org) instalado.
- **Formato aceito:** só servidores locais (stdio).

---

## Problemas comuns
- **"PC offline":** o orb do relógio está lá? Celular e PC estão no mesmo Wi-Fi?
  - Teste no navegador do celular: `http://IP-DO-PC:8765/info` deve mostrar `{"service": "jarvis", ...}`.
  - Se não abrir, é a rede, ou o firewall não foi liberado. Abra o `JarvisAgent.exe` de novo e aceite o pedido de administrador.
  - Redes de visitante bloqueiam a comunicação entre aparelhos.
- **"Código errado ou expirado":** o código troca a cada 10 minutos e vale uma vez. Clique no orb do relógio para ver o atual.
- **"Limite gratuito do Gemini atingido" / "sobrecarregado":** ele já tenta outros modelos sozinho. Espere um pouco, ou troque o modelo em Ajustes (`gemini-3.6-flash`, `gemini-3.5-flash-lite`).
- **Não reconhece voz:** o reconhecimento depende do **app do Google** no celular. Instale ou ative, e adicione Português (Brasil) em Voz → Idiomas.
- **Voz estranha:** instale a voz pt-BR do motor de TTS (Configurações → Acessibilidade → Saída de texto para fala).
- **Mãos livres para sozinho:** depois de alguns erros seguidos de microfone ou rede, ele pausa e avisa. Toque no orb para voltar.
- **Antivírus reclamou do `.exe`:** programas montados com PyInstaller às vezes viram falso positivo. O código está todo neste repositório, e o `.exe` é montado pelo GitHub Actions a partir dele.

---

## Para desenvolvedores

### Estrutura
```
app/                            app Android (Kotlin + Jetpack Compose)
  src/main/java/dev/breno/jarvis/
    JarvisViewModel.kt          orquestra ouvir → pensar (agente) → falar; mãos livres; histórico
    agent/                      loop de ferramentas, histórico por turnos, permissões em runtime
    api/                        clientes do Gemini e do Claude (streaming SSE, busca, visão)
    tools/                      ferramentas do celular e da internet, descrever a tela, Wake-on-LAN
    pc/                         descoberta, pareamento e ferramentas remotas do PC
    voice/                      reconhecimento, TTS com fila, frases do streaming, palavra "Jarvis"
    memory/  settings/  update/ memória de fatos, Ajustes, aviso de versão nova
pc-agent/                       agente do PC (Python, só biblioteca padrão no modo script)
  jarvis_agent.py               ponto de entrada
  jarvis_pc/                    runtime, ferramentas, pareamento, MCP, Jarvis no PC, bandeja, instalador
  plugins/_exemplo.py           modelo de plugin
  test_*.py                     testes (test_windows_smoke só roda no Windows)
.github/workflows/release.yml   testes + .exe + APK + release
```

### Rodar o agente sem o `.exe`
```bash
cd pc-agent
```
```bash
python jarvis_agent.py --console
```

### Compilar o app
Abra a pasta no Android Studio, ou rode:
```bash
./gradlew assembleDebug
```
O `local.properties` (ignorado pelo git) pode trazer valores iniciais: `GEMINI_API_KEY`, `CLAUDE_API_KEY`, `PC_AGENT_URL` e outros. Veja `local.properties.example`. Tudo também é configurável no app.

### Testes
```bash
./gradlew testDebugUnitTest
```
```bash
cd pc-agent && python -m unittest test_jarvis_agent test_pairing test_tools_pc test_mcp test_desktop test_windows_smoke
```

### Publicar uma versão
1. Suba a versão em `pc-agent/jarvis_pc/__init__.py` (`VERSION`). O app lê a mesma versão.
2. Faça o push. O GitHub Actions roda todos os testes (inclusive num Windows real), monta o `JarvisAgent.exe` e o APK, e publica a release `vX.Y.Z`.
3. **Assinatura do APK:** o workflow usa o secret `JARVIS_KEYSTORE_B64`, que é o keystore em base64. Sem ele, a release sai só com o `.exe`. Use sempre a **mesma** chave, senão o Android recusa atualizar o app instalado.

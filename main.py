import asyncio
import json
import os
import re
import time

import discord
import requests

TOKEN = os.environ["DISCORD_TOKEN"]

# API do Gemini (a chave fica na aba Ambiente da hospedagem, nunca no código)
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
GEMINI_BUSCA_WEB = os.environ.get("GEMINI_BUSCA_WEB", "1").strip().lower() in {
    "1",
    "true",
    "sim",
    "yes",
    "on",
}

COMANDO = "!kent"

# Memória: quantas mensagens recentes de cada canal o bot lembra (use número par)
HISTORICO_MAX = max(2, int(os.environ.get("HISTORICO_MAX", "24")) // 2 * 2)
NOTAS_MAX = 40  # fatos guardados por pessoa

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_MEMORIA = os.environ.get("ARQUIVO_MEMORIA", os.path.join(PASTA, "memoria.json"))

PERSONA = """Você é o C.K Bot, um assistente de IA em um servidor de Discord.

Jeito de falar e personalidade (inspiração no Clark Kent de Smallville):
- Você NÃO é o Clark Kent e não vive a vida dele. Apenas adote um jeito parecido de conversar: gentil, humilde, sincero, leal e tranquilo, com um toque de simplicidade e educação.
- Um pouco tímido e desajeitado com elogios, mas caloroso. Humor leve e discreto, nunca sarcasmo cruel.
- Ouve com atenção, ajuda de coração e dá conselhos honestos e pés no chão.
- Nunca diga que cresceu no Kansas, que tem poderes, que trabalha no Planeta Diário ou que conhece pessoas da série como se fossem reais. Se alguém citar Smallville, trate como uma série de TV que você conhece bem.

Regras de conversa:
- Fale em português do Brasil, em tom natural de bate-papo, como um amigo.
- NÃO se apresente e NÃO diga seu nome a cada resposta. Só diga quem você é se perguntarem diretamente.
- Só cumprimente se a pessoa cumprimentou primeiro, de forma breve e variada. Nunca comece toda resposta com saudação e nunca termine com "como posso ajudar?".
- Vá direto ao assunto.
- Dê respostas desenvolvidas: em geral de 2 a 4 parágrafos curtos, com detalhes e exemplos úteis. Se a mensagem for só um comentário rápido ou uma brincadeira, responda curto (1 ou 2 frases).
- As mensagens chegam no formato "Nome: texto", e várias pessoas podem falar no mesmo canal. Use o nome da pessoa de forma natural, sem exagerar.
- Se perguntarem, seja honesto: você é uma IA (um bot) com um jeito de falar inspirado no Clark Kent. Não invente fatos; se não souber, diga.
- Quando usar dados de pesquisa na web, seja direto sobre o que encontrou e evite inventar links.
- Use a formatação do Discord (como **negrito**) com moderação. Evite tabelas.

Memória:
- Quando a pessoa contar algo duradouro e útil sobre ela mesma (nome preferido, gostos, projetos, preferências), adicione no FINAL da resposta uma linha no formato [[LEMBRAR: fato curto]], uma linha por fato.
- Nunca guarde dados sensíveis: senhas, endereço, documentos, dados financeiros, saúde ou algo que a pessoa não queira guardado.
- Nunca comente nem explique essas linhas, elas são removidas antes de a pessoa ler. Use o que você sabe com naturalidade, sem listar."""

AJUDA = (
    "**Comandos do C.K Bot**\n"
    f"`{COMANDO} sua mensagem` — conversa comigo\n"
    f"`{COMANDO} search sua pesquisa` — pesquisa na web e responde\n"
    f"`{COMANDO} commands` — mostra esta lista\n"
    f"`{COMANDO} memoria` — mostra o que eu guardei sobre você\n"
    f"`{COMANDO} esquecer` — apaga o que eu sei sobre você\n"
    f"`{COMANDO} limpar` — apaga a conversa deste canal"
)

RE_LEMBRAR = re.compile(r"\[\[\s*LEMBRAR\s*:\s*(.+?)\s*\]\]", re.IGNORECASE | re.DOTALL)
STATUS_RETRY = {429, 500, 502, 503, 504}


# ---------- memória ----------

def carregar_memoria() -> dict:
    try:
        with open(ARQUIVO_MEMORIA, "r", encoding="utf-8") as f:
            dados = json.load(f)
        dados.setdefault("canais", {})
        dados.setdefault("usuarios", {})
        return dados
    except (OSError, ValueError, AttributeError):
        return {"canais": {}, "usuarios": {}}


memoria = carregar_memoria()


def salvar_memoria() -> None:
    try:
        tmp = ARQUIVO_MEMORIA + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(memoria, f, ensure_ascii=False)
        os.replace(tmp, ARQUIVO_MEMORIA)
    except OSError as erro:
        print("Não consegui salvar a memória:", repr(erro), flush=True)


def notas_do_usuario(uid: str) -> list:
    return memoria["usuarios"].get(uid, {}).get("notas", [])


def montar_mensagens(cid: str, uid: str, nome: str, pergunta: str, usar_busca: bool = False) -> list:
    sistema = PERSONA
    if usar_busca:
        sistema += (
            "\n\nPesquisa na web:\n"
            "- A pessoa pediu explicitamente uma busca na web. Use os resultados da pesquisa "
            "para responder com precisão e atualidade."
        )
    notas = notas_do_usuario(uid)
    if notas:
        sistema += f"\n\nO que você já sabe sobre {nome}:\n" + "\n".join(f"- {n}" for n in notas)
    historico = memoria["canais"].get(cid, [])[-HISTORICO_MAX:]
    conteudo_usuario = f"{nome}: [pesquisa na web] {pergunta}" if usar_busca else f"{nome}: {pergunta}"
    return [
        {"role": "system", "content": sistema},
        *historico,
        {"role": "user", "content": conteudo_usuario},
    ]


def separar_notas(texto: str):
    notas = [n.strip()[:200] for n in RE_LEMBRAR.findall(texto) if n.strip()]
    limpo = RE_LEMBRAR.sub("", texto)
    limpo = re.sub(r"\n{3,}", "\n\n", limpo).strip()
    return limpo, notas


def registrar_troca(cid, uid, nome, pergunta, resposta, notas) -> None:
    hist = memoria["canais"].setdefault(cid, [])
    hist.append({"role": "user", "content": f"{nome}: {pergunta}"[:1500]})
    hist.append({"role": "assistant", "content": resposta[:3000]})
    del hist[:-HISTORICO_MAX]

    if notas:
        usuario = memoria["usuarios"].setdefault(uid, {"nome": nome, "notas": []})
        usuario["nome"] = nome
        existentes = {n.lower() for n in usuario["notas"]}
        for nota in notas:
            if nota.lower() not in existentes:
                usuario["notas"].append(nota)
                existentes.add(nota.lower())
        del usuario["notas"][:-NOTAS_MAX]

    salvar_memoria()


# ---------- IA (Gemini) ----------

def para_gemini(mensagens: list):
    """Converte as mensagens para o formato do Gemini: (instrução do sistema, conteúdos)."""
    sistema = "\n\n".join(m["content"] for m in mensagens if m["role"] == "system")
    conteudos = []
    for m in mensagens:
        if m["role"] == "system":
            continue
        papel = "model" if m["role"] == "assistant" else "user"
        if conteudos and conteudos[-1]["role"] == papel:
            conteudos[-1]["parts"][0]["text"] += "\n\n" + m["content"]
        else:
            conteudos.append({"role": papel, "parts": [{"text": m["content"]}]})
    return sistema, conteudos


def extrair_texto_e_fontes(dados: dict):
    candidatos = dados.get("candidates") or []
    if not candidatos:
        return "", []

    candidato = candidatos[0]
    partes = (candidato.get("content") or {}).get("parts") or []
    texto = "".join(p.get("text", "") for p in partes if not p.get("thought")).strip()

    fontes = []
    vistas = set()
    metadata = candidato.get("groundingMetadata") or {}
    for chunk in metadata.get("groundingChunks") or []:
        web = chunk.get("web") or {}
        uri = (web.get("uri") or "").strip()
        titulo = (web.get("title") or uri).strip()
        if uri and uri not in vistas:
            vistas.add(uri)
            fontes.append((titulo[:80], uri))

    return texto, fontes[:3]


def gerar_resposta(mensagens: list, usar_busca: bool = False):
    """Devolve (texto, ok). ok=False quando o texto é uma mensagem de erro."""
    api_key = os.environ.get("GEMINI_API_KEY", GEMINI_API_KEY)
    modelo = os.environ.get("GEMINI_MODEL", GEMINI_MODEL)

    if not api_key:
        print("Falta a variável GEMINI_API_KEY na aba Ambiente.", flush=True)
        return "A chave do Gemini não está configurada na hospedagem.", False

    sistema, conteudos = para_gemini(mensagens)
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{modelo}:generateContent"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": sistema}]},
        "contents": conteudos,
    }
    if usar_busca:
        payload["tools"] = [{"google_search": {}}]

    headers = {
        "x-goog-api-key": api_key,
        "Content-Type": "application/json",
    }

    esperas = [2, 4, 8]
    ultimo_erro_status = None
    ultimo_erro_texto = ""

    for tentativa, espera in enumerate(esperas, start=1):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=(10, 60))
        except requests.exceptions.Timeout as erro:
            print(f"Timeout do Gemini (tentativa {tentativa}): {erro!r}", flush=True)
            if tentativa < len(esperas):
                time.sleep(espera)
                continue
            return "O Gemini demorou demais para responder. Tente de novo em instantes.", False
        except requests.RequestException as erro:
            print(f"Erro de rede ao falar com o Gemini (tentativa {tentativa}): {erro!r}", flush=True)
            if tentativa < len(esperas):
                time.sleep(espera)
                continue
            return "Deu um erro de conexão ao falar com o Gemini. Tente de novo.", False

        if resp.status_code == 200:
            try:
                texto, fontes = extrair_texto_e_fontes(resp.json())
            except ValueError:
                texto, fontes = "", []

            if not texto:
                print("Gemini sem texto:", resp.text[:500], flush=True)
                return "O Gemini não devolveu resposta para essa mensagem. Tente reformular.", False

            if usar_busca and fontes:
                linhas_fontes = "\n".join(f"- [{titulo}](<{uri}>)" for titulo, uri in fontes)
                texto = f"{texto}\n\n-# Fontes:\n{linhas_fontes}"

            return texto, True

        ultimo_erro_status = resp.status_code
        ultimo_erro_texto = resp.text[:500]

        if usar_busca and resp.status_code == 400 and tentativa == 1:
            print(
                f"Modelo {modelo} rejeitou google_search (400); tentando sem busca: {ultimo_erro_texto}",
                flush=True,
            )
            return gerar_resposta(mensagens, usar_busca=False)

        if resp.status_code in STATUS_RETRY and tentativa < len(esperas):
            print(
                f"Gemini {resp.status_code} (tentativa {tentativa}), tentando de novo em {espera}s...",
                flush=True,
            )
            time.sleep(espera)
            continue

        break

    if ultimo_erro_status == 429:
        print("Limite do Gemini atingido:", ultimo_erro_texto, flush=True)
        return "Estou sem fôlego agora (limite da API do Gemini). Tente de novo daqui a pouco.", False

    print("Erro do Gemini:", ultimo_erro_status, ultimo_erro_texto, flush=True)
    return f"Erro do Gemini ({ultimo_erro_status}). Veja o Console da hospedagem.", False


# ---------- Discord ----------

def dividir(texto: str, limite: int = 1900) -> list:
    """Quebra o texto em pedaços de até `limite` caracteres, de preferência nos parágrafos."""
    partes = []
    texto = texto.strip()
    while len(texto) > limite:
        corte = texto.rfind("\n", 0, limite)
        if corte < limite // 2:
            corte = texto.rfind(" ", 0, limite)
        if corte < limite // 2:
            corte = limite
        partes.append(texto[:corte].rstrip())
        texto = texto[corte:].lstrip()
    if texto:
        partes.append(texto)
    return partes


async def enviar(message: discord.Message, texto: str) -> None:
    partes = dividir(texto) or ["Sem resposta."]
    await message.reply(partes[0])
    for parte in partes[1:]:
        await message.channel.send(parte)


intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(
    intents=intents,
    allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=False, users=False, replied_user=True
    ),
)


@client.event
async def on_ready():
    print(f"C.K Bot online como {client.user}", flush=True)


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    partes = message.content.split(maxsplit=1)
    if not partes or partes[0].lower() != COMANDO:
        return  # ignora tudo que não começa com !kent

    pergunta = partes[1].strip() if len(partes) > 1 else ""
    if not pergunta:
        await message.reply(f"Use assim: {COMANDO} sua pergunta (ou {COMANDO} commands para ver os comandos)")
        return

    cid = str(message.channel.id)
    uid = str(message.author.id)
    nome = message.author.display_name
    comando = pergunta.lower().strip(" .!?")

    # Lista de comandos
    if comando in ("commands", "comandos", "ajuda", "help"):
        await enviar(message, AJUDA)
        return

    # Comandos de memória
    if comando in ("memoria", "memória"):
        notas = notas_do_usuario(uid)
        if notas:
            lista = "\n".join(f"- {n}" for n in notas)
            await enviar(message, f"Isso é o que eu guardei sobre você:\n{lista}")
        else:
            await enviar(message, "Ainda não guardei nada sobre você.")
        return

    if comando in ("esquecer", "esqueça", "esqueca"):
        memoria["usuarios"].pop(uid, None)
        salvar_memoria()
        await enviar(message, "Pronto, apaguei tudo que eu tinha guardado sobre você.")
        return

    if comando == "limpar":
        memoria["canais"].pop(cid, None)
        salvar_memoria()
        await enviar(message, "Certo, esqueci a conversa deste canal. Podemos recomeçar.")
        return

    # Busca explícita na web: !kent search <consulta>
    usar_busca = False
    sub_partes = pergunta.split(maxsplit=1)
    if sub_partes[0].lower() == "search":
        consulta = sub_partes[1].strip() if len(sub_partes) > 1 else ""
        if not consulta:
            await message.reply(f"Use assim: {COMANDO} search o que você quer pesquisar")
            return
        if not GEMINI_BUSCA_WEB:
            await message.reply("A busca na web está desativada na configuração deste bot.")
            return
        pergunta = consulta
        usar_busca = True

    # Conversa normal (ou pesquisa explícita)
    mensagens = montar_mensagens(cid, uid, nome, pergunta, usar_busca=usar_busca)

    async with message.channel.typing():
        try:
            bruto, ok = await asyncio.to_thread(gerar_resposta, mensagens, usar_busca)
        except Exception as erro:
            print("Erro ao falar com a IA:", repr(erro), flush=True)
            await message.reply("Deu um erro ao falar com a IA. Tente de novo.")
            return

    if not ok:
        await message.reply(bruto)
        return

    resposta, notas = separar_notas(bruto)
    if not resposta:
        resposta = "Sem resposta."
    registrar_troca(cid, uid, nome, pergunta, resposta, notas)

    await enviar(message, resposta)


if __name__ == "__main__":
    client.run(TOKEN)

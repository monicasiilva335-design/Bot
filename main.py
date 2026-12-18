import asyncio
import os

import discord
import requests

TOKEN = os.environ["DISCORD_TOKEN"]

# Variáveis criadas automaticamente pela IA da Bot-Hosting
AI_BASE_URL = os.environ.get("OPENAI_BASE_URL") or os.environ.get("BOTHOSTING_AI_BASE_URL")
AI_API_KEY = os.environ.get("OPENAI_API_KEY") or os.environ.get("BOTHOSTING_AI_API_KEY")
AI_MODEL = os.environ.get("BOTHOSTING_AI_MODEL", "gemini-3.8-flash")

COMANDO = "!kent"

INSTRUCAO = (
    "Você é o C.K Bot, um assistente de IA em um servidor de Discord. "
    "Responda em português, de forma clara e curta."
)

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


def gerar_resposta(pergunta: str) -> str:
    if not AI_BASE_URL or not AI_API_KEY:
        print("Faltam OPENAI_BASE_URL / OPENAI_API_KEY. Ative a IA na aba IA.", flush=True)
        return "A IA ainda não está ativada na hospedagem."

    resp = requests.post(
        f"{AI_BASE_URL.rstrip('/')}/chat/completions",
        headers={
            "Authorization": f"Bearer {AI_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": AI_MODEL,
            "messages": [
                {"role": "system", "content": INSTRUCAO},
                {"role": "user", "content": pergunta},
            ],
        },
        timeout=60,
    )

    if resp.status_code != 200:
        print("Erro da IA:", resp.status_code, resp.text[:500], flush=True)
        return f"Erro da IA ({resp.status_code}). Veja o Console da hospedagem."

    try:
        return resp.json()["choices"][0]["message"]["content"] or "Sem resposta."
    except (KeyError, IndexError, ValueError):
        print("Resposta inesperada:", resp.text[:500], flush=True)
        return "A IA devolveu uma resposta inesperada."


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

    pergunta = partes[1] if len(partes) > 1 else ""
    if not pergunta:
        await message.reply(f"Use assim: {COMANDO} sua pergunta")
        return

    async with message.channel.typing():
        try:
            resposta = await asyncio.to_thread(gerar_resposta, pergunta)
        except Exception as erro:
            print("Erro ao falar com a IA:", repr(erro), flush=True)
            resposta = "Deu um erro ao falar com a IA. Tente de novo."

    # Discord limita cada mensagem a 2000 caracteres
    for i in range(0, len(resposta), 2000):
        await message.reply(resposta[i : i + 2000])


client.run(TOKEN)

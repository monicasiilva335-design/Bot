import asyncio
import os

import discord
import requests

TOKEN = os.environ["DISCORD_TOKEN"]
GEMINI_API_KEY = os.environ.get(
    "GEMINI_API_KEY",
    "AQ.Ab8RN6LsPcgwU4Z45LkjdhQDkYyl_5LVK89D42huoB6t1UCDew",
)
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
COMANDO = "!kent"

INSTRUCAO = (
    "Você é o C.K Bot, um assistente de IA em um servidor de Discord. "
    "Responda em português, de forma clara e curta."
)

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


def gerar_resposta(pergunta: str) -> str:
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent"
    )
    resp = requests.post(
        url,
        headers={
            "x-goog-api-key": GEMINI_API_KEY,
            "Content-Type": "application/json",
        },
        json={
            "systemInstruction": {"parts": [{"text": INSTRUCAO}]},
            "contents": [{"role": "user", "parts": [{"text": pergunta}]}],
        },
        timeout=60,
    )
    resp.raise_for_status()
    dados = resp.json()
    try:
        partes = dados["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in partes) or "Sem resposta."
    except (KeyError, IndexError):
        return "A IA não retornou resposta para essa pergunta."


@client.event
async def on_ready():
    print(f"C.K Bot online como {client.user}")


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
            print("Erro na IA:", erro)
            resposta = "Deu um erro ao falar com a IA. Tente de novo."

    # Discord limita cada mensagem a 2000 caracteres
    for i in range(0, len(resposta), 2000):
        await message.reply(resposta[i : i + 2000])


client.run(TOKEN)

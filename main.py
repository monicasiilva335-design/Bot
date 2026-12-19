import asyncio
import os

import discord
import requests

TOKEN = os.environ["DISCORD_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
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
    api_key = os.environ.get("GEMINI_API_KEY", GEMINI_API_KEY)
    model = os.environ.get("GEMINI_MODEL", GEMINI_MODEL)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    resp = requests.post(
        url,
        headers={
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        },
        json={
            "system_instruction": {"parts": [{"text": INSTRUCAO}]},
            "contents": [{"parts": [{"text": pergunta}]}],
        },
        timeout=60,
    )

    if resp.status_code != 200:
        print("Erro Gemini:", resp.status_code, resp.text[:500], flush=True)
        return f"Erro do Gemini ({resp.status_code}). Veja o Console."

    try:
        data = resp.json()
        parts = data["candidates"][0]["content"]["parts"]
        texto = "".join(p.get("text", "") for p in parts).strip()
        return texto or "Sem resposta."
    except (KeyError, IndexError, ValueError, TypeError):
        print("Resposta inesperada Gemini:", resp.text[:500], flush=True)
        return "O Gemini devolveu uma resposta inesperada."


@client.event
async def on_ready():
    print(f"C.K Bot online como {client.user}", flush=True)


@client.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return

    partes = message.content.split(maxsplit=1)
    if not partes or partes[0].lower() != COMANDO:
        return

    pergunta = partes[1] if len(partes) > 1 else ""
    if not pergunta:
        await message.reply(f"Use assim: {COMANDO} sua pergunta")
        return

    async with message.channel.typing():
        try:
            resposta = await asyncio.to_thread(gerar_resposta, pergunta)
        except Exception as erro:
            print("Erro ao falar com o Gemini:", repr(erro), flush=True)
            resposta = "Deu um erro ao falar com o Gemini. Tente de novo."

    for i in range(0, len(resposta), 2000):
        await message.reply(resposta[i : i + 2000])


client.run(TOKEN)

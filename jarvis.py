#!/usr/bin/env python3
"""Джарвис — голосовой помощник: микрофон → OpenAI (речь в текст) → Claude Code (мозг и руки) → ElevenLabs (голос).

Запуск:
    .venv/bin/python jarvis.py          # режим «Джарвис, просыпайся»
    .venv/bin/python jarvis.py --enter  # говорить по нажатию Enter
    .venv/bin/python jarvis.py --check  # проверить ключи
"""
import argparse
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
import wave
from pathlib import Path

warnings.filterwarnings("ignore", message="urllib3 v2 only supports OpenSSL")

import numpy as np
import requests
import sounddevice as sd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "").strip()
STT_MODEL = os.getenv("STT_MODEL", "gpt-4o-transcribe")
TTS_MODEL = os.getenv("TTS_MODEL", "eleven_flash_v2_5")
WORKDIR = os.path.expanduser(os.getenv("JARVIS_WORKDIR", "~"))

SAMPLE_RATE = 16000
WAKE_WORDS = ("джарвис", "jarvis", "джарвиз", "жарвис")
STOP_WORDS = ("до связи", "отбой", "спать", "отключись")
AWAKE_TIMEOUT = 90  # секунд тишины после пробуждения — и снова спим

PERSONA = (
    "Ты — Джарвис, голосовой помощник Куралай с полным доступом к её Mac. "
    "Обращайся «мэм». Отвечай по-русски, коротко: 1–3 предложения, твой ответ озвучат голосом, "
    "поэтому без markdown, списков, ссылок и кода в ответе. "
    "Задачи выполняй сам через инструменты: терминал, файлы, браузер (open -a 'Google Chrome' URL), "
    "osascript для приложений macOS, screencapture для скриншота экрана. "
    "Прежде чем удалять файлы, отправлять сообщения или платить — спроси подтверждение голосом."
)
ALLOWED_TOOLS = "Bash Read Write Edit Glob Grep WebSearch WebFetch"


# ---------- уши ----------

def record_utterance(max_wait=None, max_len=30, silence_sec=1.0):
    """Ждёт речь, пишет до паузы. Возвращает WAV-байты или None, если никто не заговорил."""
    block = int(SAMPLE_RATE * 0.05)
    frames, started, silent, waited = [], False, 0.0, 0.0
    noise = None
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=block) as stream:
        while True:
            data, _ = stream.read(block)
            level = float(np.sqrt(np.mean(data.astype(np.float32) ** 2)))
            if noise is None:
                noise = level
            threshold = max(500.0, noise * 3)
            if not started:
                noise = noise * 0.95 + level * 0.05
                waited += 0.05
                if level > threshold:
                    started = True
                    frames.append(data.copy())
                elif max_wait and waited > max_wait:
                    return None
                continue
            frames.append(data.copy())
            silent = silent + 0.05 if level < threshold else 0.0
            if silent > silence_sec or len(frames) * 0.05 > max_len:
                break
    audio = np.concatenate(frames)
    if len(audio) < SAMPLE_RATE * 0.4:  # щелчок, а не фраза
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(audio.tobytes())
    return buf.getvalue()


def record_until_enter():
    frames = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                        callback=lambda d, *_: frames.append(d.copy())):
        input("🎙  Говорите… (Enter — стоп) ")
    if not frames:
        return None
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(np.concatenate(frames).tobytes())
    return buf.getvalue()


def transcribe(wav_bytes):
    r = requests.post(
        "https://api.openai.com/v1/audio/transcriptions",
        headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
        files={"file": ("speech.wav", wav_bytes, "audio/wav")},
        data={"model": STT_MODEL, "language": "ru"},
        timeout=60,
    )
    if not r.ok:
        print(f"⚠️  OpenAI не распознал речь: {r.status_code} {r.text[:200]}")
        return ""
    return r.json().get("text", "").strip()


# ---------- голос ----------

def speak(text):
    print(f"🤖 Джарвис: {text}")
    if not text:
        return
    try:
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
            headers={"xi-api-key": ELEVENLABS_API_KEY, "accept": "audio/mpeg"},
            json={"text": text, "model_id": TTS_MODEL},
            timeout=60,
        )
        r.raise_for_status()
    except requests.RequestException as e:
        print(f"⚠️  ElevenLabs недоступен ({e}), говорю системным голосом")
        subprocess.run(["say", "-v", "Milena", text])
        return
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        f.write(r.content)
    subprocess.run(["afplay", f.name])
    os.unlink(f.name)


# ---------- мозг и руки ----------

class Brain:
    def __init__(self):
        self.session_id = None

    def ask(self, text):
        cmd = ["claude", "-p", text, "--output-format", "json",
               "--append-system-prompt", PERSONA,
               "--allowedTools", *ALLOWED_TOOLS.split(),
               "--permission-mode", "acceptEdits"]
        if self.session_id:
            cmd += ["--resume", self.session_id]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, cwd=WORKDIR, timeout=600)
        except subprocess.TimeoutExpired:
            return "Задача заняла слишком много времени, мэм. Я её остановил."
        try:
            data = json.loads(out.stdout)
        except json.JSONDecodeError:
            print(out.stderr[-2000:])
            return "Не получилось связаться с Claude Code, мэм. Подробности в терминале."
        self.session_id = data.get("session_id", self.session_id)
        return (data.get("result") or "").strip() or "Готово, мэм."


# ---------- главный цикл ----------

def has_wake(text):
    t = text.lower()
    return any(w in t for w in WAKE_WORDS)


def strip_wake(text):
    """«Джарвис, открой ютуб» → «открой ютуб»; «Джарвис, просыпайся» → ''."""
    t = text
    low = t.lower()
    for w in WAKE_WORDS:
        i = low.find(w)
        if i != -1:
            t = t[i + len(w):]
            break
    t = t.strip(" ,.!?—-")
    if t.lower().startswith("просыпайся") or t.lower().startswith("проснись"):
        t = t.split(None, 1)[1] if len(t.split(None, 1)) > 1 else ""
    return t.strip(" ,.!?—-")


def handle(brain, command):
    if any(s in command.lower() for s in STOP_WORDS):
        speak("До связи, мэм.")
        return False
    print(f"🧑 Вы: {command}")
    print("🧠 Думаю…")
    speak(brain.ask(command))
    return True


def wake_loop(brain):
    print("💤 Сплю. Скажите «Джарвис, просыпайся» (Ctrl+C — выход)")
    while True:
        wav = record_utterance()
        if not wav:
            continue
        text = transcribe(wav)
        if not text or not has_wake(text):
            continue
        rest = strip_wake(text)
        if rest:
            if not handle(brain, rest):
                continue
        else:
            speak("Слушаю, мэм.")
        # бодрствуем: команды без слова «Джарвис», пока не скажут «до связи» или не замолчат
        while True:
            wav = record_utterance(max_wait=AWAKE_TIMEOUT)
            if not wav:
                print("💤 Тишина — засыпаю.")
                break
            text = transcribe(wav)
            if not text:
                continue
            if not handle(brain, strip_wake(text) if has_wake(text) else text):
                print("💤 Сплю.")
                break


def enter_loop(brain):
    print("⌨️  Enter — начать говорить, Ctrl+C — выход")
    while True:
        input("\nНажмите Enter… ")
        wav = record_until_enter()
        if not wav:
            continue
        text = transcribe(wav)
        if text and not handle(brain, text):
            return


def check():
    ok = True
    for name, val in [("OPENAI_API_KEY", OPENAI_API_KEY), ("ELEVENLABS_API_KEY", ELEVENLABS_API_KEY),
                      ("ELEVENLABS_VOICE_ID", ELEVENLABS_VOICE_ID)]:
        print(f"{'✅' if val else '❌'} {name} {'задан' if val else 'пустой — впишите в .env'}")
        ok &= bool(val)
    if OPENAI_API_KEY:
        r = requests.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {OPENAI_API_KEY}"}, timeout=20)
        print(f"{'✅' if r.ok else '❌'} OpenAI: {r.status_code}")
        ok &= r.ok
    if ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID:
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}",
                          headers={"xi-api-key": ELEVENLABS_API_KEY},
                          json={"text": "Проверка.", "model_id": TTS_MODEL}, timeout=30)
        print(f"{'✅' if r.ok else '❌'} ElevenLabs голос: {r.status_code}")
        ok &= r.ok
        if r.ok and OPENAI_API_KEY:
            t = requests.post("https://api.openai.com/v1/audio/transcriptions",
                              headers={"Authorization": f"Bearer {OPENAI_API_KEY}"},
                              files={"file": ("check.mp3", r.content, "audio/mpeg")},
                              data={"model": STT_MODEL, "language": "ru"}, timeout=60)
            print(f"{'✅' if t.ok else '❌'} Распознавание речи: {t.json().get('text') if t.ok else t.text[:200]}")
            ok &= t.ok
    print(f"{'✅' if shutil_which('claude') else '❌'} Claude Code")
    try:
        print(f"✅ Микрофон: {sd.query_devices(kind='input')['name']}")
    except Exception as e:
        print(f"❌ Микрофон: {e}")
        ok = False
    return ok


def shutil_which(cmd):
    from shutil import which
    return which(cmd)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--enter", action="store_true", help="говорить по Enter вместо слова «Джарвис»")
    p.add_argument("--check", action="store_true", help="проверить ключи и выйти")
    args = p.parse_args()
    if args.check:
        sys.exit(0 if check() else 1)
    if not (OPENAI_API_KEY and ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID):
        print("❌ Не хватает ключей. Откройте .env и впишите их, затем: .venv/bin/python jarvis.py --check")
        sys.exit(1)
    brain = Brain()
    speak("Джарвис на связи, мэм.")
    try:
        enter_loop(brain) if args.enter else wake_loop(brain)
    except KeyboardInterrupt:
        print("\n👋 Выход")


if __name__ == "__main__":
    main()

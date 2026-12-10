#!/usr/bin/env python3
"""Записывает ключи Джарвиса в .env. Ввод скрыт: вставьте ключ (Cmd+V) и нажмите Enter."""
from getpass import getpass
from pathlib import Path

ENV = Path(__file__).resolve().parent / ".env"

FIELDS = [
    ("OPENAI_API_KEY", "Ключ OpenAI (начинается с sk-)"),
    ("ELEVENLABS_API_KEY", "Ключ ElevenLabs"),
    ("ELEVENLABS_VOICE_ID", "Voice ID из ElevenLabs"),
]

lines = ENV.read_text().splitlines() if ENV.exists() else []
print("Вставьте значение и нажмите Enter. Символы не отображаются — так и должно быть.\n")
for name, label in FIELDS:
    value = getpass(f"{label}: ").strip()
    if not value:
        print("  пропущено, оставляю как было")
        continue
    lines = [l for l in lines if not l.startswith(f"{name}=")] + [f"{name}={value}"]
    print(f"  ✅ сохранено ({value[:4]}…{value[-3:]})")

ENV.write_text("\n".join(lines) + "\n")
ENV.chmod(0o600)
print("\nГотово. Теперь можно вернуться в чат и написать «готово».")

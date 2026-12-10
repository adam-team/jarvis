# Джарвис

Голосовой помощник: микрофон → OpenAI `gpt-4o-transcribe` (речь в текст) → Claude Code (думает и делает на компьютере) → ElevenLabs (отвечает голосом).

## Запуск

```bash
cd ~/Projects/jarvis
.venv/bin/python jarvis.py --check   # проверить ключи
.venv/bin/python jarvis.py           # «Джарвис, просыпайся»
.venv/bin/python jarvis.py --enter   # говорить по Enter
```

- Разбудить: «Джарвис, просыпайся» или сразу «Джарвис, открой ютуб».
- После пробуждения слушает команды без слова «Джарвис», 90 секунд тишины — засыпает.
- Выключить: «до связи» / «отбой», или Ctrl+C.
- Помнит разговор в пределах одного запуска.

## Ключи (.env)

| Переменная | Где взять |
|---|---|
| `OPENAI_API_KEY` | platform.openai.com → API keys (нужен баланс от $5) |
| `ELEVENLABS_API_KEY` | elevenlabs.io → Developers → API Keys (право Text to Speech) |
| `ELEVENLABS_VOICE_ID` | elevenlabs.io → Voices → выбрать голос → «Copy voice ID» |

## Разрешения macOS

При первом запуске macOS спросит доступ к **микрофону** для Терминала — разрешите.
Для скриншотов экрана: Системные настройки → Конфиденциальность → Запись экрана → Терминал.
Для управления приложениями: там же → Автоматизация.

## Доступ

Джарвис запускает Claude Code с инструментами Bash, Read, Write, Edit, WebSearch, WebFetch — то есть полный доступ к компьютеру. Перед удалением, отправкой сообщений и оплатой он должен спрашивать подтверждение. Список инструментов — `ALLOWED_TOOLS` в `jarvis.py`.

## Установка на новом компьютере

Нужны macOS, Python 3 и установленный Claude Code.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python setup_keys.py
```

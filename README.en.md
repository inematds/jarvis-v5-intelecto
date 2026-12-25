# Jarvis v5 INTELECTO

[![Jarvis v5 INTELECTO: you ask from your phone, it does the work, you stay in control](guia/assets/banner-en.jpg)](https://inematds.github.io/jarvis-v5-intelecto/guia/en/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

**You ask from your phone. Your Jarvis does the work. You stay in control from a panel.**

## What it is

You already pay for Claude or ChatGPT, but the work only moves forward while you are sitting in front of the screen. Jarvis v5 INTELECTO is a free assistant that you install on your own computer. It answers questions, remembers what you told it and sets reminders on the spot; long tasks go into a queue and are done by Claude Code or Codex, the AIs that work with files and run programs. Everything shows up in a panel in your browser, where you approve, cancel, redo and schedule. You need a Linux computer that stays on and one of those subscriptions.

This is the first version (5.0.0), not yet in daily use. Telegram passed the tests against a test server, not yet with a real bot. The program itself speaks Portuguese: its screens, buttons and messages are not translated. To approve, press "Sim, pode" (yes, go ahead) or type "sim"; the settings screen is called "Ajustes".

## 📖 User guide

Full guide (what it does, common questions and how to get started): **https://inematds.github.io/jarvis-v5-intelecto/guia/en/**

Build it from scratch, starting from an empty folder: **[PLAYBOOK.en.md](PLAYBOOK.en.md)**

## Ask your AI

Open Claude Code or Codex on the computer that will stay on and paste:

```text
Read the repository https://github.com/inematds/jarvis-v5-intelecto (the README and docs/ARQUITETURA.md). Explain to me in plain language what Jarvis v5 does, what it does not do, and what the "padrao" permission lets the AI do on my computer. Do not install or change anything before I say yes.
Once I say yes: download the kit into a folder of mine, run the installation check and the demo, and tell me the address and the password so I can open the panel.
```

## How much it costs

The kit is free and does not charge per use. You need a Linux computer and a Claude or ChatGPT subscription; check the price on each one's official website. Every answer and every task uses up that plan's limit.

- **🧠 AI:** answers in the conversation and does the work, through your subscription. No AI API is used.
- **⚙️ Program, no AI:** queue, reminders, memory, slash commands and panel.
- **🔌 External service:** only Telegram, if you want to use it from your phone. Creating a bot there is free.

## What's in the kit

This kit is for having an assistant on your own computer that takes requests remotely, works with the AI you already subscribe to and obeys your panel. To do that, you get:

**The main parts**

- **[Management panel](jarvis5/painel)**: shows what is waiting for you and lets you approve, cancel, redo and schedule.
- **[Conversation with approval](jarvis5/conversa.py)**: answers, stores facts and asks before touching the computer.
- **[Job queue](jarvis5/trabalhos.py)**: hands long tasks to Claude Code or Codex and waits when the limit runs out.
- **[Routines](jarvis5/rotinas.py)**: reminds you and starts tasks at the scheduled time.
- **[Memory](jarvis5/memoria.py)**: keeps what you told it; you correct and delete it whenever you want.
- **[Telegram connection](jarvis5/canais/telegram.py)**: receives text, photos and files, and only answers you.

**What comes with it**

- **[Demo](jarvis5/demo.py)** (`python3 -m jarvis5 demo`): opens the panel with made-up data, with no AI and no internet, and deletes everything when it closes.
- **[Installation check](jarvis5/cli.py)** (`python3 -m jarvis5 verificar`): tells you what is missing on your computer, without using up your plan's limit.
- **[Playbook](PLAYBOOK.en.md)**: shows how to build an assistant like this starting from an empty folder, with prompts for the AI.
- **[Analysis](docs/ANALISE.md) and [system design](docs/ARQUITETURA.md)** (in Portuguese): explain what came from the two previous projects and why.
- **[Automated tests](tests)**: check the queue, limit, approval, password and delivery in 117 cases.

---

## Technical installation

Python 3.10+, Linux, no packages. The code is new; the ideas came from INTELECTO v2 (the model only thinks, the program executes behind a lock) and from openpcbot v3 (queue, quota and full agent).

```bash
git clone https://github.com/inematds/jarvis-v5-intelecto && cd jarvis-v5-intelecto
python3 -m jarvis5 verificar
```

### See it working in 1 minute

```bash
python3 -m jarvis5 demo
```

It opens the panel at http://127.0.0.1:3155 with made-up data. It uses no AI and no internet, and deletes everything when it closes (Ctrl+C).
The password appears in the terminal.

## The process, from start to finish

| # | Step | Command | Who |
|---|---|---|---|
| 1 | Sign in to the CLI with your subscription, if you haven't yet | `claude` or `codex login` | 🧠 you |
| 2 | Check the installation (does not call a model) | `python3 -m jarvis5 verificar` | ⚙️ program |
| 3 | Start it; the first time, it shows the panel password | `python3 -m jarvis5 ligar` | 🧠 you |
| 4 | Telegram, optional: create a bot **of your own** in BotFather, put the token in `~/.jarvis5/segredos.env` and your id in `telegram_donos` | see below | 🧠 you |
| 5 | Ask for something in the chat or in the panel | "make a guide for project X" | 🧠 you |
| 6 | Choose the lane, check the quota, put it in the queue | automatic | ⚙️ program |
| 7 | Do the work | `claude -p` or `codex exec` | 🤖 agent |
| 8 | Deliver in the chat and in the panel; resend if it didn't arrive | automatic | ⚙️ program |
| 9 | Continue: reply to the result message, or `/job <n> <texto>` | in the chat | 🧠 you |
| 10 | Keep it always on, optional | `servico/jarvis5.service` | 🧠 you |

### Telegram

```bash
printf 'JARVIS5_TELEGRAM_TOKEN=%s\n' 'o token do BotFather' > ~/.jarvis5/segredos.env && chmod 600 ~/.jarvis5/segredos.env
```

Start it, send `/id` to the bot, put the number in `telegram_donos` in `~/.jarvis5/config.json` and restart. Never use the token of a
bot that is already in use: both go deaf. If that happens, this channel stops by itself and warns you in the panel.

## The two lanes

| | Conversation | Job |
|---|---|---|
| Example | "remind me to pay the electricity bill on Friday" | "make a reel about tornadoes" |
| Who runs it | Jarvis, with the lock and approval | the full CLI, with its own permissions |
| Internet and projects | no | depends on the CLI and the permission (below) |
| If the quota runs out | uses the fallback or warns you | uses the fallback or keeps the request and runs it when the quota is back |

**The lock only protects the conversation lane.** In the job lane, your CLI's permissions apply. In the default mode, the `defaultMode` and the rules in your
`settings.json` apply, along with your hooks: whatever it would ask you to confirm is denied, and the denial shows up in the result. With the CLI in
`auto`, it creates files, reads your projects and runs commands without asking, just like in the terminal. To have it not ask anything at all, change
`trabalho_permissao` to `"total"` in `config.json`: that gives it the same power you have in the terminal. The panel does not change this option.

| Measured on December 24, 2026, `trabalho_permissao: "padrao"` | Claude Code (`defaultMode: auto`) | Codex |
|---|---|---|
| Create a file in the working folder | yes | yes |
| Read other projects and run commands | yes | yes |
| Write outside the working folder | according to your rules | no |
| Internet | yes, except what one of your hooks blocks | **no** |

That is why Codex in the default mode is good for writing and programming, but not for publishing. To publish through it you need `"total"`.

## The management panel

Hoje · Conversa · Trabalhos · Rotinas · Memória · Ajustes · Registro. Password always required, even on 127.0.0.1.
Lost the password: `python3 -m jarvis5 senha`. To open it from outside, use a tunnel with HTTPS and add the hostname to `painel_hosts`. The tunnel must send the `X-Forwarded-Proto: https` header (Cloudflare Tunnel does); without it, the login is refused.

## Configuration (`~/.jarvis5/config.json`)

| Field | Default | What it does |
|---|---|---|
| `conversa_motor`, `trabalho_motor` | `claude` | `claude` or `codex` |
| `conversa_nivel`, `trabalho_nivel` | `MENOR`, `EXECUTOR` | level from `modelos.env`; the model is not hardcoded |
| `conversa_reserva`, `trabalho_reserva` | empty | who takes over when the quota runs out |
| `trabalho_pasta` | `~/.jarvis5/area` | where the CLI opens |
| `trabalho_permissao` | `padrao` | `padrao` or `total` |
| `trabalho_memoria` | `16G` | memory cap for each job |
| `trabalhos_juntos` | `1` | how many at the same time |
| `painel_endereco`, `painel_porta`, `painel_hosts` | `127.0.0.1`, `3155`, `[]` | where the panel listens |

## What it doesn't have yet

Voice, WhatsApp, importing the memory from openpcbot v3, a per-command Docker sandbox and a fallback with a local model. They are in phase 3 of the architecture.

## Development

`./testar.sh` runs everything in parallel, without opening the CLI, the network or the real quota. Failures in [FALHAS.md](FALHAS.md), versions in [CHANGELOG.md](CHANGELOG.md). [MIT](LICENSE) license.

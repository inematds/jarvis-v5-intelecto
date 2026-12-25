# Playbook: build your Jarvis from an empty folder

**🇧🇷 [Português](PLAYBOOK.md) · 🇺🇸 [English](PLAYBOOK.en.md) · 🇪🇸 [Español](PLAYBOOK.es.md)**

## What you will build

An assistant that takes requests from Telegram or the browser, answers short ones right away, queues long ones and lets you govern everything from a dashboard. It runs on your computer, with a Claude Code or Codex subscription.

```
Telegram  ─┐           ┌─ slash command      → answers without AI
Dashboard ─┼→ CORE ────┼─ CONVERSATION LANE  → the AI thinks, the program executes (guard + approval)
Terminal  ─┘           └─ JOB LANE           → queue → full Claude Code or Codex
                            everything in one SQLite → DASHBOARD
```

## Before you start

- Linux and Python 3.10 or newer. Tested on December 24, 2026 with Python 3.12. No packages to install.
- Claude Code or Codex logged in through your subscription, only for real use. Steps 1 to 7 run without AI.
- Cost: the kit is free. Building with an agent uses up your plan's limit.

Two ways to follow along: **ask your AI** to write each file using the step's prompt, or **copy the finished file** from the repository `https://github.com/inematds/jarvis-v5-intelecto`. The check is the same.

## The final tree

```
jarvis5/
  config.py       configuration and model per tier
  banco.py        SQLite, tables and migration
  trava.py        what runs directly, what asks first, what never runs
  memoria.py      stored facts, with search
  rotinas.py      reminders and scheduled jobs
  cota.py         subscription limit: check, hold, release
  motores/        Claude Code, Codex and a fake engine for testing
  trabalhos.py    the queue and what runs it
  ferramentas.py  what the conversation can ask for
  conversa.py     the AI thinks in JSON, with a cap on rounds
  comandos.py     slash commands
  nucleo.py       receives, picks the lane, delivers
  canais/telegram.py
  painel/         password, API, server and the screen
  cli.py, demo.py, identidade/
tests/            one file per subject
testar.sh         runs everything at once
```

## Step 1. The folder 🧠

Goal: an empty place, under version control.

```bash
mkdir -p ~/projetos/meu-jarvis && cd ~/projetos/meu-jarvis && git init -b main
mkdir -p jarvis5/motores jarvis5/canais jarvis5/painel/web jarvis5/identidade tests
```

Check: `ls` → `jarvis5  tests`

## Step 2. The guard, before anything else 🤖

Goal: decide what the AI can run before there is any AI. Files: `jarvis5/__init__.py`, `jarvis5/trava.py`, `tests/__init__.py`, `tests/test_trava.py`.

Prompt for your AI:

```text
Write jarvis5/trava.py in pure Python. classificar(comando, area) returns livre, aprovar or bloqueado.
livre is the exception: a program from a short read-only list, only with options I listed, with no shell
character at all and only with paths inside area, following symlinks. Return the argv to run without a shell.
bloqueado: deleting a system or personal folder, formatting a disk, shutting down, becoming administrator, downloading and executing.
Everything else is aprovar. When in doubt, aprovar. Write the tests first, with cases that look like reads and are not:
"ls & touch x", "sort -o a b", "cat ../fora", "cat atalho-para-fora".
```

Check: `python3 -m unittest tests.test_trava` → `Ran 6 tests` and `OK`

## Step 3. Database, memory and routines 🤖

Goal: remember things and fire on time. Files: `config.py`, `banco.py`, `memoria.py`, `rotinas.py`, `identidade/ALMA.md`, `identidade/DONO.md`.

The point that matters: the routine's next run time is written **before** executing. A crash in the middle loses one run, never repeats one. And when nothing is due, no row is written.

Check:

```bash
python3 -c "
import tempfile
from jarvis5.banco import Banco
from jarvis5.memoria import Memorias
m = Memorias(Banco(tempfile.mkdtemp() + '/a.db'))
m.salvar('A reunião é às três'); print(m.buscar('reuniao')[0]['texto'])"
```

→ `A reunião é às três`

## Step 4. The quota 🤖

Goal: a request that hits the limit does not die. File: `jarvis5/cota.py`.

Only the **structured** refusal returned by the CLI counts, never similar-looking text inside a response. Store the time the quota comes back and check it before launching the program again.

Check:

```bash
INEMA_COTA_DB=$(mktemp -d)/c.sqlite python3 -c "
import time
from jarvis5 import cota
cota.registrar('claude', {}, time.time() + 7200)
try: cota.conferir('claude', {})
except cota.SemCota: print('guardado até a cota voltar')"
```

→ `guardado até a cota voltar`

## Step 5. The engines and the queue 🤖

Goal: run a job from start to finish, with a fake engine. Files: `motores/`, `trabalhos.py`.

Prompt for your AI:

```text
Write jarvis5/trabalhos.py: a queue in SQLite with the states aguardando_ok, fila, rodando, feito, falhou, cancelado.
A job is one CLI call in its own process group, with a time cap and a memory cap. Cancelling changes the
state in the database and that kills the group. On restart, whatever was running becomes falhou and is not retried on its own.
No quota before starting: the fallback takes over once, or the request goes back to the queue with a time. No quota midway: save the
session and continue in it. A job proposed by the AI waits for my yes; one I asked for starts right away.
```

Check:

```bash
JARVIS5_HOME=$(mktemp -d) python3 -c "
from jarvis5 import config as c
from jarvis5.banco import Banco
from jarvis5.trabalhos import Trabalhos
f = c.Config(trabalho_motor='falso', trabalho_memoria=''); c.preparar(f)
t = Trabalhos(f, Banco(f.banco), lambda *a: True); i = t.criar('painel', 'painel', 'faça x')['id']
t.passo(); print(t.pegar(i)['estado'])"
```

→ `feito` (takes about 6 seconds)

## Step 6. Core, conversation and Telegram 🤖

Goal: bring the lanes together. Files: `ferramentas.py`, `conversa.py`, `comandos.py`, `nucleo.py`, `canais/`, `tests/base.py` and the tests for quota, core, jobs and Telegram.

Three rules that prevent most defects:

1. the message and the job it creates are written in the same transaction;
2. the reply is only marked as delivered after the channel confirms, part by part;
3. a bare "sim" only counts for a recent question.

Check: `python3 -m unittest tests.test_cota tests.test_nucleo tests.test_trabalhos tests.test_telegram` → `Ran 101 tests` and `OK`

## Step 7. The dashboard 🤖

Goal: govern from the browser. Files: `painel/`, `cli.py`, `demo.py`, `__main__.py`, `tests/test_painel.py`, `testar.sh`.

Always a password, even on your own computer: another page open in the browser can also reach this address. Writes only with the right origin. No text coming from outside becomes HTML.

Check: `./testar.sh` → six lines starting with `ok`. Then, `python3 -m jarvis5 demo` and open http://127.0.0.1:3155 with the password that is shown.

## Step 8. Turning it on for real 🧠

```bash
python3 -m jarvis5 verificar     # checks login and installation, without calling a model
python3 -m jarvis5 ligar         # shows the dashboard password the first time
```

Check: ask "what day is it today?" on the Conversa screen.

Telegram: create a **new** bot in BotFather and follow the Telegram section of the [README](README.en.md).

## Scheduling and monitoring ⚙️

The routines belong to the assistant itself: they do not need cron. To have it start with the computer, use `servico/jarvis5.service`:

- status: `systemctl --user status jarvis5`
- service log: `journalctl --user -u jarvis5 -n 50`
- what happened inside: the dashboard's Registro screen
- stop: the Parar tudo button, `/parar` in the chat or `systemctl --user stop jarvis5`

## When things go wrong

| Symptom | What to do |
|---|---|
| The request fails when the quota runs out, instead of waiting | The CLI's message changed. Save the real refusal in `tests/test_cota.py` and adjust `cota.py`. |
| The dashboard shows `[object HTMLElement]` | A list was not flattened when building the screen. Run `tests/navegador/rodar.sh`. |
| The bot stopped with "outro programa usa este mesmo bot" | Two programs with the same token. Create a bot just for this one. |
| Codex says it has no internet | That is the `padrao` mode. See the measured table in the README. |
| "migração mudou depois de aplicada" | Do not edit a table that already exists: add another migration in `banco.py`. |

## Next steps

Replace `identidade/ALMA.md` with the personality you want. For a customer service agent or a team assistant, change the tools in `ferramentas.py` and leave the guard as it is. A new tool always comes in with a test of what it **cannot** do.

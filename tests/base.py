"""Isolamento: nada aqui toca a pasta, a cota, as contas ou a rede de verdade."""
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

from jarvis5 import config as cfg
from jarvis5 import nucleo as nuc
from jarvis5.motores.claude import Claude
from jarvis5.motores.falso import Falso

CLI = '''#!%s
import json, os, sys, time
casa = os.path.dirname(os.path.abspath(__file__)); nome = os.path.basename(__file__)
if sys.argv[1:3] == ["auth", "status"]:
    print(open(os.path.join(casa, "login.json")).read()); sys.exit(0)
entrada = sys.stdin.read()
roteiro = json.load(open(os.path.join(casa, nome + ".json")))
passo = roteiro.pop(0) if len(roteiro) > 1 else roteiro[0]
json.dump(roteiro, open(os.path.join(casa, nome + ".json"), "w"))
with open(os.path.join(casa, "chamadas.jsonl"), "a") as f:
    f.write(json.dumps({"nome": nome, "args": sys.argv[1:], "entrada": entrada, "cwd": os.getcwd(), "env": dict(os.environ)}) + "\\n")
time.sleep(passo.get("demora", 0))
sys.stdout.write(passo["saida"]); sys.stderr.write(passo.get("erro", "")); sys.exit(passo.get("rc", 0))
''' % sys.executable


def claude_diz(texto, **k):
    return {"saida": json.dumps({"type": "result", "is_error": False, "result": texto, "session_id": "s-claude", "num_turns": 3, "usage": {"input_tokens": 10, "output_tokens": 5}, **k})}


def claude_sem_cota(volta="", turnos=1):
    return {"rc": 1, "saida": json.dumps({"type": "result", "is_error": True, "api_error": "usage_limit_reached", "result": f"You've hit your limit · {volta}", "num_turns": turnos, "session_id": "s-meio"})}


def codex_diz(texto):
    return {"saida": "\n".join(json.dumps(x) for x in ({"type": "thread.started", "thread_id": "s-codex"}, {"type": "item.completed", "item": {"type": "agent_message", "text": texto}}, {"type": "turn.completed", "usage": {"input_tokens": 7, "output_tokens": 3}}))}


class Canal:
    estado = "no ar"

    """Um chat de mentira que guarda o que recebeu; `caido` simula o Telegram fora do ar."""
    def __init__(self):
        self.recebidas, self.perguntas, self.caido = [], [], False

    def enviar(self, chat, texto, trabalho=None, feitas=0, enviou=None):
        if self.caido:
            raise OSError("fora do ar")
        self.recebidas.append((chat, texto, trabalho))
        if enviou:
            enviou(1000 + len(self.recebidas))

    def perguntar(self, chat, texto, id_):
        self.perguntas.append(id_)


class Base(unittest.TestCase):
    motor = "falso"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = self.raiz = self.tmp.name
        limpo = {"PATH": os.environ["PATH"], "HOME": r, "JARVIS5_HOME": r + "/jarvis", "INEMA_COTA_DB": r + "/cota/state.sqlite", "INEMA_COTA_USO_DIR": r,
                 "JARVIS5_CLAUDE_BIN": r + "/claude", "JARVIS5_CODEX_BIN": r + "/codex"}
        m = mock.patch.dict(os.environ, limpo, clear=True)
        m.start()
        self.addCleanup(m.stop)
        for n in ("claude", "codex"):
            self.gravar(n, CLI)
            os.chmod(f"{r}/{n}", stat.S_IRWXU)
        self.gravar("login.json", json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}))
        os.makedirs(r + "/.codex")
        self.gravar(".codex/auth.json", json.dumps({"auth_mode": "chatgpt"}))
        self.gravar("modelos.env", "INEMA_CLAUDE_TOPO=c-topo\nINEMA_CLAUDE_EXECUTOR=c-exec\nINEMA_CLAUDE_EXECUTOR_EFFORT=low\nINEMA_CLAUDE_MENOR=c-menor\nINEMA_CODEX_EXECUTOR=x-exec\nINEMA_CODEX_EXECUTOR_EFFORT=medium\nINEMA_CODEX_MENOR=x-menor\n")
        Claude._login.clear()
        for alvo, valor in ((nuc, ("JANELA_S", 0.02)), (Falso, ("demora", 0.05))):
            m = mock.patch.object(alvo, *valor)
            m.start()
            self.addCleanup(m.stop)
        self.c = cfg.Config(conversa_motor=self.motor, trabalho_motor=self.motor, trabalho_memoria="", modelos_env=r + "/modelos.env", codex_conta_env=r + "/nada.env", painel_porta=0)
        self.n = nuc.Nucleo(self.c)
        self.canal = self.n.canais["telegram"] = Canal()
        self.addCleanup(self.n.fim.set)

    def gravar(self, nome, texto):
        with open(f"{self.raiz}/{nome}", "w") as f:
            f.write(texto)

    def roteiro(self, nome, *passos):
        self.gravar(nome + ".json", json.dumps(passos))

    def chamadas(self):
        try:
            with open(self.raiz + "/chamadas.jsonl") as f:
                return [json.loads(x) for x in f]
        except OSError:
            return []

    def esperar(self, cond, prazo=8):
        fim = time.monotonic() + prazo
        while time.monotonic() < fim:
            r = cond()
            if r:
                return r
            time.sleep(0.02)
        self.fail("não aconteceu no prazo")

    def passar_o_tempo(self):
        """As esperas de reenvio vencem."""
        self.n.b.rodar("UPDATE mensagens SET tentar_em=0")

    def dizer(self, texto, **k):
        antes = len(self.canal.recebidas)
        self.n.receber("telegram", "7", texto, **k)
        self.esperar(lambda: len(self.canal.recebidas) > antes)
        return self.canal.recebidas[-1][1]

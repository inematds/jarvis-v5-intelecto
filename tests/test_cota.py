import json
import os
import sqlite3
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from jarvis5 import cota

from .base import Base


class Cota(Base):
    def trava(self):
        db = sqlite3.connect(os.environ["INEMA_COTA_DB"])
        r = db.execute("SELECT pool, blocked, until FROM pools").fetchall()
        db.close()
        return r

    def test_sem_banco_fica_livre_e_nao_cria_nada(self):
        cota.conferir("claude", {})
        self.assertFalse(os.path.exists(os.environ["INEMA_COTA_DB"]))

    def test_mesma_chave_do_v3(self):
        self.assertEqual(cota.pool("claude", {}), f"claude:{self.raiz}/.claude")
        self.assertEqual(cota.pool("claude", {"CLAUDE_CONFIG_DIR": "/x/.claude-b"}), "claude:/x/.claude-b")
        self.assertEqual(cota.pool("codex", {}), "codex:" + os.path.realpath(self.raiz + "/.codex"))

    def test_registrar_e_conferir(self):
        ate = time.time() + 7200
        cota.registrar("claude", {}, ate)
        with self.assertRaises(cota.SemCota) as e:
            cota.conferir("claude", {})
        self.assertAlmostEqual(e.exception.ate, ate)
        cota.conferir("claude", {"CLAUDE_CONFIG_DIR": "/outra"})        # outra conta segue livre

    def test_solta_com_folga_medida_e_nunca_com_uso_alto(self):
        agora = time.time()
        cota.registrar("claude", {}, agora + 90000, agora - 7200)
        arq = f"{self.raiz}/cc_limits_{os.getuid()}.json"
        self.gravar(os.path.basename(arq), json.dumps({"limits": [{"percent": 97}]}))
        with self.assertRaises(cota.SemCota):
            cota.conferir("claude", {}, agora)
        self.gravar(os.path.basename(arq), json.dumps({"limits": [{"percent": 4}]}))
        cota.conferir("claude", {}, agora)
        self.assertEqual(self.trava()[0][2], 0)

    def test_sonda_uma_vez_por_hora(self):
        agora = time.time()
        cota.registrar("claude", {}, agora + 90000, agora - 4000)
        cota.conferir("claude", {}, agora)                      # 1 h depois da recusa: sonda
        cota.registrar("claude", {}, agora + 90000, agora)      # recusou de novo
        with self.assertRaises(cota.SemCota):
            cota.conferir("claude", {}, agora + 60)

    def test_situacao_do_painel_nao_solta(self):
        agora = time.time()
        cota.registrar("claude", {}, agora + 90000, agora - 7200)
        self.assertFalse(cota.situacao("claude", {}, agora)["livre"])
        self.assertGreater(self.trava()[0][2], agora)

    def test_bloqueio_manual_vale(self):
        cota.registrar("codex", {}, 0)
        db = sqlite3.connect(os.environ["INEMA_COTA_DB"])
        db.execute("UPDATE pools SET blocked=1")
        db.commit()
        db.close()
        with self.assertRaises(cota.SemCota) as e:
            cota.conferir("codex", {})
        self.assertTrue(e.exception.manual)

    def test_banco_com_defeito_nao_impede(self):
        os.makedirs(os.path.dirname(os.environ["INEMA_COTA_DB"]))
        with open(os.environ["INEMA_COTA_DB"], "w") as f:
            f.write("isto não é um banco" * 100)
        cota.conferir("claude", {})

    def test_horario_de_volta(self):
        sp = ZoneInfo("America/Sao_Paulo")
        agora = datetime(2026, 12, 24, 20, 0, tzinfo=sp).timestamp()
        self.assertEqual(cota.horario_volta("resets 9pm (America/Sao_Paulo)", agora), datetime(2026, 12, 24, 21, 0, tzinfo=sp).timestamp())
        self.assertEqual(cota.horario_volta("resets 5:20am (America/Sao_Paulo)", agora), datetime(2026, 12, 25, 5, 20, tzinfo=sp).timestamp())
        self.assertEqual(cota.horario_volta("resets Dec 29, 12am (America/Sao_Paulo)", agora), datetime(2026, 12, 29, 0, 0, tzinfo=sp).timestamp())
        virada = datetime(2026, 12, 30, 12, 0, tzinfo=sp).timestamp()
        self.assertEqual(cota.horario_volta("resets Jan 2, 3pm (America/Sao_Paulo)", virada), datetime(2027, 1, 2, 15, 0, tzinfo=sp).timestamp())
        for ruim in ("", "resets 9pm (Lugar/Nenhum)", "resets Feb 30, 9pm (America/Sao_Paulo)", "resets Dec 1, 9pm (America/Sao_Paulo)"):
            self.assertIsNone(cota.horario_volta(ruim, agora), ruim)

    def test_recusa_real_do_codex(self):
        # amostra real de 24/12/2026 (codex-cli 0.179.0): apóstrofo curvo e hora de volta
        real = "You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit https://chatgpt.com/settings/usage to purchase more credits or try again at 10:24 PM."
        agora = datetime(2026, 12, 24, 22, 20).timestamp()
        self.assertEqual(cota.recusa_codex(real, None, agora), datetime(2026, 12, 24, 22, 25).timestamp())
        self.assertEqual(cota.recusa_codex(real.replace("’", "'"), None, datetime(2026, 12, 24, 23, 0).timestamp()), datetime(2026, 12, 25, 22, 25).timestamp())
        self.assertEqual(cota.recusa_codex("You’ve hit your usage limit.", None, agora), agora + 3600)
        com_data = real.replace("10:24 PM", "Dec 25th, 2026 3:24 AM")      # segunda amostra real, mesma noite
        self.assertEqual(cota.recusa_codex(com_data, None, agora), datetime(2026, 12, 25, 3, 25).timestamp())
        self.assertEqual(cota.recusa_codex(com_data.replace("Dec 25th", "Feb 30th"), None, agora), agora + 3600)
        self.assertEqual(cota.recusa_codex("Your workspace is out of credits.", None, agora), agora + 3600)

    def test_texto_de_resposta_nunca_e_recusa(self):
        self.assertIsNone(cota.recusa_claude({"is_error": False, "result": "usage_limit_reached resets 9pm"}, 0))
        self.assertIsNone(cota.recusa_claude(None, 0))
        self.assertIsNone(cota.recusa_codex("falha de rede", None, 0))

import json
import os
import subprocess
import time
from unittest import mock

from jarvis5 import cota
from jarvis5.motores import base as mb

from .base import Base, claude_diz, claude_sem_cota, codex_diz


class Fila(Base):
    motor = "claude"

    def novo(self, pedido="faça x", **k):
        return self.n.trabalhos.criar("telegram", "7", pedido, **k)["id"]

    def ver(self, id_):
        return self.n.trabalhos.pegar(id_)

    def test_do_inicio_ao_fim(self):
        self.roteiro("claude", claude_diz("Pronto."))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "OPENAI_API_KEY": "y", "JARVIS5_TELEGRAM_TOKEN": "z"}):
            i = self.novo()
            self.assertTrue(self.n.trabalhos.passo())
        t = self.ver(i)
        self.assertEqual((t["estado"], t["resultado"], t["sessao"], t["modelo"]), ("feito", "Pronto.", "s-claude", "c-exec"))
        self.assertEqual(self.canal.recebidas, [("7", "Pronto.", i)])
        ch = self.chamadas()[0]
        self.assertEqual(ch["args"], ["-p", "--output-format", "json", "--model", "c-exec", "--effort", "low"])
        self.assertIn("regras e as skills", ch["entrada"])
        self.assertEqual(ch["cwd"], os.path.realpath(self.c.area))
        for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "JARVIS5_TELEGRAM_TOKEN"):
            self.assertNotIn(k, ch["env"])
        self.assertEqual(ch["env"]["LONGRUN_PAUSA_TOKENS"], "0")
        self.assertFalse(self.n.trabalhos.passo())

    def test_acao_negada_pela_cli_aparece(self):
        self.roteiro("claude", claude_diz("Pronto.", permission_denials=[{"tool_name": "Bash"}, {"tool_name": "Write"}]))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertIn("negou 2 ação(ões) por falta de permissão (Bash, Write)", self.ver(i)["resultado"])

    def test_permissao_total_so_quando_ligada(self):
        self.roteiro("claude", claude_diz("ok"))
        self.c.trabalho_permissao = "total"
        self.novo()
        self.n.trabalhos.passo()
        self.assertIn("--dangerously-skip-permissions", self.chamadas()[0]["args"])

    def test_conta_de_api_e_recusada(self):
        self.gravar("login.json", json.dumps({"loggedIn": True, "authMethod": "api_key"}))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertIn("assinatura", self.ver(i)["erro"])
        self.assertEqual(self.chamadas(), [])

    def test_sem_cota_guarda_avisa_uma_vez_e_volta(self):
        self.roteiro("claude", claude_sem_cota(), claude_diz("feito depois"))
        i = self.novo()
        self.n.trabalhos.passo()
        t = self.ver(i)
        self.assertEqual((t["estado"], t["parou_no_meio"]), ("fila", 0))
        self.assertIn("sem cota", t["espera"])
        self.assertGreater(t["disponivel"], time.time())
        self.assertFalse(self.n.trabalhos.passo())               # ainda não é hora
        self.n.b.rodar("UPDATE trabalhos SET disponivel=0")
        self.n.trabalhos.passo()                                 # hora de conferir, ainda preso: não abre o programa
        self.assertEqual(len(self.chamadas()), 1)
        self.assertEqual(len(self.canal.recebidas), 1)
        self.n.b.rodar("UPDATE trabalhos SET disponivel=0")
        os.remove(os.environ["INEMA_COTA_DB"])                   # a cota voltou
        self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["resultado"], "feito depois")

    def test_reserva_assume_na_largada(self):
        self.c.trabalho_reserva = "codex"
        self.roteiro("claude", claude_sem_cota())
        self.roteiro("codex", codex_diz("fiz pelo codex"))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertTrue(self.n.trabalhos.passo())
        t = self.ver(i)
        self.assertEqual((t["estado"], t["motor"], t["resultado"]), ("feito", "codex", "fiz pelo codex"))
        self.assertEqual(len(self.canal.recebidas), 1)           # sem aviso de espera
        a = self.chamadas()[1]["args"]
        self.assertIn('sandbox_mode="workspace-write"', a)
        self.assertIn("x-exec", a)

    def test_reserva_tambem_recusa_e_o_trabalho_volta_ao_motor_de_origem(self):
        self.c.trabalho_reserva = "codex"
        self.roteiro("claude", claude_sem_cota(), claude_diz("voltou"))
        self.roteiro("codex", {"rc": 1, "saida": json.dumps({"type": "turn.failed", "error": {"message": "You’ve hit your usage limit."}})})
        i = self.novo()
        self.n.trabalhos.passo()
        self.n.trabalhos.passo()
        self.assertEqual((self.ver(i)["estado"], self.ver(i)["motor"]), ("fila", "claude"))
        os.remove(os.environ["INEMA_COTA_DB"])
        self.n.b.rodar("UPDATE trabalhos SET disponivel=0")
        self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["resultado"], "voltou")

    def test_trava_que_nao_grava_nao_vira_laco(self):
        self.c.trabalho_reserva = "codex"
        self.roteiro("claude", claude_sem_cota())
        self.roteiro("codex", codex_diz("x"))
        self.novo()
        with mock.patch.object(cota, "registrar"):
            voltas = sum(self.n.trabalhos.passo() for _ in range(10))
        self.assertLessEqual(voltas, 2)
        self.assertLessEqual(len(self.chamadas()), 2)

    def test_saida_velha_e_apagada(self):
        for nome, idade in (("trabalho-1.txt", 40), ("trabalho-2.txt", 1), ("outro.txt", 40)):
            p = f"{self.c.saidas}/{nome}"
            open(p, "w").close()
            os.utime(p, (time.time() - idade * 86400,) * 2)
        self.n.trabalhos.limpar_saidas()
        self.assertEqual(sorted(os.listdir(self.c.saidas)), ["outro.txt", "trabalho-2.txt"])

    def test_parou_no_meio_continua_a_mesma_conversa_e_nao_troca_de_motor(self):
        self.c.trabalho_reserva = "codex"
        self.roteiro("claude", claude_sem_cota(turnos=9), claude_diz("terminei"))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertEqual((self.ver(i)["parou_no_meio"], self.ver(i)["sessao"]), (1, "s-meio"))
        self.n.b.rodar("UPDATE trabalhos SET disponivel=0")
        os.remove(os.environ["INEMA_COTA_DB"])
        self.n.trabalhos.passo()
        ch = self.chamadas()[1]
        self.assertEqual(ch["nome"], "claude")
        self.assertEqual(ch["args"][-2:], ["--resume", "s-meio"])
        self.assertIn("não repita nada que já saiu", ch["entrada"])

    def test_continuar_recente_retoma_e_antigo_comeca_outra(self):
        self.roteiro("claude", claude_diz("versão um"))
        i = self.novo("crie a capa")
        self.n.trabalhos.passo()
        self.novo("mude a cor", continua=i)
        self.n.trabalhos.passo()
        self.assertEqual(self.chamadas()[1]["args"][-2:], ["--resume", "s-claude"])
        self.n.b.rodar("UPDATE trabalhos SET terminado=terminado-4000 WHERE id=?", i)
        self.novo("mude o texto", continua=i)
        self.n.trabalhos.passo()
        self.assertNotIn("--resume", self.chamadas()[2]["args"])
        self.assertIn("versão um", self.chamadas()[2]["entrada"])

    def test_hook_nao_vira_resposta(self):
        self.roteiro("claude", claude_diz("UserPromptSubmit operation blocked by hook: cache venceu"))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["estado"], "falhou")

    def test_motivo_real_do_codex(self):
        self.c.trabalho_motor = "codex"
        self.roteiro("codex", {"rc": 1, "erro": "ruído de conector", "saida": json.dumps({"type": "turn.failed", "error": {"message": "modelo não existe"}})})
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertIn("modelo não existe", self.ver(i)["erro"])
        self.assertNotIn("ruído", self.ver(i)["erro"])

    def test_cota_do_codex(self):
        self.c.trabalho_motor = "codex"
        self.roteiro("codex", {"rc": 1, "saida": json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit."}})})
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["estado"], "fila")
        with self.assertRaises(cota.SemCota):
            cota.conferir("codex", {})

    def test_cancelar_mata_o_processo(self):
        self.roteiro("claude", {**claude_diz("tarde demais"), "demora": 60})
        i = self.novo()
        self.n.trabalhos.ligar()
        pid = self.esperar(lambda: self.ver(i)["pid"])
        self.esperar(self.chamadas)
        self.assertTrue(self.n.trabalhos.cancelar(i))
        self.esperar(lambda: mb.inicio_do_processo(pid) is None)
        self.assertEqual(self.ver(i)["estado"], "cancelado")
        self.assertEqual(self.canal.recebidas, [])
        self.n.trabalhos.desligar()

    def test_reinicio_no_meio_mata_o_orfao_e_nao_repete(self):
        i = self.novo()
        p = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.n.b.rodar("UPDATE trabalhos SET estado='rodando', pid=?, pid_inicio=? WHERE id=?", p.pid, mb.inicio_do_processo(p.pid), i)
        self.assertEqual(self.n.trabalhos.recuperar(), 1)
        self.assertIsNotNone(p.wait(timeout=5))
        self.assertEqual(self.ver(i)["estado"], "falhou")
        self.assertIn("reiniciado", self.canal.recebidas[0][1])

    def test_numero_de_processo_reaproveitado_nao_e_morto(self):
        i = self.novo()
        p = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        self.n.b.rodar("UPDATE trabalhos SET estado='rodando', pid=?, pid_inicio='1' WHERE id=?", p.pid, i)
        self.n.trabalhos.recuperar()
        self.assertIsNone(p.poll())

    def test_resultado_e_reenviado_ate_chegar_uma_vez(self):
        self.roteiro("claude", claude_diz("Pronto."))
        self.canal.caido = True
        i = self.novo()
        self.n.trabalhos.passo()
        self.n.tique()
        self.assertIsNone(self.ver(i)["entregue"])
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM eventos WHERE tipo='envio_falhou'")["n"], 1)
        self.canal.caido = False
        self.n.tique()
        self.assertEqual(self.canal.recebidas, [])               # cada tentativa espera a vez
        self.passar_o_tempo()
        self.n.tique()
        self.n.tique()
        self.assertEqual(len(self.canal.recebidas), 1)
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM mensagens WHERE papel='jarvis'")["n"], 1)

    def test_ordem_e_passar_na_frente(self):
        self.roteiro("claude", claude_diz("ok"))
        a, b = self.novo(), self.novo()
        self.n.trabalhos.priorizar(b)
        self.n.trabalhos.passo()
        self.assertEqual((self.ver(a)["estado"], self.ver(b)["estado"]), ("fila", "feito"))

    def test_segredo_no_pedido_nao_vai_para_o_banco(self):
        i = self.novo("use a chave " + "sk-ant-" + "a" * 30)
        self.assertNotIn("sk-ant", self.ver(i)["pedido"])

    def test_cancelado_antes_da_queda_tambem_morre_ao_religar(self):
        i = self.novo()
        p = subprocess.Popen(["sleep", "60"], start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.n.b.rodar("UPDATE trabalhos SET estado='rodando', pid=?, pid_inicio=? WHERE id=?", p.pid, mb.inicio_do_processo(p.pid), i)
        self.n.trabalhos.cancelar(i)
        self.n.trabalhos.recuperar()
        self.assertIsNotNone(p.wait(timeout=5))
        self.assertEqual((self.ver(i)["estado"], self.ver(i)["pid"]), ("cancelado", None))

    def test_parou_no_meio_sem_conversa_nao_repete_sozinho(self):
        self.roteiro("claude", claude_sem_cota(turnos=9))
        with open(self.raiz + "/claude.json") as f:
            d = json.load(f)
        s = json.loads(d[0]["saida"])
        del s["session_id"]
        d[0]["saida"] = json.dumps(s)
        self.gravar("claude.json", json.dumps(d))
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["estado"], "falhou")
        self.assertIn("Confira o que já saiu", self.ver(i)["erro"])

    def test_refazer_continuacao_guarda_o_vinculo(self):
        self.roteiro("claude", claude_diz("ok"))
        a = self.novo("crie a capa")
        self.n.trabalhos.passo()
        b = self.novo("agora publique", continua=a)
        self.n.trabalhos.passo()
        self.assertEqual(self.n.trabalhos.refazer(b)["continua"], a)

    def test_parar_no_meio_do_caminho_vale(self):
        self.novo()
        real = self.n.b.parado
        with mock.patch.object(self.n.b, "parado", side_effect=lambda alvo: (self.assertTrue(self.n.b.db.in_transaction), real(alvo))[1]):
            self.n.b.rodar("INSERT INTO interruptores VALUES ('tudo','x',0)")
            self.assertFalse(self.n.trabalhos.passo())

    def test_pid_da_retomada_nao_e_apagado_pela_tentativa_anterior(self):
        self.roteiro("claude", claude_sem_cota())
        i = self.novo()
        real = self.n.trabalhos._sem_cota

        def outra_linha_pegou(t, e):
            self.assertIsNone(self.ver(i)["pid"])
            real(t, e)
            self.n.b.rodar("UPDATE trabalhos SET estado='rodando', pid=4242 WHERE id=?", i)
        with mock.patch.object(self.n.trabalhos, "_sem_cota", side_effect=outra_linha_pegou):
            self.n.trabalhos.passo()
        self.assertEqual(self.ver(i)["pid"], 4242)

    def test_parado_nao_comeca(self):
        self.novo()
        self.n.parar("trabalhos", "teste")
        self.assertFalse(self.n.trabalhos.passo())

    def test_teto_de_memoria(self):
        with mock.patch.object(mb.shutil, "which", return_value="/usr/bin/systemd-run"):
            cmd = mb.com_teto(["claude", "-p"], "16G")
        self.assertIn("MemoryMax=16G", cmd)
        self.assertEqual(cmd[-3:], ["--", "claude", "-p"])
        self.assertEqual(mb.com_teto(["claude"], ""), ["claude"])

    def test_passou_do_tempo(self):
        self.c.tempo_trabalho = 1
        self.roteiro("claude", {**claude_diz("x"), "demora": 30})
        i = self.novo()
        self.n.trabalhos.passo()
        self.assertIn("passou de 1 s", self.ver(i)["erro"])

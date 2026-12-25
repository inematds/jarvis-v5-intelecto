import hashlib
import json
import os
import threading
import time
from datetime import datetime
from unittest import mock

from jarvis5 import config as cfg
from jarvis5 import nucleo as nuc
from jarvis5.banco import MIGRACOES, Banco
from jarvis5.conversa import ler_resposta

from .base import Base, claude_diz


class Roteador(Base):
    def test_pedido_de_producao_vai_para_a_fila_sem_segundo_ok(self):
        for p in ("faz um reel sobre tornados", "Crie um guia para o projeto X", "quero que você faça um vídeo curto", "pode atualizar o portal com o curso novo", "Jarvis, corrige o bug do projeto Y", "baixa https://youtu.be/abc"):
            self.assertRegex(p, nuc.PRODUCAO)
        self.assertIn("trabalho #1", self.dizer("faz um reel sobre tornados"))
        t = self.n.trabalhos.pegar(1)
        self.assertEqual((t["origem"], t["estado"]), ("dono", "fila"))

    def test_conversa_fica_na_conversa(self):
        for p in ("bom dia", "quando é a feira?", "o que você acha de fazer um reel?", "o vídeo ficou bom", "como faço um guia?", "lembre que o portal muda na sexta", "qual projeto publicou ontem?"):
            self.assertNotRegex(p, nuc.PRODUCAO)
        self.assertIn("Recebi", self.dizer("bom dia"))
        self.assertEqual(self.n.trabalhos.listar(), [])

    def test_ideia_do_modelo_espera_o_ok(self):
        self.dizer("proponha: pesquisar adubo")
        self.assertEqual(self.n.trabalhos.pegar(1)["estado"], "aguardando_ok")
        self.assertFalse(self.n.trabalhos.passo())
        self.n.decidir(self.canal.perguntas[0], True, "teste")
        self.assertTrue(self.n.trabalhos.passo())
        self.assertIn("já foi respondida", self.n.decidir(self.canal.perguntas[0], False, "teste"))

    def test_ok_solto_nao_aprova_proposta_antiga(self):
        self.dizer("proponha: " + "x" * 3000 + " FIM")
        self.assertTrue(self.n.b.um("SELECT texto FROM aprovacoes")["texto"].endswith("FIM"))
        self.n.b.rodar("UPDATE aprovacoes SET criada=criada-3600")
        self.dizer("ok")
        self.assertEqual(self.n.trabalhos.pegar(1)["estado"], "aguardando_ok")

    def test_situacao_sem_modelo(self):
        self.dizer("faz um reel sobre x")
        with mock.patch.object(self.n.conversa, "responder", side_effect=AssertionError("não era para pensar")):
            self.assertIn("#1 na fila", self.dizer("como está?"))

    def test_responder_ao_resultado_continua(self):
        self.dizer("faz um reel sobre x")
        self.n.trabalhos.passo()
        msg = self.n.b.um("SELECT msg FROM entregas")["msg"]
        self.assertIn("continuando o #1", self.dizer("troca a música", resposta_a=msg))
        self.assertEqual(self.n.trabalhos.pegar(2)["continua"], 1)

    def test_respostas_a_trabalhos_diferentes_nao_se_misturam(self):
        for k in "ab":
            self.dizer(f"/trabalho {k}")
            self.n.trabalhos.passo()
        msgs = [m["msg"] for m in self.n.b.todos("SELECT msg FROM entregas ORDER BY trabalho")]
        with mock.patch.object(nuc, "JANELA_S", 0.2):
            self.n.receber("telegram", "7", "muda A", resposta_a=msgs[0])
            self.n.receber("telegram", "7", "muda B", resposta_a=msgs[1])
            self.esperar(lambda: len(self.n.trabalhos.listar()) == 4)
        self.assertEqual([(t["pedido"], t["continua"]) for t in self.n.trabalhos.listar()][:2][::-1], [("muda A", 1), ("muda B", 2)])

    def test_sim_em_resposta_a_um_resultado_nao_aprova_outra_coisa(self):
        self.dizer("/trabalho a")
        self.n.trabalhos.passo()
        self.dizer("proponha: pesquisar adubo")
        self.dizer("sim", resposta_a=self.n.b.um("SELECT msg FROM entregas")["msg"])
        self.assertEqual(self.n.trabalhos.pegar(2)["estado"], "aguardando_ok")
        self.assertEqual(self.n.trabalhos.pegar(3)["continua"], 1)

    def test_queda_no_comando_avisa_e_queda_depois_do_trabalho_nao_pede_de_novo(self):
        class Queda(BaseException):
            pass
        with mock.patch.object(self.n.comandos, "rodar", side_effect=Queda), self.assertRaises(Queda):
            self.n.receber("telegram", "7", "/trabalho x", externo="1")
        with mock.patch.object(self.n, "entregar", side_effect=Queda), self.assertRaises(Queda):
            self.n.receber("telegram", "7", "/trabalho y", externo="2")       # criou e caiu antes de responder
        self.n.fim.set()
        self.n.ligar()
        textos = [r[1] for r in self.canal.recebidas]
        self.assertEqual(sum("/trabalho x" in t for t in textos), 1)
        self.assertEqual(sum("/trabalho y" in t for t in textos), 0)
        self.assertEqual([t["pedido"] for t in self.n.trabalhos.listar()], ["y"])

    def test_erro_num_grupo_nao_leva_o_outro(self):
        self.dizer("/trabalho a")
        self.n.trabalhos.passo()
        msg = self.n.b.um("SELECT msg FROM entregas")["msg"]
        with mock.patch.object(nuc, "JANELA_S", 0.2), mock.patch.object(self.n.conversa, "responder", side_effect=OSError("quebrou")):
            self.n.receber("telegram", "7", "bom dia")
            self.n.receber("telegram", "7", "muda a cor", resposta_a=msg)
            self.esperar(lambda: self.n.trabalhos.pegar(2))
        self.assertTrue(any("quebrou" in r[1] for r in self.canal.recebidas))

    def test_reenvio_nao_repete_o_que_esta_saindo(self):
        solta, real = threading.Event(), self.canal.enviar

        def lento(*a):
            solta.wait(5)
            real(*a)
        self.canal.enviar = lento
        t = threading.Thread(target=self.n.entregar, args=("telegram", "7", "uma vez"))
        t.start()
        self.esperar(lambda: self.n._voando)
        self.n.reenviar()
        self.assertTrue(self.n.entregar("painel", "painel", "não espera a rede"))
        solta.set()
        t.join()
        self.n.reenviar()
        self.assertEqual(len(self.canal.recebidas), 1)

    def test_segredo_no_motivo_e_na_rotina(self):
        self.dizer("/parar tudo " + "sk-ant-" + "a" * 30)
        self.n.rotinas.criar("r", "lembrete", "sk-ant-" + "a" * 30, {"tipo": "intervalo", "minutos": 60}, "telegram", "7")
        for tabela in ("interruptores", "eventos", "rotinas", "mensagens"):
            self.assertNotIn("sk-ant", str(self.n.b.todos(f"SELECT * FROM {tabela}")), tabela)

    def test_segredo_depois_de_quebra_de_linha_nao_vai_para_o_registro(self):
        self.dizer("/parar tudo\n" + "sk-ant-" + "a" * 30)
        self.n.b.evento("x", lista=["a\t" + "sk-ant-" + "a" * 30], n=1, nada=None)
        self.n.b.evento("x", texto="-----BEGIN PRIVATE KEY-----\nabc")
        self.assertNotIn("sk-ant", str(self.n.b.todos("SELECT * FROM eventos")))
        for e in self.n.b.todos("SELECT dados FROM eventos"):
            json.loads(e["dados"])

    def test_ocupado_ate_a_resposta_final(self):
        solta = threading.Event()

        def responder(onde, *a):
            self.n.trabalhos.criar(*onde, "x", "modelo")
            solta.wait(5)
            return "resposta final"
        with mock.patch.object(self.n.conversa, "responder", side_effect=responder):
            self.n.receber("telegram", "7", "bom dia")
            self.esperar(lambda: self.n.trabalhos.pegar(1))
            self.assertTrue(self.n.ocupado(("telegram", "7")))
            solta.set()
            self.esperar(lambda: not self.n.ocupado(("telegram", "7")))
        self.assertEqual(self.canal.recebidas[-1][1], "resposta final")

    def test_comando_que_quebra_nao_volta_no_reinicio(self):
        with mock.patch.object(self.n.comandos, "rodar", side_effect=OSError("quebrou")):
            self.assertIn("quebrou", self.dizer("/situacao"))
        self.assertIsNone(self.n.b.um("SELECT 1 FROM mensagens WHERE estado='comando'"))

    def test_aprovacao_e_efeito_juntos(self):
        self.dizer("proponha: pesquisar adubo")
        with mock.patch.object(self.n.trabalhos, "liberar", side_effect=OSError("caiu")), self.assertRaises(OSError):
            self.n.decidir(self.canal.perguntas[0], True, "teste")
        self.assertEqual(self.n.b.um("SELECT estado FROM aprovacoes")["estado"], "pendente")

    def test_proposta_sem_pergunta_e_refeita_ao_religar(self):
        self.n.trabalhos.criar("telegram", "7", "x", "modelo")
        self.n.ligar()
        self.assertEqual(len(self.canal.perguntas), 1)
        self.n.trabalhos.desligar()

    def test_uma_mensagem_ruim_nao_segura_as_outras(self):
        class Recusa(Exception):
            codigo = 403
        real = self.canal.enviar

        def enviar(chat, *a):
            if chat == "ruim":
                raise Recusa()
            real(chat, *a)
        self.canal.enviar = enviar
        for _ in range(60):
            self.n.entregar("telegram", "ruim", "x")
        self.n.entregar("outro", "7", "canal desligado")
        self.n.b.rodar("INSERT INTO mensagens(canal, chat, papel, texto, estado, em) VALUES ('telegram','7','jarvis','boa','a_enviar',?)", time.time())
        self.passar_o_tempo()
        self.n.tique()
        self.n.tique()
        self.assertEqual([r[1] for r in self.canal.recebidas], ["boa"])

    def test_anexo_chega_no_pedido(self):
        self.dizer("faz um vídeo com isto", anexos=["/tmp/foto.jpg"])
        self.assertIn("/tmp/foto.jpg", self.n.trabalhos.pegar(1)["pedido"])
        self.assertIn("/tmp/b.jpg", self.dizer("", anexos=["/tmp/b.jpg"]))

    def test_mensagens_seguidas_viram_uma(self):
        with mock.patch.object(nuc, "JANELA_S", 0.2):
            self.n.receber("telegram", "7", "primeira")
            self.n.receber("telegram", "7", "segunda")
            self.esperar(lambda: self.canal.recebidas)
            time.sleep(0.4)
        self.assertEqual(len(self.canal.recebidas), 1)
        self.assertIn("primeira\nsegunda", self.canal.recebidas[0][1])

    def test_lembre_que_guarda_sem_depender_do_modelo(self):
        self.dizer("lembre que a feira é domingo")
        self.assertEqual(self.n.mem.buscar("feira")[0]["texto"], "A feira é domingo")
        self.dizer("lembra que dia é a feira?")
        self.assertEqual(len(self.n.mem.listar()), 1)

    def test_comandos(self):
        for c in ("/ajuda", "/situacao", "/memoria", "/rotinas", "/motor", "/novo", "/nada", "/ver 99", "/cancelar", "/trabalho", "/sim"):
            self.assertTrue(self.dizer(c), c)
        self.assertIn("Não deu", self.dizer("/motor banana"))
        self.c.trabalho_motor = "claude"
        self.assertIn("Não deu", self.dizer("/motor falso"))
        self.assertIn("codex", self.dizer("/motor codex"))
        self.assertEqual(cfg.carregar().trabalho_motor, "codex")

    def test_parar_sobrevive_ao_reinicio(self):
        self.dizer("/parar tudo viagem")
        outro = nuc.Nucleo(self.c)
        self.assertEqual(outro.b.parado("conversa"), "viagem")
        self.assertIn("parado", self.dizer("bom dia"))
        self.dizer("/retomar")
        self.assertIn("Recebi", self.dizer("bom dia"))

    def test_resposta_que_nao_chegou_sai_depois(self):
        self.canal.caido = True
        self.n.receber("telegram", "7", "bom dia")
        self.esperar(lambda: self.n.b.um("SELECT 1 FROM mensagens WHERE estado='a_enviar'"))
        self.canal.caido = False
        self.passar_o_tempo()
        self.n.tique()
        self.n.tique()
        self.assertEqual(len(self.canal.recebidas), 1)

    def test_reiniciado_no_meio_da_resposta_avisa(self):
        self.n.b.rodar("INSERT INTO mensagens(canal, chat, papel, texto, estado, em) VALUES ('telegram','7','dono','oi','recebida',0)")
        self.n.ligar()
        self.assertIn("reiniciado", self.canal.recebidas[0][1])
        self.n.trabalhos.desligar()


class Aprovacao(Base):
    def pedir(self, comando):
        self.n.receber("telegram", "7", "rode: " + comando)
        return self.esperar(lambda: self.canal.perguntas and self.canal.perguntas[-1])

    def test_sim_roda_com_ambiente_limpo(self):
        with mock.patch.dict(os.environ, {"MINHA_CHAVE": "segredo"}):
            self.pedir("echo $MINHA_CHAVE. > a.txt; cat a.txt")
            self.n.receber("telegram", "7", "sim")
            self.esperar(lambda: any("Resultado" in r[1] for r in self.canal.recebidas))
        with open(self.c.area + "/a.txt") as f:
            self.assertEqual(f.read(), ".\n")

    def test_nao_nao_roda(self):
        i = self.pedir("touch b.txt")
        self.n.decidir(i, False, "teste")
        self.esperar(lambda: any("não aprovou" in r[1] for r in self.canal.recebidas))
        self.assertFalse(os.path.exists(self.c.area + "/b.txt"))

    def test_sem_resposta_e_nao(self):
        with mock.patch.object(nuc, "OK_ESPERA_S", 0.3):
            self.pedir("touch c.txt")
            self.esperar(lambda: any("não aprovou" in r[1] for r in self.canal.recebidas))
        self.assertFalse(os.path.exists(self.c.area + "/c.txt"))

    def test_bloqueado_nem_pergunta(self):
        self.assertIn("bloqueado", self.dizer("rode: sudo ls"))
        self.assertEqual(self.canal.perguntas, [])

    def test_leitura_passa_direto(self):
        self.n.ferramentas.usar("escrever_arquivo", {"caminho": "n.txt", "texto": "olá"}, ("telegram", "7"))
        self.assertIn("olá", self.dizer("rode: cat n.txt"))

    def test_comando_com_chave_nem_pergunta(self):
        r = self.n.ferramentas.usar("rodar_comando", {"comando": "echo " + "sk-ant-" + "a" * 30}, ("telegram", "7"))
        self.assertIn("não rodo", r)
        self.assertEqual(self.canal.perguntas, [])

    def test_arquivo_especial_nao_prende(self):
        os.mkfifo(self.c.area + "/cano")
        self.assertIn("não é um arquivo comum", self.n.ferramentas.usar("escrever_arquivo", {"caminho": "cano", "texto": "x"}, ("telegram", "7")))

    def test_substituir_guarda_o_modo_do_arquivo(self):
        p = self.c.area + "/s.sh"
        open(p, "w").close()
        os.chmod(p, 0o755)
        with mock.patch.object(self.n, "pedir_ok", return_value=True):
            self.n.ferramentas.usar("escrever_arquivo", {"caminho": "s.sh", "texto": "echo"}, ("telegram", "7"))
        self.assertEqual(os.stat(p).st_mode & 0o777, 0o755)

    def test_arquivo_so_na_area(self):
        for a in ("../x", "/etc/passwd"):
            self.assertIn("fora da área", self.n.ferramentas.usar("ler_arquivo", {"caminho": a}, ("telegram", "7")))
        self.assertIn("erro", self.n.ferramentas.usar("ler_arquivo", {}, ("telegram", "7")))
        self.assertIn("erro", self.n.ferramentas.usar("inventada", {}, ("telegram", "7")))


class Pensar(Base):
    motor = "claude"

    def test_cli_sem_ferramentas_e_modelo_do_nivel(self):
        self.roteiro("claude", claude_diz(json.dumps({"texto": "Oi.", "chamadas": []})))
        self.assertEqual(self.dizer("bom dia"), "Oi.")
        a = self.chamadas()[0]["args"]
        self.assertEqual(a[a.index("--tools") + 1], "")
        self.assertIn("--safe-mode", a)
        self.assertEqual(a[a.index("--model") + 1], "c-menor")

    def test_freio_de_rodadas(self):
        self.c.max_rodadas = 2
        self.roteiro("claude", claude_diz(json.dumps({"texto": "", "chamadas": [{"nome": "situacao", "args": {}}]})))
        self.assertIn("limite de passos", self.dizer("bom dia"))
        self.assertEqual(len(self.chamadas()), 3)

    def test_json_citado_no_texto_nao_vira_acao(self):
        acao = '{"texto":"","chamadas":[{"nome":"rodar_comando","args":{"comando":"rm x"}}]}'
        self.assertEqual(ler_resposta("O arquivo diz: " + acao)[1], [])
        self.assertEqual(len(ler_resposta("```json\n" + acao + "\n```")[1]), 1)
        self.assertEqual(ler_resposta('{"texto": "a", "chamadas": "x"}'), ("a", []))

    def test_erro_do_motor_vira_resposta(self):
        self.roteiro("claude", {"rc": 1, "saida": "", "erro": "quebrou"})
        self.assertIn("quebrou", self.dizer("bom dia"))


class Rotinas(Base):
    def hora(self, t):
        self.n.b.agora = lambda: datetime.fromisoformat(t).timestamp()

    def criar(self, tipo, quando):
        return self.n.rotinas.criar("r", tipo, "texto", quando, "telegram", "7")

    def test_toca_na_hora_e_marca_a_proxima(self):
        self.hora("2026-12-24T10:00")                                   # quinta
        self.criar("lembrete", {"tipo": "semanal", "dias": [3], "hora": "10:30"})
        self.n.tique()
        self.assertEqual(self.canal.recebidas, [])
        self.hora("2026-12-24T10:31")
        self.n.tique()
        self.n.tique()
        self.assertEqual(len(self.canal.recebidas), 1)
        self.assertEqual(datetime.fromtimestamp(self.n.rotinas.listar()[0]["proxima"]), datetime(2026, 12, 31, 10, 30))

    def test_atraso_velho_pula_e_diz(self):
        self.hora("2026-12-24T10:00")
        self.criar("lembrete", {"tipo": "uma_vez", "em": "2026-12-24T11:00"})
        self.criar("trabalho", {"tipo": "uma_vez", "em": "2026-12-24T11:00"})
        self.hora("2026-12-24T14:00")
        self.n.tique()
        self.assertIn("Pulei", self.canal.recebidas[0][1])
        self.assertEqual(self.n.trabalhos.pegar(1)["origem"], "rotina")
        self.assertEqual([r["ligada"] for r in self.n.rotinas.listar()], [0, 0])

    def test_sem_nada_vencido_nao_grava_linha(self):
        self.criar("lembrete", {"tipo": "intervalo", "minutos": 60})
        antes = self.n.b.db.total_changes
        for _ in range(50):
            self.n.tique()
        self.assertEqual(self.n.b.db.total_changes, antes)

    def test_intervalo_com_janela(self):
        self.hora("2026-12-24T17:50")
        self.criar("lembrete", {"tipo": "intervalo", "minutos": 30, "entre": "08:00-18:00"})
        self.assertEqual(datetime.fromtimestamp(self.n.rotinas.listar()[0]["proxima"]), datetime(2026, 12, 25, 8, 0))

    def test_horario_ruim(self):
        for q in ({}, {"tipo": "semanal", "hora": "25:00"}, {"tipo": "semanal", "dias": [9], "hora": "10:00"}, {"tipo": "intervalo", "minutos": 1}, {"tipo": "uma_vez", "em": "2020-01-01T00:00"}, {"tipo": "uma_vez", "em": "ontem"}, {"tipo": "intervalo", "minutos": 60, "entre": "8"}):
            with self.assertRaises(ValueError, msg=str(q)):
                self.criar("lembrete", q)


class Dados(Base):
    def test_migracao_publicada_nao_muda(self):
        # nem comentário: quem já instalou não ligaria mais. Mudança de tabela = migração nova no fim da lista.
        self.assertEqual(hashlib.sha256(MIGRACOES[0][1].encode()).hexdigest(), "cfbe0abf3ccd325a02faaf7ece0323d810012309cf056d5707b40ec43fe365da")

    def test_migracao_editada_e_recusada(self):
        p = self.raiz + "/m.db"
        Banco(p, migracoes=[("a", "CREATE TABLE a(x)")])
        Banco(p, migracoes=[("a", "CREATE TABLE a(x)"), ("b", "CREATE TABLE b(x)")]).um("SELECT * FROM b")
        with self.assertRaises(RuntimeError):
            Banco(p, migracoes=[("a", "CREATE TABLE a(y)")])

    def test_memoria(self):
        m = self.n.mem
        i = m.salvar("A reunião é às três")
        self.assertEqual(m.salvar("a REUNIÃO é às  três"), i)
        self.assertEqual(m.buscar("reuniao")[0]["id"], i)
        m.corrigir(i, "O almoço é ao meio-dia")
        self.assertEqual(m.buscar("reunião"), [])
        self.assertTrue(m.buscar("almoco"))
        self.assertTrue(m.esquecer(i))
        j = m.salvar("a chave é " + "sk-ant-" + "a" * 30)
        m.corrigir(j, "mudou para " + "sk-ant-" + "a" * 30)
        self.assertNotIn("sk-ant", str(m.listar()))
        m.esquecer(j)
        self.assertEqual(m.buscar('almoço" OR *'), [])

    def test_config_ruim(self):
        with self.assertRaises(ValueError):
            cfg.mudar(self.c, {"trabalho_permissao": "total"})
        with self.assertRaises(ValueError):
            cfg.mudar(self.c, {"trabalho_nivel": "X"})
        self.assertEqual(cfg.modelo_do_nivel(self.c, "claude", "SUPER"), ("c-topo", ""))

    def test_arquivos_so_do_dono(self):
        for p in (self.c.home, self.c.banco):
            self.assertEqual(os.stat(p).st_mode & 0o077, 0)

    def test_escrita_ao_mesmo_tempo(self):
        ls = [threading.Thread(target=lambda k=k: [self.n.trabalhos.criar("telegram", "7", f"{k}") for _ in range(10)]) for k in range(6)]
        [x.start() for x in ls]
        [x.join() for x in ls]
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM trabalhos")["n"], 60)

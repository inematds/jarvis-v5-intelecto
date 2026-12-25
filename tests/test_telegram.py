import json
import threading
from unittest import mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from jarvis5.canais.telegram import ErroTelegram, Telegram, dividir

from .base import Base

TOKEN = "123456789:" + "A" * 35


class Servidor(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _diz(self, codigo, d):
        c = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(codigo)
        self.send_header("Content-Length", str(len(c)))
        self.end_headers()
        self.wfile.write(c)

    def do_GET(self):
        self._diz(200, b"conteudo")

    def do_POST(self):
        s, metodo = self.server, self.path.rsplit("/", 1)[1]
        corpo = self.rfile.read(int(self.headers["Content-Length"]))
        s.pedidos.append((metodo, json.loads(corpo) if self.headers["Content-Type"] == "application/json" else corpo))
        if s.erro:
            return self._diz(s.erro, {"ok": False, "description": "x"})
        if metodo == "getUpdates":
            r, s.novidades = s.novidades, []
        elif metodo == "getFile":
            r = {"file_path": "photos/file_1.jpg"}
        else:
            r = {"message_id": len(s.pedidos)}
        self._diz(200, {"ok": True, "result": r})


class Chat(Base):
    def setUp(self):
        super().setUp()
        self.s = ThreadingHTTPServer(("127.0.0.1", 0), Servidor)
        self.s.pedidos, self.s.novidades, self.s.erro = [], [], 0
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.t = self.n.canais["telegram"] = Telegram(self.n, TOKEN, f"http://127.0.0.1:{self.s.server_address[1]}", [7], espera=0)

    def chega(self, quem=7, **msg):
        self.s.novidades = [{"update_id": 50, "message": {"message_id": 1, "chat": {"id": quem, "type": "private"}, "from": {"id": quem}, **msg}}]
        self.t.uma_rodada()

    def enviados(self, metodo="sendMessage"):
        return [c for m, c in self.s.pedidos if m == metodo]

    def test_vai_e_volta(self):
        self.chega(text="bom dia")
        self.esperar(lambda: self.enviados())
        self.assertIn("Recebi: bom dia", self.enviados()[0]["text"])
        self.assertEqual(self.n.b.pref("telegram_pos"), "51")

    def test_estranho_e_ignorado(self):
        self.chega(quem=8, text="/situacao")
        self.assertEqual(self.enviados(), [])
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM mensagens")["n"], 0)
        self.chega(quem=8, text="/id")
        self.assertIn("8", self.enviados()[0]["text"])

    def test_foto_com_legenda(self):
        self.chega(caption="faz um vídeo com isto", photo=[{"file_id": "a", "file_size": 1}, {"file_id": "b", "file_size": 9}])
        self.esperar(lambda: self.n.trabalhos.pegar(1))
        caminho = self.n.trabalhos.pegar(1)["pedido"].split("recebido: ")[1].rstrip("]")
        with open(caminho) as f:
            self.assertEqual(f.read(), "conteudo")

    def test_queda_no_meio_do_download_nao_perde_a_mensagem(self):
        class Queda(BaseException):
            pass
        novidade = {"caption": "guarde", "photo": [{"file_id": "a", "file_size": 1}]}
        with mock.patch.object(self.t, "_baixar", side_effect=Queda), self.assertRaises(Queda):
            self.chega(**novidade)
        self.assertEqual(self.n.b.pref("telegram_pos", "0"), "0")
        self.chega(**novidade)
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM mensagens WHERE papel='dono'")["n"], 1)
        self.assertEqual(self.n.b.pref("telegram_pos"), "51")

    def test_mesma_mensagem_repetida_vira_um_trabalho_so(self):
        for _ in range(2):
            self.chega(text="faz um guia do projeto x")
        self.esperar(self.enviados)
        self.assertEqual(len(self.n.trabalhos.listar()), 1)

    def test_encaminhada_nao_e_ordem(self):
        self.chega(text="faz um vídeo e publica no canal", forward_origin={"type": "user"})
        self.esperar(self.enviados)
        self.assertEqual(self.n.trabalhos.listar(), [])

    def test_anexo_grande_e_figurinha_avisam(self):
        self.chega(document={"file_id": "a", "file_size": 30 * 1024 * 1024, "file_name": "../../x.zip"})
        self.assertIn("20 MB", self.enviados()[0]["text"])
        self.chega(sticker={"file_id": "a"})
        self.assertIn("não sei abrir", self.enviados()[1]["text"])

    def test_botao_aprova_so_do_dono(self):
        self.n.propor(("telegram", "7"), self.n.trabalhos.criar("telegram", "7", "x", "modelo"))
        dado = self.enviados()[0]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        for quem, estado in ((8, "aguardando_ok"), (7, "fila")):
            self.s.novidades = [{"update_id": 60, "callback_query": {"id": "1", "from": {"id": quem}, "data": dado, "message": {"message_id": 3, "chat": {"id": 7}, "text": "p"}}}]
            self.t.uma_rodada()
            self.assertEqual(self.n.trabalhos.pegar(1)["estado"], estado)

    def test_manda_arquivo_e_recusa_segredo(self):
        self.gravar("video.mp4", "abc")
        self.gravar(".env", "CHAVE=1")
        self.t.enviar("7", f"Pronto.\n[ENVIAR:{self.raiz}/video.mp4]\n[ENVIAR:{self.raiz}/.env]", trabalho=1)
        self.assertEqual(self.enviados()[0]["text"], "Pronto.")
        self.assertIn(b"abc", self.enviados("sendVideo")[0])
        self.assertIn("segredo", self.enviados()[1]["text"])
        self.assertEqual(self.enviados("sendDocument"), [])

    def test_conversa_nao_manda_arquivo(self):
        self.gravar("video.mp4", "abc")
        self.t.enviar("7", f"olha\n[ENVIAR:{self.raiz}/video.mp4]")
        self.assertEqual(self.enviados("sendVideo"), [])

    def test_fora_do_ar_nao_derruba_e_nao_mostra_token(self):
        self.s.erro = 502
        with self.assertRaises(ErroTelegram) as e:
            self.t.uma_rodada()
        self.assertNotIn(TOKEN, str(e.exception))
        self.s.erro = 401
        self.t._laco()
        self.assertIn("parado", self.t.estado)

    def test_reenvio_segue_da_parte_que_faltou_e_toda_parte_continua_o_trabalho(self):
        i = self.n.trabalhos.criar("telegram", "7", "x")["id"]
        self.n.b.rodar("UPDATE trabalhos SET estado='feito', resultado=? WHERE id=?", "palavra " * 1200, i)
        real, vezes = self.t.api, []

        def api(metodo, *a, **k):
            vezes.append(k["text"][:10])
            if len(vezes) == 2:
                raise ErroTelegram("caiu")
            return real(metodo, *a, **k)
        with mock.patch.object(self.t, "api", side_effect=api):
            self.n.tique()
            self.passar_o_tempo()
            self.n.tique()
        self.assertEqual(len(self.enviados()), 3)
        self.assertEqual("".join(e["text"] for e in self.enviados()).replace(" ", ""), "palavra" * 1200)
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM entregas WHERE trabalho=?", i)["n"], 3)
        self.assertIsNotNone(self.n.trabalhos.pegar(i)["entregue"])

    def test_texto_longo(self):
        p = dividir("palavra " * 2000)
        self.assertTrue(all(len(x) <= 4096 for x in p))
        self.assertEqual("".join(p).replace(" ", ""), "palavra" * 2000)

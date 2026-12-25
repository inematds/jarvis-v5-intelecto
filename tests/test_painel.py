import http.client
import json
from unittest import mock

from jarvis5.painel.servidor import Painel

from .base import Base


class PainelWeb(Base):
    def setUp(self):
        super().setUp()
        with self.assertRaises(RuntimeError):
            Painel(self.n)                         # sem senha não abre
        from jarvis5.painel.acesso import Acesso
        self.senha = Acesso(self.n.b).gerar_senha()
        self.p = Painel(self.n)
        self.p.ligar()
        self.addCleanup(self.p.server_close)
        self.addCleanup(self.p.shutdown)
        self.porta = self.p.server_address[1]
        self.host = f"127.0.0.1:{self.porta}"
        self.cookie = ""

    def pedir(self, metodo, caminho, corpo=None, **cab):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        h = {"Host": self.host}
        if self.cookie:
            h["Cookie"] = self.cookie
        if metodo == "POST":
            h.update({"Origin": f"http://{self.host}", "X-Jarvis": "1", "Content-Type": "application/json"})
        h.update({k.replace("_", "-"): v for k, v in cab.items()})
        c.request(metodo, caminho, json.dumps(corpo or {}) if metodo == "POST" else None, {k: v for k, v in h.items() if v is not None})
        r = c.getresponse()
        t = r.read()
        c.close()
        return r, json.loads(t) if "json" in (r.getheader("Content-Type") or "") else t.decode()

    def entrar(self):
        r, _ = self.pedir("POST", "/api/entrar", {"senha": self.senha})
        self.assertEqual(r.status, 200)
        bruto = r.getheader("Set-Cookie")
        self.assertIn("HttpOnly", bruto)
        self.assertIn("SameSite=Strict", bruto)
        self.cookie = bruto.split(";")[0]

    def agir(self, caminho, corpo=None, espera=200):
        r, d = self.pedir("POST", "/api/" + caminho, corpo)
        self.assertEqual(r.status, espera, d)
        return d

    def test_sem_senha_nada_abre(self):
        for c in ("/api/estado", "/api/memorias", "/api/registro"):
            self.assertEqual(self.pedir("GET", c)[0].status, 401)
        self.assertEqual(self.pedir("GET", "/")[0].status, 303)
        self.assertEqual(self.pedir("GET", "/app.js")[0].status, 303)
        self.assertEqual(self.pedir("POST", "/api/trabalhos", {"pedido": "x"})[0].status, 401)
        self.assertEqual(self.n.trabalhos.listar(), [])

    def test_pedido_de_fora_e_recusado(self):
        self.entrar()
        for cab in ({"Origin": "http://mau.com"}, {"Origin": None}, {"Origin": "null"}, {"Origin": f"https://{self.host}"}, {"X_Jarvis": None}, {"Content_Type": "text/plain"}):
            self.assertEqual(self.pedir("POST", "/api/trabalhos", {"pedido": "x"}, **cab)[0].status, 403, cab)
        self.assertEqual(self.pedir("GET", "/api/estado", Host="mau.com")[0].status, 421)
        self.assertEqual(self.n.trabalhos.listar(), [])

    def test_limite_de_tentativas(self):
        for _ in range(6):
            self.assertEqual(self.pedir("POST", "/api/entrar", {"senha": "errada"})[0].status, 401)
        self.assertEqual(self.pedir("POST", "/api/entrar", {"senha": self.senha})[0].status, 429)

    def test_trocar_a_senha_desconecta(self):
        self.entrar()
        self.assertEqual(self.pedir("GET", "/api/estado")[0].status, 200)
        self.p.acesso.gerar_senha()
        self.assertEqual(self.pedir("GET", "/api/estado")[0].status, 401)

    def test_senha_trocada_durante_o_login(self):
        from jarvis5.painel import acesso
        a, real = self.p.acesso, acesso._derivar
        vez = []

        def troca_no_meio(senha, sal):
            r = real(senha, sal)
            if not vez:
                vez.append(1)
                a.gerar_senha()
            return r
        with mock.patch.object(acesso, "_derivar", side_effect=troca_no_meio):
            self.assertIsNone(a.entrar(self.senha))
        self.assertEqual(self.n.b.um("SELECT COUNT(*) n FROM sessoes_painel")["n"], 0)

    def test_sair(self):
        self.entrar()
        self.agir("sair")
        self.assertEqual(self.pedir("GET", "/api/estado")[0].status, 401)

    def test_gerir_um_trabalho(self):
        self.entrar()
        i = self.agir("trabalhos", {"pedido": "faça x"})["id"]
        self.agir(f"trabalhos/{i}/frente")
        self.n.trabalhos.passo()
        _, d = self.pedir("GET", f"/api/trabalhos/{i}")
        self.assertEqual(d["estado"], "feito")
        j = self.agir(f"trabalhos/{i}/refazer")["id"]
        self.agir(f"trabalhos/{j}/cancelar")
        self.agir(f"trabalhos/{j}/cancelar", espera=400)
        k = self.agir(f"trabalhos/{i}/continuar", {"pedido": "mude y"})["id"]
        self.assertEqual(self.n.trabalhos.pegar(k)["continua"], i)
        self.assertEqual([t["id"] for t in self.pedir("GET", "/api/trabalhos?estado=abertos")[1]], [k])
        self.agir("trabalhos/999/cancelar", espera=404)
        self.agir("trabalhos/abc/cancelar", espera=400)

    def test_gerir_o_resto(self):
        self.entrar()
        m = self.agir("memorias", {"texto": "gosto de café"})["id"]
        self.agir(f"memorias/{m}/corrigir", {"texto": "gosto de chá"})
        self.assertEqual(self.pedir("GET", "/api/memorias?busca=ch%C3%A1")[1]["itens"][0]["id"], m)
        self.agir(f"memorias/{m}/esquecer")
        r = self.agir("rotinas", {"nome": "n", "tipo": "lembrete", "texto": "t", "quando": {"tipo": "semanal", "dias": [1], "hora": "09:00"}})["id"]
        self.agir(f"rotinas/{r}/ligar", {"ligada": False})
        self.agir(f"rotinas/{r}/rodar")
        self.assertIn("⏰ t", self.pedir("GET", "/api/conversa")[1]["mensagens"][-1]["texto"])
        self.agir(f"rotinas/{r}/apagar")
        self.agir("rotinas", {"nome": "n", "tipo": "lembrete", "texto": "t", "quando": {"tipo": "x"}}, espera=400)
        self.agir("parar", {"alvo": "tudo"})
        self.assertEqual(self.pedir("GET", "/api/estado")[1]["parados"][0]["alvo"], "tudo")
        self.agir("retomar")
        self.agir("identidade/dono", {"texto": "Sou da roça."})
        self.assertIn("roça", self.n.conversa.identidade())
        self.agir("identidade/../../x", {"texto": "x"}, espera=404)
        self.agir("ajustes", {"trabalho_motor": "codex", "trabalho_reserva": "claude"})
        self.assertEqual(self.c.trabalho_motor, "codex")
        self.agir("ajustes", {"trabalho_permissao": "total"}, espera=400)
        self.assertTrue(any(e["tipo"] == "ajuste" for e in self.pedir("GET", "/api/registro")[1]))

    def test_conversar_e_aprovar(self):
        self.entrar()
        self.agir("conversa", {"texto": "rode: touch x.txt"})
        a = self.esperar(lambda: self.pedir("GET", "/api/estado")[1]["aprovacoes"])
        self.agir(f"aprovacoes/{a[0]['id']}", {"sim": "talvez"}, espera=400)
        self.agir(f"aprovacoes/{a[0]['id']}", {"sim": True})
        self.esperar(lambda: any("Resultado" in m["texto"] for m in self.pedir("GET", "/api/conversa")[1]["mensagens"]))

    def test_pagina_sem_script_solto(self):
        self.entrar()
        r, html = self.pedir("GET", "/")
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertNotIn("<script>", html)
        js = self.pedir("GET", "/app.js")[1]
        for proibido in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
            self.assertNotIn(proibido, js)

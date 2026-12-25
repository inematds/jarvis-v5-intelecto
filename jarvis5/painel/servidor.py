"""Servidor do painel: biblioteca padrão, senha sempre, escrita só vinda da própria página."""
import json
import os
import re
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .acesso import VALIDADE_S, Acesso
from .api import Api, NaoAchei

WEB = os.path.join(os.path.dirname(__file__), "web")
TIPOS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
ABERTOS = {"/entrar": "entrar.html", "/entrar.js": "entrar.js", "/app.css": "app.css", "/icone.svg": "icone.svg"}
FECHADOS = {"/": "index.html", "/app.js": "app.js"}
COOKIE = "jarvis5"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
       "img-src 'self'; connect-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'")
CORPO_MAX = 256 * 1024


class Pagina(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "jarvis5", ""
    timeout = 30

    def log_message(self, *a):      # o registro que importa está no banco
        pass

    def _responder(self, codigo: int, corpo: bytes, tipo: str, extra=()) -> None:
        self.send_response(codigo)
        for k, v in (("Content-Type", f"{tipo}; charset=utf-8"), ("Content-Length", str(len(corpo))), ("Content-Security-Policy", CSP),
                     ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "same-origin"), ("Cache-Control", "no-store"), *extra):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def _json(self, codigo: int, d, extra=()) -> None:
        self._responder(codigo, json.dumps(d, ensure_ascii=False).encode(), "application/json", extra)

    def _erro(self, codigo: int, texto: str) -> None:
        self.close_connection = True      # o corpo pode não ter sido lido
        self._json(codigo, {"erro": texto}, [("Connection", "close")])

    def _host_ok(self) -> bool:
        """Só nomes conhecidos: barra página de fora que aponte o próprio endereço para esta máquina."""
        nome = re.sub(r":\d+$", "", self.headers.get("Host", "")).lower()
        return nome in self.server.nomes

    def _segredo(self) -> str:
        try:
            c = SimpleCookie(self.headers.get("Cookie", "")).get(COOKIE)
        except Exception:
            return ""
        return c.value if c else ""

    def do_GET(self):
        try:
            self._get()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except NaoAchei as e:
            self._erro(404, str(e))
        except ValueError as e:
            self._erro(400, str(e))
        except Exception as e:
            self.server.api.b.evento("erro", onde="painel", erro=str(e)[:300])
            self._erro(500, "erro interno; veja o Registro")

    def _get(self):
        if not self._host_ok():
            return self._erro(421, "endereço não reconhecido: acrescente em painel_hosts no config.json")
        u = urlsplit(self.path)
        if u.path in ABERTOS:
            return self._arquivo(ABERTOS[u.path])
        dentro = self.server.acesso.vale(self._segredo())
        if u.path in FECHADOS:
            return self._arquivo(FECHADOS[u.path]) if dentro else self._responder(303, b"", "text/plain", [("Location", "/entrar")])
        if not u.path.startswith("/api/"):
            return self._erro(404, "não existe")
        if not dentro:
            return self._erro(401, "entre com a senha")
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        a = self.server.api
        partes = u.path[5:].split("/")
        match partes:
            case ["estado"]: r = a.estado()
            case ["trabalhos"]: r = a.trabalhos(q.get("estado", ""))
            case ["trabalhos", n]: r = a.trabalho(int(n))
            case ["conversa"]: r = a.conversa(int(q.get("depois", 0)))
            case ["memorias"]: r = a.memorias(q.get("busca", ""))
            case ["rotinas"]: r = a.n.rotinas.listar()
            case ["ajustes"]: r = a.ajustes()
            case ["registro"]: r = a.registro(q.get("tipo", ""))
            case _: raise NaoAchei("não existe")
        self._json(200, r)

    def do_POST(self):
        try:
            self._post()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except NaoAchei as e:
            self._erro(404, str(e))
        except ValueError as e:
            self._erro(400, str(e))
        except Exception as e:
            self.server.api.b.evento("erro", onde="painel", erro=str(e)[:300])
            self._erro(500, "erro interno; veja o Registro")

    def _post(self):
        if not self._host_ok():
            return self._erro(421, "endereço não reconhecido")
        origem = self.headers.get("Origin")
        esquema = "https" if self.headers.get("X-Forwarded-Proto") == "https" else "http"
        if not origem or origem.lower() != f"{esquema}://{self.headers.get('Host', '').lower()}":
            return self._erro(403, "pedido de outra página")
        if self.headers.get("X-Jarvis") != "1" or not self.headers.get("Content-Type", "").startswith("application/json"):
            return self._erro(403, "pedido fora do formato do painel")
        dentro = self.server.acesso.vale(self._segredo())
        caminho = urlsplit(self.path).path
        if not dentro and caminho != "/api/entrar":
            return self._erro(401, "entre com a senha")
        tam = self.headers.get("Content-Length", "")
        if not tam.isdigit() or int(tam) > CORPO_MAX:
            return self._erro(413, "texto grande demais")
        bruto = self.rfile.read(int(tam))
        try:
            d = json.loads(bruto or b"{}")
        except ValueError:
            raise ValueError("não entendi o pedido") from None
        if not isinstance(d, dict):
            raise ValueError("não entendi o pedido")
        if caminho == "/api/entrar":
            try:
                s = self.server.acesso.entrar(str(d.get("senha") or ""), self.headers.get("User-Agent", ""))
            except PermissionError as e:
                return self._erro(429, str(e))
            if not s:
                return self._erro(401, "Senha errada.")
            return self._json(200, {}, [("Set-Cookie", self._cookie(s, VALIDADE_S))])
        if caminho == "/api/sair":
            self.server.acesso.sair(self._segredo())
            return self._json(200, {}, [("Set-Cookie", self._cookie("", 0))])
        if not caminho.startswith("/api/"):
            raise NaoAchei("não existe")
        self._json(200, self.server.api.agir(caminho[5:].split("/"), d))

    def _cookie(self, valor: str, idade: int) -> str:
        https = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return f"{COOKIE}={valor}; Path=/; HttpOnly; SameSite=Strict; Max-Age={idade}{https}"

    def _arquivo(self, nome: str) -> None:
        with open(os.path.join(WEB, nome), "rb") as f:
            self._responder(200, f.read(), TIPOS[os.path.splitext(nome)[1]])


class Painel(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, nucleo):
        c = nucleo.c
        self.acesso = Acesso(nucleo.b)
        if not self.acesso.tem_senha():
            raise RuntimeError("o painel não abre sem senha: rode `python3 -m jarvis5 senha`")
        self.api = Api(nucleo)
        self.nomes = {"127.0.0.1", "localhost", c.painel_endereco.lower(), *(str(h).lower() for h in c.painel_hosts)} - {"0.0.0.0", ""}
        super().__init__((c.painel_endereco, c.painel_porta), Pagina)

    def ligar(self) -> None:
        threading.Thread(target=self.serve_forever, args=(0.1,), daemon=True, name="painel").start()

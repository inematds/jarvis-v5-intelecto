"""O que o painel lê e o que ele manda fazer. Sem HTTP aqui: recebe e devolve dicionários."""
import json
import os

from .. import __version__
from .. import config as cfg
from .. import cota
from ..motores.base import ambiente
from ..trava import redigir

CHAT = "painel"
ARQUIVOS = {"alma": "ALMA.md", "dono": "DONO.md"}


class NaoAchei(ValueError):
    pass


def _texto(d: dict, k: str, maximo: int = 20_000) -> str:
    v = d.get(k)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"preencha o campo {k}")
    if len(v) > maximo:
        raise ValueError(f"o campo {k} passou de {maximo} letras")
    return v.strip()


def _sim(d: dict, k: str) -> bool:
    if not isinstance(d.get(k), bool):
        raise ValueError(f"o campo {k} deve ser verdadeiro ou falso")
    return d[k]


def _curto(t: dict) -> dict:
    d = {k: t[k] for k in ("id", "canal", "origem", "estado", "motor", "modelo", "nivel", "prioridade", "disponivel", "continua", "espera", "criado", "iniciado", "terminado", "entregue")}
    d["pedido"] = redigir(t["pedido"])[:240]
    d["erro"] = (t["erro"] or "")[:240] or None
    return d


class Api:
    def __init__(self, nucleo):
        self.n, self.b, self.c = nucleo, nucleo.b, nucleo.c

    # ---- leitura
    def estado(self) -> dict:
        agora = self.b.agora()
        motores = dict.fromkeys(m for m in (self.c.conversa_motor, self.c.conversa_reserva, self.c.trabalho_motor, self.c.trabalho_reserva) if m and m != "falso")
        tg = self.n.canais.get("telegram")
        uso = self.b.todos("SELECT pista, motor, COUNT(*) chamadas, SUM(entrada) entrada, SUM(saida) saida, SUM(ok=0) falhas, AVG(segundos) media FROM chamadas WHERE em>? GROUP BY pista, motor ORDER BY pista, motor", agora - 7 * 86400)
        return {
            "agora": agora, "versao": __version__, "nome": self.c.nome, "demonstracao": self.c.trabalho_motor == "falso",
            "aprovacoes": self.b.todos("SELECT id, canal, tipo, texto, motivo, trabalho, criada FROM aprovacoes WHERE estado='pendente' ORDER BY id"),
            "abertos": [_curto(t) for t in self.n.trabalhos.abertos()],
            "falhas": [_curto(t) for t in self.b.todos("SELECT * FROM trabalhos WHERE estado='falhou' AND terminado>? ORDER BY terminado DESC LIMIT 5", agora - 86400)],
            "prontos": [_curto(t) for t in self.b.todos("SELECT * FROM trabalhos WHERE estado='feito' AND terminado>? ORDER BY terminado DESC LIMIT 5", agora - 86400)],
            "proximas": [r for r in self.n.rotinas.listar() if r["ligada"]][:5],
            "parados": self.b.todos("SELECT * FROM interruptores"),
            "cotas": [cota.situacao(m, ambiente(m, self.c), agora) for m in motores],
            "telegram": tg.estado if tg else "não configurado",
            "uso": uso,
        }

    def trabalhos(self, filtro: str = "") -> list:
        grupos = {"abertos": ("aguardando_ok", "fila", "rodando"), "feito": ("feito",), "falhou": ("falhou",), "cancelado": ("cancelado",)}
        return [_curto(t) for t in self.n.trabalhos.listar(grupos.get(filtro, ()), 100)]

    def trabalho(self, id_: int) -> dict:
        t = self.n.trabalhos.pegar(id_)
        if not t:
            raise NaoAchei(f"não achei o trabalho #{id_}")
        return {**_curto(t), "pedido": redigir(t["pedido"]), "erro": t["erro"], "resultado": t["resultado"],
                "chamadas": self.b.todos("SELECT em, motor, modelo, entrada, saida, segundos, ok FROM chamadas WHERE trabalho=? ORDER BY id", id_)}

    def conversa(self, depois: int = 0) -> dict:
        linhas = self.b.todos("SELECT id, papel, texto, trabalho, em, estado FROM mensagens WHERE canal='painel' AND chat=? AND id>? ORDER BY id DESC LIMIT 80", CHAT, depois)
        return {"mensagens": linhas[::-1], "pensando": self.n.ocupado(("painel", CHAT))}

    def memorias(self, busca: str = "") -> dict:
        return {"itens": self.n.mem.buscar(busca, 50) if busca.strip() else self.n.mem.listar(), "total": self.b.um("SELECT COUNT(*) n FROM memorias")["n"]}

    def ajustes(self) -> dict:
        d = {k: getattr(self.c, k) for k in cfg.PELO_PAINEL}
        d["niveis"] = {m: {n: dict(zip(("modelo", "esforco"), cfg.modelo_do_nivel(self.c, m, n))) for n in cfg.NIVEIS} for m in ("claude", "codex")}
        d["motores"] = ["claude", "codex"] + (["falso"] if "falso" in (self.c.conversa_motor, self.c.trabalho_motor) else [])
        d.update(permissao=self.c.trabalho_permissao, pasta=self.c.pasta_trabalho, memoria=self.c.trabalho_memoria, arquivo=self.c.arquivo)
        for k, nome in ARQUIVOS.items():
            try:
                with open(os.path.join(self.c.identidade, nome), encoding="utf-8") as f:
                    d[k] = f.read(20_000)
            except OSError:
                d[k] = ""
        return d

    def registro(self, tipo: str = "") -> list:
        onde, args = ("WHERE tipo=?", [tipo]) if tipo else ("", [])
        def ler(t):
            try:
                return json.loads(t)
            except ValueError:            # um evento ilegível não derruba a tela
                return {"aviso": "evento ilegível"}
        return [{**e, "dados": ler(e["dados"])} for e in self.b.todos(f"SELECT * FROM eventos {onde} ORDER BY id DESC LIMIT 200", *args)]

    # ---- gestão
    def agir(self, partes: list, d: dict) -> dict:
        """POST /api/<partes>. Toda ação fica no registro."""
        r = self._agir(partes, d)
        self.b.evento("painel", acao="/".join(partes))
        return r

    def _agir(self, partes: list, d: dict) -> dict:
        t = self.n.trabalhos
        match partes:
            case ["conversa"]:
                return {"id": self.n.receber("painel", CHAT, _texto(d, "texto"))}
            case ["trabalhos"]:
                return {"id": t.criar("painel", CHAT, _texto(d, "pedido"))["id"]}
            case ["trabalhos", n, "continuar"]:
                a = self._existe(int(n))
                return {"id": t.criar(a["canal"], a["chat"], _texto(d, "pedido"), continua=a["id"])["id"]}
            case ["trabalhos", n, "refazer"]:
                return {"id": t.refazer(int(n))["id"]}
            case ["trabalhos", n, "cancelar"]:
                if not t.cancelar(self._existe(int(n))["id"]):
                    raise ValueError("esse trabalho já terminou")
            case ["trabalhos", n, "frente"]:
                if not t.priorizar(self._existe(int(n))["id"]):
                    raise ValueError("só dá para passar na frente o que está na fila")
            case ["aprovacoes", n]:
                return {"texto": self.n.decidir(int(n), _sim(d, "sim"), "painel")}
            case ["memorias"]:
                return {"id": self.n.mem.salvar(_texto(d, "texto", 4000), "painel")}
            case ["memorias", n, "corrigir"]:
                if not self.n.mem.corrigir(int(n), _texto(d, "texto", 4000)):
                    raise NaoAchei("não achei essa memória")
            case ["memorias", n, "esquecer"]:
                if not self.n.mem.esquecer(int(n)):
                    raise NaoAchei("não achei essa memória")
            case ["rotinas"]:
                canal, chat = self._destino(d.get("destino", "painel"))
                if not isinstance(d.get("quando"), dict):
                    raise ValueError("falta o horário")
                return {"id": self.n.rotinas.criar(_texto(d, "nome", 120), _texto(d, "tipo", 20), _texto(d, "texto"), d["quando"], canal, chat)}
            case ["rotinas", n, "ligar"]:
                if not self.n.rotinas.ligar(int(n), _sim(d, "ligada")):
                    raise NaoAchei("não achei essa rotina")
            case ["rotinas", n, "rodar"]:
                r = self.b.um("SELECT * FROM rotinas WHERE id=?", int(n))
                if not r:
                    raise NaoAchei("não achei essa rotina")
                self.n.rodar_rotina(r)
            case ["rotinas", n, "apagar"]:
                if not self.n.rotinas.apagar(int(n)):
                    raise NaoAchei("não achei essa rotina")
            case ["parar"]:
                return {"cancelados": self.n.parar(_texto(d, "alvo", 20), str(d.get("motivo") or "pelo painel"))}
            case ["retomar"]:
                self.n.retomar(str(d.get("alvo") or ""))
            case ["ajustes"]:
                novos = {k: v for k, v in d.items() if isinstance(v, str)}
                if "falso" in novos.values() and self.c.trabalho_motor != "falso":
                    raise ValueError("o motor de demonstração só liga pelo comando demo")
                mudou = cfg.mudar(self.c, novos)
                if mudou:
                    self.b.evento("ajuste", por="painel", **{k: novos[k] for k in mudou})
            case ["identidade", qual] if qual in ARQUIVOS:
                cfg.gravar_atomico(os.path.join(self.c.identidade, ARQUIVOS[qual]), _texto(d, "texto") + "\n")
            case _:
                raise NaoAchei("não existe")
        return {}

    def _existe(self, id_: int) -> dict:
        a = self.n.trabalhos.pegar(id_)
        if not a:
            raise NaoAchei(f"não achei o trabalho #{id_}")
        return a

    def _destino(self, qual: str) -> tuple:
        if qual == "telegram":
            if not self.c.telegram_donos or "telegram" not in self.n.canais:
                raise ValueError("o Telegram não está configurado")
            return "telegram", str(self.c.telegram_donos[0])
        return "painel", CHAT

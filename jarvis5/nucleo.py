"""O núcleo: recebe de qualquer canal, escolhe a pista, entrega a resposta."""
import itertools
import json
import re
import threading
import time
from datetime import datetime

from . import config as cfg
from .banco import Banco
from .comandos import Comandos
from .conversa import Conversa
from .ferramentas import Ferramentas
from .memoria import Memorias, fato_direto
from .rotinas import Rotinas
from .trabalhos import Trabalhos
from .trava import redigir

JANELA_S = 1.2                # junta mensagens mandadas em seguida
OK_ESPERA_S = 180
OK_SOLTO_S = 600

# pedido de produção SEU: verbo de ordem no começo + objeto de produção em qualquer lugar
VERBO = r"(?:fa[zç]a?|cri[ae]r?|mont[ae]r?|ger[ae]r?|public(?:a|ar)|publique|refa[zç]a?|corrij[ae]|corrig[ei]r?|atualiz[ae]r?|traduz[ai]?r?|edit[ae]r?|baix[ae]r?|transcrev[ae]r?|programe|implement[ae]r?|escrev[ae]r?|pesquis[ae]r?|analis[ae]r?|coloc?[aq]u?e?|post[ae]r?|sub[ae]|suba)"
OBJETO = r"(?:v[ií]deos?|reels?|shorts?|guias?|cursos?|sites?|p[áa]ginas?|portal|projetos?|reposit[óo]rios?|repo|c[óo]digo|scripts?|bots?|app|thumbs?|capas?|banners?|carross[eé]is|carrossel|posts?|avatar|legendas?|dublag\w+|github|commit|bug|testes?|relat[óo]rio|slides|apresenta\w+|planilha|https?://\S+)"
PRODUCAO = re.compile(rf"^(?:(?:oi|ei|jarvis|por favor|pfv|agora|ent[ãa]o)[\s,]+)*(?:(?:quero|preciso|pode|poderia|consegue|vamos)\s+(?:que\s+(?:voc[êe]\s+)?)?)?{VERBO}\b.*\b{OBJETO}", re.I | re.S)
SITUACAO = re.compile(r"^(?:e\s+a[ií]|como (?:est[áa]|vai|anda)|(?:qual|quais)\s+(?:é\s+)?(?:a\s+)?(?:situa[çc][ãa]o|status)|status|situa[çc][ãa]o|j[áa] (?:terminou|acabou|ficou pronto)|terminou|ficou pronto|o que (?:est[áa]|t[áa]) (?:rodando|fazendo))\b[^\n]{0,60}\??$", re.I)
SIM = {"sim", "s", "ok", "pode", "aprovo", "aprovado", "/sim"}
NAO = {"não", "nao", "n", "negativo", "/nao", "/não"}


def quando_foi(em) -> str:
    return datetime.fromtimestamp(em).strftime("%d/%m %H:%M") if em else ""


class Nucleo:
    def __init__(self, c: cfg.Config, banco: Banco | None = None):
        cfg.preparar(c)
        self.c = c
        self.b = banco or Banco(c.banco)
        self.fim = threading.Event()
        self.canais = {}                  # nome → objeto com enviar(chat, texto, trabalho) -> id da mensagem | None
        self.mem = Memorias(self.b)
        self.rotinas = Rotinas(self.b)
        self.trabalhos = Trabalhos(c, self.b, self.entregar, self.mem)
        self.ferramentas = Ferramentas(self)
        self.conversa = Conversa(self)
        self.comandos = Comandos(self)
        self._vez = {}                    # (canal, chat) → trava da conversa
        self._trava = threading.Lock()
        self._entrega = threading.Lock()
        self._voando = set()              # mensagens sendo enviadas agora
        self._atual = threading.local()
        self._abertos = {}                # (canal, chat) → atendimentos em curso
        self.trabalhos.atendendo = lambda: getattr(self._atual, "ids", ())

    # ---- entrada
    def receber(self, canal: str, chat: str, texto: str, anexos=(), resposta_a: str | None = None, externo: str | None = None) -> int:
        """Grava e devolve logo. Comando responde na hora; o resto vai para a linha da conversa."""
        chat, texto = str(chat), (texto or "").strip()
        if not texto and not anexos:
            return 0
        onde = (canal, chat)
        anterior = None
        if resposta_a:
            e = self.b.um("SELECT trabalho FROM entregas WHERE canal=? AND chat=? AND msg=?", canal, chat, str(resposta_a))
            anterior = e["trabalho"] if e else None
        limpo = redigir(texto)
        comando = texto.startswith("/")
        r = self.b.rodar("INSERT OR IGNORE INTO mensagens(canal, chat, papel, texto, anexos, trabalho, estado, externo, em) VALUES (?,?,'dono',?,?,?,?,?,?)",
                         canal, chat, limpo, json.dumps(list(anexos)), anterior, "comando" if comando else "recebida", externo, self.b.agora())
        if not r.rowcount:
            return 0
        id_ = r.lastrowid
        if comando:
            self._atual.ids = (id_,)
            try:
                r = self.comandos.rodar(onde, texto)
            except ValueError as e:
                r = f"Não deu: {e}"
            except Exception as e:
                self.b.evento("erro", onde="comando", erro=str(e)[:400])
                r = f"Deu erro aqui dentro: {redigir(str(e))[:300]}"
            finally:
                self._atual.ids = ()
            self.b.rodar("UPDATE mensagens SET estado='ok' WHERE id=?", id_)
            if r:
                self.entregar(canal, chat, r)
            return id_
        with self._trava:
            self._abertos[onde] = self._abertos.get(onde, 0) + 1
        threading.Thread(target=self._linha, args=(onde,), daemon=True, name="conversa").start()
        return id_

    def _linha(self, onde: tuple) -> None:
        try:
            self._atender(onde)
        finally:
            with self._trava:
                self._abertos[onde] -= 1

    def ocupado(self, onde: tuple) -> bool:
        """Ainda há resposta sendo preparada nesta conversa?"""
        with self._trava:
            return self._abertos.get(onde, 0) > 0

    def _atender(self, onde: tuple) -> None:
        # "sim" e "não" respondem à pergunta aberta, mesmo com a conversa ocupada esperando por eles
        if self._ok_por_texto(onde):
            return
        with self._trava:
            vez = self._vez.setdefault(onde, threading.Lock())
        time.sleep(JANELA_S)
        with vez:
            linhas = self.b.todos("SELECT * FROM mensagens WHERE canal=? AND chat=? AND estado='recebida' ORDER BY id", *onde)
            if not linhas:
                return                    # outra linha já juntou esta mensagem
            # resposta a um resultado não se mistura com a de outro nem com conversa solta; erro num grupo não leva os outros
            for _, g in itertools.groupby(linhas, key=lambda m: m["trabalho"]):
                grupo = list(g)
                self._atual.ids = tuple(m["id"] for m in grupo)
                try:
                    self._tratar(onde, grupo)
                except Exception as e:
                    self.b.evento("erro", onde="conversa", erro=str(e)[:400])
                    self.entregar(*onde, f"Deu erro aqui dentro: {redigir(str(e))[:300]}")
                finally:
                    ids, self._atual.ids = self._atual.ids, ()
                    self.b.rodar(f"UPDATE mensagens SET estado='ok' WHERE id IN ({','.join('?' * len(ids))})", *ids)

    def _ok_por_texto(self, onde: tuple) -> bool:
        m = self.b.um("SELECT * FROM mensagens WHERE canal=? AND chat=? AND estado='recebida' ORDER BY id DESC LIMIT 1", *onde)
        palavra = m["texto"].lower().strip(" .!") if m else ""
        if palavra not in SIM | NAO or m["trabalho"]:      # "sim" respondendo a um resultado é daquele trabalho
            return False
        # um "ok" solto só vale para pergunta recente; a antiga precisa do botão ou do número
        abertas = self.b.todos("SELECT id FROM aprovacoes WHERE canal=? AND chat=? AND estado='pendente' AND criada>?", *onde, self.b.agora() - OK_SOLTO_S)
        if not abertas:
            return False
        self.b.rodar("UPDATE mensagens SET estado='ok' WHERE id=?", m["id"])
        if len(abertas) > 1:
            self.entregar(*onde, "Há mais de uma pergunta aberta: " + ", ".join(f"/sim {a['id']} ou /nao {a['id']}" for a in abertas))
            return True
        self.entregar(*onde, self.decidir(abertas[0]["id"], palavra in SIM, onde[0]))
        return True

    def _tratar(self, onde: tuple, linhas: list) -> None:
        texto = "\n".join(m["texto"] for m in linhas if m["texto"]).strip()
        anexos = [a for m in linhas for a in json.loads(m["anexos"])]
        completo = texto + ("\n\n" if texto and anexos else "") + "\n".join(f"[anexo recebido: {a}]" for a in anexos)
        anterior = next((m["trabalho"] for m in linhas if m["trabalho"]), None)
        motivo = self.b.parado("conversa")
        if motivo:
            self.entregar(*onde, f"Estou parado ({motivo}). /retomar libera.")
            return
        if anterior:                      # respondeu à mensagem de um resultado: continua aquele trabalho
            try:
                self._abrir(onde, completo, continua=anterior)
            except ValueError as e:
                self.entregar(*onde, f"Não deu: {e}.")
            return
        if SITUACAO.match(texto) and self.trabalhos.abertos():
            self.entregar(*onde, self.texto_situacao())
            return
        if anexos and not texto:
            self.entregar(*onde, "Recebi e guardei:\n" + "\n".join(anexos) + "\n\nO que faço com isso?")
            return
        if PRODUCAO.match(texto):
            self._abrir(onde, completo)
            return
        fato, aviso = fato_direto(texto), ""
        if fato:
            aviso = f"Este fato já foi guardado (memória {self.mem.salvar(fato)}): {fato}. Confirme em uma frase curta."
        self.entregar(*onde, self.conversa.responder(onde, completo, linhas[0]["id"], aviso))

    def _abrir(self, onde: tuple, pedido: str, continua: int | None = None) -> None:
        t = self.trabalhos.criar(*onde, pedido, continua=continua)
        frente = self.b.um("SELECT COUNT(*) n FROM trabalhos WHERE estado IN ('rodando','fila') AND id<>?", t["id"])["n"]
        self.entregar(*onde, f"Virou o trabalho #{t['id']}" + (f", continuando o #{continua}" if continua else "")
                      + (f". {frente} na frente" if frente else "") + f". /cancelar {t['id']} desiste.")

    # ---- aprovação
    def pedir_ok(self, onde: tuple, tipo: str, texto: str, motivo: str) -> bool:
        """Pergunta ao dono e espera. Sem resposta = não."""
        id_ = self.b.rodar("INSERT INTO aprovacoes(canal, chat, tipo, texto, motivo, criada) VALUES (?,?,?,?,?,?)", *onde, tipo, redigir(texto), motivo, self.b.agora()).lastrowid
        self.perguntar(onde, id_, f"Posso rodar isto?\n\n{redigir(texto)}\n\nMotivo da pergunta: {motivo}.\n/sim {id_} ou /nao {id_} (vale por {OK_ESPERA_S // 60} min)")
        limite = time.monotonic() + OK_ESPERA_S
        while time.monotonic() < limite and not self.fim.is_set():
            e = self.b.um("SELECT estado FROM aprovacoes WHERE id=?", id_)["estado"]
            if e != "pendente":
                return e == "sim"
            time.sleep(0.2)
        expirou = self.b.rodar("UPDATE aprovacoes SET estado='expirou', decidida=? WHERE id=? AND estado='pendente'", self.b.agora(), id_).rowcount
        return not expirou and self.b.um("SELECT estado FROM aprovacoes WHERE id=?", id_)["estado"] == "sim"

    def propor(self, onde: tuple, t: dict) -> None:
        id_ = self.b.rodar("INSERT INTO aprovacoes(canal, chat, tipo, texto, motivo, trabalho, criada) VALUES (?,?,'trabalho',?,?,?,?)",
                           *onde, redigir(t["pedido"]), "o Jarvis propôs este trabalho", t["id"], self.b.agora()).lastrowid
        self.perguntar(onde, id_, f"Posso começar o trabalho #{t['id']}?\n\n{redigir(t['pedido'])}\n\n/sim {id_} ou /nao {id_}")

    def perguntar(self, onde: tuple, id_: int, texto: str) -> None:
        if onde[0] == "painel":
            return                        # a tela já mostra a pergunta com os botões
        canal = self.canais.get(onde[0])
        if canal and hasattr(canal, "perguntar"):
            try:
                canal.perguntar(onde[1], texto, id_)
                self._guardar_msg(onde, texto, None)
                return
            except Exception as e:        # sem os botões, vai como texto (com /sim e /nao) quando o canal voltar
                self.b.evento("erro", onde=onde[0], erro=redigir(str(e))[:300])
        self.entregar(*onde, texto)

    def decidir(self, id_: int, sim: bool, por: str) -> str:
        with self.b.tx():
            a = self.b.um("SELECT * FROM aprovacoes WHERE id=?", id_)
            if not a:
                raise ValueError(f"não achei a pergunta {id_}")
            if a["estado"] != "pendente":
                return "Essa pergunta já foi respondida ou venceu."
            self.b.rodar("UPDATE aprovacoes SET estado=?, decidida=?, por=? WHERE id=?", "sim" if sim else "nao", self.b.agora(), por, id_)
            self.b.evento("aprovacao", id=id_, sim=sim, por=por, texto=a["texto"][:300])
            if a["tipo"] == "trabalho":   # mesma transação: a decisão e o efeito dela não se separam
                (self.trabalhos.liberar if sim else self.trabalhos.cancelar)(a["trabalho"])
        if a["canal"] == "painel":        # deixa no histórico da conversa o que foi decidido
            self._guardar_msg((a["canal"], a["chat"]), f"Você {'aprovou' if sim else 'não aprovou'}: {a['texto'][:500]}", None)
        if a["tipo"] == "trabalho":
            if sim:
                return f"Aprovado. O trabalho #{a['trabalho']} entrou na fila."
            return f"Certo, o trabalho #{a['trabalho']} não vai rodar."
        return "Aprovado." if sim else "Certo, não vou rodar."

    # ---- saída
    def _guardar_msg(self, onde, texto, trabalho, estado="ok") -> int:
        return self.b.rodar("INSERT INTO mensagens(canal, chat, papel, texto, trabalho, estado, em) VALUES (?,?,'jarvis',?,?,?,?)", *onde, texto, trabalho, estado, self.b.agora()).lastrowid

    def entregar(self, canal: str, chat: str, texto: str, trabalho: int | None = None) -> bool:
        """Grava a mensagem e manda. True = chegou. Não chegou: fica 'a_enviar' e o relógio tenta de novo."""
        interno = canal in ("painel", "terminal")        # esses leem do histórico
        with self._entrega:
            m = trabalho and self.b.um("SELECT estado FROM mensagens WHERE trabalho=? AND papel='jarvis'", trabalho)
            if m:
                return m["estado"] == "ok"
            with self.b.tx():
                id_ = self._guardar_msg((canal, chat), redigir(texto or ""), trabalho, "ok" if interno else "a_enviar")
                if interno and trabalho:
                    self.b.rodar("UPDATE trabalhos SET entregue=? WHERE id=?", self.b.agora(), trabalho)
        return interno or self._mandar(id_) is None

    def _mandar(self, id_: int):
        """Uma tentativa, a partir da parte que falta. Devolve o erro, ou None se não há mais o que mandar.
        A trava só reserva a mensagem: a rede fica de fora dela, e um arquivo lento não segura as outras entregas."""
        with self._entrega:
            m = self.b.um("SELECT * FROM mensagens WHERE id=? AND estado='a_enviar'", id_)
            if not m or id_ in self._voando:
                return None
            self._voando.add(id_)
        try:
            return self._tentar(m)
        finally:
            with self._entrega:
                self._voando.discard(id_)

    def _tentar(self, m: dict):
        def enviou(msg):                  # toda parte aponta para o trabalho: responder a qualquer uma continua
            with self.b.tx():
                self.b.rodar("UPDATE mensagens SET partes=partes+1 WHERE id=?", m["id"])
                if m["trabalho"] and msg is not None:
                    self.b.rodar("INSERT OR REPLACE INTO entregas VALUES (?,?,?,?)", m["canal"], m["chat"], str(msg), m["trabalho"])
        try:
            obj = self.canais.get(m["canal"])
            if obj is None:
                raise OSError("canal desligado")
            obj.enviar(m["chat"], m["texto"], m["trabalho"], m["partes"], enviou)
        except Exception as e:
            n = m["tentativas"]
            self.b.rodar("UPDATE mensagens SET tentativas=?, tentar_em=? WHERE id=?", n + 1, self.b.agora() + min(3600, 15 * 2 ** min(n, 8)), m["id"])
            if not n:                     # uma linha por mensagem, não uma por tentativa
                self.b.evento("envio_falhou", canal=m["canal"], trabalho=m["trabalho"], erro=redigir(str(e))[:300])
            return e
        with self.b.tx():
            self.b.rodar("UPDATE mensagens SET estado='ok' WHERE id=?", m["id"])
            if m["trabalho"]:
                self.b.rodar("UPDATE trabalhos SET entregue=? WHERE id=?", self.b.agora(), m["trabalho"])
        return None

    def reenviar(self) -> int:
        """O que não chegou sai quando o canal volta. Cada mensagem tem a sua espera: uma ruim não segura as outras.
        Resultado de trabalho é tentado sempre; conversa, por um dia."""
        n, fora = 0, set()
        agora = self.b.agora()
        for m in self.b.todos("SELECT * FROM mensagens WHERE estado='a_enviar' AND tentar_em<=? AND (trabalho IS NOT NULL OR em>?) ORDER BY tentar_em, id LIMIT 50", agora, agora - 86400):
            if m["canal"] in fora:
                continue
            e = self._mandar(m["id"])
            if e is None:
                n += 1
            elif getattr(e, "codigo", 0) not in (400, 403):
                fora.add(m["canal"])      # o canal inteiro caiu: não gasta o tempo de cada mensagem nesta volta
        return n

    def texto_situacao(self, completo: bool = False) -> str:
        nomes = {"aguardando_ok": "espera o seu OK", "fila": "na fila", "rodando": "rodando", "feito": "pronto", "falhou": "falhou", "cancelado": "cancelado"}
        linhas = []
        for t in self.trabalhos.abertos():
            extra = f" desde {quando_foi(t['iniciado'])}" if t["estado"] == "rodando" else f" ({t['espera']})" if t["espera"] else ""
            linhas.append(f"#{t['id']} {nomes[t['estado']]}{extra}: {redigir(t['pedido'])[:90]}")
        if completo or not linhas:
            for t in self.trabalhos.listar(("feito", "falhou"), 5):
                linhas.append(f"#{t['id']} {nomes[t['estado']]} em {quando_foi(t['terminado'])}: {redigir(t['pedido'])[:90]}")
        parados = self.b.todos("SELECT * FROM interruptores")
        linhas += [f"Parado: {p['alvo']} ({p['motivo']}), desde {quando_foi(p['em'])}" for p in parados]
        return "\n".join(linhas) or "Nenhum trabalho aberto."

    # ---- interruptores
    def parar(self, alvo: str, motivo: str = "") -> int:
        if alvo not in ("tudo", "conversa", "trabalhos", "rotinas"):
            raise ValueError("dá para parar: tudo, conversa, trabalhos ou rotinas")
        self.b.rodar("INSERT OR REPLACE INTO interruptores VALUES (?,?,?)", alvo, redigir(motivo.strip())[:200] or "pedido do dono", self.b.agora())
        self.b.evento("parar", alvo=alvo, motivo=motivo[:200])
        n = 0
        if alvo in ("tudo", "trabalhos"):       # o que está rodando para agora; o que está na fila espera o /retomar
            for t in self.trabalhos.listar(("rodando",)):
                n += self.trabalhos.cancelar(t["id"])
        return n

    def retomar(self, alvo: str = "") -> int:
        n = self.b.rodar("DELETE FROM interruptores WHERE ?='' OR alvo=?", alvo, alvo).rowcount
        self.b.evento("retomar", alvo=alvo or "tudo que estava parado")
        self.trabalhos.acordar.set()
        return n

    # ---- relógio
    def tique(self) -> None:
        """Uma volta completa. Sem nada vencido, não grava nada."""
        self.tique_rotinas()
        self.tique_entregas()

    def tique_rotinas(self) -> None:
        if not self.b.parado("rotinas"):
            for r, pular in self.rotinas.vencidas():
                self.b.evento("rotina", id=r["id"], nome=r["nome"], pulada=pular)
                if pular:
                    self.entregar(r["canal"], r["chat"], f"Pulei a rotina \"{r['nome']}\": {pular}.")
                else:
                    self.rodar_rotina(r)

    def tique_entregas(self) -> None:
        self.trabalhos.entregar_pendentes()
        self.reenviar()

    def rodar_rotina(self, r: dict) -> None:
        if r["tipo"] == "lembrete":
            self.entregar(r["canal"], r["chat"], f"⏰ {r['texto']}")
        else:
            t = self.trabalhos.criar(r["canal"], r["chat"], r["texto"], "rotina")
            self.b.rodar("UPDATE rotinas SET ultimo_resultado=? WHERE id=?", f"abriu o trabalho #{t['id']}", r["id"])

    def ligar(self) -> None:
        self.trabalhos.recuperar()
        for t in self.b.todos("SELECT * FROM trabalhos t WHERE estado='aguardando_ok' AND NOT EXISTS (SELECT 1 FROM aprovacoes a WHERE a.trabalho=t.id AND a.estado='pendente')"):
            self.propor((t["canal"], t["chat"]), t)      # caiu entre criar a proposta e perguntar
        self.b.rodar("UPDATE aprovacoes SET estado='expirou', decidida=? WHERE estado='pendente' AND tipo='comando'", self.b.agora())
        # o que já virou trabalho foi marcado junto com ele: aqui só sobra o que não teve efeito completo
        for m in self.b.todos("SELECT * FROM mensagens WHERE estado IN ('recebida','comando') ORDER BY id"):
            self.entregar(m["canal"], m["chat"], f"Fui reiniciado antes de terminar isto: \"{m['texto'][:200]}\". Mande de novo, por favor.")
            self.b.rodar("UPDATE mensagens SET estado='ok' WHERE id=?", m["id"])
        self.trabalhos.ligar()
        for f in (self._relogio, self._carteiro):      # separados: envio lento não atrasa lembrete
            threading.Thread(target=f, daemon=True, name=f.__name__).start()
        self.b.evento("ligou")

    def _relogio(self) -> None:
        faxina = 0.0
        while not self.fim.wait(15):
            try:
                self.tique_rotinas()
                if time.monotonic() - faxina > 86400 or not faxina:
                    faxina = time.monotonic()
                    self.b.limpar_antigos()
                    self.trabalhos.limpar_saidas()
            except Exception as e:
                print(f"[relógio] {e}", flush=True)

    def _carteiro(self) -> None:
        while not self.fim.wait(15):
            try:
                self.tique_entregas()
            except Exception as e:
                print(f"[entregas] {e}", flush=True)

    def desligar(self) -> None:
        self.fim.set()
        self.trabalhos.desligar()
        self.b.evento("desligou")

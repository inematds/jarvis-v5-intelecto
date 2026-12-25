"""Comandos com barra: respondem na hora, sem modelo."""
from . import config as cfg
from .trava import redigir

AJUDA = """O que dá para fazer:
/situacao  o que está aberto e o que terminou
/trabalho <pedido>  manda para a fila, mesmo que pareça conversa
/job <n> <texto>  continua um trabalho terminado
/ver <n>  detalhe de um trabalho
/cancelar <n> · /refazer <n> · /frente <n>
/sim <n> · /nao <n>  responde a uma pergunta
/memoria [busca]  o que eu guardei · /esquecer <n>
/rotinas  lembretes e trabalhos com hora
/parar [tudo|conversa|trabalhos|rotinas] [motivo] · /retomar
/motor [claude|codex]  quem faz os próximos trabalhos
/novo  começa conversa nova

Responder à mensagem de um resultado continua aquele trabalho."""


def _n(texto: str) -> int:
    p = texto.split()
    if not p or not p[0].lstrip("#").isdigit():
        raise ValueError("faltou o número")
    return int(p[0].lstrip("#"))


class Comandos:
    def __init__(self, nucleo):
        self.n = nucleo

    def rodar(self, onde: tuple, texto: str) -> str:
        cabeca, _, resto = texto.partition(" ")
        nome = cabeca[1:].split("@")[0].lower().replace("ã", "a").replace("ç", "c").replace("ó", "o")
        resto = resto.strip()
        apelidos = {"start": "ajuda", "help": "ajuda", "status": "situacao", "stop": "parar", "resume": "retomar", "memorias": "memoria"}
        f = getattr(self, "c_" + apelidos.get(nome, nome), None)
        return f(onde, resto) if f else f"Não conheço /{redigir(nome)[:30]}. /ajuda mostra a lista."

    def c_ajuda(self, onde, r):
        return AJUDA

    def c_situacao(self, onde, r):
        return self.n.texto_situacao(completo=True)

    def c_trabalho(self, onde, r):
        if not r:
            raise ValueError("escreva o pedido depois de /trabalho")
        self.n._abrir(onde, r)
        return ""

    def c_job(self, onde, r):
        _, _, texto = r.partition(" ")
        if not texto.strip():
            raise ValueError("use /job <n> <texto>")
        self.n._abrir(onde, texto, continua=_n(r))
        return ""

    def c_ver(self, onde, r):
        t = self.n.trabalhos.pegar(_n(r))
        if not t:
            raise ValueError("não achei esse trabalho")
        return "\n".join(x for x in (f"#{t['id']} {t['estado']} · {t['motor']} {t['modelo']}", redigir(t["pedido"])[:800], t["espera"], t["erro"], (t["resultado"] or "")[:2500]) if x)

    def c_cancelar(self, onde, r):
        return "Cancelado." if self.n.trabalhos.cancelar(_n(r)) else "Esse trabalho já terminou ou não existe."

    def c_refazer(self, onde, r):
        return f"Refazendo como trabalho #{self.n.trabalhos.refazer(_n(r))['id']}."

    def c_frente(self, onde, r):
        return "Passou na frente." if self.n.trabalhos.priorizar(_n(r)) else "Só dá para passar na frente o que está na fila."

    def c_sim(self, onde, r):
        return self.n.decidir(_n(r) if r else self._unica(onde), True, onde[0])

    def c_nao(self, onde, r):
        return self.n.decidir(_n(r) if r else self._unica(onde), False, onde[0])

    def _unica(self, onde) -> int:
        a = self.n.b.todos("SELECT id FROM aprovacoes WHERE canal=? AND chat=? AND estado='pendente'", *onde)
        if len(a) != 1:
            raise ValueError("diga o número da pergunta" if a else "não há pergunta aberta")
        return a[0]["id"]

    def c_memoria(self, onde, r):
        a = self.n.mem.buscar(r, 15) if r else self.n.mem.listar(15)
        return "\n".join(f"{m['id']}. {m['texto'][:200]}" for m in a) or "Nada guardado ainda."

    def c_esquecer(self, onde, r):
        return "Esqueci." if self.n.mem.esquecer(_n(r)) else "Não achei essa memória."

    def c_rotinas(self, onde, r):
        return "\n".join(f"{x['id']}. {x['nome']} · {x['quando_texto']}{'' if x['ligada'] else ' · desligada'}" for x in self.n.rotinas.listar()) or "Nenhuma rotina. Peça um lembrete ou crie no painel."

    def c_parar(self, onde, r):
        alvo, _, motivo = r.partition(" ")
        if alvo and alvo not in ("tudo", "conversa", "trabalhos", "rotinas"):
            alvo, motivo = "tudo", r
        n = self.n.parar(alvo or "tudo", motivo)
        return f"Parado: {alvo or 'tudo'}." + (f" Cancelei {n} trabalho(s) que estava(m) rodando." if n else "") + " /retomar libera."

    def c_retomar(self, onde, r):
        return "De volta." if self.n.retomar(r) else "Não havia nada parado."

    def c_motor(self, onde, r):
        c = self.n.c
        if r:
            if r.lower() == "falso" and c.trabalho_motor != "falso":
                raise ValueError("o motor de demonstração só liga pelo comando demo")
            cfg.mudar(c, {"trabalho_motor": r.lower()})
            self.n.b.evento("ajuste", por=onde[0], trabalho_motor=r.lower())
        return f"Trabalhos: {c.trabalho_motor} ({c.trabalho_nivel}), reserva {c.trabalho_reserva or 'nenhuma'}. Conversa: {c.conversa_motor} ({c.conversa_nivel}). Vale para os próximos pedidos."

    def c_novo(self, onde, r):
        u = self.n.b.um("SELECT COALESCE(MAX(id),0) m FROM mensagens WHERE canal=? AND chat=?", *onde)["m"]
        self.n.b.por_pref(f"novo:{onde[0]}:{onde[1]}", str(u))
        return "Conversa nova. O que está na fila continua."

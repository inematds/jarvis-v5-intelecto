"""Pista trabalho: a fila e quem a executa. Um trabalho = uma chamada da CLI completa."""
import os
import threading

from . import config as cfg
from . import cota, motores
from .motores.base import Cancelado, ErroMotor, Pedido, ambiente, inicio_do_processo, matar_grupo
from .trava import redigir

SESSAO_VALE_S = 55 * 60       # conversa mais velha que isto não é retomada: reler tudo custa caro e já travou o v3
RECONFERE_S = 1800
ABERTOS = ("aguardando_ok", "fila", "rodando")

INSTRUCOES = """Você foi chamado pelo {nome}, o assistente pessoal do seu dono, para fazer um trabalho enquanto ele está longe do computador.

- Siga as regras e as skills que já valem nesta conta e as do projeto em que mexer (AGENTS.md ou CLAUDE.md).
- Não deixe processo rodando sozinho para "avisar depois": quando você terminar, ninguém volta a olhar. Espere acabar.
- Ele não está olhando a tela. Se faltar uma decisão que só ele pode tomar, pare e termine com a pergunta.
- Termine com um resumo curto em português: o que ficou pronto, onde está e o que faltou.
- Para mandar um arquivo no chat, ponha no fim uma linha só com [ENVIAR:/caminho/completo]."""
RETOMADA = "Este pedido já tinha começado e parou. Antes de agir, confira arquivos, commits, publicações e envios já feitos. Continue do ponto em que parou e não repita nada que já saiu."


class Trabalhos:
    def __init__(self, c: cfg.Config, banco, avisar, memorias=None):
        """avisar(canal, chat, texto, trabalho) -> bool: entrega no chat."""
        self.c, self.b, self.avisar, self.mem = c, banco, avisar, memorias
        self.acordar = threading.Event()
        self.fim = threading.Event()
        self._linhas = []
        self.atendendo = lambda: ()      # mensagens que estão virando este trabalho (o núcleo informa)

    # ---- gestão
    def criar(self, canal: str, chat: str, pedido: str, origem: str = "dono", continua: int | None = None) -> dict:
        pedido = redigir(pedido.strip())      # chave colada no pedido não vai para o banco nem para o agente
        if not pedido:
            raise ValueError("escreva o que é para fazer")
        if origem not in ("dono", "modelo", "rotina"):
            raise ValueError("origem inválida")
        agora = self.b.agora()
        with self.b.tx():
            motor, nivel = self.c.trabalho_motor, self.c.trabalho_nivel
            if continua:
                a = self.pegar(continua)
                if not a:
                    raise ValueError(f"não achei o trabalho #{continua}")
                if a["estado"] in ABERTOS:
                    raise ValueError(f"o trabalho #{continua} ainda não terminou")
                if a["sessao_motor"]:
                    motor = a["sessao_motor"]
            # quem manda é o dono: ideia do modelo espera o OK dele
            estado = "aguardando_ok" if origem == "modelo" else "fila"
            id_ = self.b.rodar("INSERT INTO trabalhos(canal, chat, pedido, origem, estado, motor, nivel, continua, criado) VALUES (?,?,?,?,?,?,?,?,?)",
                               canal, chat, pedido, origem, estado, motor, nivel, continua, agora).lastrowid
            for m in self.atendendo():     # mesma transação: a mensagem e o trabalho que ela gerou não se separam
                self.b.rodar("UPDATE mensagens SET estado='ok' WHERE id=?", m)
            self.b.evento("trabalho_criado", id=id_, origem=origem, pedido=redigir(pedido[:300]))
        self.acordar.set()
        return self.pegar(id_)

    def pegar(self, id_: int):
        return self.b.um("SELECT * FROM trabalhos WHERE id=?", id_)

    def listar(self, estados=(), limite: int = 60) -> list:
        onde = f"WHERE estado IN ({','.join('?' * len(estados))})" if estados else ""
        return self.b.todos(f"SELECT * FROM trabalhos {onde} ORDER BY id DESC LIMIT ?", *estados, limite)

    def abertos(self) -> list:
        return self.b.todos("SELECT * FROM trabalhos WHERE estado IN ('aguardando_ok','fila','rodando') ORDER BY estado='rodando' DESC, prioridade DESC, id")

    def cancelar(self, id_: int) -> bool:
        with self.b.tx():
            n = self.b.rodar("UPDATE trabalhos SET estado='cancelado', terminado=?, entregue=?, espera=NULL WHERE id=? AND estado IN ('aguardando_ok','fila','rodando')",
                             self.b.agora(), self.b.agora(), id_).rowcount
            if n:
                self.b.rodar("UPDATE aprovacoes SET estado='expirou', decidida=? WHERE trabalho=? AND estado='pendente'", self.b.agora(), id_)
                self.b.evento("trabalho_cancelado", id=id_)
        return bool(n)

    def refazer(self, id_: int) -> dict:
        t = self.pegar(id_)
        if not t:
            raise ValueError(f"não achei o trabalho #{id_}")
        if t["estado"] in ABERTOS:
            raise ValueError(f"o trabalho #{id_} ainda não terminou")
        return self.criar(t["canal"], t["chat"], t["pedido"], continua=t["continua"])

    def priorizar(self, id_: int) -> bool:
        with self.b.tx():
            topo = self.b.um("SELECT COALESCE(MAX(prioridade),0)+1 p FROM trabalhos WHERE estado='fila'")["p"]
            ok = self.b.rodar("UPDATE trabalhos SET prioridade=? WHERE id=? AND estado='fila'", topo, id_).rowcount == 1
        self.acordar.set()
        return ok

    def liberar(self, id_: int) -> bool:
        """O dono aprovou uma ideia do modelo."""
        ok = self.b.rodar("UPDATE trabalhos SET estado='fila' WHERE id=? AND estado='aguardando_ok'", id_).rowcount == 1
        self.acordar.set()
        return ok

    # ---- execução
    def recuperar(self) -> int:
        """Ao ligar: o que estava rodando ficou órfão. Mata o que sobrou e não repete sozinho."""
        # cancelado com pid: o Jarvis caiu entre o cancelar e a morte do processo
        for t in self.b.todos("SELECT * FROM trabalhos WHERE pid IS NOT NULL"):
            if t["pid_inicio"] and inicio_do_processo(t["pid"]) == t["pid_inicio"]:
                matar_grupo(t["pid"])
            self.b.rodar("UPDATE trabalhos SET pid=NULL WHERE id=?", t["id"])
        orfaos = self.b.todos("SELECT id FROM trabalhos WHERE estado='rodando'")
        for t in orfaos:
            self._fechar(t["id"], "falhou", erro="o Jarvis foi reiniciado no meio deste trabalho. Confira o que já saiu antes de refazer.")
        return len(orfaos)

    def _pegar_proximo(self):
        with self.b.tx():
            if self.b.parado("trabalhos"):       # dentro da transação: um /parar no meio do caminho vale
                return None
            t = self.b.um("SELECT id FROM trabalhos WHERE estado='fila' AND disponivel<=? ORDER BY prioridade DESC, id LIMIT 1", self.b.agora())
            if not t:
                return None
            self.b.rodar("UPDATE trabalhos SET estado='rodando', iniciado=COALESCE(iniciado, ?), espera=NULL WHERE id=?", self.b.agora(), t["id"])
            return self.pegar(t["id"])

    def passo(self) -> bool:
        """Executa um trabalho, se houver. False = nada para fazer agora."""
        t = self._pegar_proximo()
        if not t:
            return False
        try:
            self._executar(t)
        except Exception as e:      # defeito nosso também fecha o trabalho: nada fica "rodando" para sempre
            self._fechar(t["id"], "falhou", erro=f"erro interno: {e}")
        return True

    def _escolher(self, t: dict) -> tuple:
        """(motor, ambiente). Quem já começou continua no mesmo motor; senão a reserva assume se a conta estiver sem cota."""
        env = ambiente(t["motor"], self.c)
        try:
            cota.conferir(t["motor"], env)
            return t["motor"], env
        except cota.SemCota as falta:
            r = self.c.trabalho_reserva
            if t["parou_no_meio"] or not r or r == t["motor"]:
                raise
            env = ambiente(r, self.c)
            try:
                cota.conferir(r, env)
            except cota.SemCota:
                raise falta from None
            self.b.evento("reserva_assumiu", trabalho=t["id"], de=t["motor"], para=r)
            return r, env

    def _sessao(self, t: dict, motor: str) -> tuple:
        """(sessão para retomar, texto de contexto quando não dá para retomar)."""
        if t["parou_no_meio"] and t["sessao"] and t["sessao_motor"] == motor:
            return t["sessao"], ""
        a = self.pegar(t["continua"]) if t["continua"] else None
        if not a:
            return None, ""
        if a["sessao"] and a["sessao_motor"] == motor and self.b.agora() - (a["terminado"] or 0) < SESSAO_VALE_S:
            return a["sessao"], ""
        return None, f"[Trabalho anterior #{a['id']}]\nPedido: {a['pedido'][:2000]}\nResultado: {(a['resultado'] or a['erro'] or '')[:4000]}"

    def montar(self, t: dict, contexto: str, sessao) -> str:
        partes = [INSTRUCOES.format(nome=self.c.nome)]
        if t["parou_no_meio"]:
            partes.append(RETOMADA)
        if contexto:
            partes.append(contexto)
        if self.mem and not sessao:
            achadas = self.mem.buscar(t["pedido"])
            if achadas:
                partes.append("[Memórias que podem ajudar]\n" + "\n".join(f"- {m['texto']}" for m in achadas))
        partes.append(f"[Pedido #{t['id']}]\n{t['pedido']}")
        return "\n\n".join(partes)

    def _executar(self, t: dict) -> None:
        id_ = t["id"]
        cancelado = lambda: (self.pegar(id_) or {}).get("estado") != "rodando" or self.fim.is_set()  # noqa: E731
        t0 = self.b.agora()
        motor, modelo = t["motor"], ""
        try:
            motor, env = self._escolher(t)
            sessao, contexto = self._sessao(t, motor)
            modelo, esforco = cfg.modelo_do_nivel(self.c, motor, t["nivel"])
            self.b.rodar("UPDATE trabalhos SET motor=?, modelo=? WHERE id=?", motor, modelo, id_)
            pasta = self.c.pasta_trabalho
            if not os.path.isdir(pasta):
                raise ErroMotor(f"a pasta de trabalho não existe: {pasta}")
            p = Pedido(texto=self.montar(t, contexto, sessao), modelo=modelo, esforco=esforco, pasta=pasta, sessao=sessao,
                       total=self.c.trabalho_permissao == "total", memoria=self.c.trabalho_memoria, tempo=self.c.tempo_trabalho,
                       arquivo_saida=os.path.join(self.c.saidas, f"trabalho-{id_}.txt"), cancelado=cancelado,
                       ao_abrir=lambda pid: self.b.rodar("UPDATE trabalhos SET pid=?, pid_inicio=? WHERE id=?", pid, inicio_do_processo(pid), id_))
            try:
                s = motores.criar(motor).trabalhar(p, env)
            finally:      # o processo acabou e o trabalho ainda é nosso: depois daqui ele pode ir para outra linha
                self.b.rodar("UPDATE trabalhos SET pid=NULL WHERE id=?", id_)
        except Cancelado:
            if self.fim.is_set() and (self.pegar(id_) or {}).get("estado") == "rodando":
                self._fechar(id_, "falhou", erro="o Jarvis foi desligado no meio deste trabalho. Confira o que já saiu antes de refazer.")
            return
        except cota.SemCota as e:
            self._sem_cota(t, e)
            return
        except ErroMotor as e:
            self._chamada(motor, modelo, id_, t0, erro=str(e))
            self._fechar(id_, "falhou", erro=str(e))
            return
        self._chamada(motor, modelo, id_, t0, s)
        self.b.rodar("UPDATE trabalhos SET sessao=?, sessao_motor=? WHERE id=?", s.sessao, motor, id_)
        self._fechar(id_, "feito", resultado=s.texto)

    def _sem_cota(self, t: dict, e: cota.SemCota) -> None:
        """Pedido sem cota não morre: a reserva assume, ou ele fica guardado com hora de volta."""
        agora = self.b.agora()
        self.b.evento("sem_cota", trabalho=t["id"], motor=e.motor, ate=e.ate, comecou=e.comecou)
        if agora - t["criado"] > cota.MAX_ESPERA_S:
            self._fechar(t["id"], "falhou", erro=f"{e}. Esperou 8 dias e desisti.")
            return
        meio = bool(e.comecou or t["parou_no_meio"])
        if meio and not (e.sessao or t["sessao"]):      # sem a conversa, retomar sozinho repetiria o que já saiu
            self._fechar(t["id"], "falhou", erro=f"{e}. Parou no meio e não dá para retomar a conversa. Confira o que já saiu antes de refazer.")
            return
        quando = min((agora // RECONFERE_S + 1) * RECONFERE_S, e.ate + 60 if e.ate and e.ate > agora else 9e12)
        # pula para a reserva UMA vez por trabalho: se a trava não puder ser gravada, isto não vira laço de chamadas
        if not meio and self.c.trabalho_reserva not in ("", e.motor) and not self.b.pref(f"pulo_{t['id']}"):
            try:
                cota.conferir(self.c.trabalho_reserva, ambiente(self.c.trabalho_reserva, self.c), soltar=False)
                self.b.por_pref(f"pulo_{t['id']}", "1")
                quando = agora       # recusa na largada com reserva livre: volta já e a reserva assume
            except cota.SemCota:
                pass
        # quem não começou volta ao motor de origem: a reserva recusada não prende o trabalho nela
        n = self.b.rodar("UPDATE trabalhos SET estado='fila', motor=?, disponivel=?, espera=?, parou_no_meio=?, sessao=COALESCE(?, sessao), sessao_motor=CASE WHEN ? IS NULL THEN sessao_motor ELSE ? END, pid=NULL WHERE id=? AND estado='rodando'",
                         e.motor if e.comecou else t["motor"], quando, str(e), int(meio), e.sessao if e.comecou else None, e.sessao if e.comecou else None, e.motor, t["id"]).rowcount
        if n and quando > agora and not self.b.pref(f"espera_{t['id']}"):
            self.b.por_pref(f"espera_{t['id']}", "1")
            self.avisar(t["canal"], t["chat"], f"{str(e)[0].upper()}{str(e)[1:]}. O trabalho #{t['id']} {'parou no meio e ' if meio else ''}ficou guardado e roda sozinho quando a cota voltar. /cancelar {t['id']} desiste.", None)

    def _chamada(self, motor, modelo, trabalho, t0, s=None, erro=None) -> None:
        self.b.rodar("INSERT INTO chamadas(em, pista, motor, modelo, trabalho, entrada, saida, segundos, ok, erro) VALUES (?,?,?,?,?,?,?,?,?,?)",
                     t0, "trabalho", motor, modelo, trabalho, s.entrada if s else 0, s.saida if s else 0, self.b.agora() - t0, int(s is not None), redigir(erro)[:500] if erro else None)

    def _fechar(self, id_: int, estado: str, resultado: str | None = None, erro: str | None = None) -> None:
        with self.b.tx():
            n = self.b.rodar("UPDATE trabalhos SET estado=?, resultado=?, erro=?, terminado=?, pid=NULL, espera=NULL WHERE id=? AND estado='rodando'",
                             estado, redigir(resultado) if resultado else None, redigir(erro) if erro else None, self.b.agora(), id_).rowcount
            self.b.rodar("DELETE FROM prefs WHERE chave IN (?,?)", f"espera_{id_}", f"pulo_{id_}")
            if n:
                self.b.evento("trabalho_" + estado, id=id_, **({"erro": redigir(erro)[:300]} if erro else {}))
        if n:
            self.entregar_pendentes()

    def limpar_saidas(self, dias: int = 30) -> None:
        """A saída crua serve para investigar falha recente; depois disso é só espaço."""
        for nome in os.listdir(self.c.saidas):
            p = os.path.join(self.c.saidas, nome)
            if nome.startswith("trabalho-") and self.b.agora() - os.path.getmtime(p) > dias * 86400:
                os.remove(p)

    def entregar_pendentes(self) -> int:
        """Todo trabalho terminado gera uma mensagem no chat. Daí em diante o núcleo cuida de reenviar."""
        linhas = self.b.todos("SELECT * FROM trabalhos t WHERE estado IN ('feito','falhou') AND entregue IS NULL AND NOT EXISTS "
                              "(SELECT 1 FROM mensagens m WHERE m.trabalho=t.id AND m.papel='jarvis') ORDER BY id")
        for t in linhas:
            self.avisar(t["canal"], t["chat"], t["resultado"] if t["estado"] == "feito" else f"O trabalho #{t['id']} falhou: {t['erro']}\n\n/refazer {t['id']} tenta de novo.", t["id"])
        return len(linhas)

    # ---- laço
    def ligar(self) -> None:
        for i in range(self.c.trabalhos_juntos):
            l = threading.Thread(target=self._laco, name=f"trabalho-{i}", daemon=True)
            l.start()
            self._linhas.append(l)

    def _laco(self) -> None:
        while not self.fim.is_set():
            try:
                if self.passo():
                    continue
            except Exception as e:
                print(f"[trabalhos] {e}", flush=True)
            self.acordar.wait(2)
            self.acordar.clear()

    def desligar(self) -> None:
        self.fim.set()
        self.acordar.set()
        for l in self._linhas:
            l.join(timeout=12)

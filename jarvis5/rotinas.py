"""Rotinas: lembretes e trabalhos com hora.

  {"tipo": "uma_vez",   "em": "2026-12-26T09:00"}
  {"tipo": "semanal",   "dias": [0, 4], "hora": "17:00"}         0 = segunda … 6 = domingo
  {"tipo": "intervalo", "minutos": 30, "entre": "08:00-18:00"}   "entre" é opcional

Atraso tratado de propósito: venceu com o Jarvis desligado, ainda roda enquanto faz sentido (lembrete 2 h, trabalho 6 h).
Passou disso, pula e diz por quê. Sem nada vencido, nenhuma linha é gravada.
"""
import json
from datetime import datetime, timedelta

from .trava import redigir

ATRASO = {"lembrete": 2 * 3600, "trabalho": 6 * 3600}


def _hm(t: str) -> tuple:
    h, m = (int(x) for x in str(t).strip().split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"hora inválida: {t}")
    return h, m


def _dentro(entre: str, d: datetime) -> bool:
    a, b = ((lambda x: x[0] * 60 + x[1])(_hm(p)) for p in entre.split("-"))
    x = d.hour * 60 + d.minute
    return a <= x < b if a <= b else (x >= a or x < b)


def validar(q: dict) -> dict:
    """Devolve a forma limpa, ou ValueError com o motivo em português."""
    try:
        tipo = q.get("tipo")
        if tipo == "uma_vez":
            em = datetime.fromisoformat(q["em"])
            if em.tzinfo:
                em = em.astimezone().replace(tzinfo=None)
            return {"tipo": tipo, "em": em.isoformat(timespec="minutes")}
        if tipo == "semanal":
            dias = sorted({int(d) for d in (q.get("dias") or range(7))})
            if any(d < 0 or d > 6 for d in dias):
                raise ValueError("dia da semana vai de 0 (segunda) a 6 (domingo)")
            return {"tipo": tipo, "dias": dias, "hora": "%02d:%02d" % _hm(q["hora"])}
        if tipo == "intervalo":
            m = int(q["minutos"])
            if not 5 <= m <= 10080:
                raise ValueError("o intervalo vai de 5 minutos a 7 dias")
            limpo = {"tipo": tipo, "minutos": m}
            if q.get("entre"):
                _dentro(q["entre"], datetime.now())
                limpo["entre"] = q["entre"]
            return limpo
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError(f"horário incompleto: {e}") from e
    raise ValueError("tipo de horário deve ser uma_vez, semanal ou intervalo")


def proxima(q: dict, depois: float):
    d = datetime.fromtimestamp(depois)
    if q["tipo"] == "uma_vez":
        t = datetime.fromisoformat(q["em"]).timestamp()
        return t if t > depois else None
    if q["tipo"] == "semanal":
        h, m = _hm(q["hora"])
        for n in range(8):
            c = (d + timedelta(days=n)).replace(hour=h, minute=m, second=0, microsecond=0)
            if c > d and c.weekday() in q["dias"]:
                return c.timestamp()
        return None
    c = d + timedelta(minutes=q["minutos"])
    if q.get("entre") and not _dentro(q["entre"], c):
        h, m = _hm(q["entre"].split("-")[0])
        alvo = c.replace(hour=h, minute=m, second=0, microsecond=0)
        c = alvo if alvo >= c else alvo + timedelta(days=1)
    return c.timestamp()


def descrever(q: dict) -> str:
    if q["tipo"] == "uma_vez":
        return datetime.fromisoformat(q["em"]).strftime("uma vez, %d/%m/%Y às %H:%M")
    if q["tipo"] == "semanal":
        nomes = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]
        dias = "todo dia" if len(q["dias"]) == 7 else ", ".join(nomes[d] for d in q["dias"])
        return f"{dias} às {q['hora']}"
    m = q["minutos"]
    passo = f"{m // 60} h" if m % 60 == 0 else f"{m} min"
    return f"a cada {passo}" + (f", entre {q['entre'].replace('-', ' e ')}" if q.get("entre") else "")


class Rotinas:
    def __init__(self, banco):
        self.b = banco

    def criar(self, nome: str, tipo: str, texto: str, quando: dict, canal: str, chat: str) -> int:
        if tipo not in ATRASO:
            raise ValueError("a rotina é um lembrete ou um trabalho")
        nome, texto = redigir(nome.strip())[:120], redigir(texto.strip())
        if not nome or not texto:
            raise ValueError("a rotina precisa de nome e de texto")
        q = validar(quando)
        prox = proxima(q, self.b.agora())
        if prox is None:
            raise ValueError("esse horário já passou")
        return self.b.rodar("INSERT INTO rotinas(nome, tipo, texto, quando, canal, chat, proxima, criada) VALUES (?,?,?,?,?,?,?,?)",
                            nome, tipo, texto, json.dumps(q), canal, chat, prox, self.b.agora()).lastrowid

    def listar(self) -> list:
        linhas = self.b.todos("SELECT * FROM rotinas ORDER BY ligada DESC, proxima IS NULL, proxima, id DESC")
        for r in linhas:
            r["quando"] = json.loads(r["quando"])
            r["quando_texto"] = descrever(r["quando"])
        return linhas

    def ligar(self, id_: int, ligada: bool) -> bool:
        r = self.b.um("SELECT quando FROM rotinas WHERE id=?", id_)
        if not r:
            return False
        prox = proxima(json.loads(r["quando"]), self.b.agora()) if ligada else None
        if ligada and prox is None:
            raise ValueError("essa rotina era de uma vez só e a hora já passou")
        self.b.rodar("UPDATE rotinas SET ligada=?, proxima=? WHERE id=?", int(ligada), prox, id_)
        return True

    def apagar(self, id_: int) -> bool:
        return self.b.rodar("DELETE FROM rotinas WHERE id=?", id_).rowcount == 1

    def vencidas(self) -> list:
        """Tira da agenda o que venceu e devolve [(rotina, pular_por)]. O avanço da hora é gravado ANTES de executar:
        cair no meio perde uma vez, nunca repete."""
        agora = self.b.agora()
        saida = []
        for r in self.b.todos("SELECT * FROM rotinas WHERE ligada=1 AND proxima<=? ORDER BY proxima", agora):
            atraso = agora - r["proxima"]
            pular = f"venceu às {datetime.fromtimestamp(r['proxima']):%d/%m %H:%M} e já não fazia sentido" if atraso > ATRASO[r["tipo"]] else None
            prox = proxima(json.loads(r["quando"]), agora)
            n = self.b.rodar("UPDATE rotinas SET proxima=?, ligada=?, ultima=?, ultimo_resultado=? WHERE id=? AND proxima=?",
                             prox, int(prox is not None), agora, pular or "rodou", r["id"], r["proxima"]).rowcount
            if n:
                saida.append((r, pular))
        return saida

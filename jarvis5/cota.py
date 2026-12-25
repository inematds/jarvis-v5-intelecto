"""Trava de cota da assinatura, compartilhada com os outros sistemas da máquina.

Mesma tabela `pools` do EngineBridge, do openpcbot v3 e dos crons: quando a assinatura recusa por cota, ninguém mais
abre o programa até a hora de voltar. Aqui só se usa `blocked` e `until`; nunca o `lease`.
As regras de recusa e de soltura são as mesmas do v3 (src/fila/cota.ts): mudou lá, mudar aqui.
"""
import json
import os
import re
import sqlite3
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

PADRAO_S = 3600          # recusa sem horário legível
CURTO_S = 300            # 429 passageiro
SOLTAR_ABAIXO = 90       # % de uso medido
MEDICAO_MAX_S = 1800
SONDA_S = 3600
MAX_ESPERA_S = 8 * 86400


class SemCota(Exception):
    def __init__(self, motor: str, ate: float | None, manual: bool = False, comecou: bool = False, sessao: str | None = None):
        self.motor, self.ate, self.manual, self.comecou, self.sessao = motor, ate, manual, comecou, sessao
        volta = "bloqueio manual" if manual else f"volta prevista {hora(ate)}" if ate else "sem horário de volta"
        super().__init__(f"{motor} sem cota ({volta})")


def hora(em: float) -> str:
    return datetime.fromtimestamp(em).strftime("%d/%m %H:%M")


def caminho() -> str:
    return os.environ.get("INEMA_COTA_DB") or os.path.expanduser("~/.local/state/enginebridge/state.sqlite")


def pool(motor: str, env: dict) -> str:
    if motor == "claude":
        return "claude:" + (env.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))
    return "codex:" + os.path.realpath(env.get("CODEX_HOME") or os.path.expanduser("~/.codex"))


def _abrir() -> sqlite3.Connection:
    p = caminho()
    os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
    db = sqlite3.connect(p, timeout=10, isolation_level=None)
    db.execute("CREATE TABLE IF NOT EXISTS pools (pool TEXT PRIMARY KEY, blocked INTEGER DEFAULT 0, until REAL DEFAULT 0, owner TEXT, lease REAL DEFAULT 0)")
    db.execute("CREATE TABLE IF NOT EXISTS solturas (pool TEXT PRIMARY KEY, em REAL)")
    return db


def uso_medido(p: str, agora: float):
    """Maior uso (%) medido da conta do Claude, do cache da linha de status. None = sem medição recente."""
    if not p.startswith("claude:"):
        return None
    pasta = os.path.abspath(p[len("claude:"):])
    sufixo = "" if pasta == os.path.expanduser("~/.claude") else "_" + os.path.basename(pasta)
    arq = os.path.join(os.environ.get("INEMA_COTA_USO_DIR") or "/tmp", f"cc_limits_{os.getuid()}{sufixo}.json")
    try:
        if agora - os.path.getmtime(arq) > MEDICAO_MAX_S:
            return None
        with open(arq, encoding="utf-8") as f:
            pct = [x["percent"] for x in json.load(f)["limits"]]
        return max(pct) if pct and all(isinstance(x, (int, float)) for x in pct) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _soltar(db, p: str, ate: float, agora: float) -> bool:
    """A cota pode voltar antes da hora marcada. Solta com folga medida; sem medição, uma chamada por hora serve de sonda."""
    if not p.startswith("claude:") or ate - agora <= CURTO_S:
        return False
    uso = uso_medido(p, agora)
    if uso is not None and uso >= SOLTAR_ABAIXO:
        return False
    db.execute("BEGIN IMMEDIATE")
    try:
        u = db.execute("SELECT em FROM solturas WHERE pool=?", (p,)).fetchone()
        soltou = not (u and agora - u[0] < SONDA_S) and db.execute(
            "UPDATE pools SET until=0 WHERE pool=? AND until=? AND blocked=0", (p, ate)).rowcount == 1
        if soltou:
            db.execute("INSERT OR REPLACE INTO solturas VALUES (?,?)", (p, agora))
        db.execute("COMMIT")
        return soltou
    except BaseException:
        db.execute("ROLLBACK")
        raise


def conferir(motor: str, env: dict, agora: float | None = None, soltar: bool = True) -> None:
    """Antes de abrir o programa. Banco com defeito nunca impede a chamada: a trava é proteção, não portão."""
    if motor == "falso" or not os.path.exists(caminho()):
        return
    agora = time.time() if agora is None else agora
    p = pool(motor, env)
    try:
        db = _abrir()
        try:
            r = db.execute("SELECT blocked, until FROM pools WHERE pool=?", (p,)).fetchone()
            if not r:
                return
            preso = bool(r[0]) or ((r[1] or 0) > agora and not (soltar and _soltar(db, p, r[1], agora)))
        finally:
            db.close()
    except (sqlite3.Error, OSError):
        return
    if preso:
        raise SemCota(motor, None if r[0] else r[1], manual=bool(r[0]))


def registrar(motor: str, env: dict, ate: float, agora: float | None = None) -> None:
    agora = time.time() if agora is None else agora
    p = pool(motor, env)
    try:
        db = _abrir()
        try:
            db.execute("INSERT INTO pools(pool, until) VALUES (?,?) ON CONFLICT(pool) DO UPDATE SET until=MAX(COALESCE(pools.until,0), excluded.until)", (p, ate))
            if ate - agora > CURTO_S:
                db.execute("INSERT OR REPLACE INTO solturas VALUES (?,?)", (p, agora))
        finally:
            db.close()
    except (sqlite3.Error, OSError):
        pass


def situacao(motor: str, env: dict, agora: float | None = None) -> dict:
    """Só leitura, para o painel: nunca solta nada."""
    agora = time.time() if agora is None else agora
    d = {"motor": motor, "conta": os.path.basename(pool(motor, env).split(":", 1)[1]), "livre": True, "ate": None,
         "manual": False, "uso": uso_medido(pool(motor, env), agora)}
    try:
        conferir(motor, env, agora, soltar=False)
    except SemCota as e:
        d.update(livre=False, ate=e.ate, manual=e.manual)
    return d


MESES = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def horario_volta(texto: str, agora: float):
    """'resets 9pm (America/Sao_Paulo)' ou 'resets Nov 16, 9pm (…)' → epoch. None = ilegível ou absurdo."""
    m = re.search(r"resets\s+(?:([A-Z][a-z]{2})\s+(\d{1,2}),\s*)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*\(([A-Za-z_]+/[A-Za-z_/]+)\)", texto or "")
    if not m or (m[1] and m[1] not in MESES):
        return None
    try:
        local = datetime.fromtimestamp(agora, ZoneInfo(m[6]))
        alvo = local.replace(hour=int(m[3]) % 12 + (12 if m[5] == "pm" else 0), minute=int(m[4] or 0), second=0, microsecond=0)
        if m[1]:
            alvo = alvo.replace(month=MESES[m[1]], day=int(m[2]))
            if alvo.timestamp() < agora - 180 * 86400:      # "Jan 2" lido em dezembro
                alvo = alvo.replace(year=alvo.year + 1)
    except (ValueError, KeyError, OSError):
        return None
    if not m[1] and alvo.timestamp() <= agora:
        alvo += timedelta(days=1)
    t = alvo.timestamp()
    return t if agora < t <= agora + MAX_ESPERA_S else None


def recusa_claude(d, agora: float):
    """Só a recusa estruturada conta (is_error + campo da API). Texto de resposta nunca."""
    if not isinstance(d, dict) or d.get("is_error") is not True:
        return None
    if d.get("api_error") == "usage_limit_reached":
        return horario_volta(str(d.get("result") or ""), agora) or agora + PADRAO_S
    if d.get("api_error_status") == 429 or d.get("api_error_type") == "rate_limit_error":
        return agora + CURTO_S
    return None


def _hora_codex(texto: str, agora: float):
    """'try again at 10:24 PM' ou 'try again at Dec 25th, 2026 3:24 AM' (hora da máquina). Ilegível: None, e vale 1 h."""
    m = re.search(r"try again at (?:([A-Z][a-z]{2}) (\d{1,2})(?:st|nd|rd|th)?, (\d{4}),? )?(\d{1,2}):(\d{2})\s*(AM|PM)\b", texto, re.I)
    if not m or not 1 <= int(m[4]) <= 12:
        return None
    try:
        alvo = datetime.fromtimestamp(agora).replace(hour=int(m[4]) % 12 + (12 if m[6].upper() == "PM" else 0), minute=int(m[5]), second=0, microsecond=0)
        if m[1]:
            alvo = alvo.replace(year=int(m[3]), month=MESES[m[1].title()], day=int(m[2]))
            return alvo.timestamp() + 60 if agora < alvo.timestamp() <= agora + MAX_ESPERA_S else None
    except (ValueError, KeyError):
        return None
    if alvo.timestamp() <= agora - 300:
        alvo += timedelta(days=1)
    return max(alvo.timestamp(), agora) + 60


def recusa_codex(mensagem: str, codigo, agora: float):
    if codigo == "usage_limit_reached" or re.match(r"You.ve hit your usage limit\b", mensagem or "", re.I):     # o apóstrofo real é o curvo
        return _hora_codex(mensagem or "", agora) or agora + PADRAO_S
    if re.match(r"Your workspace is out of credits\b", mensagem or "", re.I):
        return agora + PADRAO_S
    if codigo == "rate_limit_exceeded":
        return agora + CURTO_S
    return None

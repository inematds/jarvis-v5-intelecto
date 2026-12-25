"""Comandos do terminal: python3 -m jarvis5 <comando>."""
import argparse
import fcntl
import os
import shutil
import signal
import sqlite3
import sys
import tempfile
import threading
import time

from . import __version__
from . import config as cfg
from . import cota, motores
from .banco import Banco
from .motores.base import ErroMotor, ambiente


def _nucleo(c):
    from .nucleo import Nucleo
    return Nucleo(c)


def _unico(c):
    """Um Jarvis por pasta de dados: dois executariam o mesmo trabalho."""
    f = open(os.path.join(c.home, "ligado.trava"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit("Já existe um Jarvis v5 ligado com esta pasta de dados.") from None
    return f


def ligar(c, demo=False) -> int:
    from .painel.acesso import Acesso
    from .painel.servidor import Painel
    cfg.preparar(c)
    trava = _unico(c)
    n = _nucleo(c)
    a = Acesso(n.b)
    if not a.tem_senha():
        print(f"Senha do painel (guarde, não aparece de novo): {a.gerar_senha()}", flush=True)
    painel = Painel(n)
    token = "" if demo else cfg.token_telegram(c)
    if token:
        from .canais.telegram import Telegram
        n.canais["telegram"] = Telegram(n, token, c.telegram_url, c.telegram_donos)
    n.ligar()
    painel.ligar()
    if token:
        n.canais["telegram"].ligar()
    print(f"Jarvis v{__version__} ligado. Painel: http://{c.painel_endereco}:{painel.server_address[1]}  ·  Telegram: {'ligando' if token else 'não configurado'}", flush=True)
    fim = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: fim.set())
    fim.wait()
    painel.shutdown()
    n.desligar()
    trava.close()
    return 0


def demonstracao(porta: int) -> int:
    """Tudo de mentira, numa pasta que some no fim: não abre CLI, não usa internet, não lê a cota da máquina."""
    casa = tempfile.mkdtemp(prefix="jarvis5-demo-")
    os.environ.update(JARVIS5_HOME=casa, INEMA_COTA_DB=os.path.join(casa, "cota.sqlite"))
    c = cfg.Config(conversa_motor="falso", trabalho_motor="falso", trabalho_memoria="", painel_porta=porta)
    cfg.preparar(c)
    cfg.salvar(c)
    from .demo import semear
    b = Banco(c.banco)
    semear(b)
    try:
        return ligar(c, demo=True)
    finally:
        shutil.rmtree(casa, ignore_errors=True)


def verificar(c) -> int:
    """Confere a instalação sem chamar modelo e sem mudar nada."""
    ruim = 0

    def linha(ok, nome, texto):
        nonlocal ruim
        ruim += ok is False
        print(f"  {'ok   ' if ok else 'FALTA' if ok is False else 'aviso'}  {nome}: {texto}")
    linha(sys.version_info >= (3, 10), "Python", sys.version.split()[0])
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        linha(True, "SQLite", f"{sqlite3.sqlite_version}, com busca")
    except sqlite3.OperationalError:
        linha(False, "SQLite", "sem a busca FTS5")
    linha(True if os.path.isfile(os.path.expanduser(c.modelos_env)) else None, "modelos.env", c.modelos_env if os.path.isfile(os.path.expanduser(c.modelos_env)) else "não achei: vale o modelo padrão de cada CLI")
    for m in dict.fromkeys(x for x in (c.conversa_motor, c.conversa_reserva, c.trabalho_motor, c.trabalho_reserva) if x):
        env = ambiente(m, c)
        try:
            linha(True, m, motores.criar(m).conferir_login(env))
        except ErroMotor as e:
            linha(False, m, str(e))
        if m != "falso":
            s = cota.situacao(m, env)
            linha(True if s["livre"] else None, f"cota {m}", "livre" if s["livre"] else f"presa até {cota.hora(s['ate']) if s['ate'] else 'alguém soltar'}")
    linha(os.path.isdir(c.pasta_trabalho) or None, "pasta de trabalho", c.pasta_trabalho)
    linha(True if shutil.which("systemd-run") or not c.trabalho_memoria else None, "teto de memória", c.trabalho_memoria or "desligado")
    linha(None if c.trabalho_permissao == "total" else True, "permissão dos trabalhos", c.trabalho_permissao)
    tem = bool(cfg.token_telegram(c))
    linha(True if tem and c.telegram_donos else None, "Telegram", "configurado" if tem and c.telegram_donos else "falta o token ou o seu id (opcional)")
    return 1 if ruim else 0


def principal(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jarvis5", description="Jarvis v5 INTELECTO")
    p.add_argument("--version", action="version", version=__version__)
    s = p.add_subparsers(dest="cmd")
    s.add_parser("ligar", help="liga tudo: painel, fila, rotinas e Telegram")
    d = s.add_parser("demo", help="demonstração sem IA e sem internet, numa pasta temporária")
    d.add_argument("--porta", type=int, default=3155)
    s.add_parser("verificar", help="confere a instalação, sem chamar modelo")
    s.add_parser("senha", help="gera uma senha nova para o painel")
    s.add_parser("situacao", help="mostra os trabalhos")
    f = s.add_parser("falar", help="manda uma mensagem e espera a resposta (com o Jarvis desligado)")
    f.add_argument("texto")
    a = p.parse_args(argv)
    if a.cmd == "demo":
        return demonstracao(a.porta)
    if a.cmd is None:
        p.print_help()
        return 0
    try:
        c = cfg.carregar()
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    if a.cmd == "ligar":
        if not os.path.exists(c.arquivo):
            cfg.salvar(c)
        return ligar(c)
    if a.cmd == "verificar":
        return verificar(c)
    cfg.preparar(c)
    if a.cmd == "senha":
        from .painel.acesso import Acesso
        print(Acesso(Banco(c.banco)).gerar_senha())
        return 0
    if a.cmd == "situacao":
        print(_nucleo(c).texto_situacao(completo=True))
        return 0
    trava = _unico(c)
    n = _nucleo(c)
    antes = n.receber("terminal", "terminal", a.texto)
    vistos = antes
    acabou = False
    while not acabou:
        acabou = not n.ocupado(("terminal", "terminal"))   # antes de ler: a última resposta não se perde
        for m in n.b.todos("SELECT id, texto FROM mensagens WHERE canal='terminal' AND papel='jarvis' AND id>? ORDER BY id", vistos):
            print(m["texto"], flush=True)
            vistos = m["id"]
        pend = n.b.um("SELECT id FROM aprovacoes WHERE canal='terminal' AND estado='pendente' AND tipo='comando'")
        if pend:
            n.decidir(pend["id"], sys.stdin.isatty() and input("[s/N] ").strip().lower() in ("s", "sim"), "terminal")
        time.sleep(0.2)
    trava.close()
    return 0

"""O que é comum às CLIs: ambiente só de assinatura, processo com teto e morte da árvore inteira."""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from dataclasses import dataclass

from .. import config as cfg

TETO_SAIDA = 64 * 1024 * 1024
HOOK = re.compile(r"^\s*\w+ operation blocked by hook\b")
CHAVES = re.compile(r"^(ANTHROPIC_|OPENAI_|OPENROUTER_|AZURE_OPENAI_|CLAUDE_CODE_OAUTH_TOKEN$|CLAUDE_CODE_USE_|CODEX_API_KEY$|JARVIS5_TELEGRAM_TOKEN$)")


class ErroMotor(RuntimeError):
    pass


class Cancelado(Exception):
    pass


@dataclass
class Saida:
    texto: str
    sessao: str | None = None
    entrada: int = 0
    saida: int = 0


@dataclass
class Pedido:
    """Tudo o que uma chamada precisa. `cancelado` é consultado a cada meio segundo."""
    texto: str
    modelo: str = ""
    esforco: str = ""
    sistema: str = ""
    pasta: str = ""
    sessao: str | None = None
    total: bool = False
    memoria: str = ""
    tempo: int = 300
    arquivo_saida: str = ""
    cancelado: object = None
    ao_abrir: object = None


def ambiente(motor: str, c: cfg.Config) -> dict:
    env = {k: v for k, v in os.environ.items() if not CHAVES.match(k)}
    env["PADRAO_AGENTE"] = f"jarvis5-{motor}"
    env["LONGRUN_AVISOS"] = "0"
    env["LONGRUN_PAUSA_TOKENS"] = "0"       # sem isto o hook de sessão fria responde no lugar do agente
    if not env.get("CLAUDE_CONFIG_DIR"):
        env.pop("CLAUDE_CONFIG_DIR", None)
    if motor == "codex":
        casa = cfg.ler_env(c.codex_conta_env).get("CODEX_HOME")
        if casa:
            env["CODEX_HOME"] = os.path.expanduser(casa)
    return env


def inicio_do_processo(pid: int) -> str | None:
    """Marca que distingue este processo de outro que reaproveite o mesmo número."""
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
            return f.read().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return None


def matar_grupo(pid: int, espera: float = 5.0) -> None:
    for sinal, prazo in ((signal.SIGTERM, espera), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(pid, sinal)
        except (ProcessLookupError, PermissionError):
            return
        fim = time.monotonic() + prazo
        while time.monotonic() < fim:
            try:
                os.waitpid(pid, os.WNOHANG)      # filho nosso: recolhe para o grupo sumir
            except (ChildProcessError, OSError):
                pass
            try:
                os.killpg(pid, 0)
            except (ProcessLookupError, PermissionError):
                return
            time.sleep(0.05)


def com_teto(cmd: list, memoria: str) -> list:
    """Escopo systemd próprio: se o agente estourar a memória, morre só ele, nunca o Jarvis."""
    if not memoria or not shutil.which("systemd-run"):
        return cmd
    return ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--description=jarvis5 trabalho",
            "-p", f"MemoryMax={memoria}", "-p", "MemorySwapMax=0", "--", *cmd]


def executar(cmd: list, p: Pedido, env: dict) -> tuple:
    """Roda a CLI com o pedido na entrada. Devolve (código, stdout, fim do stderr). A saída crua vai para arquivo."""
    if p.cancelado and p.cancelado():
        raise Cancelado()
    with tempfile.TemporaryDirectory(prefix="jarvis5-") as tmp:
        arq = p.arquivo_saida or os.path.join(tmp, "saida")
        with open(arq, "wb") as out, open(os.path.join(tmp, "erro"), "w+b") as err, open(os.path.join(tmp, "entrada"), "w+b") as ent:
            os.chmod(arq, 0o600)
            ent.write(p.texto.encode())
            ent.seek(0)
            try:
                proc = subprocess.Popen(com_teto(cmd, p.memoria), stdin=ent, stdout=out, stderr=err, env=env,
                                        cwd=p.pasta or tmp, start_new_session=True)
            except OSError as e:
                raise ErroMotor(f"não consegui abrir {os.path.basename(cmd[0])}: {e}") from e
            try:
                if p.ao_abrir:
                    p.ao_abrir(proc.pid)
                fim = time.monotonic() + p.tempo
                while True:
                    try:
                        rc = proc.wait(timeout=0.5)
                        break
                    except subprocess.TimeoutExpired:
                        pass
                    if p.cancelado and p.cancelado():
                        raise Cancelado()
                    if time.monotonic() > fim:
                        raise ErroMotor(f"{os.path.basename(cmd[0])} passou de {p.tempo} s e foi encerrado")
                    if os.path.getsize(arq) > TETO_SAIDA:
                        raise ErroMotor("a saída passou de 64 MB e o trabalho foi encerrado")
            except BaseException:
                matar_grupo(proc.pid)
                proc.wait()
                raise
            err.seek(0, os.SEEK_END)
            err.seek(max(0, err.tell() - 2000))
            fim_erro = err.read().decode("utf-8", "replace").strip()
        with open(arq, "rb") as f:
            texto = f.read(TETO_SAIDA).decode("utf-8", "replace")
    if rc == -signal.SIGKILL and p.memoria:
        raise ErroMotor(f"o trabalho foi morto, provavelmente por falta de memória (teto {p.memoria})")
    return rc, texto, fim_erro


def achar(variavel: str, programa: str) -> str:
    b = os.environ.get(variavel) or shutil.which(programa)
    if not b:
        raise ErroMotor(f"não achei o `{programa}`: instale e entre com a sua assinatura")
    return b

"""Trava de comandos da pista conversa.

  bloqueado — destrutivo conhecido: nunca roda, nem com OK
  livre     — programa da lista curta, sem caractere de shell, opções conhecidas, só dentro da pasta de trabalho
  aprovar   — todo o resto: pergunta ao dono

O livre é a exceção e roda SEM shell. A lista de destrutivos é rede de apoio: quem protege é o "pergunta sempre".
"""
import os
import re
import shlex
from dataclasses import dataclass, field

LIVRE, APROVAR, BLOQUEADO = "livre", "aprovar", "bloqueado"

# programa → opções curtas aceitas (letras) e longas aceitas. Fora disso, pergunta.
# Ficam de fora de propósito: env, printenv, sort, uniq, tree, find, tee (executam, gravam ou mostram segredo).
LISTA = {
    "ls": ("lahtrS1R", {"--all", "--human-readable"}),
    "cat": ("nb", {"--number"}),
    "head": ("nc0123456789", set()),
    "tail": ("nc0123456789", set()),
    "wc": ("lwcm", {"--lines", "--words"}),
    "grep": ("invcwEFrlHhoABC0123456789", {"--ignore-case", "--count"}),
    "stat": ("", set()),
    "du": ("shacd0123456789", {"--summarize", "--human-readable"}),
}
SEM_CAMINHO = {
    "pwd": "", "whoami": "", "uptime": "p", "free": "hmg", "df": "hT", "uname": "amrs",
}
SHELL = re.compile(r"[;&|<>$`(){}\[\]*?~!#\\\n\r]")

DESTRUTIVOS = [
    (r"\bmkfs(\.\w+)?\b", "formatar disco"),
    (r"\bdd\b.*\bof=/dev/", "escrever direto no disco"),
    (r">\s*/dev/(sd|nvme|hd|mmcblk|vd)", "escrever direto no disco"),
    (r"\b(shutdown|reboot|halt|poweroff)\b", "desligar a máquina"),
    (r":\(\)\s*\{", "comando que trava a máquina"),
    (r"\b(curl|wget)\b[^|]*\|\s*(sudo\s+)?\w*sh\b", "baixar e executar direto"),
    (r"\b(sudo|doas|pkexec)\b", "comando como administrador"),
    (r"\bgit\s+push\b.*(\s-f\b|--force)", "sobrescrever o histórico publicado"),
]
RAIZES = r"(/|/\*|~|~/|~/\*|\$home|\$\{home\}|\$home/\*?|/home|/home/[^/\s]+|/etc|/usr|/var|/boot|/root|/opt|\.\.|\.\./?\*?)/?"
RM = re.compile(r"\brm\b(?P<args>[^;&|\n]*)")


@dataclass
class Veredito:
    classe: str
    motivo: str = ""
    argv: list = field(default_factory=list)     # só no livre


def _rm_grave(texto: str) -> bool:
    for m in RM.finditer(texto):
        partes = m["args"].replace("'", " ").replace('"', " ").split()
        opcoes = [p for p in partes if p.startswith("-")]
        recursivo = any(p in ("--recursive", "--no-preserve-root") or (not p.startswith("--") and "r" in p) for p in opcoes)
        if recursivo and any(re.fullmatch(RAIZES, p) for p in partes if not p.startswith("-")):
            return True
    return False


def _dentro(area: str, caminho: str) -> bool:
    raiz = os.path.realpath(area)
    alvo = os.path.realpath(os.path.join(raiz, caminho))
    return alvo == raiz or alvo.startswith(raiz + os.sep)


def classificar(comando: str, area: str) -> Veredito:
    bruto = (comando or "").strip()
    if not bruto:
        return Veredito(BLOQUEADO, "comando vazio")
    if "\0" in bruto:
        return Veredito(BLOQUEADO, "caractere inválido")
    baixo = re.sub(r"\s+", " ", bruto.lower())
    for padrao, motivo in DESTRUTIVOS:
        if re.search(padrao, baixo):
            return Veredito(BLOQUEADO, motivo)
    if _rm_grave(baixo):
        return Veredito(BLOQUEADO, "apagar pasta do sistema ou a sua pasta pessoal")
    if SHELL.search(bruto):
        return Veredito(APROVAR, "usa recurso do shell")
    try:
        argv = shlex.split(bruto)
    except ValueError:
        return Veredito(APROVAR, "aspas sem fechar")
    if not argv:
        return Veredito(APROVAR, "não entendi o comando")
    prog, args = argv[0], argv[1:]
    if prog in SEM_CAMINHO:
        if all(a.startswith("-") and not a.startswith("--") and set(a[1:]) <= set(SEM_CAMINHO[prog]) and len(a) > 1 for a in args):
            return Veredito(LIVRE, "só leitura", argv)
        return Veredito(APROVAR, f"{prog} com opção que não conheço")
    if prog not in LISTA:
        return Veredito(APROVAR, f"'{prog}' não está na lista de só leitura")
    curtas, longas = LISTA[prog]
    fim_opcoes = False
    for a in args:
        if not fim_opcoes and a == "--":
            fim_opcoes = True
        elif not fim_opcoes and a.startswith("--"):
            if a not in longas:
                return Veredito(APROVAR, f"{prog} com opção que não conheço ({a})")
        elif not fim_opcoes and a.startswith("-") and len(a) > 1:
            if not set(a[1:]) <= set(curtas):
                return Veredito(APROVAR, f"{prog} com opção que não conheço ({a})")
        elif not _dentro(area, a):
            return Veredito(APROVAR, "lê fora da pasta de trabalho")
    return Veredito(LIVRE, "só leitura", argv)


SEGREDOS = [
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}\b|\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)"),
]


def redigir(texto: str) -> str:
    """Tira chave e senha conhecidas do que vai para o chat, o banco e o painel."""
    for r in SEGREDOS:
        texto = r.sub("[segredo escondido]", texto)
    return texto

"""Configuração: um JSON na pasta do Jarvis (JARVIS5_HOME, padrão ~/.jarvis5).

Segredo não entra aqui: o token do Telegram fica em segredos.env (só você lê) ou em JARVIS5_TELEGRAM_TOKEN.
Modelo também não: a configuração guarda o NÍVEL, e o modelo de cada nível vem do modelos.env.
"""
import json
import os
import re
import shutil
import threading
from dataclasses import asdict, dataclass, field, fields

MOTORES = ("claude", "codex", "falso")
NIVEIS = ("SUPER", "TOPO", "EXECUTOR", "MENOR")
PERMISSOES = ("padrao", "total")
# o que o painel pode mudar; o resto só editando o arquivo na máquina
PELO_PAINEL = ("conversa_motor", "conversa_nivel", "conversa_reserva", "trabalho_motor", "trabalho_nivel", "trabalho_reserva")


def pasta_home() -> str:
    return os.path.abspath(os.path.expanduser(os.environ.get("JARVIS5_HOME") or "~/.jarvis5"))


@dataclass
class Config:
    nome: str = "Jarvis"
    dono: str = ""
    # pista conversa: o modelo pensa, o Jarvis executa
    conversa_motor: str = "claude"
    conversa_nivel: str = "MENOR"
    conversa_reserva: str = ""
    max_rodadas: int = 6
    tempo_comando: int = 60
    tempo_conversa: int = 300
    # pista trabalho: a CLI completa
    trabalho_motor: str = "claude"
    trabalho_nivel: str = "EXECUTOR"
    trabalho_reserva: str = ""
    trabalho_permissao: str = "padrao"      # padrao = as permissões da sua CLI | total = sem perguntar nada
    trabalho_pasta: str = ""                # vazio = <home>/area
    trabalho_memoria: str = "16G"           # teto do agente (systemd-run); vazio = sem teto
    trabalhos_juntos: int = 1
    tempo_trabalho: int = 3 * 3600
    # canais
    painel_endereco: str = "127.0.0.1"
    painel_porta: int = 3155
    painel_hosts: list = field(default_factory=list)   # nomes extras aceitos no cabeçalho Host
    telegram_donos: list = field(default_factory=list)
    telegram_url: str = "https://api.telegram.org"
    # fontes da máquina
    modelos_env: str = "~/.config/inema/modelos.env"
    codex_conta_env: str = "~/.config/inema/codex-conta.env"

    def validar(self) -> list:
        e = []
        for k in ("conversa_motor", "trabalho_motor"):
            if getattr(self, k) not in MOTORES:
                e.append(f"{k} deve ser um de {', '.join(MOTORES)}")
        for k in ("conversa_reserva", "trabalho_reserva"):
            if getattr(self, k) not in ("",) + MOTORES:
                e.append(f"{k} deve ficar vazio ou ser um de {', '.join(MOTORES)}")
        for k in ("conversa_nivel", "trabalho_nivel"):
            if getattr(self, k) not in NIVEIS:
                e.append(f"{k} deve ser um de {', '.join(NIVEIS)}")
        if self.trabalho_permissao not in PERMISSOES:
            e.append(f"trabalho_permissao deve ser um de {', '.join(PERMISSOES)}")
        for k, a, b in (("max_rodadas", 1, 20), ("tempo_comando", 1, 3600), ("tempo_conversa", 10, 3600),
                        ("tempo_trabalho", 60, 86400), ("trabalhos_juntos", 1, 4), ("painel_porta", 0, 65535)):
            v = getattr(self, k)
            if not isinstance(v, int) or isinstance(v, bool) or not a <= v <= b:
                e.append(f"{k} deve ser um número entre {a} e {b}")
        if self.trabalho_memoria and not re.fullmatch(r"\d+[KMGT]?", self.trabalho_memoria):
            e.append("trabalho_memoria deve ser algo como 16G")
        for k in ("telegram_donos", "painel_hosts"):
            if not isinstance(getattr(self, k), list):
                e.append(f"{k} deve ser uma lista")
        return e

    home = property(lambda s: pasta_home())
    arquivo = property(lambda s: os.path.join(s.home, "config.json"))
    banco = property(lambda s: os.path.join(s.home, "jarvis5.db"))
    area = property(lambda s: os.path.join(s.home, "area"))
    anexos = property(lambda s: os.path.join(s.home, "anexos"))
    saidas = property(lambda s: os.path.join(s.home, "saidas"))
    identidade = property(lambda s: os.path.join(s.home, "identidade"))
    segredos = property(lambda s: os.path.join(s.home, "segredos.env"))

    @property
    def pasta_trabalho(self) -> str:
        return os.path.abspath(os.path.expanduser(self.trabalho_pasta)) if self.trabalho_pasta else self.area


_trava = threading.Lock()


def carregar() -> Config:
    c = Config()
    if os.path.isfile(c.arquivo):
        with open(c.arquivo, encoding="utf-8") as f:
            dados = json.load(f)
        nomes = {x.name for x in fields(Config)}
        for k, v in dados.items():
            if k in nomes:
                setattr(c, k, v)
    erros = c.validar()
    if erros:
        raise ValueError(f"{c.arquivo}: " + "; ".join(erros))
    return c


def salvar(c: Config) -> None:
    erros = c.validar()
    if erros:
        raise ValueError("; ".join(erros))
    os.makedirs(c.home, mode=0o700, exist_ok=True)
    gravar_atomico(c.arquivo, json.dumps(asdict(c), ensure_ascii=False, indent=2) + "\n")


def mudar(c: Config, novos: dict) -> list:
    """Muda pelo painel ou por comando: só os campos liberados, tudo ou nada. Devolve o que mudou."""
    with _trava:
        fora = [k for k in novos if k not in PELO_PAINEL]
        if fora:
            raise ValueError("só dá para mudar no arquivo da máquina: " + ", ".join(sorted(fora)))
        teste = Config(**{**asdict(c), **novos})
        if teste.validar():
            raise ValueError("; ".join(teste.validar()))
        mudou = [k for k, v in novos.items() if getattr(c, k) != v]
        salvar(teste)
        for k in mudou:
            setattr(c, k, novos[k])
        return mudou


def gravar_atomico(caminho: str, texto: str, modo: int = 0o600) -> None:
    tmp = f"{caminho}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, modo)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texto)
    os.chmod(tmp, modo)                   # o umask pode ter tirado parte do modo pedido
    os.replace(tmp, caminho)


def preparar(c: Config) -> None:
    os.makedirs(c.home, mode=0o700, exist_ok=True)
    for p in (c.area, c.anexos, c.saidas, c.identidade):
        os.makedirs(p, mode=0o700, exist_ok=True)
    modelos = os.path.join(os.path.dirname(__file__), "identidade")
    for nome in ("ALMA.md", "DONO.md"):
        destino = os.path.join(c.identidade, nome)
        if not os.path.exists(destino):
            shutil.copy(os.path.join(modelos, nome), destino)


def ler_env(caminho: str) -> dict:
    """KEY=valor por linha; comentário e linha torta são ignorados."""
    saida = {}
    try:
        with open(os.path.expanduser(caminho), encoding="utf-8") as f:
            for linha in f:
                m = re.match(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]*)=(.*)$", linha.rstrip("\n"))
                if m:
                    saida[m.group(1)] = m.group(2).strip().strip("'\"")
    except OSError:
        pass
    return saida


def modelo_do_nivel(c: Config, motor: str, nivel: str) -> tuple:
    """(modelo, esforço) do modelos.env. SUPER vazio herda TOPO. Vazio = o padrão da própria CLI."""
    v = ler_env(c.modelos_env)
    base = f"INEMA_{motor.upper()}_"
    if nivel == "SUPER" and not v.get(base + "SUPER"):
        nivel = "TOPO"
    return v.get(base + nivel, ""), v.get(f"{base}{nivel}_EFFORT", "")


def token_telegram(c: Config) -> str:
    return os.environ.get("JARVIS5_TELEGRAM_TOKEN") or ler_env(c.segredos).get("JARVIS5_TELEGRAM_TOKEN", "")

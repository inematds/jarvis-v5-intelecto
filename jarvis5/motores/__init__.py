"""Os cérebros. Cada um sabe duas coisas: `pensar` (só devolve texto) e `trabalhar` (a CLI completa)."""
from .base import ErroMotor, Saida  # noqa: F401


def criar(nome: str):
    if nome == "claude":
        from .claude import Claude
        return Claude()
    if nome == "codex":
        from .codex import Codex
        return Codex()
    if nome == "falso":
        from .falso import Falso
        return Falso()
    raise ErroMotor(f"motor desconhecido: {nome}")

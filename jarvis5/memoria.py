"""Memória de longo prazo: SQLite com busca FTS5, sem duplicar, acha sem acento."""
import re

from .trava import redigir

VAZIAS = set("a o as os de do da dos das e é que qual quais meu minha um uma em no na para por com se me eu você the is my what".split())
LEMBRETE = re.compile(r"^(?:lembre|lembra|lembre-se|guarde|guarda|anote|anota)(?:\s+(?:aí|isso|de))?(?:\s*:\s*|\s+que\s+)(?P<fato>.+)$", re.I | re.S)


def _chave(t: str) -> str:
    return " ".join(t.lower().split())


def fato_direto(texto: str):
    """'lembre que X' é guardado aqui, sem depender do modelo. Pergunta não é pedido."""
    m = LEMBRETE.match(texto.strip())
    if not m or texto.rstrip().endswith("?"):
        return None
    f = m["fato"].strip().rstrip(".!")
    return f[0].upper() + f[1:] if len(f) >= 3 else None


class Memorias:
    def __init__(self, banco):
        self.b = banco

    def salvar(self, texto: str, origem: str = "dono") -> int:
        texto = redigir(texto.strip())
        if not texto:
            raise ValueError("memória vazia")
        if len(texto) > 4000:
            raise ValueError("memória grande demais (máximo 4.000 letras)")
        with self.b.tx():
            r = self.b.um("SELECT id FROM memorias WHERE chave=?", _chave(texto))
            if r:
                return r["id"]
            return self.b.rodar("INSERT INTO memorias(texto, chave, origem, em) VALUES (?,?,?,?)", texto, _chave(texto), origem, self.b.agora()).lastrowid

    def corrigir(self, id_: int, texto: str) -> bool:
        texto = redigir(texto.strip())
        if not texto or len(texto) > 4000:
            raise ValueError("a memória precisa ter entre 1 e 4.000 letras")
        with self.b.tx():
            if self.b.um("SELECT 1 FROM memorias WHERE chave=? AND id<>?", _chave(texto), id_):
                raise ValueError("já existe uma memória igual a essa")
            return self.b.rodar("UPDATE memorias SET texto=?, chave=?, em=? WHERE id=?", texto, _chave(texto), self.b.agora(), id_).rowcount == 1

    def esquecer(self, id_: int) -> bool:
        return self.b.rodar("DELETE FROM memorias WHERE id=?", id_).rowcount == 1

    def buscar(self, texto: str, limite: int = 5) -> list:
        termos = [t for t in re.findall(r"\w+", texto.lower()) if t not in VAZIAS and len(t) > 1][:20]
        if not termos:
            return []
        q = " OR ".join(f'"{t}"' for t in termos)
        return self.b.todos("SELECT m.* FROM memorias_fts f JOIN memorias m ON m.id=f.rowid WHERE memorias_fts MATCH ? ORDER BY bm25(memorias_fts) LIMIT ?", q, limite)

    def listar(self, limite: int = 200) -> list:
        return self.b.todos("SELECT * FROM memorias ORDER BY id DESC LIMIT ?", limite)

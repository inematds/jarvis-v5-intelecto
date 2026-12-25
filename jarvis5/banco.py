"""SQLite: uma conexão por linha de execução, WAL, e migração com soma de conferência."""
import contextlib
import hashlib
import json
import os
import sqlite3
import threading
import time

from .trava import redigir

MIGRACOES = [
    ("base", """
CREATE TABLE mensagens (
  id INTEGER PRIMARY KEY AUTOINCREMENT, canal TEXT NOT NULL, chat TEXT NOT NULL,
  papel TEXT NOT NULL,                -- dono | jarvis
  texto TEXT NOT NULL, anexos TEXT NOT NULL DEFAULT '[]',
  trabalho INTEGER, estado TEXT NOT NULL DEFAULT 'ok',   -- recebida | comando | ok | a_enviar
  externo TEXT,                       -- número da mensagem no canal: a mesma nunca entra duas vezes
  partes INTEGER NOT NULL DEFAULT 0,  -- quantas partes já chegaram: o reenvio segue daí
  tentativas INTEGER NOT NULL DEFAULT 0, tentar_em REAL NOT NULL DEFAULT 0,
  em REAL NOT NULL);
CREATE INDEX i_msg_enviar ON mensagens(estado, tentar_em);
CREATE UNIQUE INDEX i_msg_externo ON mensagens(canal, externo) WHERE externo IS NOT NULL;
CREATE INDEX i_msg ON mensagens(canal, chat, id);
CREATE TABLE trabalhos (
  id INTEGER PRIMARY KEY AUTOINCREMENT, canal TEXT NOT NULL, chat TEXT NOT NULL,
  pedido TEXT NOT NULL, origem TEXT NOT NULL,            -- dono | modelo | rotina
  estado TEXT NOT NULL, motor TEXT NOT NULL DEFAULT '', nivel TEXT NOT NULL DEFAULT '', modelo TEXT NOT NULL DEFAULT '',
  prioridade INTEGER NOT NULL DEFAULT 0, disponivel REAL NOT NULL DEFAULT 0,
  continua INTEGER, sessao TEXT, sessao_motor TEXT, parou_no_meio INTEGER NOT NULL DEFAULT 0,
  pid INTEGER, pid_inicio TEXT, espera TEXT, resultado TEXT, erro TEXT,
  criado REAL NOT NULL, iniciado REAL, terminado REAL, entregue REAL);
CREATE INDEX i_trab ON trabalhos(estado, disponivel, prioridade DESC, id);
CREATE TABLE aprovacoes (
  id INTEGER PRIMARY KEY AUTOINCREMENT, canal TEXT NOT NULL, chat TEXT NOT NULL,
  tipo TEXT NOT NULL,                 -- comando | trabalho
  texto TEXT NOT NULL, motivo TEXT NOT NULL DEFAULT '', trabalho INTEGER,
  estado TEXT NOT NULL DEFAULT 'pendente',               -- pendente | sim | nao | expirou
  criada REAL NOT NULL, decidida REAL, por TEXT);
CREATE TABLE memorias (
  id INTEGER PRIMARY KEY AUTOINCREMENT, texto TEXT NOT NULL, chave TEXT NOT NULL UNIQUE,
  origem TEXT NOT NULL DEFAULT 'dono', em REAL NOT NULL);
CREATE VIRTUAL TABLE memorias_fts USING fts5(texto, content='memorias', content_rowid='id', tokenize='unicode61 remove_diacritics 2');
CREATE TRIGGER mem_i AFTER INSERT ON memorias BEGIN INSERT INTO memorias_fts(rowid, texto) VALUES (new.id, new.texto); END;
CREATE TRIGGER mem_d AFTER DELETE ON memorias BEGIN INSERT INTO memorias_fts(memorias_fts, rowid, texto) VALUES ('delete', old.id, old.texto); END;
CREATE TRIGGER mem_u AFTER UPDATE OF texto ON memorias BEGIN
  INSERT INTO memorias_fts(memorias_fts, rowid, texto) VALUES ('delete', old.id, old.texto);
  INSERT INTO memorias_fts(rowid, texto) VALUES (new.id, new.texto); END;
CREATE TABLE rotinas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL, tipo TEXT NOT NULL,   -- lembrete | trabalho
  texto TEXT NOT NULL, quando TEXT NOT NULL, canal TEXT NOT NULL, chat TEXT NOT NULL,
  ligada INTEGER NOT NULL DEFAULT 1, proxima REAL, ultima REAL, ultimo_resultado TEXT, criada REAL NOT NULL);
CREATE TABLE chamadas (
  id INTEGER PRIMARY KEY AUTOINCREMENT, em REAL NOT NULL, pista TEXT NOT NULL, motor TEXT NOT NULL, modelo TEXT NOT NULL,
  trabalho INTEGER, entrada INTEGER NOT NULL DEFAULT 0, saida INTEGER NOT NULL DEFAULT 0, segundos REAL NOT NULL, ok INTEGER NOT NULL, erro TEXT);
CREATE TABLE eventos (id INTEGER PRIMARY KEY AUTOINCREMENT, em REAL NOT NULL, tipo TEXT NOT NULL, dados TEXT NOT NULL);
CREATE TABLE interruptores (alvo TEXT PRIMARY KEY, motivo TEXT NOT NULL, em REAL NOT NULL);
CREATE TABLE entregas (canal TEXT NOT NULL, chat TEXT NOT NULL, msg TEXT NOT NULL, trabalho INTEGER NOT NULL, PRIMARY KEY (canal, chat, msg));
CREATE TABLE sessoes_painel (resumo TEXT PRIMARY KEY, criada REAL NOT NULL, vista REAL NOT NULL, aparelho TEXT NOT NULL DEFAULT '');
CREATE TABLE prefs (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
"""),
]


def _limpar(v):
    """Tira segredo valor por valor: no JSON pronto, a quebra de linha vira \\n e a chave escapa do padrão."""
    if isinstance(v, dict):
        return {k: _limpar(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_limpar(x) for x in v]
    return v if v is None or isinstance(v, (bool, int, float)) else redigir(str(v))


class Banco:
    def __init__(self, caminho: str, agora=time.time, migracoes=None):
        self.caminho = caminho
        self.agora = agora
        self._local = threading.local()
        os.makedirs(os.path.dirname(os.path.abspath(caminho)), mode=0o700, exist_ok=True)
        self._migrar(MIGRACOES if migracoes is None else migracoes)
        os.chmod(caminho, 0o600)

    @property
    def db(self) -> sqlite3.Connection:
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.caminho, timeout=15, isolation_level=None)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.c = c
        return c

    def _migrar(self, migracoes) -> None:
        self.db.execute("CREATE TABLE IF NOT EXISTS migracoes (n INTEGER PRIMARY KEY, nome TEXT, soma TEXT, em REAL)")
        feitas = {r["n"]: r["soma"] for r in self.db.execute("SELECT n, soma FROM migracoes")}
        for n, (nome, sql) in enumerate(migracoes, 1):
            soma = hashlib.sha256(sql.encode()).hexdigest()
            if n in feitas:
                if feitas[n] != soma:
                    raise RuntimeError(f"migração {n} ({nome}) mudou depois de aplicada: crie outra em vez de editar")
                continue
            # executescript faz COMMIT antes: a transação vai dentro do próprio script
            self.db.executescript(f"BEGIN IMMEDIATE;{sql};INSERT INTO migracoes VALUES ({n}, '{nome}', '{soma}', {self.agora()});COMMIT;")

    @contextlib.contextmanager
    def tx(self):
        db = self.db
        if db.in_transaction:      # já dentro de uma: participa dela
            yield db
            return
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    def um(self, sql: str, *args):
        r = self.db.execute(sql, args).fetchone()
        return dict(r) if r else None

    def todos(self, sql: str, *args) -> list:
        return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    def rodar(self, sql: str, *args) -> sqlite3.Cursor:
        return self.db.execute(sql, args)

    # ---- registro do que aconteceu
    def evento(self, tipo: str, **dados) -> None:
        self.rodar("INSERT INTO eventos(em, tipo, dados) VALUES (?,?,?)", self.agora(), tipo, json.dumps(_limpar(dados), ensure_ascii=False, default=str))

    def limpar_antigos(self, dias: int = 90) -> int:
        corte = self.agora() - dias * 86400
        return self.rodar("DELETE FROM eventos WHERE em < ?", corte).rowcount

    def pref(self, chave: str, padrao: str = "") -> str:
        r = self.um("SELECT valor FROM prefs WHERE chave=?", chave)
        return r["valor"] if r else padrao

    def por_pref(self, chave: str, valor: str) -> None:
        self.rodar("INSERT INTO prefs VALUES (?,?) ON CONFLICT(chave) DO UPDATE SET valor=excluded.valor", chave, valor)

    # ---- interruptores: sobrevivem ao reinício
    def parado(self, alvo: str):
        """Motivo da parada, ou None. 'tudo' para qualquer alvo."""
        r = self.um("SELECT motivo FROM interruptores WHERE alvo IN ('tudo', ?) ORDER BY alvo='tudo' DESC", alvo)
        return r["motivo"] if r else None

"""Senha e sessões do painel. A senha existe sempre, até em 127.0.0.1: outra página aberta no navegador também chega lá."""
import hashlib
import hmac
import os
import secrets
import threading
import time

VALIDADE_S = 30 * 86400
N, R, P = 2 ** 15, 8, 1


def _derivar(senha: str, sal: bytes) -> bytes:
    return hashlib.scrypt(senha.encode(), salt=sal, n=N, r=R, p=P, maxmem=128 * N * R * 2, dklen=32)


class Acesso:
    def __init__(self, banco):
        self.b = banco
        self._erros = []
        self._trava = threading.Lock()

    def tem_senha(self) -> bool:
        return bool(self.b.pref("painel_senha"))

    def por_senha(self, senha: str) -> None:
        if len(senha) < 10:
            raise ValueError("a senha precisa de pelo menos 10 letras")
        sal = os.urandom(16)
        with self.b.tx():
            self.b.por_pref("painel_senha", f"{sal.hex()}:{_derivar(senha, sal).hex()}")
            self.b.rodar("DELETE FROM sessoes_painel")       # trocar a senha desconecta todo mundo

    def gerar_senha(self) -> str:
        s = "-".join(secrets.token_hex(2) for _ in range(4))
        self.por_senha(s)
        return s

    def entrar(self, senha: str, aparelho: str = ""):
        """Devolve o segredo da sessão, None (senha errada) ou levanta PermissionError (tentativas demais)."""
        with self._trava:
            agora = time.monotonic()
            self._erros = [e for e in self._erros if agora - e < 300]
            if len(self._erros) >= 6:
                raise PermissionError("Muitas tentativas. Espere 5 minutos.")
            self._erros.append(agora)          # conta antes de conferir: tentativas juntas não furam o limite
        gravada = self.b.pref("painel_senha")
        sal, _, certo = gravada.partition(":")
        if not certo or not hmac.compare_digest(_derivar(senha[:200], bytes.fromhex(sal)), bytes.fromhex(certo)):
            self.b.evento("painel_senha_errada", aparelho=aparelho[:120])
            return None
        segredo, em = secrets.token_urlsafe(32), self.b.agora()
        with self.b.tx():
            if self.b.pref("painel_senha") != gravada:      # trocaram a senha enquanto esta era conferida
                return None
            self.b.rodar("DELETE FROM sessoes_painel WHERE vista<?", em - VALIDADE_S)
            self.b.rodar("INSERT INTO sessoes_painel VALUES (?,?,?,?)", self._resumo(segredo), em, em, aparelho[:120])
        with self._trava:
            self._erros.clear()
        self.b.evento("painel_entrou", aparelho=aparelho[:120])
        return segredo

    @staticmethod
    def _resumo(segredo: str) -> str:
        return hashlib.sha256(segredo.encode()).hexdigest()

    def vale(self, segredo: str) -> bool:
        if not segredo:
            return False
        em = self.b.agora()
        r = self.b.um("SELECT vista FROM sessoes_painel WHERE resumo=?", self._resumo(segredo))
        if not r or em - r["vista"] > VALIDADE_S:
            return False
        if em - r["vista"] > 3600:
            self.b.rodar("UPDATE sessoes_painel SET vista=? WHERE resumo=?", em, self._resumo(segredo))
        return True

    def sair(self, segredo: str) -> None:
        self.b.rodar("DELETE FROM sessoes_painel WHERE resumo=?", self._resumo(segredo or ""))

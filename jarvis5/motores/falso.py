"""Motor de mentira, para a demonstração e os testes: não abre programa nem usa internet."""
import json
import re
import time

from .base import Cancelado, ErroMotor, Pedido, Saida


class Falso:
    nome = "falso"
    demora = 6.0          # segundos que um trabalho de mentira leva

    def conferir_login(self, env: dict) -> str:
        return "motor de demonstração"

    def pensar(self, p: Pedido, env: dict) -> Saida:
        conversa = json.loads(p.texto.split("\n", 1)[1].rsplit("\n\n", 1)[0])
        ultima = conversa[-1]
        if ultima["papel"] == "resultado_ferramenta":
            return self._diz(f"Resultado: {ultima['texto'][:600]}")
        t = next(m["texto"] for m in reversed(conversa) if m["papel"] == "dono")
        if any(m["papel"] == "aviso" and "guardado" in m["texto"] for m in conversa):
            return self._diz("Guardei.")
        m = re.match(r"rode?:?\s+(.+)", t, re.I | re.S)
        if m:
            return self._usa("rodar_comando", comando=m[1])
        m = re.match(r"proponha:?\s+(.+)", t, re.I | re.S)
        if m:
            return self._usa("abrir_trabalho", pedido=m[1])
        if re.search(r"\b(qual|quando|quem|lembra)\b", t, re.I):
            return self._usa("buscar_memoria", texto=t)
        return self._diz(f"(demonstração) Recebi: {t}")

    def trabalhar(self, p: Pedido, env: dict) -> Saida:
        fim = time.monotonic() + self.demora
        while time.monotonic() < fim:
            if p.cancelado and p.cancelado():
                raise Cancelado()
            time.sleep(0.05)
        if "falhe" in p.texto.rsplit("[Pedido", 1)[-1].lower():
            raise ErroMotor("falha de demonstração")
        return Saida("(demonstração) Trabalho feito. Num uso real, aqui vem a resposta do Claude Code ou do Codex.", p.sessao or "sessao-falsa", 1200, 80)

    @staticmethod
    def _diz(t: str) -> Saida:
        return Saida(json.dumps({"texto": t, "chamadas": []}, ensure_ascii=False), None, 100, 20)

    @staticmethod
    def _usa(nome: str, **args) -> Saida:
        return Saida(json.dumps({"texto": "", "chamadas": [{"nome": nome, "args": args}]}, ensure_ascii=False), None, 100, 20)

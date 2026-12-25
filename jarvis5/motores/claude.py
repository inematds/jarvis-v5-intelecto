"""Claude Code pela assinatura."""
import json
import os
import subprocess
import tempfile
import time

from .. import cota
from .base import HOOK, ErroMotor, Pedido, Saida, achar, executar


class Claude:
    nome = "claude"
    _login = {}

    def conferir_login(self, env: dict) -> str:
        """Só passa login do claude.ai. Não chama modelo."""
        try:
            r = subprocess.run([achar("JARVIS5_CLAUDE_BIN", "claude"), "auth", "status", "--json"], capture_output=True,
                               text=True, timeout=60, env=env, stdin=subprocess.DEVNULL)
            d = json.loads(r.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            raise ErroMotor(f"não consegui conferir o login do claude: {e}") from e
        if not isinstance(d, dict) or not d.get("loggedIn"):
            raise ErroMotor("o claude não está logado: rode `claude` uma vez e entre com a sua conta")
        if d.get("authMethod") != "claude.ai" or d.get("apiProvider", "firstParty") != "firstParty":
            raise ErroMotor("o claude não está logado pela assinatura: rode `claude auth login` e entre pelo claude.ai")
        return f"assinatura {d.get('subscriptionType') or 'claude.ai'}"

    def _garantir(self, env: dict) -> str:
        conta = env.get("CLAUDE_CONFIG_DIR", "")
        if time.monotonic() - self._login.get(conta, -9e9) > 3600:
            self.conferir_login(env)
            self._login[conta] = time.monotonic()
        return achar("JARVIS5_CLAUDE_BIN", "claude")

    def pensar(self, p: Pedido, env: dict) -> Saida:
        """Ferramentas, MCP, hooks, skills e sessão desligados: a CLI só devolve texto."""
        b = self._garantir(env)
        with tempfile.TemporaryDirectory(prefix="jarvis5-") as tmp:
            arq = os.path.join(tmp, "sistema.txt")
            with open(arq, "w", encoding="utf-8") as f:
                f.write(p.sistema)
            cmd = [b, "-p", "--output-format", "json", "--tools", "", "--strict-mcp-config", "--no-session-persistence",
                   "--setting-sources", "", "--safe-mode", "--disable-slash-commands", "--system-prompt-file", arq, *self._modelo(p)]
            return self._rodar(cmd, p, env)

    def trabalhar(self, p: Pedido, env: dict) -> Saida:
        """A CLI completa, com as regras e as skills da conta."""
        cmd = [self._garantir(env), "-p", "--output-format", "json", *self._modelo(p)]
        if p.total:
            cmd.append("--dangerously-skip-permissions")
        if p.sessao:
            cmd += ["--resume", p.sessao]
        return self._rodar(cmd, p, env)

    @staticmethod
    def _modelo(p: Pedido) -> list:
        return [*(["--model", p.modelo] if p.modelo else []), *(["--effort", p.esforco] if p.esforco else [])]

    def _rodar(self, cmd: list, p: Pedido, env: dict) -> Saida:
        t0 = time.monotonic()
        rc, out, err = executar(cmd, p, env)
        try:
            d = json.loads(out)
        except ValueError:
            d = None
        if isinstance(d, list):                      # algumas versões devolvem a lista de eventos
            d = next((x for x in reversed(d) if isinstance(x, dict) and x.get("type") == "result"), None)
        agora = time.time()
        ate = cota.recusa_claude(d, agora)
        if ate:
            cota.registrar("claude", env, ate, agora)
            raise cota.SemCota("claude", ate, comecou=(d.get("num_turns") or 0) > 1 or time.monotonic() - t0 > 60, sessao=d.get("session_id"))
        texto = str(d.get("result") or "") if isinstance(d, dict) else ""
        if HOOK.match(texto or out):
            raise ErroMotor("um hook da máquina barrou o pedido antes de começar")
        if not isinstance(d, dict):
            raise ErroMotor(f"o claude saiu com código {rc} sem resposta: {(err or out).strip()[-400:]}")
        if rc != 0 or d.get("is_error"):
            raise ErroMotor(f"o claude falhou ({d.get('subtype') or rc}): {(texto or err)[:400]}")
        if not texto.strip():
            raise ErroMotor("o claude terminou sem resposta")
        u = d.get("usage") or {}
        negadas = [str(x.get("tool_name")) for x in d.get("permission_denials") or [] if isinstance(x, dict)]
        if negadas:       # sem isto, um trabalho barrado pela permissão sairia como "pronto" sem aviso
            texto += f"\n\n⚠️ A CLI negou {len(negadas)} ação(ões) por falta de permissão ({', '.join(sorted(set(negadas)))}). Confira o que ficou de fora."
        return Saida(texto.strip(), d.get("session_id"), sum(u.get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")), u.get("output_tokens") or 0)

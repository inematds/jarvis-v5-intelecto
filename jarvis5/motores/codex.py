"""Codex pela assinatura do ChatGPT."""
import json
import os
import time

from .. import cota
from .base import HOOK, ErroMotor, Pedido, Saida, achar, executar

DESLIGAR = ("shell_tool", "unified_exec", "hooks", "apps", "plugins", "browser_use", "browser_use_external", "computer_use",
            "image_generation", "multi_agent", "view_image", "in_app_browser", "skill_search", "goals")


class Codex:
    nome = "codex"

    def conferir_login(self, env: dict) -> str:
        casa = env.get("CODEX_HOME") or os.path.expanduser("~/.codex")
        try:
            with open(os.path.join(casa, "auth.json"), encoding="utf-8") as f:
                modo = json.load(f).get("auth_mode")
        except (OSError, ValueError, AttributeError):
            modo = None
        if modo != "chatgpt":
            raise ErroMotor("o codex não está logado pela assinatura: rode `codex login` e entre com o ChatGPT")
        return "assinatura ChatGPT"

    def _base(self, p: Pedido, env: dict) -> list:
        self.conferir_login(env)
        cmd = [achar("JARVIS5_CODEX_BIN", "codex"), "exec"]
        if p.sessao:
            cmd.append("resume")
        cmd += ["--skip-git-repo-check", "--json", "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"', "-c", 'approval_policy="never"']
        if p.modelo:
            cmd += ["-m", p.modelo]
        if p.esforco:
            cmd += ["-c", f'model_reasoning_effort="{p.esforco}"']
        return cmd

    def pensar(self, p: Pedido, env: dict) -> Saida:
        cmd = self._base(p, env) + ["--ephemeral", "--ignore-user-config", "--ignore-rules", "-c", 'sandbox_mode="read-only"',
                                    "-c", 'web_search="disabled"', "-c", "project_doc_max_bytes=0"]
        for f in DESLIGAR:
            cmd += ["--disable", f]
        p.texto = f"{p.sistema}\n\n---\n\n{p.texto}"
        return self._rodar(cmd + ["-"], p, env)

    def trabalhar(self, p: Pedido, env: dict) -> Saida:
        modo = "danger-full-access" if p.total else "workspace-write"
        return self._rodar(self._base(p, env) + ["-c", f'sandbox_mode="{modo}"', *([p.sessao] if p.sessao else []), "-"], p, env)

    def _rodar(self, cmd: list, p: Pedido, env: dict) -> Saida:
        rc, out, err = executar(cmd, p, env)
        texto, sessao, falha, codigo, fim, agiu, uso = "", p.sessao, "", None, False, False, {}
        for linha in out.splitlines():
            try:
                e = json.loads(linha)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            tipo = str(e.get("type"))
            item = e.get("item") or {}
            agiu |= tipo.startswith("item.")
            if tipo == "thread.started":
                sessao = e.get("thread_id") or sessao
            elif tipo == "item.completed" and item.get("type") == "agent_message":
                texto = item.get("text") or ""
            elif tipo == "turn.completed":
                fim, uso = True, e.get("usage") or {}
            elif tipo in ("turn.failed", "error"):
                er = e.get("error") if isinstance(e.get("error"), dict) else {}
                falha = str(er.get("message") or e.get("message") or "").strip() or falha
                codigo = er.get("code") or e.get("code") or codigo
        agora = time.time()
        if not fim:
            ate = cota.recusa_codex(falha, codigo, agora)
            if ate:
                cota.registrar("codex", env, ate, agora)
                raise cota.SemCota("codex", ate, comecou=agiu, sessao=sessao)
        if HOOK.match(texto):
            raise ErroMotor("um hook da máquina barrou o pedido antes de começar")
        if not fim or rc != 0 or not texto.strip():
            raise ErroMotor(f"o codex falhou: {(falha or err or 'terminou sem resposta')[-400:]}")
        return Saida(texto.strip(), sessao, uso.get("input_tokens") or 0, uso.get("output_tokens") or 0)

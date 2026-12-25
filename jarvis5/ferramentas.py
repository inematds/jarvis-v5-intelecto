"""As 9 ferramentas da pista conversa. Todas recebem `onde` (canal, chat): nada age fora da conversa de quem pediu."""
import os
import subprocess

from . import rotinas as rot
from .config import gravar_atomico
from .trava import APROVAR, BLOQUEADO, LIVRE, _dentro, classificar, redigir

MAX = 12_000


def _obj(**props) -> dict:
    return {"type": "object", "properties": {k: {"type": t, "description": d} for k, (t, d) in props.items()}, "required": list(props)}


class Ferramentas:
    def __init__(self, nucleo):
        self.n = nucleo
        self.c = nucleo.c
        self.tabela = {
            "lembrar": (self.lembrar, "Guarda um fato sobre o dono ou a vida dele, para sempre.", _obj(fato=("string", "o fato, numa frase completa"))),
            "buscar_memoria": (self.buscar_memoria, "Procura nos fatos guardados.", _obj(texto=("string", "palavras para procurar"))),
            "listar_arquivos": (self.listar_arquivos, "Lista uma pasta dentro da área do Jarvis.", _obj(pasta=("string", "caminho relativo; . é a raiz"))),
            "ler_arquivo": (self.ler_arquivo, "Lê um arquivo de texto da área do Jarvis.", _obj(caminho=("string", "caminho relativo"))),
            "escrever_arquivo": (self.escrever_arquivo, "Cria ou substitui um arquivo de texto na área do Jarvis.", _obj(caminho=("string", "caminho relativo"), texto=("string", "conteúdo inteiro"))),
            "rodar_comando": (self.rodar_comando, "Roda um comando na área do Jarvis. O que não for só leitura pede o OK do dono.", _obj(comando=("string", "o comando"))),
            "criar_lembrete": (self.criar_lembrete, "Marca um lembrete para o dono.", {"type": "object", "required": ["texto", "quando"], "properties": {
                "texto": {"type": "string"}, "quando": {"type": "object", "description": 'uma de: {"tipo":"uma_vez","em":"AAAA-MM-DDTHH:MM"} · {"tipo":"semanal","dias":[0-6, 0=segunda],"hora":"HH:MM"} · {"tipo":"intervalo","minutos":N,"entre":"HH:MM-HH:MM"}'}}}),
            "situacao": (self.situacao, "Mostra os trabalhos abertos e os últimos terminados.", _obj()),
            "abrir_trabalho": (self.abrir_trabalho, "Propõe um trabalho longo (programar, pesquisar na internet, mexer em projeto, vídeo, publicação). O dono aprova antes de começar.",
                               _obj(pedido=("string", "o pedido completo, com tudo o que quem for fazer precisa saber"))),
        }

    def descrever(self) -> list:
        return [{"nome": n, "para": d, "parametros": p} for n, (_, d, p) in self.tabela.items()]

    def usar(self, nome: str, args: dict, onde: tuple) -> str:
        if nome not in self.tabela:
            return f"erro: não existe a ferramenta {nome}"
        f, _, esquema = self.tabela[nome]
        args = args if isinstance(args, dict) else {}
        faltou = [k for k in esquema["required"] if k not in args]
        errado = [k for k in args if k in esquema["properties"] and esquema["properties"][k]["type"] == "string" and not isinstance(args[k], str)]
        if faltou or errado:
            return "erro: argumento faltando ou do tipo errado: " + ", ".join(faltou + errado)
        try:
            r = f(onde, **{k: v for k, v in args.items() if k in esquema["properties"]})
        except (ValueError, OSError) as e:
            r = f"erro: {e}"
        self.n.b.evento("ferramenta", nome=nome, args={k: redigir(str(v))[:300] for k, v in args.items()}, ok=not r.startswith("erro:"))
        return redigir(r)

    # ---- memória
    def lembrar(self, onde, fato):
        return f"guardado (memória {self.n.mem.salvar(fato, 'conversa')})"

    def buscar_memoria(self, onde, texto):
        a = self.n.mem.buscar(texto, 8)
        return "\n".join(f"- {m['texto']}" for m in a) or "nada guardado sobre isso"

    # ---- arquivos da área
    def _caminho(self, relativo: str) -> str:
        if not _dentro(self.c.area, relativo):
            raise ValueError("fora da área do Jarvis")
        return os.path.realpath(os.path.join(self.c.area, relativo))

    def listar_arquivos(self, onde, pasta):
        p = self._caminho(pasta)
        nomes = sorted(os.listdir(p))
        return "\n".join(n + ("/" if os.path.isdir(os.path.join(p, n)) else "") for n in nomes[:300]) or "pasta vazia"

    def ler_arquivo(self, onde, caminho):
        p = self._caminho(caminho)
        if not os.path.isfile(p):
            raise ValueError("não é um arquivo")
        with open(p, encoding="utf-8", errors="replace") as f:
            t = f.read(MAX + 1)
        return t if len(t) <= MAX else t[:MAX] + "\n(cortado aqui)"

    def escrever_arquivo(self, onde, caminho, texto):
        p = self._caminho(caminho)
        if os.path.lexists(p) and not os.path.isfile(p):
            raise ValueError("já existe algo com esse nome que não é um arquivo comum")
        if os.path.exists(p):      # substituir perde o que havia: quem decide é o dono
            if not self.n.pedir_ok(onde, "comando", f"substituir o arquivo {caminho}", "já existe um arquivo com esse nome"):
                return "o dono não aprovou substituir"
        os.makedirs(os.path.dirname(p), exist_ok=True)
        gravar_atomico(p, texto, os.stat(p).st_mode & 0o777 if os.path.exists(p) else 0o600)
        return f"gravado: {caminho}"

    # ---- comando
    def rodar_comando(self, onde, comando):
        if redigir(comando) != comando:      # a pergunta mostraria uma coisa e rodaria outra
            return "erro: o comando tem uma chave ou senha escrita nele; não rodo"
        v = classificar(comando, self.c.area)
        if v.classe == BLOQUEADO:
            self.n.b.evento("comando", comando=redigir(comando)[:500], decisao="bloqueado", motivo=v.motivo)
            return f"bloqueado: {v.motivo}. Isso não roda nem com aprovação."
        if v.classe == APROVAR and not self.n.pedir_ok(onde, "comando", comando, v.motivo):
            self.n.b.evento("comando", comando=redigir(comando)[:500], decisao="não aprovado", motivo=v.motivo)
            return "o dono não aprovou este comando"
        self.n.b.evento("comando", comando=redigir(comando)[:500], decisao="livre" if v.classe == LIVRE else "aprovado", motivo=v.motivo)
        # ambiente limpo: nenhuma chave do terminal entra
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": self.c.area, "LANG": os.environ.get("LANG", "C.UTF-8")}
        return self._processo(v.argv if v.classe == LIVRE else ["/bin/sh", "-c", comando], env)

    def _processo(self, argv, env):
        from .motores.base import matar_grupo
        import tempfile
        with tempfile.TemporaryFile() as out:
            p = subprocess.Popen(argv, cwd=self.c.area, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                rc = p.wait(timeout=self.c.tempo_comando)
            except subprocess.TimeoutExpired:
                matar_grupo(p.pid, 1)
                p.wait()
                return f"parou: passou de {self.c.tempo_comando} s"
            out.seek(0)
            t = out.read(MAX * 4).decode("utf-8", "replace")
        t = t if len(t) <= MAX else t[:MAX] + "\n(cortado aqui)"
        return t.strip() or "(sem saída)" if rc == 0 else f"terminou com código {rc}\n{t.strip()}"

    # ---- agenda e trabalho
    def criar_lembrete(self, onde, texto, quando):
        id_ = self.n.rotinas.criar(texto[:60], "lembrete", texto, quando, *onde)
        return f"lembrete {id_} marcado: {rot.descrever(rot.validar(quando))}"

    def situacao(self, onde):
        return self.n.texto_situacao(completo=True)

    def abrir_trabalho(self, onde, pedido):
        t = self.n.trabalhos.criar(*onde, pedido, "modelo")
        self.n.propor(onde, t)
        return f"trabalho #{t['id']} proposto; só começa quando o dono aprovar"

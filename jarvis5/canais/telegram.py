"""Telegram pela Bot API, só com a biblioteca padrão. Só responde aos seus ids.

Fora do ar não derruba nada: este canal vive na linha dele, espera cada vez mais (até 5 min) e volta sozinho.
Token usado por outro bot (erro 409): o canal para e avisa, para não deixar o outro surdo.
"""
import json
import mimetypes
import os
import re
import threading
import urllib.error
import urllib.request
import uuid

LIMITE = 4096
MAX_BAIXAR = 20 * 1024 * 1024
MAX_ENVIAR = 50 * 1024 * 1024
ENVIAR = re.compile(r"^\s*\[ENVIAR:(/[^\]\n]+)\]\s*$", re.M)
PROIBIDO = re.compile(r"/(\.ssh|\.gnupg|\.aws|\.config/gh)(/|$)|/(\.env[^/]*|segredos\.env|auth\.json|\.credentials\.json|id_[a-z0-9]+|[^/]+\.pem)$")


class ErroTelegram(RuntimeError):
    def __init__(self, texto: str, codigo: int = 0, espera: int = 0):
        super().__init__(texto)
        self.codigo, self.espera = codigo, espera


def dividir(texto: str, limite: int = LIMITE) -> list:
    partes = []
    while len(texto) > limite:
        corte = max(texto.rfind("\n", 0, limite), texto.rfind(" ", 0, limite) if texto.rfind("\n", 0, limite) < limite // 2 else -1)
        corte = corte if corte > 0 else limite
        partes.append(texto[:corte])
        texto = texto[corte:].lstrip("\n")
    return partes + [texto] if texto.strip() or not partes else partes


class Telegram:
    nome = "telegram"

    def __init__(self, nucleo, token: str, url: str, donos, espera: int = 30):
        self.n, self.url, self._token = nucleo, url.rstrip("/"), token
        self.donos = {str(d) for d in donos}
        self.espera = espera
        self.estado = "ligando"
        self.fim = nucleo.fim

    # ---- rede
    def _pedir(self, metodo: str, corpo: bytes, tipo: str, tempo: int) -> dict:
        req = urllib.request.Request(f"{self.url}/bot{self._token}/{metodo}", data=corpo, headers={"Content-Type": tipo}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=tempo) as r:
                d = json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                d = json.loads(e.read())
            except ValueError:
                d = {}
            raise ErroTelegram(f"{metodo}: {e.code} {d.get('description', '')}".strip(), e.code, (d.get("parameters") or {}).get("retry_after", 0)) from None
        except (OSError, ValueError) as e:
            raise ErroTelegram(f"{metodo}: {type(e).__name__}") from None     # sem o endereço, que leva o token
        if not d.get("ok"):
            raise ErroTelegram(f"{metodo}: {d.get('description', 'erro')}")
        return d["result"]

    def api(self, metodo: str, tempo: int = 40, **p):
        return self._pedir(metodo, json.dumps(p).encode(), "application/json", tempo)

    # ---- saída
    def enviar(self, chat: str, texto: str, trabalho=None, feitas: int = 0, enviou=None) -> None:
        """Texto em partes e depois os arquivos. Pula as `feitas` e chama `enviou(id)` a cada parte que chegou."""
        # só resultado de trabalho manda arquivo: a conversa não lê fora da área e não pode contornar isso por aqui
        arquivos = ENVIAR.findall(texto) if trabalho else []
        texto = (ENVIAR.sub("", texto) if trabalho else texto).strip()
        partes = [("texto", p) for p in (dividir(texto) if texto else [])] + [("arquivo", a) for a in arquivos]
        for tipo, valor in partes[feitas:]:
            id_ = self._arquivo(chat, valor) if tipo == "arquivo" else self.api("sendMessage", chat_id=chat, text=valor)["message_id"]
            if enviou:
                enviou(id_)

    def _arquivo(self, chat: str, caminho: str):
        real = os.path.realpath(caminho)
        motivo = "não existe" if not os.path.isfile(real) else "parece guardar segredo" if PROIBIDO.search(real) else "passa de 50 MB" if os.path.getsize(real) > MAX_ENVIAR else ""
        if motivo:
            return self.api("sendMessage", chat_id=chat, text=f"Não mandei o arquivo {caminho}: {motivo}.")["message_id"]
        campo, metodo = ("video", "sendVideo") if real.lower().endswith(".mp4") else ("photo", "sendPhoto") if real.lower().endswith((".jpg", ".jpeg", ".png")) and os.path.getsize(real) < 10 * 1024 * 1024 else ("document", "sendDocument")
        with open(real, "rb") as f:
            dados = f.read()
        lim = uuid.uuid4().hex
        nome = re.sub(r'["\r\n]', "_", os.path.basename(real))
        corpo = (f'--{lim}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat}\r\n--{lim}\r\nContent-Disposition: form-data; name="{campo}"; filename="{nome}"\r\n'
                 f"Content-Type: {mimetypes.guess_type(real)[0] or 'application/octet-stream'}\r\n\r\n").encode() + dados + f"\r\n--{lim}--\r\n".encode()
        return self._pedir(metodo, corpo, f"multipart/form-data; boundary={lim}", 300)["message_id"]

    def perguntar(self, chat: str, texto: str, id_: int) -> None:
        partes = dividir(texto)
        for p in partes[:-1]:
            self.api("sendMessage", chat_id=chat, text=p)
        self.api("sendMessage", chat_id=chat, text=partes[-1], reply_markup={"inline_keyboard": [[
            {"text": "Sim", "callback_data": f"ok:{id_}:1"}, {"text": "Não", "callback_data": f"ok:{id_}:0"}]]})

    # ---- entrada
    def _baixar(self, msg: dict) -> tuple:
        """(caminhos, avisos). Anexo nunca some calado."""
        itens = [msg["photo"][-1]] if msg.get("photo") else []
        itens += [msg[k] for k in ("document", "video", "audio", "voice", "animation", "video_note") if msg.get(k)][:1]
        caminhos, avisos = [], []
        for i in itens:
            nome = re.sub(r"[^\w.\-]", "_", i.get("file_name") or "")[-80:].lstrip(".")
            if (i.get("file_size") or 0) > MAX_BAIXAR:
                avisos.append(f"Não baixei {nome or 'o anexo'}: passa de 20 MB, o limite do Telegram para bots. Mande um link.")
                continue
            try:
                remoto = self.api("getFile", file_id=i["file_id"])["file_path"]
                with urllib.request.urlopen(f"{self.url}/file/bot{self._token}/{remoto}", timeout=120) as r:
                    dados = r.read(MAX_BAIXAR + 1)
                destino = os.path.join(self.n.c.anexos, f"{uuid.uuid4().hex[:8]}-{nome or re.sub(r'[^a-zA-Z0-9.]', '_', os.path.basename(remoto))}")
                with open(destino, "wb") as f:
                    f.write(dados)
                caminhos.append(destino)
            except (ErroTelegram, OSError, KeyError) as e:
                avisos.append(f"Recebi {nome or 'um anexo'}, mas não consegui baixar ({type(e).__name__}). Mande de novo.")
        return caminhos, avisos

    def tratar(self, u: dict) -> None:
        cb = u.get("callback_query")
        if cb:
            if str((cb.get("from") or {}).get("id")) not in self.donos:
                return
            m = re.fullmatch(r"ok:(\d+):([01])", cb.get("data") or "")
            texto = self.n.decidir(int(m[1]), m[2] == "1", "telegram") if m else "Não entendi."
            self.api("answerCallbackQuery", callback_query_id=cb["id"], text=texto[:190])
            msg = cb.get("message") or {}
            if msg.get("message_id"):
                self.api("editMessageText", chat_id=msg["chat"]["id"], message_id=msg["message_id"], text=f"{(msg.get('text') or '')[:3800]}\n\n→ {texto}")
            return
        msg = u.get("message") or {}
        chat, quem = str((msg.get("chat") or {}).get("id", "")), str((msg.get("from") or {}).get("id", ""))
        texto = (msg.get("text") or msg.get("caption") or "").strip()
        if not chat:
            return
        if quem not in self.donos:
            if texto == "/id" and (msg.get("chat") or {}).get("type") == "private":
                self.api("sendMessage", chat_id=chat, text=f"Seu id é {quem}. Ponha em telegram_donos no config.json.")
            else:
                self.n.b.evento("telegram_ignorado", id=quem)
            return
        if msg.get("forward_origin") and texto:      # palavras de outra pessoa não são ordem sua
            texto = f"[mensagem encaminhada, escrita por outra pessoa]\n{texto}"
        caminhos, avisos = self._baixar(msg)
        for a in avisos:
            self.n.entregar("telegram", chat, a)
        if not texto and not caminhos:
            if not avisos:
                self.n.entregar("telegram", chat, "Só leio texto, foto, vídeo, áudio e arquivo. Isso aí eu não sei abrir.")
            return
        self.n.receber("telegram", chat, texto, caminhos, (msg.get("reply_to_message") or {}).get("message_id"), str(u["update_id"]))
        if not texto.startswith("/"):
            try:
                self.api("sendChatAction", chat_id=chat, action="typing")
            except ErroTelegram:
                pass

    def uma_rodada(self) -> int:
        pos = int(self.n.b.pref("telegram_pos", "0"))
        lista = self.api("getUpdates", tempo=self.espera + 15, offset=pos, timeout=self.espera, allowed_updates=["message", "callback_query"])
        for u in lista:
            # a posição só avança depois de tratar: cair no meio de um download não perde a mensagem.
            # Duas quedas na mesma mensagem: ela é que derruba, então segue em frente.
            id_ = int(u["update_id"])
            vista, _, vezes = self.n.b.pref("telegram_tentativa", "0:0").partition(":")
            vezes = int(vezes) + 1 if int(vista) == id_ else 1
            self.n.b.por_pref("telegram_tentativa", f"{id_}:{vezes}")
            try:
                if vezes <= 2:
                    self.tratar(u)
                else:
                    self.n.b.evento("telegram_pulou", id=id_)
            except Exception as e:
                self.n.b.evento("erro", onde="telegram", erro=str(e)[:300])
                chat, quem = ((u.get("message") or {}).get("chat") or {}).get("id"), ((u.get("message") or {}).get("from") or {}).get("id")
                if chat and str(quem) in self.donos:
                    self.n.entregar("telegram", str(chat), "Deu erro ao ler a sua última mensagem. Mande de novo, por favor.")
            self.n.b.por_pref("telegram_pos", str(id_ + 1))
        return len(lista)

    def ligar(self) -> None:
        threading.Thread(target=self._laco, daemon=True, name="telegram").start()

    def _laco(self) -> None:
        falhas = 0
        while not self.fim.is_set():
            try:
                self.uma_rodada()
                if falhas or self.estado != "no ar":
                    self.estado = "no ar"
                    self.n.b.evento("telegram", estado="no ar")
                falhas = 0
            except ErroTelegram as e:
                falhas += 1
                if e.codigo in (401, 404) or (e.codigo == 409 and falhas >= 5):     # 409 logo após reiniciar passa sozinho
                    self.estado = "parado: " + ("outro programa usa este mesmo bot" if e.codigo == 409 else "o token não vale mais")
                    self.n.b.evento("telegram", estado=self.estado)
                    return
                if falhas == 1:
                    self.n.b.evento("telegram", estado="fora do ar", erro=str(e))
                self.estado = "fora do ar, tentando de novo"
                self.fim.wait(e.espera or min(300, 5 * 2 ** min(falhas - 1, 6)))
            except Exception as e:
                falhas += 1
                self.estado = "com erro, tentando de novo"
                self.n.b.evento("erro", onde="telegram", erro=str(e)[:300])
                self.fim.wait(min(300, 5 * 2 ** min(falhas - 1, 6)))

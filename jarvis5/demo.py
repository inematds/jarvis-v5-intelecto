"""Dados de exemplo da demonstração. Tudo inventado."""
import json

from .rotinas import Rotinas


def semear(b) -> None:
    ag = b.agora()
    P = ("painel", "painel")

    def trab(pedido, estado, criado, dur=0, **k):
        d = dict(canal=P[0], chat=P[1], pedido=pedido, origem="dono", estado=estado, motor="falso", nivel="EXECUTOR", criado=ag - criado, **k)
        if dur:
            d.update(iniciado=ag - criado + 5, terminado=ag - criado + dur, entregue=ag - criado + dur)
        return b.rodar(f"INSERT INTO trabalhos({','.join(d)}) VALUES ({','.join('?' * len(d))})", *d.values()).lastrowid
    trab("Atualize o README do projeto da horta com o passo a passo de plantio", "feito", 9 * 3600, 640, resultado="README atualizado com 6 passos e uma tabela de épocas.\n\nFaltou a foto do canteiro: não achei o arquivo na pasta.")
    trab("Gere a planilha de gastos de novembro a partir dos extratos", "falhou", 5 * 3600, 95, erro="não achei a pasta de extratos em ~/documentos/2026-11")
    trab("Crie uma página de convite para a feira de domingo", "feito", 2 * 3600, 1310, resultado="Página pronta em convite/index.html, em uma coluna, com mapa e horário.")
    trab("Traduza o guia da horta para espanhol", "fila", 600, disponivel=ag + 5400, espera="claude sem cota (volta prevista em 1 h 30)")
    p = trab("Pesquise três fornecedores de adubo orgânico com entrega na cidade", "aguardando_ok", 240)
    b.rodar("UPDATE trabalhos SET origem='modelo' WHERE id=?", p)
    b.rodar("INSERT INTO aprovacoes(canal, chat, tipo, texto, motivo, trabalho, criada) VALUES ('painel','painel','trabalho',?,?,?,?)",
            "Pesquise três fornecedores de adubo orgânico com entrega na cidade", "o Jarvis propôs este trabalho", p, ag - 240)
    for t in ("A feira é todo domingo, das 7h às 12h", "Prefiro respostas curtas, com o resultado primeiro", "O fornecedor de mudas é o viveiro da Rua das Acácias"):
        b.rodar("INSERT INTO memorias(texto, chave, em) VALUES (?,?,?)", t, t.lower(), ag - 86400)
    r = Rotinas(b)
    r.criar("Regar a horta", "lembrete", "Hora de regar a horta", {"tipo": "semanal", "dias": [0, 2, 4], "hora": "18:30"}, *P)
    r.criar("Resumo da semana", "trabalho", "Resuma o que mudou nos projetos esta semana", {"tipo": "semanal", "dias": [4], "hora": "17:00"}, *P)
    for papel, t in (("dono", "Quando é a feira?"), ("jarvis", "Todo domingo, das 7h às 12h.")):
        b.rodar("INSERT INTO mensagens(canal, chat, papel, texto, em) VALUES (?,?,?,?,?)", *P, papel, t, ag - 3000)
    for i, (pista, seg) in enumerate((("conversa", 3.1), ("trabalho", 635), ("trabalho", 90), ("trabalho", 1305))):
        b.rodar("INSERT INTO chamadas(em, pista, motor, modelo, entrada, saida, segundos, ok) VALUES (?,?,'falso','',?,?,?,?)", ag - 9000 - i * 3000, pista, 4200 * (i + 1), 310 * (i + 1), seg, int(i != 2))
    b.rodar("INSERT INTO eventos(em, tipo, dados) VALUES (?,?,?)", ag - 86400, "demonstracao", json.dumps({"aviso": "todos os dados desta tela são inventados"}, ensure_ascii=False))

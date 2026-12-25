# Arquitetura do Jarvis v5 INTELECTO

Python 3.10+ sem nenhum pacote. Um processo, um banco SQLite, uma pasta de dados (`~/.jarvis5`).

```
Telegram ─┐                    ┌─ comando /…        → responde na hora
Painel   ─┼→ NÚCLEO → roteador ┼─ "como está?"      → responde pela fila, sem modelo
Terminal ─┘                    ├─ PISTA CONVERSA    → o modelo pensa, o Jarvis executa (trava + aprovação)
                               └─ PISTA TRABALHO    → fila → Claude Code ou Codex completo
```

## 1. As duas pistas

| | Conversa | Trabalho |
|---|---|---|
| Para quê | pergunta, memória, lembrete, comando curto | reel, guia, código, publicação |
| Quem age | o Jarvis, com 9 ferramentas próprias | a CLI completa, com as suas regras e skills |
| Trava de comandos | **vale** | **não vale**: valem as permissões da sua CLI |
| Internet | não tem | Claude: tem · Codex: só com permissão `total` |
| Onde | na hora, uma por conversa | fila, uma por vez (configurável) |

**O que acontece quando você pede um reel pelo Telegram:** o roteador reconhece pedido de produção seu e cria o trabalho direto,
sem segundo OK. No modo padrão isso vale com o Claude; o Codex padrão não tem internet e não publica. O trabalho abre o Claude Code com o seu `~/.claude/CLAUDE.md` e as suas skills, e o resultado volta no chat.
Responder à mensagem do resultado continua aquele mesmo trabalho.

**Quando o modelo é que quer abrir um trabalho** (a pista conversa percebeu que precisa), ele só propõe: você aprova com um toque.
A ordem vem de você, nunca de um texto que o modelo leu.

## 2. Estados de um trabalho

`aguardando_ok → fila → rodando → feito | falhou | cancelado`

- Sem cota antes de começar: a reserva assume; sem reserva, volta para a `fila` com hora de volta e avisa uma vez.
- Sem cota no meio: guarda a conversa da CLI e continua nela, com o aviso de não repetir o que já saiu.
- O serviço caiu no meio: vira `falhou` com o motivo e mata o que sobrou. Não repete sozinho, para não publicar duas vezes.
- Resultado que não chegou ao Telegram é reenviado até chegar, a partir da parte que faltou.
- Parou no meio e a conversa da CLI se perdeu: vira `falhou` e espera você, para não repetir o que já saiu.

Não há lease nem heartbeat: um processo só, garantido por trava de arquivo.
A mensagem e o trabalho que ela gera são gravados juntos: queda no meio não perde nem repete o pedido.
Só resultado de trabalho manda arquivo no chat; a conversa não.

## 3. Dados

Banco `jarvis5.db`: `mensagens`, `trabalhos`, `aprovacoes`, `memorias` (busca FTS5), `rotinas`, `chamadas`, `eventos`,
`interruptores`, `entregas`, `sessoes_painel`, `prefs`. Migração com soma de conferência: SQL já aplicado não muda.

## 4. Trava de comandos (só na pista conversa)

1. **Destrutivo conhecido** nunca roda, nem com OK.
2. **Livre** é a exceção: um programa da lista curta, sem nenhum caractere de shell, com opções conhecidas, e só com caminhos
   dentro da pasta de trabalho. Roda sem shell.
3. **Todo o resto pergunta.** O comando aprovado roda com ambiente limpo, sem as suas chaves.

A lista de destrutivos é rede de apoio; quem protege é a regra 3.

## 5. Painel de gestão

Porta 3155, só em 127.0.0.1 por padrão. **Senha sempre.** Escrita só com sessão, origem igual, cabeçalho próprio e nome de host
conhecido. Nada de token na URL. A tela nunca monta HTML com texto vindo de fora.

| Tela | O que você gere |
|---|---|
| Hoje | o que espera você, o que está rodando, falhas, cota; parar e retomar |
| Conversa | falar com o Jarvis e aprovar pelo navegador |
| Trabalhos | criar, cancelar, refazer, continuar, passar na frente, ver resultado |
| Rotinas | criar, ligar, desligar, rodar agora, apagar |
| Memória | buscar, acrescentar, corrigir, esquecer |
| Ajustes | motor, nível e reserva de cada pista; identidade |
| Registro | tudo o que aconteceu, com data e hora |

Permissão total da pista trabalho **não** muda pelo painel: só editando `config.json` na máquina.

## 6. Regras que o código garante

- Só assinatura: as variáveis de API saem do ambiente da CLI e o login é conferido.
- Modelos vêm de `~/.config/inema/modelos.env` por nível (SUPER, TOPO, EXECUTOR, MENOR). Nenhum nome de modelo no código.
- Teste nunca abre `claude`, `codex`, Telegram nem a trava de cota real.

## 7. Fases

| Fase | O que entra | Pronto quando |
|---|---|---|
| **1 (esta)** | núcleo, duas pistas, cota, memória, rotinas, Telegram, painel de gestão | testes passam e o painel gere um trabalho do início ao fim no modo demonstração |
| 2 | uma semana de uso real ao lado do v3, com bot próprio | 7 dias sem pedido perdido |
| 3 | importar a memória do v3; voz no painel; caixa Docker por comando; reserva local para conversa | cada uma com teste |
| 4 | decidir se substitui o v3 | ordem do Nei |

# Análise: INTELECTO v2 e openpcbot v3, para nascer o Jarvis v5

Data: 24/12/2026. Fonte: leitura do código dos dois, do `FALHAS.md` do v3 e de um mês de uso dele.

## 1. Os dois executam de jeitos opostos

| | INTELECTO v2 | openpcbot v3 |
|---|---|---|
| Tamanho | Python puro, ~2.900 linhas sem os testes | TypeScript, ~14.000 linhas sem os testes, 71 arquivos de teste |
| Quem age | O modelo só pensa (ferramentas da CLI desligadas); o programa executa, com trava e aprovação | O Claude Code ou o Codex inteiro, com as skills do terminal, sem pedir permissão |
| Bom para | Conversa, memória, comando curto, segurança | Trabalho de verdade: reel, guia, projeto, publicação |
| Fraco em | Não faz trabalho longo; Telegram só lê texto; não tem painel nem fila | Sem trava depois que o agente abre; muita peça sem uso; painel quase só de leitura |

Nenhum dos dois está errado: são duas pistas diferentes. O v5 tem as duas e diz em qual a trava vale.

## 2. O que um mês de uso do v3 ensinou

| O que se viu | O que isso pede no v5 |
|---|---|
| Poucas mensagens por dia, de uma pessoa só | Um processo só. Nada de desenhar para multidão |
| O valor está no trabalho longo feito pelo agente | A pista de trabalho é o coração do sistema |
| A maior parte das falhas foi falta de cota | Conferir a cota antes, guardar o pedido e usar a reserva desde o primeiro corte |
| O erro do Codex chegava sem o motivo | Ler o motivo real do JSONL, não o ruído do erro |
| Quase toda linha da fila era tique de rotina | Rotina sem nada a fazer não grava linha |
| Os agentes especialistas quase não foram chamados | Um agente só |
| Propostas de memória e quadro entre agentes ficaram vazios | Não portar |
| O roteador por API só observava, sem mudar a rota | Não portar |

## 3. O que vem de cada um

**Do INTELECTO (refeito, não copiado):** identidade em arquivos de texto, laço com freio, o cérebro que só devolve JSON,
"lembre que…" guardado sem depender do modelo, memória em SQLite com busca, aprovação do dono, rotinas com atraso
tratado de propósito, zero pacote para instalar.

**Do openpcbot v3 (refeito, não copiado):** fila com estados, trava de cota compartilhada (`pools`), pedido guardado sem cota,
continuar um trabalho pela conversa dele, `/parar` que sobrevive ao reinício, anexos do Telegram, teto de memória próprio para
o agente, situação respondida pela fila sem gastar modelo, segurança do painel (senha, origem, limite de tentativas).

**Não vem:** roteador por modelo local, especialistas, Jev, Slack, WhatsApp, propostas de memória, mente coletiva, painel de
produção do INEMA (canais, VPS, sites). Esse último continua no v3: é painel do ecossistema, não do assistente.

## 4. A trava foi refeita

A trava do v5 parte de outra regra: só passa direto o programa de uma lista curta, com opções conhecidas, sem recurso do shell e
dentro da pasta de trabalho. Todo o resto pergunta (ARQUITETURA, seção 4). Os casos que parecem leitura e não são estão em
`tests/test_trava.py`.

## 5. Falhas do v3 → mecanismo no v5

| Falha registrada (datas do `FALHAS.md` do v3) | No v5 | Teste |
|---|---|---|
| Sem cota: pedido morre e não volta (24/12, 17/11, 01/12) | `cota.py` confere antes; reserva assume; senão o pedido fica guardado com hora de volta | sim |
| Trava de cota presa com a conta já livre (22/12) | mesma regra de soltura do v3: uso medido abaixo de 90% ou uma sonda por hora | sim |
| Erro do Codex sem motivo (24/12) | motivo lido do `turn.failed` | sim |
| Agente derruba o serviço por memória (14/10) | escopo systemd próprio com teto | sim (monta o comando) |
| Telegram fora do ar derruba tudo (19/11) | canal em linha própria; falha vira espera crescente | sim |
| Anexo sumia sem aviso (14/10, 22/10) | baixa e passa o caminho; não deu, avisa | sim |
| `[SEND_FILE:…]` virava texto (11/11) | marcador `[ENVIAR:/caminho]` tratado no canal | sim |
| Conversa de 286 mil tokens travada (11/10, 05/11) | trabalho novo = conversa nova; só continua conversa com menos de 55 min | sim |
| Texto do hook virou resposta (05/11) | saída "blocked by hook" é falha | sim |
| "Vou verificar…" e parava (09/10) | situação respondida pela fila; ação só existe por ferramenta | sim |
| Cancelar não matava o agente (14/09) | o estado no banco mata o grupo de processos | sim |
| Agente sem as skills do terminal (09/12) | abre a CLI com as regras e skills da sua conta; o pedido manda seguir o padrão | sim |
| Painel aberto na rede sem senha (06/09) | senha sempre, até em 127.0.0.1 | sim |
| Login recusado por `Origin: null` (09/11) | `Referrer-Policy: same-origin`; conferido em navegador real | sim |
| Custo fictício da assinatura travava orçamento (25/09) | não há orçamento em dólar: mede chamadas e tokens | não se aplica |
| Teste lendo configuração de produção (12/12) | todo teste roda em pasta temporária, com cota e modelos próprios | sim |
| Falha sem data (28/11) | todo item do painel mostra data e hora | sim |
| Agente promete avisar e encerra (14/10) | o pedido proíbe deixar processo solto e encerrar | parcial: é instrução, não trava |
| Falhas de Google, Ollama, Jev, VPS, guia e versões do npm | essas peças não existem no v5 | não se aplica |

## 6. Relação com os outros projetos

O v5 é o assistente pessoal. O `jarvisv7` é outro produto (interface web em Node, com APIs) e não é base deste.

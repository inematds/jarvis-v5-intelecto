# Playbook: monte o seu Jarvis da pasta vazia

**🇧🇷 [Português](PLAYBOOK.md) · 🇺🇸 [English](PLAYBOOK.en.md) · 🇪🇸 [Español](PLAYBOOK.es.md)**

## O que você vai construir

Um assistente que recebe pedidos pelo Telegram ou pelo navegador, responde na hora o que é curto, põe na fila o que é longo e deixa você governar tudo num painel. Roda no seu computador, com a assinatura do Claude Code ou do Codex.

```
Telegram ─┐             ┌─ comando com barra  → responde sem IA
Painel   ─┼→ NÚCLEO ────┼─ PISTA CONVERSA     → a IA pensa, o programa executa (trava + aprovação)
Terminal ─┘             └─ PISTA TRABALHO     → fila → Claude Code ou Codex completo
                              tudo em um SQLite → PAINEL
```

## Antes de começar

- Linux e Python 3.10 ou mais novo. Testado em 24/12/2026 com Python 3.12. Nenhum pacote para instalar.
- Claude Code ou Codex com login pela assinatura, só para o uso real. Os passos 1 a 7 rodam sem IA.
- Custo: o kit é grátis. A construção com agente gasta o limite do seu plano.

Dois jeitos de seguir: **peça à sua IA** para escrever cada arquivo com o pedido do passo, ou **copie o arquivo pronto** do repositório `https://github.com/inematds/jarvis-v5-intelecto`. A conferência é a mesma.

## A árvore final

```
jarvis5/
  config.py       configuração e modelo por nível
  banco.py        SQLite, tabelas e migração
  trava.py        o que roda direto, o que pergunta, o que nunca roda
  memoria.py      fatos guardados, com busca
  rotinas.py      lembretes e trabalhos com hora
  cota.py         limite da assinatura: conferir, guardar, soltar
  motores/        Claude Code, Codex e um motor de mentira para teste
  trabalhos.py    a fila e quem a executa
  ferramentas.py  o que a conversa pode pedir
  conversa.py     a IA pensa em JSON, com freio de rodadas
  comandos.py     comandos com barra
  nucleo.py       recebe, escolhe a pista, entrega
  canais/telegram.py
  painel/         senha, API, servidor e a tela
  cli.py, demo.py, identidade/
tests/            um arquivo por assunto
testar.sh         roda tudo ao mesmo tempo
```

## Passo 1. A pasta 🧠

Objetivo: um lugar vazio, com controle de versão.

```bash
mkdir -p ~/projetos/meu-jarvis && cd ~/projetos/meu-jarvis && git init -b main
mkdir -p jarvis5/motores jarvis5/canais jarvis5/painel/web jarvis5/identidade tests
```

Confira: `ls` → `jarvis5  tests`

## Passo 2. A trava, antes de tudo 🤖

Objetivo: decidir o que a IA pode rodar antes de existir IA. Arquivos: `jarvis5/__init__.py`, `jarvis5/trava.py`, `tests/__init__.py`, `tests/test_trava.py`.

Pedido para a sua IA:

```text
Escreva jarvis5/trava.py em Python puro. classificar(comando, area) devolve livre, aprovar ou bloqueado.
Livre é a exceção: programa de uma lista curta de leitura, só com opções que eu listei, sem nenhum caractere
de shell e só com caminhos dentro da area, seguindo atalhos. Devolva o argv para rodar sem shell.
Bloqueado: apagar pasta do sistema ou pessoal, formatar disco, desligar, virar administrador, baixar e executar.
Todo o resto é aprovar. Na dúvida, aprovar. Escreva os testes antes, com casos que parecem leitura e não são:
"ls & touch x", "sort -o a b", "cat ../fora", "cat atalho-para-fora".
```

Confira: `python3 -m unittest tests.test_trava` → `Ran 6 tests` e `OK`

## Passo 3. Banco, memória e rotinas 🤖

Objetivo: lembrar das coisas e tocar na hora. Arquivos: `config.py`, `banco.py`, `memoria.py`, `rotinas.py`, `identidade/ALMA.md`, `identidade/DONO.md`.

O ponto que importa: a próxima hora da rotina é gravada **antes** de executar. Uma queda no meio perde uma vez, nunca repete. E, sem nada vencido, nenhuma linha é gravada.

Confira:

```bash
python3 -c "
import tempfile
from jarvis5.banco import Banco
from jarvis5.memoria import Memorias
m = Memorias(Banco(tempfile.mkdtemp() + '/a.db'))
m.salvar('A reunião é às três'); print(m.buscar('reuniao')[0]['texto'])"
```

→ `A reunião é às três`

## Passo 4. A cota 🤖

Objetivo: pedido sem limite não morre. Arquivo: `jarvis5/cota.py`.

Só vale a recusa **estruturada** que a CLI devolve, nunca um texto parecido numa resposta. Guarde a hora de volta e confira antes de abrir o programa de novo.

Confira:

```bash
INEMA_COTA_DB=$(mktemp -d)/c.sqlite python3 -c "
import time
from jarvis5 import cota
cota.registrar('claude', {}, time.time() + 7200)
try: cota.conferir('claude', {})
except cota.SemCota: print('guardado até a cota voltar')"
```

→ `guardado até a cota voltar`

## Passo 5. Os motores e a fila 🤖

Objetivo: executar um trabalho do começo ao fim, com um motor de mentira. Arquivos: `motores/`, `trabalhos.py`.

Pedido para a sua IA:

```text
Escreva jarvis5/trabalhos.py: fila em SQLite com os estados aguardando_ok, fila, rodando, feito, falhou, cancelado.
Um trabalho é uma chamada da CLI num grupo de processos próprio, com teto de tempo e de memória. Cancelar muda o
estado no banco e isso mata o grupo. Ao religar, o que estava rodando vira falhou e não é repetido sozinho.
Sem cota antes de começar: a reserva assume uma vez, ou o pedido volta para a fila com hora. Sem cota no meio: guarde a
sessão e continue nela. Trabalho proposto pela IA espera o meu sim; o que eu pedi começa direto.
```

Confira:

```bash
JARVIS5_HOME=$(mktemp -d) python3 -c "
from jarvis5 import config as c
from jarvis5.banco import Banco
from jarvis5.trabalhos import Trabalhos
f = c.Config(trabalho_motor='falso', trabalho_memoria=''); c.preparar(f)
t = Trabalhos(f, Banco(f.banco), lambda *a: True); i = t.criar('painel', 'painel', 'faça x')['id']
t.passo(); print(t.pegar(i)['estado'])"
```

→ `feito` (leva uns 6 segundos)

## Passo 6. Núcleo, conversa e Telegram 🤖

Objetivo: juntar as pistas. Arquivos: `ferramentas.py`, `conversa.py`, `comandos.py`, `nucleo.py`, `canais/`, `tests/base.py` e os testes de cota, núcleo, trabalhos e Telegram.

Três regras que evitam a maioria dos defeitos:

1. a mensagem e o trabalho que ela gera são gravados na mesma transação;
2. a resposta só é marcada como entregue depois que o canal confirma, parte por parte;
3. "sim" solto só vale para pergunta recente.

Confira: `python3 -m unittest tests.test_cota tests.test_nucleo tests.test_trabalhos tests.test_telegram` → `Ran 101 tests` e `OK`

## Passo 7. O painel 🤖

Objetivo: governar pelo navegador. Arquivos: `painel/`, `cli.py`, `demo.py`, `__main__.py`, `tests/test_painel.py`, `testar.sh`.

Senha sempre, mesmo no próprio computador: outra página aberta no navegador também alcança esse endereço. Escrita só com a origem certa. Nenhum texto vindo de fora vira HTML.

Confira: `./testar.sh` → seis linhas começando com `ok`. Depois, `python3 -m jarvis5 demo` e abra http://127.0.0.1:3155 com a senha que aparece.

## Passo 8. Ligar de verdade 🧠

```bash
python3 -m jarvis5 verificar     # confere login e instalação, sem chamar modelo
python3 -m jarvis5 ligar         # mostra a senha do painel na primeira vez
```

Confira: peça "que dia é hoje?" na tela Conversa.

Telegram: crie um bot **novo** no BotFather e siga a seção Telegram do [README](README.md).

## Agendamento e acompanhamento ⚙️

As rotinas são do próprio assistente: não precisam de cron. Para ele subir com o computador, use `servico/jarvis5.service`:

- estado: `systemctl --user status jarvis5`
- registro do serviço: `journalctl --user -u jarvis5 -n 50`
- o que aconteceu lá dentro: tela Registro do painel
- parar: botão Parar tudo, `/parar` no chat ou `systemctl --user stop jarvis5`

## Quando der errado

| Sintoma | O que fazer |
|---|---|
| O pedido falha com a cota acabada, em vez de esperar | A mensagem da CLI mudou. Guarde a recusa real em `tests/test_cota.py` e ajuste `cota.py`. |
| O painel mostra `[object HTMLElement]` | Faltou achatar uma lista ao montar a tela. Rode `tests/navegador/rodar.sh`. |
| O bot parou com "outro programa usa este mesmo bot" | Dois programas com o mesmo token. Crie um bot só para este. |
| O Codex diz que não tem internet | É o modo `padrao`. Veja a tabela medida no README. |
| "migração mudou depois de aplicada" | Não edite tabela já criada: acrescente outra migração em `banco.py`. |

## Próximos passos

Troque `identidade/ALMA.md` pelo jeito que você quer. Para um atendente ou um assistente de equipe, mude as ferramentas em `ferramentas.py` e deixe a trava como está. Uma ferramenta nova sempre entra com um teste do que ela **não** pode fazer.

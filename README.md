# Jarvis v5 INTELECTO

[![Jarvis v5 INTELECTO: você pede pelo celular, ele trabalha, você governa](guia/assets/banner.jpg)](https://inematds.github.io/jarvis-v5-intelecto/guia/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

**Você pede pelo celular. O seu Jarvis trabalha. Você governa num painel.**

## O que é

Você já paga o Claude ou o ChatGPT, mas o trabalho só anda com você na frente da tela. O Jarvis v5 INTELECTO é um assistente gratuito que você instala no seu computador. Ele responde perguntas, guarda o que você contou e marca lembretes na hora; o serviço longo entra numa fila e é feito pelo Claude Code ou pelo Codex, as IAs que mexem em arquivos e rodam programas. Tudo aparece num painel no navegador, onde você aprova, cancela, refaz e agenda. Você precisa de um computador com Linux que fique ligado e de uma dessas assinaturas.

É a primeira versão (5.0.0), ainda sem uso diário. O Telegram passou nos testes com um servidor de teste, ainda não com um bot de verdade.

## 📖 Guia de uso

Guia completo (o que ele faz, as dúvidas e como começar): **https://inematds.github.io/jarvis-v5-intelecto/guia/**

Construir do zero, da pasta vazia: **[PLAYBOOK.md](PLAYBOOK.md)**

## Peça para a sua IA

Abra o Claude Code ou o Codex no computador que vai ficar ligado e cole:

```text
Leia o repositório https://github.com/inematds/jarvis-v5-intelecto (o README e o docs/ARQUITETURA.md). Me explique em linguagem simples o que o Jarvis v5 faz, o que ele não faz e o que a permissão "padrao" deixa a IA fazer no meu computador. Não instale nem mude nada antes do meu sim.
Com o meu sim: baixe o kit numa pasta minha, rode a conferência da instalação e a demonstração, e me diga o endereço e a senha para eu abrir o painel.
```

## Quanto custa

O kit é grátis e não cobra por uso. Você precisa ter um computador com Linux e uma assinatura do Claude ou do ChatGPT; confira o preço no site oficial de cada uma. Cada resposta e cada serviço gastam o limite desse plano.

- **🧠 IA:** responde na conversa e faz o trabalho, pela assinatura. Nenhuma API de IA é usada.
- **⚙️ Programa, sem IA:** fila, lembretes, memória, comandos com barra e painel.
- **🔌 Serviço externo:** só o Telegram, se você quiser usar pelo celular. Criar um bot lá é grátis.

## O que vem no kit

Este kit serve para você ter um assistente no seu computador que recebe pedidos de longe, trabalha com a IA que você já assina e obedece ao seu painel. Para isso, você recebe:

**As peças principais**

- **[Painel de gestão](jarvis5/painel)**: mostra o que espera você e deixa aprovar, cancelar, refazer e agendar.
- **[Conversa com aprovação](jarvis5/conversa.py)**: responde, guarda fatos e pergunta antes de mexer no computador.
- **[Fila de trabalhos](jarvis5/trabalhos.py)**: entrega o serviço longo ao Claude Code ou ao Codex e espera quando o limite acaba.
- **[Rotinas](jarvis5/rotinas.py)**: lembra você e começa serviços na hora marcada.
- **[Memória](jarvis5/memoria.py)**: guarda o que você contou; você corrige e apaga quando quiser.
- **[Ligação com o Telegram](jarvis5/canais/telegram.py)**: recebe texto, foto e arquivo, e só responde a você.

**O que vem junto**

- **[Demonstração](jarvis5/demo.py)** (`python3 -m jarvis5 demo`): abre o painel com dados inventados, sem IA e sem internet, e apaga tudo ao fechar.
- **[Conferência da instalação](jarvis5/cli.py)** (`python3 -m jarvis5 verificar`): diz o que falta no seu computador, sem gastar o limite do plano.
- **[Playbook](PLAYBOOK.md)**: mostra como montar um assistente assim desde a pasta vazia, com pedidos para a IA.
- **[Análise](docs/ANALISE.md) e [desenho do sistema](docs/ARQUITETURA.md)**: contam o que veio dos dois projetos anteriores e por quê.
- **[Testes automáticos](tests)**: conferem fila, limite, aprovação, senha e entrega em 117 casos.

---

## Instalação técnica

Python 3.10+, Linux, nenhum pacote. O código é novo; as ideias vieram do INTELECTO v2 (o modelo só pensa, o programa executa com trava) e do openpcbot v3 (fila, cota e agente completo).

```bash
git clone https://github.com/inematds/jarvis-v5-intelecto && cd jarvis-v5-intelecto
python3 -m jarvis5 verificar
```

### Ver funcionando em 1 minuto

```bash
python3 -m jarvis5 demo
```

Abre o painel em http://127.0.0.1:3155 com dados inventados. Não usa IA nem internet, e apaga tudo ao fechar (Ctrl+C).
A senha aparece no terminal.

## O processo, do início ao fim

| # | Passo | Comando | Quem |
|---|---|---|---|
| 1 | Entrar com a assinatura na CLI, se ainda não entrou | `claude` ou `codex login` | 🧠 você |
| 2 | Conferir a instalação (não chama modelo) | `python3 -m jarvis5 verificar` | ⚙️ programa |
| 3 | Ligar; na primeira vez ele mostra a senha do painel | `python3 -m jarvis5 ligar` | 🧠 você |
| 4 | Telegram, opcional: criar um bot **próprio** no BotFather, pôr o token em `~/.jarvis5/segredos.env` e o seu id em `telegram_donos` | ver abaixo | 🧠 você |
| 5 | Pedir algo no chat ou no painel | "faz um guia do projeto X" | 🧠 você |
| 6 | Escolher a pista, conferir a cota, pôr na fila | automático | ⚙️ programa |
| 7 | Fazer o trabalho | `claude -p` ou `codex exec` | 🤖 agente |
| 8 | Entregar no chat e no painel; reenviar se não chegou | automático | ⚙️ programa |
| 9 | Continuar: responder à mensagem do resultado, ou `/job <n> <texto>` | no chat | 🧠 você |
| 10 | Deixar sempre ligado, opcional | `servico/jarvis5.service` | 🧠 você |

### Telegram

```bash
printf 'JARVIS5_TELEGRAM_TOKEN=%s\n' 'o token do BotFather' > ~/.jarvis5/segredos.env && chmod 600 ~/.jarvis5/segredos.env
```

Ligue, mande `/id` ao bot, ponha o número em `telegram_donos` no `~/.jarvis5/config.json` e reinicie. Nunca use o token de um
bot que já está em uso: os dois ficam surdos. Se acontecer, este canal para sozinho e avisa no painel.

## As duas pistas

| | Conversa | Trabalho |
|---|---|---|
| Exemplo | "me lembra de pagar a luz na sexta" | "faz um reel sobre tornados" |
| Quem executa | o Jarvis, com trava e aprovação | a CLI completa, com as permissões dela |
| Internet e projetos | não | depende da CLI e da permissão (abaixo) |
| Se a cota acabar | usa a reserva ou avisa | usa a reserva ou guarda o pedido e roda quando voltar |

**A trava só protege a pista conversa.** No trabalho valem as permissões da sua CLI. No modo padrão valem o `defaultMode` e as regras do seu
`settings.json`, e os seus hooks: o que ela pediria para confirmar é negado, e a negação aparece no resultado. Com a CLI em
`auto`, ela cria arquivo, lê os seus projetos e roda comando sem perguntar, igual no terminal. Para ela não perguntar nada, mude
`trabalho_permissao` para `"total"` no `config.json`: isso dá a ela o mesmo poder que você tem no terminal. O painel não muda essa opção.

| Medido em 24/12/2026, `trabalho_permissao: "padrao"` | Claude Code (`defaultMode: auto`) | Codex |
|---|---|---|
| Criar arquivo na pasta de trabalho | sim | sim |
| Ler outros projetos e rodar comando | sim | sim |
| Gravar fora da pasta de trabalho | conforme as suas regras | não |
| Internet | sim, salvo o que um hook seu barrar | **não** |

Por isso o Codex no modo padrão serve para escrever e programar, mas não para publicar. Para publicar por ele é preciso `"total"`.

## O painel de gestão

Hoje · Conversa · Trabalhos · Rotinas · Memória · Ajustes · Registro. Senha sempre, mesmo em 127.0.0.1.
Perdeu a senha: `python3 -m jarvis5 senha`. Para abrir de fora, use um túnel com HTTPS e acrescente o nome em `painel_hosts`. O túnel precisa mandar o cabeçalho `X-Forwarded-Proto: https` (o Cloudflare Tunnel manda); sem ele, o login é recusado.

## Configuração (`~/.jarvis5/config.json`)

| Campo | Padrão | O que faz |
|---|---|---|
| `conversa_motor`, `trabalho_motor` | `claude` | `claude` ou `codex` |
| `conversa_nivel`, `trabalho_nivel` | `MENOR`, `EXECUTOR` | nível do `modelos.env`; o modelo não fica no código |
| `conversa_reserva`, `trabalho_reserva` | vazio | quem assume quando falta cota |
| `trabalho_pasta` | `~/.jarvis5/area` | onde a CLI abre |
| `trabalho_permissao` | `padrao` | `padrao` ou `total` |
| `trabalho_memoria` | `16G` | teto de memória de cada trabalho |
| `trabalhos_juntos` | `1` | quantos ao mesmo tempo |
| `painel_endereco`, `painel_porta`, `painel_hosts` | `127.0.0.1`, `3155`, `[]` | onde o painel atende |

## O que ainda não tem

Voz, WhatsApp, importação da memória do openpcbot v3, caixa Docker por comando e reserva com modelo local. Estão na fase 3 da arquitetura.

## Desenvolvimento

`./testar.sh` roda tudo em paralelo, sem abrir CLI, rede ou a cota real. Falhas em [FALHAS.md](FALHAS.md), versões em [CHANGELOG.md](CHANGELOG.md). Licença [MIT](LICENSE).

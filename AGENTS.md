# Jarvis v5 INTELECTO

Leia README.md e docs/ARQUITETURA.md antes de mexer.

- Python puro, só biblioteca padrão. Nada de `pip install`.
- Claude e Codex só pela assinatura. Nenhum adaptador de API. Modelo local só com aprovação explícita do Nei.
- Nome de modelo nunca no código: nível do `~/.config/inema/modelos.env`. Este projeto nunca edita esse arquivo.
- `./testar.sh` passa antes de todo commit. Teste nunca abre `claude`, `codex`, Telegram nem a trava de cota real (ver `tests/base.py`).
- Regra nova na trava: caso em `tests/test_trava.py`. Na dúvida, perguntar ao dono, nunca liberar.
- `jarvis5/cota.py` segue as regras de `openpcbotv3/src/fila/cota.ts` e do `ia_motor.py`: mudou lá, mudar aqui.
- Tela: nada de `innerHTML`; todo texto por `textContent`. Mudou a tela, abrir num navegador de verdade e olhar.
- Migração já aplicada não se edita: cria-se outra em `banco.py`.
- Não tocar no openpcbot v3, no intelecto e no intelecto-v2 a partir daqui. Bot do Telegram sempre próprio.
- Não ligar serviço, cron ou bot sem ordem do Nei.
- Autor e committer: inematds <inematds@gmail.com>. Publicação via git.
- Falha real corrigida: uma linha no topo da tabela do FALHAS.md. Mudou o fluxo: atualizar "O processo, do início ao fim" no mesmo commit.

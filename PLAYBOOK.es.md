# Playbook: arma tu Jarvis desde la carpeta vacía

**🇧🇷 [Português](PLAYBOOK.md) · 🇺🇸 [English](PLAYBOOK.en.md) · 🇪🇸 [Español](PLAYBOOK.es.md)**

## Lo que vas a construir

Un asistente que recibe pedidos por Telegram o por el navegador, responde al instante lo que es corto, pone en la cola lo que es largo y te deja gobernar todo desde un panel. Corre en tu computadora, con la suscripción de Claude Code o de Codex.

```
Telegram ─┐             ┌─ comando con barra    → responde sin IA
Panel    ─┼→ NÚCLEO ────┼─ CARRIL CONVERSACIÓN  → la IA piensa, el programa ejecuta (candado + aprobación)
Terminal ─┘             └─ CARRIL TRABAJO       → cola → Claude Code o Codex completo
                              todo en un SQLite → PANEL
```

## Antes de empezar

- Linux y Python 3.10 o más nuevo. Probado el 24/12/2026 con Python 3.12. Ningún paquete que instalar.
- Claude Code o Codex con inicio de sesión por la suscripción, solo para el uso real. Los pasos 1 a 7 corren sin IA.
- Costo: el kit es gratis. La construcción con agente gasta el límite de tu plan.

Dos maneras de seguir: **pídele a tu IA** que escriba cada archivo con el pedido del paso, o **copia el archivo listo** del repositorio `https://github.com/inematds/jarvis-v5-intelecto`. La verificación es la misma.

## El árbol final

```
jarvis5/
  config.py       configuración y modelo por nivel
  banco.py        SQLite, tablas y migración
  trava.py        lo que corre directo, lo que pregunta, lo que nunca corre
  memoria.py      hechos guardados, con búsqueda
  rotinas.py      recordatorios y trabajos con hora
  cota.py         límite de la suscripción: verificar, guardar, soltar
  motores/        Claude Code, Codex y un motor de mentira para pruebas
  trabalhos.py    la cola y quien la ejecuta
  ferramentas.py  lo que la conversación puede pedir
  conversa.py     la IA piensa en JSON, con freno de rondas
  comandos.py     comandos con barra
  nucleo.py       recibe, elige el carril, entrega
  canais/telegram.py
  painel/         contraseña, API, servidor y la pantalla
  cli.py, demo.py, identidade/
tests/            un archivo por tema
testar.sh         corre todo al mismo tiempo
```

## Paso 1. La carpeta 🧠

Objetivo: un lugar vacío, con control de versiones.

```bash
mkdir -p ~/projetos/meu-jarvis && cd ~/projetos/meu-jarvis && git init -b main
mkdir -p jarvis5/motores jarvis5/canais jarvis5/painel/web jarvis5/identidade tests
```

Verifica: `ls` → `jarvis5  tests`

## Paso 2. El candado, antes que nada 🤖

Objetivo: decidir lo que la IA puede ejecutar antes de que exista la IA. Archivos: `jarvis5/__init__.py`, `jarvis5/trava.py`, `tests/__init__.py`, `tests/test_trava.py`.

Pedido para tu IA:

```text
Escribe jarvis5/trava.py en Python puro. classificar(comando, area) devuelve livre, aprovar o bloqueado.
livre es la excepción: programa de una lista corta de lectura, solo con opciones que yo listé, sin ningún carácter
de shell y solo con rutas dentro de area, siguiendo los enlaces simbólicos. Devuelve el argv para ejecutar sin shell.
bloqueado: borrar una carpeta del sistema o personal, formatear el disco, apagar, volverse administrador, descargar y ejecutar.
Todo lo demás es aprovar. En caso de duda, aprovar. Escribe las pruebas antes, con casos que parecen lectura y no lo son:
"ls & touch x", "sort -o a b", "cat ../fora", "cat atalho-para-fora".
```

Verifica: `python3 -m unittest tests.test_trava` → `Ran 6 tests` y `OK`

## Paso 3. Base de datos, memoria y rutinas 🤖

Objetivo: recordar las cosas y avisar a la hora. Archivos: `config.py`, `banco.py`, `memoria.py`, `rotinas.py`, `identidade/ALMA.md`, `identidade/DONO.md`.

El punto que importa: la próxima hora de la rutina se graba **antes** de ejecutar. Una caída a la mitad pierde una vez, nunca repite. Y, si no hay nada vencido, no se graba ninguna línea.

Verifica:

```bash
python3 -c "
import tempfile
from jarvis5.banco import Banco
from jarvis5.memoria import Memorias
m = Memorias(Banco(tempfile.mkdtemp() + '/a.db'))
m.salvar('A reunião é às três'); print(m.buscar('reuniao')[0]['texto'])"
```

→ `A reunião é às três`

## Paso 4. La cuota 🤖

Objetivo: un pedido sin límite disponible no muere. Archivo: `jarvis5/cota.py`.

Solo vale el rechazo **estructurado** que devuelve la CLI, nunca un texto parecido dentro de una respuesta. Guarda la hora de regreso y verifícala antes de abrir el programa de nuevo.

Verifica:

```bash
INEMA_COTA_DB=$(mktemp -d)/c.sqlite python3 -c "
import time
from jarvis5 import cota
cota.registrar('claude', {}, time.time() + 7200)
try: cota.conferir('claude', {})
except cota.SemCota: print('guardado até a cota voltar')"
```

→ `guardado até a cota voltar`

## Paso 5. Los motores y la cola 🤖

Objetivo: ejecutar un trabajo de principio a fin, con un motor de mentira. Archivos: `motores/`, `trabalhos.py`.

Pedido para tu IA:

```text
Escribe jarvis5/trabalhos.py: cola en SQLite con los estados aguardando_ok, fila, rodando, feito, falhou, cancelado.
Un trabajo es una llamada de la CLI en un grupo de procesos propio, con tope de tiempo y de memoria. Cancelar cambia el
estado en la base de datos y eso mata al grupo. Al volver a encender, lo que estaba corriendo pasa a falhou y no se repite solo.
Sin cuota antes de empezar: la reserva asume una vez, o el pedido vuelve a la cola con hora. Sin cuota a la mitad: guarda la
sesión y continúa en ella. Un trabajo propuesto por la IA espera mi sí; lo que yo pedí empieza directo.
```

Verifica:

```bash
JARVIS5_HOME=$(mktemp -d) python3 -c "
from jarvis5 import config as c
from jarvis5.banco import Banco
from jarvis5.trabalhos import Trabalhos
f = c.Config(trabalho_motor='falso', trabalho_memoria=''); c.preparar(f)
t = Trabalhos(f, Banco(f.banco), lambda *a: True); i = t.criar('painel', 'painel', 'faça x')['id']
t.passo(); print(t.pegar(i)['estado'])"
```

→ `feito` (tarda unos 6 segundos)

## Paso 6. Núcleo, conversación y Telegram 🤖

Objetivo: unir los carriles. Archivos: `ferramentas.py`, `conversa.py`, `comandos.py`, `nucleo.py`, `canais/`, `tests/base.py` y las pruebas de cuota, núcleo, trabajos y Telegram.

Tres reglas que evitan la mayoría de los defectos:

1. el mensaje y el trabajo que genera se graban en la misma transacción;
2. la respuesta solo se marca como entregada después de que el canal confirma, parte por parte;
3. un "sim" suelto solo vale para una pregunta reciente.

Verifica: `python3 -m unittest tests.test_cota tests.test_nucleo tests.test_trabalhos tests.test_telegram` → `Ran 101 tests` y `OK`

## Paso 7. El panel 🤖

Objetivo: gobernar desde el navegador. Archivos: `painel/`, `cli.py`, `demo.py`, `__main__.py`, `tests/test_painel.py`, `testar.sh`.

Contraseña siempre, incluso en tu propia computadora: otra página abierta en el navegador también alcanza esa dirección. Escritura solo con el origen correcto. Ningún texto que venga de afuera se convierte en HTML.

Verifica: `./testar.sh` → seis líneas que empiezan con `ok`. Después, `python3 -m jarvis5 demo` y abre http://127.0.0.1:3155 con la contraseña que aparece.

## Paso 8. Encender de verdad 🧠

```bash
python3 -m jarvis5 verificar     # verifica el inicio de sesión y la instalación, sin llamar al modelo
python3 -m jarvis5 ligar         # muestra la contraseña del panel la primera vez
```

Verifica: pregunta "¿qué día es hoy?" en la pantalla Conversa.

Telegram: crea un bot **nuevo** en BotFather y sigue la sección Telegram del [README](README.es.md).

## Programación y seguimiento ⚙️

Las rutinas son del propio asistente: no necesitan cron. Para que arranque junto con la computadora, usa `servico/jarvis5.service`:

- estado: `systemctl --user status jarvis5`
- registro del servicio: `journalctl --user -u jarvis5 -n 50`
- lo que pasó ahí adentro: pantalla Registro del panel
- detener: botón Parar tudo, `/parar` en el chat o `systemctl --user stop jarvis5`

## Cuando algo salga mal

| Síntoma | Qué hacer |
|---|---|
| El pedido falla con la cuota agotada, en vez de esperar | El mensaje de la CLI cambió. Guarda el rechazo real en `tests/test_cota.py` y ajusta `cota.py`. |
| El panel muestra `[object HTMLElement]` | Faltó aplanar una lista al armar la pantalla. Ejecuta `tests/navegador/rodar.sh`. |
| El bot se detuvo con "outro programa usa este mesmo bot" | Dos programas con el mismo token. Crea un bot solo para este. |
| Codex dice que no tiene internet | Es el modo `padrao`. Mira la tabla medida en el README. |
| "migração mudou depois de aplicada" | No edites una tabla ya creada: agrega otra migración en `banco.py`. |

## Próximos pasos

Cambia `identidade/ALMA.md` por el estilo que tú quieras. Para un agente de atención o un asistente de equipo, cambia las herramientas en `ferramentas.py` y deja el candado como está. Una herramienta nueva siempre entra con una prueba de lo que **no** puede hacer.

# Jarvis v5 INTELECTO

[![Jarvis v5 INTELECTO: tú pides desde el celular, él trabaja, tú gobiernas](guia/assets/banner-es.jpg)](https://inematds.github.io/jarvis-v5-intelecto/guia/es/)

**🇧🇷 [Português](README.md) · 🇺🇸 [English](README.en.md) · 🇪🇸 [Español](README.es.md)**

**Tú pides desde el celular. Tu Jarvis trabaja. Tú gobiernas desde un panel.**

## Qué es

Ya pagas Claude o ChatGPT, pero el trabajo solo avanza contigo frente a la pantalla. Jarvis v5 INTELECTO es un asistente gratuito que instalas en tu computadora. Responde preguntas, guarda lo que le contaste y programa recordatorios al instante; el trabajo largo entra en una cola y lo hacen Claude Code o Codex, las IA que modifican archivos y ejecutan programas. Todo aparece en un panel en el navegador, donde apruebas, cancelas, rehaces y programas. Necesitas una computadora con Linux que quede encendida y una de esas suscripciones.

Es la primera versión (5.0.0), todavía sin uso diario. Telegram pasó las pruebas con un servidor de prueba, todavía no con un bot de verdad. El programa habla portugués: sus pantallas, botones y mensajes no están traducidos. Para aprobar, toca «Sim, pode» (sí, puedes) o escribe «sim», con m; «sí» no vale.

## 📖 Guía de uso

Guía completa (qué hace, las dudas y cómo empezar): **https://inematds.github.io/jarvis-v5-intelecto/guia/es/**

Construir desde cero, desde la carpeta vacía: **[PLAYBOOK.es.md](PLAYBOOK.es.md)**

## Pídeselo a tu IA

Abre Claude Code o Codex en la computadora que va a quedar encendida y pega:

```text
Lee el repositorio https://github.com/inematds/jarvis-v5-intelecto (el README y docs/ARQUITETURA.md). Explícame en lenguaje sencillo qué hace Jarvis v5, qué no hace y qué le permite hacer a la IA en mi computadora el permiso "padrao". No instales ni cambies nada antes de mi sí.
Con mi sí: descarga el kit en una carpeta mía, ejecuta la verificación de la instalación y la demostración, y dime la dirección y la contraseña para que yo abra el panel.
```

## Cuánto cuesta

El kit es gratis y no cobra por uso. Necesitas tener una computadora con Linux y una suscripción de Claude o de ChatGPT; revisa el precio en el sitio oficial de cada una. Cada respuesta y cada trabajo consumen el límite de ese plan.

- **🧠 IA:** responde en la conversación y hace el trabajo, mediante la suscripción. No se usa ninguna API de IA.
- **⚙️ Programa, sin IA:** cola, recordatorios, memoria, comandos con barra y panel.
- **🔌 Servicio externo:** solo Telegram, si quieres usarlo desde el celular. Crear un bot ahí es gratis.

## Qué incluye el kit

Este kit sirve para que tengas un asistente en tu computadora que recibe pedidos a distancia, trabaja con la IA que ya tienes contratada y obedece a tu panel. Para eso, recibes:

**Las piezas principales**

- **[Panel de gestión](jarvis5/painel)**: muestra lo que te está esperando y permite aprobar, cancelar, rehacer y programar.
- **[Conversación con aprobación](jarvis5/conversa.py)**: responde, guarda datos y pregunta antes de tocar la computadora.
- **[Cola de trabajos](jarvis5/trabalhos.py)**: entrega el trabajo largo a Claude Code o a Codex y espera cuando se acaba el límite.
- **[Rutinas](jarvis5/rotinas.py)**: te recuerda cosas e inicia trabajos a la hora programada.
- **[Memoria](jarvis5/memoria.py)**: guarda lo que le contaste; tú corriges y borras cuando quieras.
- **[Conexión con Telegram](jarvis5/canais/telegram.py)**: recibe texto, foto y archivo, y solo te responde a ti.

**Lo que viene incluido**

- **[Demostración](jarvis5/demo.py)** (`python3 -m jarvis5 demo`): abre el panel con datos inventados, sin IA y sin internet, y borra todo al cerrar.
- **[Verificación de la instalación](jarvis5/cli.py)** (`python3 -m jarvis5 verificar`): dice qué le falta a tu computadora, sin gastar el límite del plan.
- **[Playbook](PLAYBOOK.es.md)**: muestra cómo armar un asistente así desde la carpeta vacía, con pedidos para la IA.
- **[Análisis](docs/ANALISE.md) (en portugués) y [diseño del sistema](docs/ARQUITETURA.md) (en portugués)**: cuentan qué vino de los dos proyectos anteriores y por qué.
- **[Pruebas automáticas](tests)**: verifican cola, límite, aprobación, contraseña y entrega en 117 casos.

---

## Instalación técnica

Python 3.10+, Linux, ningún paquete. El código es nuevo; las ideas vinieron de INTELECTO v2 (el modelo solo piensa, el programa ejecuta con bloqueo) y de openpcbot v3 (cola, cuota y agente completo).

```bash
git clone https://github.com/inematds/jarvis-v5-intelecto && cd jarvis-v5-intelecto
python3 -m jarvis5 verificar
```

### Verlo funcionando en 1 minuto

```bash
python3 -m jarvis5 demo
```

Abre el panel en http://127.0.0.1:3155 con datos inventados. No usa IA ni internet, y borra todo al cerrar (Ctrl+C).
La contraseña aparece en la terminal.

## El proceso, de principio a fin

| # | Paso | Comando | Quién |
|---|---|---|---|
| 1 | Iniciar sesión con la suscripción en la CLI, si todavía no lo hiciste | `claude` o `codex login` | 🧠 tú |
| 2 | Verificar la instalación (no llama al modelo) | `python3 -m jarvis5 verificar` | ⚙️ programa |
| 3 | Encender; la primera vez muestra la contraseña del panel | `python3 -m jarvis5 ligar` | 🧠 tú |
| 4 | Telegram, opcional: crear un bot **propio** en BotFather, poner el token en `~/.jarvis5/segredos.env` y tu id en `telegram_donos` | ver abajo | 🧠 tú |
| 5 | Pedir algo en el chat o en el panel | "haz una guía del proyecto X" | 🧠 tú |
| 6 | Elegir la pista, verificar la cuota, poner en la cola | automático | ⚙️ programa |
| 7 | Hacer el trabajo | `claude -p` o `codex exec` | 🤖 agente |
| 8 | Entregar en el chat y en el panel; reenviar si no llegó | automático | ⚙️ programa |
| 9 | Continuar: responder al mensaje del resultado, o `/job <n> <texto>` | en el chat | 🧠 tú |
| 10 | Dejarlo siempre encendido, opcional | `servico/jarvis5.service` | 🧠 tú |

### Telegram

```bash
printf 'JARVIS5_TELEGRAM_TOKEN=%s\n' 'o token do BotFather' > ~/.jarvis5/segredos.env && chmod 600 ~/.jarvis5/segredos.env
```

Enciéndelo, envía `/id` al bot, pon el número en `telegram_donos` en `~/.jarvis5/config.json` y reinicia. Nunca uses el token de un
bot que ya está en uso: los dos se quedan sordos. Si ocurre, este canal se detiene solo y avisa en el panel.

## Las dos pistas

| | Conversación | Trabajo |
|---|---|---|
| Ejemplo | "recuérdame pagar la luz el viernes" | "haz un reel sobre tornados" |
| Quién ejecuta | Jarvis, con bloqueo y aprobación | la CLI completa, con sus propios permisos |
| Internet y proyectos | no | depende de la CLI y del permiso (abajo) |
| Si se acaba la cuota | usa la reserva o avisa | usa la reserva o guarda el pedido y lo ejecuta cuando vuelva |

**El bloqueo solo protege la pista de conversación.** En el trabajo rigen los permisos de tu CLI. En el modo predeterminado rigen el `defaultMode` y las reglas de tu
`settings.json`, y tus hooks: lo que ella pediría confirmar se niega, y la negación aparece en el resultado. Con la CLI en
`auto`, crea archivos, lee tus proyectos y ejecuta comandos sin preguntar, igual que en la terminal. Para que no pregunte nada, cambia
`trabalho_permissao` a `"total"` en `config.json`: eso le da el mismo poder que tú tienes en la terminal. El panel no cambia esta opción.

| Medido el 24/12/2026, `trabalho_permissao: "padrao"` | Claude Code (`defaultMode: auto`) | Codex |
|---|---|---|
| Crear un archivo en la carpeta de trabajo | sí | sí |
| Leer otros proyectos y ejecutar comandos | sí | sí |
| Escribir fuera de la carpeta de trabajo | según tus reglas | no |
| Internet | sí, salvo lo que bloquee un hook tuyo | **no** |

Por eso Codex en el modo predeterminado sirve para escribir y programar, pero no para publicar. Para publicar con él hace falta `"total"`.

## El panel de gestión

Hoje · Conversa · Trabalhos · Rotinas · Memória · Ajustes · Registro. Contraseña siempre, incluso en 127.0.0.1.
Si perdiste la contraseña: `python3 -m jarvis5 senha`. Para abrirlo desde afuera, usa un túnel con HTTPS y agrega el nombre en `painel_hosts`. El túnel tiene que enviar el encabezado `X-Forwarded-Proto: https` (Cloudflare Tunnel lo envía); sin él, el inicio de sesión se rechaza.

## Configuración (`~/.jarvis5/config.json`)

| Campo | Predeterminado | Qué hace |
|---|---|---|
| `conversa_motor`, `trabalho_motor` | `claude` | `claude` o `codex` |
| `conversa_nivel`, `trabalho_nivel` | `MENOR`, `EXECUTOR` | nivel del `modelos.env`; el modelo no queda en el código |
| `conversa_reserva`, `trabalho_reserva` | vacío | quién asume cuando falta cuota |
| `trabalho_pasta` | `~/.jarvis5/area` | dónde se abre la CLI |
| `trabalho_permissao` | `padrao` | `padrao` o `total` |
| `trabalho_memoria` | `16G` | tope de memoria de cada trabajo |
| `trabalhos_juntos` | `1` | cuántos al mismo tiempo |
| `painel_endereco`, `painel_porta`, `painel_hosts` | `127.0.0.1`, `3155`, `[]` | dónde atiende el panel |

## Lo que todavía no tiene

Voz, WhatsApp, importación de la memoria de openpcbot v3, caja Docker por comando y reserva con modelo local. Están en la fase 3 de la arquitectura.

## Desarrollo

`./testar.sh` ejecuta todo en paralelo, sin abrir la CLI, la red ni la cuota real. Fallas en [FALHAS.md](FALHAS.md), versiones en [CHANGELOG.md](CHANGELOG.md). Licencia [MIT](LICENSE).

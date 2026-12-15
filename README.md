# stork-server

Recibe los botones de los avisos de Telegram de Stork Agents y los ejecuta sobre GitHub: ejecutar un plan, descartar o reintentar una tarea y mergear un PR del agente (con confirmación). No guarda estado: GitHub es la fuente de verdad.

## Variables

| Variable | Qué es |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot |
| `TELEGRAM_USER_ID` | Único usuario de Telegram que puede apretar botones |
| `TELEGRAM_WEBHOOK_SECRET` | De 32 a 256 caracteres (letras, números, `_`, `-`); va en la ruta del webhook y en la cabecera de Telegram |
| `GITHUB_TOKEN` | Token fine-grained, solo de los repos permitidos: Issues, Pull requests y Contents en escritura |
| `REPOS` | Lista `dueño/repo` separada por comas |
| `PUBLIC_URL` | URL https pública del servicio; con ella registra el webhook al arrancar |

Los secretos van solo como variables del servicio, nunca en el repo.

## Tests

`./run-tests.sh` (usa Docker con Python 3.12).

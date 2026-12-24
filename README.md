# stork-server

Recibe los botones de los avisos de Telegram de Stork Agents y los ejecuta sobre GitHub: ejecutar un plan, descartar o reintentar una tarea y mergear un PR del agente (con confirmación). También crea tareas (`/tarea` en Telegram o la página Nueva tarea del panel). Además sirve un panel web (inicio, planta, proyectos, consumo y fábrica) con el recorrido de cada tarea y su costo. No guarda estado: GitHub es la fuente de verdad.

## Variables

| Variable | Qué es |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Token del bot |
| `TELEGRAM_USER_ID` | Único usuario de Telegram que puede apretar botones |
| `TELEGRAM_WEBHOOK_SECRET` | De 32 a 256 caracteres (letras, números, `_`, `-`); va en la ruta del webhook y en la cabecera de Telegram |
| `GITHUB_TOKEN` | Token fine-grained, solo de los repos permitidos: Issues, Pull requests y Contents en escritura; Actions en lectura (para el panel) |
| `REPOS` | Lista `dueño/repo` separada por comas |
| `PUBLIC_URL` | URL https pública del servicio; con ella registra el webhook al arrancar |
| `PANEL_PASSWORD_HASH` | Hash scrypt de la contraseña del panel. Si falta, el panel queda apagado y los botones siguen andando |
| `PANEL_SESSION_SECRET` | De 32 a 256 caracteres (letras, números, `_`, `-`); firma la cookie de sesión. Obligatoria si hay hash |
| `MAX_POR_DIA` | Tope diario de corridas del motor (por defecto 10); solo para mostrar el contador |

## Panel

Para generar el hash sin que la contraseña quede en ningún lado:

```
docker run --rm -it -v "$PWD:/app" -w /app python:3.12-slim sh -c "pip install -q -r requirements.txt && python -m app.panel.sesion"
```

Cargá el resultado como `PANEL_PASSWORD_HASH`; el secreto de sesión se puede generar con `openssl rand -hex 32`. Entran solo quienes saben la contraseña: 5 intentos fallidos bloquean 15 minutos y la sesión dura 12 horas. Ejecutar y Reintentar actúan directo; Mergear y Descartar mandan primero una confirmación a Telegram. Los costos son el equivalente al precio de la API, no lo facturado.

Los secretos van solo como variables del servicio, nunca en el repo.

**Inicio** (`/`): el resumen del día: cuántas tareas esperan tu decisión y cuántas están en marcha, las corridas de hoy contra el tope, el costo de hoy y del mes, y debajo las listas de lo que te toca, lo que corre y lo terminado hoy.

**Fábrica** (`/fabrica`): explicación con dibujos de cómo actúa la fábrica: los nueve roles, el mapa de caminos que puede tomar una tarea y el recorrido paso a paso. Es una página fija, no lee GitHub.

**Planta** (`/planta`): un carril por tarea con sus estaciones (Ficha, Tu OK, Dev, Tests, QA, Riesgo, Merge; Plan y Sup. cuando participan). Lo que te toca aparece primero, con el motivo, qué autoriza tu respuesta y los botones. Debajo van las tareas en marcha, en cola y terminadas hoy.

**Por dónde va** (arriba en el detalle de cada tarea, antes del Recorrido): el mismo mapa de caminos de la Fábrica, con lo que la tarea ya recorrió iluminado en secuencia y la estación donde está ahora latiendo. Sale de los pasos de costos, el riesgo, la revisión y, si hay una corrida en curso, de los trabajos de GitHub Actions (`app/panel/mapa.py`). Sin JavaScript: solo CSS.

**PR en conflicto:** si otro cambio se fusionó antes y el PR del agente ya no se puede fusionar, la tarea pasa a «PR en conflicto» y aparece entre las que esperan tu decisión. *Rehacer sobre la rama actual* reintenta la tarea: el motor la reconstruye sobre la rama principal de ahora y el PR se actualiza solo. En un plan no se ofrece (el motor sigue sobre la rama existente): ahí el conflicto se resuelve en GitHub. El panel lo detecta consultando el detalle de cada PR abierto, así que puede tardar hasta un minuto en aparecer.

Cada tarea tiene su pantalla con una línea de tiempo: resultado, modelo, costo y duración de cada paso, más las observaciones del QA y el diagnóstico del supervisor. La hora es la del final de la corrida, así que los pasos de una misma corrida la comparten.

Las tareas con una ficha esperando se aprueban con el botón Aprobar (en Telegram, el botón del aviso); la ficha completa está en la pantalla de la tarea.

Muestra el riesgo (`bajo` o `alto`) que calcula el motor, con sus motivos, leído del comentario del bot con marca `stork-riesgo`.

## Nueva tarea

- **Panel:** botón *Nueva tarea* (título, qué hay que hacer, criterios opcionales y cómo se hace: *Que Stork decida* —la opción por defecto—, Haiku, Sonnet o planificada por el arquitecto). *Que Stork decida* pone la etiqueta `ficha`: el Analista arma la ficha, vos la aprobás y se construye con el modelo que sugirió; si la ficha dice que el pedido es grande, el panel te ofrece *Planificar con el arquitecto (recomendado)* en primer lugar. *Crear sin ejecutar* deja el issue con la etiqueta `espera`; después se ejecuta desde la Planta.
- **Telegram:** `/tarea Título` y, en las líneas siguientes, qué hay que hacer (solo en el chat privado con el bot). El bot responde una vista previa con botones y no crea nada hasta que toques uno.
- Con el tope diario de corridas lleno solo se puede crear sin ejecutar. Si ya hay una tarea abierta con el mismo título creada hace menos de 2 minutos, no crea otra.

## Tests

`./run-tests.sh` (usa Docker con Python 3.12).

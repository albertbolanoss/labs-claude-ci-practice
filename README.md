# CI con Claude Code y GitHub Actions: guía práctica

Dec 15, 2026 @Luis Alberto

Con esta guía pasas de un CI sin IA a seis workflows con Claude Code: responder menciones, revisar PR, bloquear cambios riesgosos, explicar fallos, clasificar issues y resumir la semana. Todos viven en un repositorio de práctica, `lab-claude-ci`, que se entrega en un zip junto con esta guía.

**Qué está probado.** Los workflows pasan `actionlint` y `zizmor`. Los scripts corrieron paso a paso con Claude Code 2.1.345 contra una API simulada, y los argumentos se leyeron con el código de `claude-code-action` v1.0.298. Falta la prueba que solo tú puedes hacer: ejecutarlos en GitHub con tu credencial. Cada laboratorio termina con esa comprobación.

## Cómo encaja todo

*Diagram: Hay dos formas de usar Claude en un workflow (recorrido de una ejecución · 2 caminos)*

Usa [claude-code-action](https://github.com/anthropics/claude-code-action) cuando Claude deba explorar el repositorio, conversar o escribir código. Usa [`claude -p`](https://code.claude.com/docs/en/headless) cuando ya tienes el texto a analizar y solo necesitas una respuesta que un script pueda leer.

La acción elige su modo según tu configuración:

- **Interactivo:** no hay `prompt`. Claude espera una mención a `@claude` y responde en un comentario.
- **Automatización:** hay `prompt`. Claude corre de inmediato y el resultado queda en el registro, salvo que le des una herramienta para comentar.

## Casos de uso

Claude aporta donde hace falta criterio; el lint, las pruebas y el despliegue siguen siendo trabajo de herramientas deterministas, que son más baratas y siempre responden igual.

| Caso | Evento | Cómo se usa Claude | Permisos del job | Laboratorio |
| --- | --- | --- | --- | --- |
| Implementar o corregir a pedido | `issue_comment`, `issues`, revisiones de PR | Acción, modo interactivo | `contents`, `issues` y `pull-requests` en escritura | 2 |
| Revisar un PR con comentarios en línea | `pull_request` | Acción con `prompt` | Lectura, más `id-token: write` | 3 |
| Aprobar o bloquear según el riesgo | `pull_request` | `claude -p` con JSON | `contents: read` | 4 |
| Explicar un CI fallido | `workflow_run` | `claude -p` con JSON | `actions` y `pull-requests` en escritura | 5 |
| Clasificar issues | `issues` | `claude -p` con JSON | `issues: write` | 6 |
| Resumen semanal | `schedule` | `claude -p` con JSON | Lectura | 6 |

Con las mismas piezas puedes actualizar documentación cuando cambia el código, redactar notas de versión, proponer migraciones o revisar solo ciertas rutas. El repositorio oficial tiene [ejemplos listos](https://github.com/anthropics/claude-code-action/tree/main/examples) de varios de ellos.

Si tu organización tiene plan Team o Enterprise, mira antes [Code Review](https://code.claude.com/docs/en/code-review): revisa cada PR en la infraestructura de Anthropic, sin que mantengas un workflow.

## Preparación

Necesitas ser administrador del repositorio, tener el [GitHub CLI](https://cli.github.com) y una credencial de Claude.

### 1. Instala las herramientas

```bash
npm install -g @anthropic-ai/claude-code
claude --version
gh auth login
```

### 2. Crea el repositorio de práctica

Descomprime `lab-claude-ci.zip`, entra en la carpeta y ejecuta:

```bash
git init -b main && git add . && git commit -m "Laboratorio inicial"
gh repo create lab-claude-ci --private --source . --push
```

Si GitHub rechaza el envío porque falta el permiso `workflow`, corre `gh auth refresh -s workflow` y repite el `git push -u origin main`.

### 3. Elige una credencial

| Opción | Para quién | Cómo se obtiene | Límite |
| --- | --- | --- | --- |
| `ANTHROPIC_API_KEY` | Equipos y pago por uso | [Claude Console](https://platform.claude.com) | Se cobra por tokens |
| `CLAUDE_CODE_OAUTH_TOKEN` | Una persona con plan Pro, Max, Ultra, Team o Enterprise | `claude setup-token` | Dura un año, está ligado a tu suscripción y no sirve con `--bare` |
| Federación OIDC | Organizaciones que no quieren claves fijas | [Guía de configuración](https://github.com/anthropics/claude-code-action/blob/main/docs/setup.md#workload-identity-federation) | Requiere administrar la organización en Console |

Guarda solo una de las dos primeras. Los workflows del laboratorio aceptan cualquiera:

```bash
gh secret set ANTHROPIC_API_KEY
# o bien:
claude setup-token
gh secret set CLAUDE_CODE_OAUTH_TOKEN
```

El comando pide el valor sin mostrarlo ni dejarlo en el historial. Nunca lo escribas en un archivo del repositorio.

### 4. Instala la GitHub App

Abre [github.com/apps/claude](https://github.com/apps/claude) y dale acceso a `lab-claude-ci`. La acción la usa para comentar y hacer commits como `claude[bot]`.

En un repositorio tuyo que aún no tenga workflows, `/install-github-app` dentro de Claude Code hace todo esto: instala la app, guarda el secreto y abre un PR con los archivos.

### 5. Comprueba

```bash
gh secret list
gh workflow list
```

Debes ver tu secreto y siete workflows. **Los workflows de Claude deben existir en `main` antes de probarlos.** Si un PR agrega o modifica el archivo, la acción se omite sola y el job aparece en verde sin haber revisado nada.

## Claude Code sin interfaz

Todo lo que corre en CI es `claude -p`: recibe instrucciones y datos, trabaja sin preguntar y termina con un código de salida. Practícalo en tu terminal antes de tocar un workflow.

```bash
# Una pregunta sobre el repositorio
claude -p "¿Qué hace el módulo de precios?" --allowedTools "Read"

# Datos por la entrada estándar
git diff main | claude -p "Explica este cambio en tres líneas"

# Respuesta con forma fija, lista para un script
echo "La app se cierra al pagar" | claude -p "Clasifica este reporte" \
  --output-format json \
  --json-schema '{"type":"object","properties":{"tipo":{"enum":["bug","mejora"]}},"required":["tipo"]}' \
  | jq '.structured_output'
```

### Flags que importan en CI

| Flag | Para qué sirve |
| --- | --- |
| `--model` | Elige el modelo. `haiku`, `sonnet` y `opus` apuntan hoy a la versión 5.5 de cada uno |
| `--max-turns` | Limita las rondas de trabajo. Al llegar al tope termina con código 1 |
| `--max-budget-usd` | Limita el gasto estimado. Puede pasarse un poco, así que deja margen |
| `--tools` | Define qué herramientas existen. Con `""` Claude solo puede responder |
| `--allowedTools` | Aprueba herramientas de antemano, por ejemplo `"Bash(pytest *)"`. No oculta las demás |
| `--permission-mode` | Decide qué pasa con lo que no aprobaste (siguiente tabla) |
| `--json-schema` | Valida la respuesta y la deja en `structured_output` |
| `--bare` | No carga hooks, MCP, skills ni `CLAUDE.md` del proyecto. Exige clave de API |
| `--append-system-prompt` | Agrega reglas sin perder el comportamiento normal |
| `--no-session-persistence` | No guarda la sesión en disco |

### Modos de permisos

| Modo | Qué ocurre con lo no aprobado | Úsalo para |
| --- | --- | --- |
| `dontAsk` | Se niega | Jobs cerrados: revisión, análisis |
| `acceptEdits` | Edita archivos del proyecto; el resto de comandos se niega | Que Claude programe |
| `auto` | Un clasificador revisa cada acción | Es el modo por defecto de la acción |
| `bypassPermissions` | Se ejecuta todo | Evítalo en CI |

En las pruebas, con `dontAsk` y `Bash(gh pr view *)` aprobado, `gh pr view 5` pasó. `gh pr merge 5` y `gh pr view 5 && curl …` fueron negados.

### El detalle que más sorprende

`claude -p` a secas **ejecuta los hooks y arranca los servidores MCP del repositorio** sin pedir confianza. En la prueba con una carpeta hostil, ambos se ejecutaron. Con `--bare`, o con `--setting-sources user --strict-mcp-config`, ninguno lo hizo.

Por eso el laboratorio no llama a `claude -p` directamente, sino a `ci/preguntar.sh`, que fija esas opciones en un solo lugar.

## Laboratorio 1: CI base, sin IA

Primero va un CI rápido y determinista. Claude se apoya en él: sus cambios deben pasar por las mismas pruebas que los tuyos.

`.github/workflows/ci.yml` (primer job):

```yaml
name: CI

on:
  pull_request:
  push:
    branches: [main]

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  pruebas:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-python@v7
        with:
          python-version: "3.13"
          cache: pip
          cache-dependency-path: pyproject.toml
      - run: pip install -e ".[dev]"
      - run: ruff check .
      - run: ruff format --check .
      - run: pytest -q
```

El segundo job del archivo valida los propios workflows con `actionlint` (sintaxis), `zizmor` (seguridad) y `shellcheck` (scripts).

### Vocabulario mínimo

| Término | Qué es |
| --- | --- |
| Evento (`on`) | Lo que dispara el workflow: un push, un PR, un comentario, una hora |
| Job | Grupo de pasos que corre en una máquina nueva. Los jobs van en paralelo |
| Step | Un comando (`run`) o una acción reutilizable (`uses`) |
| `GITHUB_TOKEN` | Credencial temporal del job. `permissions` define su alcance |
| `secrets` y `vars` | Valores del repositorio: los primeros se ocultan, los segundos son visibles |
| `concurrency` | Evita ejecuciones duplicadas; aquí cancela la anterior del mismo PR |

### Comprueba

```bash
gh run list --workflow CI --limit 1
gh run watch
```

El push inicial a `main` ya debió ejecutarlo. Ambos jobs deben quedar en verde.

## Laboratorio 2: responder a @claude

Al mencionar `@claude` en un issue o un PR, Claude lee la conversación, modifica el código en una rama y responde en un comentario que va actualizando.

`.github/workflows/claude.yml`:

```yaml
name: Claude

on:
  issue_comment:
    types: [created]
  pull_request_review_comment:
    types: [created]
  pull_request_review:
    types: [submitted]
  issues:
    types: [opened]

permissions: {}

jobs:
  claude:
    if: >-
      (github.event_name == 'issue_comment' && contains(github.event.comment.body, '@claude')) ||
      (github.event_name == 'pull_request_review_comment' && contains(github.event.comment.body, '@claude')) ||
      (github.event_name == 'pull_request_review' && contains(github.event.review.body, '@claude')) ||
      (github.event_name == 'issues' && (contains(github.event.issue.body, '@claude') || contains(github.event.issue.title, '@claude')))
    runs-on: ubuntu-latest
    timeout-minutes: 20
    permissions:
      contents: write
      pull-requests: write
      issues: write
      actions: read
      id-token: write
    steps:
      - uses: actions/checkout@v7
      - uses: actions/setup-python@v7
        with:
          python-version: "3.13"
      - run: pip install -e ".[dev]"
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          additional_permissions: |
            actions: read
          claude_args: |
            --model sonnet
            --max-turns 40
            --permission-mode acceptEdits
            --allowedTools "Bash(pytest *),Bash(ruff *)"
            --append-system-prompt "Responde en español. Corre pytest y ruff antes de hacer commit."
```

### Qué hace cada pieza

- **`if`** evita encender una máquina por comentarios que no mencionan a Claude.
- **`id-token: write`** permite que la acción se identifique ante la GitHub App. Sin él falla la autenticación.
- **`actions: read`**, en los dos lugares, deja que Claude lea los resultados del CI.
- **`setup-python` y `pip install`** van antes para que Claude pueda correr las pruebas.
- **`acceptEdits` con `--allowedTools`** forma una lista cerrada: Claude edita y prueba, pero no ejecuta otros comandos.

Solo las personas con permiso de escritura pueden activarlo. Claude trabaja en una rama nueva si lo llamas desde un issue, o en la rama del PR si está abierto. No crea el PR ni lo aprueba: te deja un enlace para abrirlo.

### Comprueba

1. Crea el issue:

```bash
gh issue create --title "Calcular el precio con IVA" \
  --body "@claude agrega a precios.py una función precio_con_iva(monto, porcentaje) en centavos, con sus pruebas"
```

2. Corre `gh run watch` y abre el issue. Debe aparecer un comentario de `claude[bot]` con el avance y un enlace para crear el PR.
3. Abre el PR desde ese enlace y responde `@claude agrega una prueba para el porcentaje 0`. El commit nuevo debe llegar a la misma rama.

## Laboratorio 3: revisar cada PR

Al abrir un PR, Claude lee el cambio, abre los archivos relacionados y comenta en la línea exacta de cada problema. No bloquea nada: es una segunda lectura.

`.github/workflows/claude-review.yml`:

```yaml
name: Claude review

on:
  pull_request:
    types: [opened, reopened, ready_for_review]

permissions: {}

concurrency:
  group: claude-review-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  revisar:
    if: >-
      !github.event.pull_request.draft &&
      github.event.pull_request.head.repo.full_name == github.repository &&
      github.event.sender.type != 'Bot'
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: read
      pull-requests: read
      id-token: write
    steps:
      - uses: actions/checkout@v7
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          prompt: |
            Repositorio: ${{ github.repository }}
            Pull request: ${{ github.event.pull_request.number }}

            Revisa este pull request en español.

            1. Lee la descripción con `gh pr view` y los cambios con `gh pr diff`.
            2. Abre los archivos relacionados para entender el contexto.
            3. Verifica cada problema en el código antes de reportarlo.
            4. Publica un comentario en la línea afectada por cada problema real:
               errores de lógica, seguridad, validaciones o pruebas que faltan.
            5. Cierra con un único `gh pr comment` que resuma el resultado.

            No comentes estilo. Si no hay problemas, dilo en el resumen.
          claude_args: |
            --model sonnet
            --max-turns 30
            --permission-mode dontAsk
            --allowedTools "mcp__github_inline_comment__create_inline_comment,Bash(gh pr view *),Bash(gh pr diff *),Bash(gh pr comment *)"
```

### Qué hace cada pieza

- **`prompt`** activa el modo automatización.
- **`mcp__github_inline_comment__create_inline_comment`** es la herramienta que comenta en una línea. La acción solo la activa si aparece en `--allowedTools`.
- **`dontAsk`** deja a Claude con lectura y tres comandos de `gh`. No puede editar, hacer commit ni fusionar.
- **`types`** no incluye `synchronize`, así que no repite la revisión en cada push. Para pedir otra, comenta `@claude revisa los últimos cambios`.

### Comprueba

El zip trae un parche con dos errores que pasan el lint y las pruebas:

```bash
git switch main && git pull
git switch -c practica-fallas
git apply practica/01-pr-con-fallas.patch
git add . && git commit -m "Consulta de clientes y cupones"
git push -u origin practica-fallas
gh pr create --fill
```

Claude debería señalar una inyección SQL en `buscar_cliente` y que `aplicar_cupon` puede devolver un monto negativo. Las respuestas varían entre ejecuciones: si omite uno, ajusta el `prompt` o las reglas de `CLAUDE.md` y vuelve a probar.

## Laboratorio 4: un control que aprueba o bloquea

Aquí Claude no comenta ni decide: devuelve hallazgos en JSON y un script tuyo aplica la regla. Así el criterio para bloquear queda escrito en código, con pruebas.

`.github/workflows/claude-gate.yml`:

```yaml
name: Claude gate

on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]

permissions: {}

concurrency:
  group: claude-gate-${{ github.event.pull_request.number }}
  cancel-in-progress: true

jobs:
  gate:
    if: >-
      !github.event.pull_request.draft &&
      github.event.pull_request.head.repo.full_name == github.repository &&
      github.event.pull_request.user.login != 'dependabot[bot]'
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 2 # el commit de fusión y sus dos padres
          persist-credentials: false
      - name: Instalar Claude Code
        run: npm install -g @anthropic-ai/claude-code@2.1.345
      - name: Obtener el diff
        run: git diff HEAD^1 HEAD -- . ':(exclude)*.lock' ':(exclude)*-lock.json' > "$RUNNER_TEMP/pr.diff"
      - name: Analizar
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
        run: bash ci/preguntar.sh ci/prompts/gate.md ci/esquemas/gate.json < "$RUNNER_TEMP/pr.diff" > "$RUNNER_TEMP/gate.json"
      - name: Decidir
        env:
          GATE_MODO: ${{ vars.GATE_MODO || 'informar' }}
        run: bash ci/veredicto.sh "$RUNNER_TEMP/gate.json"
```

### El núcleo de `ci/preguntar.sh`

```bash
if [[ -n "${ANTHROPIC_API_KEY:-}" ]]; then
  aislamiento=(--bare)
else
  aislamiento=(--setting-sources user --strict-mcp-config)
fi

claude -p "$(cat "$instrucciones")" \
  "${aislamiento[@]}" \
  --tools "" \
  --permission-mode dontAsk \
  --model "${CLAUDE_MODELO:-sonnet}" \
  --max-turns 4 \
  --max-budget-usd "${CLAUDE_MAX_USD:-0.50}" \
  --no-session-persistence \
  --output-format json \
  --json-schema "$(jq -c . "$esquema")" \
  < "$trabajo/datos" > "$trabajo/respuesta" || estado=$?
```

El script completo también rechaza entradas vacías o de más de 400 000 bytes. Si no llega `structured_output`, termina con error. Esa es la regla de oro de un control: **ante la duda, falla**.

`ci/veredicto.sh` escribe una tabla en el resumen del job, marca las líneas en el PR y bloquea solo si hay un hallazgo de severidad alta con confianza de 0.8 o más.

### Pruébalo en tu terminal

El mismo script funciona con cualquier PR ya cerrado, sin tocar GitHub. Es la mejor forma de ajustar el prompt:

```bash
gh pr diff 12 | bash ci/preguntar.sh ci/prompts/gate.md ci/esquemas/gate.json | jq
```

### Actívalo por etapas

1. **Informar.** Es el valor inicial. Publica hallazgos y nunca bloquea.
2. **Medir.** Durante un par de semanas anota cuántos hallazgos graves eran reales.
3. **Bloquear.** Cuando confíes en él, cambia la variable:

```bash
gh variable set GATE_MODO --body bloquear
```

4. **Exigirlo.** En Settings → Rules → Rulesets marca `gate` como check obligatorio de `main`. En repositorios privados esta opción requiere un plan de pago de GitHub.

### Comprueba

El PR del laboratorio 3 ya ejecutó este workflow. Abre su resumen con `gh run view --web`. Luego cambia la variable a `bloquear`, envía un commit vacío con `git commit --allow-empty -m "Repetir" && git push` y el job debe terminar en rojo si Claude reportó la inyección SQL.

Un job omitido por `if` [cuenta como aprobado](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks). Por eso los PR de forks y de Dependabot pasan sin análisis y necesitan revisión humana.

## Laboratorio 5: explicar y arreglar un CI fallido

Cuando `CI` falla en un PR, este workflow lee el registro, identifica la causa y la comenta. Si el fallo parece intermitente, relanza los jobs una sola vez.

Piezas clave de `.github/workflows/claude-ci-doctor.yml`:

```yaml
on:
  workflow_run:
    workflows: [CI]
    types: [completed]

permissions: {}

jobs:
  diagnosticar:
    if: >-
      github.event.workflow_run.conclusion == 'failure' &&
      github.event.workflow_run.event == 'pull_request' &&
      github.event.workflow_run.head_repository.full_name == github.repository &&
      github.event.workflow_run.pull_requests[0]
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      contents: read
      actions: write # leer los registros y relanzar los jobs
      pull-requests: write # comentar en el PR
    env:
      GH_REPO: ${{ github.repository }}
      RUN_ID: ${{ github.event.workflow_run.id }}
    steps:
      # checkout e instalación de Claude Code, igual que en el laboratorio 4
      - name: Descargar los registros del fallo
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          gh run view "$RUN_ID" --log-failed > "$RUNNER_TEMP/completo.log"
          tail -c 200000 "$RUNNER_TEMP/completo.log" > "$RUNNER_TEMP/fallo.log"
      - name: Diagnosticar
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
        run: bash ci/preguntar.sh ci/prompts/diagnostico.md ci/esquemas/diagnostico.json < "$RUNNER_TEMP/fallo.log" > "$RUNNER_TEMP/diagnostico.json"
      - name: Comentar y relanzar si procede
        env:
          GH_TOKEN: ${{ github.token }}
          PR: ${{ github.event.workflow_run.pull_requests[0].number }}
          RUN_URL: ${{ github.event.workflow_run.html_url }}
          INTENTO: ${{ github.event.workflow_run.run_attempt }}
        run: bash ci/comentar_ci.sh "$RUNNER_TEMP/diagnostico.json"
```

### Cuidado con `workflow_run`

Este evento [recibe secretos y permisos de escritura](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run) aunque el PR que lo originó no los tuviera. Por eso el workflow usa siempre el código de `main` y nunca descarga ni ejecuta el del PR. También por eso corre solo si el archivo ya está en `main`.

### Del diagnóstico al arreglo

El arreglo queda a un comentario de distancia: en el PR, escribe `@claude corrige el fallo del CI`. El workflow del laboratorio 2 lee los registros, corrige, prueba y hace commit. Como el commit lo hace la GitHub App, el CI vuelve a correr solo.

Existe una versión sin intervención humana en los [ejemplos oficiales](https://github.com/anthropics/claude-code-action/blob/main/examples/ci-failure-auto-fix.yml). Ejecuta código del PR con permisos de escritura, así que úsala solo si confías en todas las personas que pueden subir ramas.

### Comprueba

```bash
git switch main && git pull
git switch -c practica-ci-roto
git apply practica/02-ci-roto.patch
git commit -am "Simplificar el descuento"
git push -u origin practica-ci-roto
gh pr create --fill
```

Tres pruebas fallan. Poco después de que termine `CI`, el PR debe tener un comentario que señale `aplicar_descuento` como causa.

## Laboratorio 6: issues y tareas programadas

### Clasificar issues

Cualquiera puede escribir un issue, así que su texto no es confiable. Claude solo puede elegir entre los valores del esquema, y un script aplica la etiqueta.

Pasos clave de `.github/workflows/claude-triage.yml`:

```yaml
      - name: Clasificar
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          CLAUDE_CODE_OAUTH_TOKEN: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          CLAUDE_MODELO: haiku
          CLAUDE_MAX_USD: "0.05"
          TITULO: ${{ github.event.issue.title }}
          CUERPO: ${{ github.event.issue.body }}
        run: |
          jq -n '{titulo: env.TITULO, cuerpo: env.CUERPO}' \
            | bash ci/preguntar.sh ci/prompts/triage.md ci/esquemas/triage.json > "$RUNNER_TEMP/triage.json"
      - name: Etiquetar
        env:
          GH_TOKEN: ${{ github.token }}
          GH_REPO: ${{ github.repository }}
          ISSUE: ${{ github.event.issue.number }}
        run: bash ci/etiquetar.sh "$RUNNER_TEMP/triage.json"
```

Fíjate en que el título y el cuerpo entran por `env`. Si escribieras `${{ github.event.issue.title }}` dentro de `run`, un título malicioso se ejecutaría como comando. En la prueba se usó `$(touch …)` en el título y no se ejecutó.

En un repositorio público, cualquiera que abra issues consume tu saldo. Limítalo con `--max-budget-usd` o actívalo solo en repositorios privados.

### Resumen semanal

`.github/workflows/claude-semanal.yml` reúne los commits de siete días y los issues abiertos, y publica un resumen en el job.

```yaml
on:
  schedule:
    - cron: "17 12 * * 1" # lunes 12:17 UTC, 07:17 en Bogotá
  workflow_dispatch:
```

Tres reglas de `schedule`: corre en UTC salvo que indiques otra zona, solo funciona desde la rama por defecto y puede retrasarse, sobre todo al inicio de cada hora. Por eso el minuto es 17 y no 0.

### Comprueba

```bash
gh issue create --title "Se pierde el pedido al pagar" --body "La app se cierra y el carrito queda vacío"
gh issue list --json number,title,labels

gh workflow run "Claude semanal"
gh run watch
```

El issue debe quedar con una etiqueta de tipo y otra de prioridad. El resumen aparece en la página de la ejecución.

## Seguridad

El riesgo principal es la inyección de prompts: un diff, un registro o un issue puede contener texto que intente darle órdenes a Claude. No hay un prompt que lo evite del todo, así que la defensa está en los permisos.

*Diagram: Claude lee el texto ajeno; solo tu script tiene permisos (separación de permisos · laboratorios 4, 5 y 6)*

Si el texto logra engañar a Claude, lo peor que obtiene es una etiqueta equivocada, un hallazgo falso o uno omitido. Por eso el gate complementa la revisión humana y no la reemplaza. El modo interactivo no sigue este patrón: ahí Claude tiene herramientas y token, y por eso solo lo activan personas con permiso de escritura.

### Reglas que sigue el laboratorio

| Regla | Por qué |
| --- | --- |
| `permissions: {}` arriba y permisos por job | Un job nuevo empieza sin acceso |
| Datos externos por `env`, nunca dentro de `run` | Evita que un título se ejecute como comando |
| Nada de código del PR en `workflow_run` o `pull_request_target` | Esos eventos tienen secretos |
| `timeout-minutes` en todos los jobs | Corta ejecuciones que se quedan colgadas |
| Versión fija de Claude Code | Una actualización no cambia el control sin que lo decidas |
| El texto de Claude se escapa antes de imprimirlo | Una línea con `::error::` es una orden para el runner |

### Lo que la acción ya hace por ti

Según su [documentación de seguridad](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md):

- Rechaza a quien no tiene permiso de escritura y a los bots, salvo que los autorices.
- Omite los PR de forks. Para admitirlos existe `allow_fork_prs: "true"`, pero lee antes los riesgos.
- En un PR, toma `.claude/`, `.mcp.json` y `CLAUDE.md` de la rama de destino. Un PR no puede cambiar las reglas con las que se revisa.
- Usa por defecto el modo `auto`. Si quieres una lista cerrada de herramientas, fija `dontAsk` o `acceptEdits`, como en los laboratorios.

### Evita

- `allowed_non_write_users: "*"` y `allowed_bots: "*"` en repositorios públicos.
- `show_full_output: true`: imprime los resultados de las herramientas, que pueden incluir secretos.
- `Bash(*)` o `Bash(git:*)`: son demasiado amplios.
- Que Claude sea el único revisor. Protege `.github/` y `ci/` con un archivo `CODEOWNERS`, porque quien edita esos archivos en un PR edita el control.

## Costos y límites

Pagas dos cosas: los tokens de Claude y los minutos de GitHub Actions. Con `CLAUDE_CODE_OAUTH_TOKEN` los tokens salen de tu suscripción.

| Modelo | Entrada (USD por millón) | Salida (USD por millón) | Úsalo para |
| --- | --- | --- | --- |
| Haiku 5.5 | 0.10 | 0.50 | Clasificar, resumir textos cortos |
| Sonnet 5.5 | 2 | 10 | Revisar, diagnosticar, programar |
| Opus 5.5 | 4 | 20 | Cambios difíciles o revisión a fondo |

Precios de la [página oficial](https://platform.claude.com/docs/en/about-claude/pricing). Haiku 5.5 cuesta cinco veces más si el prompt supera 100 000 tokens.

**Ejemplo.** Un diff de 20 000 tokens con una respuesta de 1 500, en Sonnet 5.5, cuesta 0.04 + 0.015 = USD 0.055. Con 100 análisis al mes son USD 5.50. Una revisión con la acción cuesta más, porque Claude abre archivos y da varias vueltas.

En GitHub, un runner Linux estándar [cuesta USD 0.006 por minuto](https://docs.github.com/en/billing/concepts/product-billing/github-actions) en repositorios privados, con USD 12 de uso mensual incluidos en el plan gratuito. En los públicos es gratis.

### Cómo acotarlo

- Pon `--max-turns` y `--max-budget-usd` en cada llamada, y un límite de gasto mensual en Console.
- Cancela ejecuciones viejas con `concurrency` y omite borradores.
- Filtra rutas con `paths` para no analizar cambios de documentación. No lo hagas en un check obligatorio: se queda pendiente y bloquea el PR.
- Mantén corto `CLAUDE.md`, porque la acción lo lee en cada ejecución.
- Registra el gasto: `preguntar.sh` imprime el modelo y el costo estimado de cada llamada.

## Errores frecuentes

| Síntoma | Causa | Solución |
| --- | --- | --- |
| El job queda verde, pero Claude no hizo nada. El registro dice `workflow validation` | El workflow no está en `main` o el PR lo modifica | Fusiona primero el archivo y prueba con otro PR |
| `Could not fetch an OIDC token` | Falta un permiso | Agrega `id-token: write` al job |
| `@claude` no responde | La app no está instalada, no tienes permiso de escritura o escribiste `@claude-bot` | Revisa esos tres puntos en ese orden |
| `Workflow initiated by non-human actor` | Lo disparó un bot | Filtra los bots en el `if` o nómbralo en `allowed_bots` |
| El CI no corre con los commits de Claude | Pasaste `github_token: ${{ secrets.GITHUB_TOKEN }}` | Quita esa línea para que use la GitHub App |
| `Not logged in` | No llegó ninguna credencial, o usaste `--bare` con el token de suscripción | Revisa `gh secret list`; con `--bare` usa una clave de API |
| `Credit balance is too low` | La cuenta de Console no tiene saldo | Agrega crédito o usa el token de suscripción |
| `structured_output` llega vacío | Se acabaron los turnos o el presupuesto, o la acción omitió la ejecución | Trátalo como fallo y mira `subtype` en el JSON |
| No aparecen los comentarios en línea | La herramienta no está en `--allowedTools` | Agrega `mcp__github_inline_comment__create_inline_comment` |
| `Resource not accessible by integration` | Al token le falta un permiso | Ajusta `permissions` en ese job |

### Cómo investigar

```bash
gh run list --status failure --limit 5
gh run view <id> --log-failed
```

Si el problema es la respuesta y no el workflow, reprodúcelo en tu terminal con `claude -p` y `--output-format json`. Mira `subtype`, `num_turns` y `permission_denials`: dicen si faltaron turnos, presupuesto o permisos.

## Nivel avanzado

### Mide el control antes de confiar en él

Es lo que más separa un experimento de un control real. Junta 20 o 30 PR ya cerrados, anota qué problemas tenían y corre el mismo análisis sobre todos:

```bash
mkdir -p resultados
for pr in 12 15 18 21; do
  gh pr diff "$pr" | bash ci/preguntar.sh ci/prompts/gate.md ci/esquemas/gate.json > "resultados/$pr.json"
done
jq -r '[input_filename, (.hallazgos | map(select(.severidad == "alta")) | length)] | @tsv' resultados/*.json
```

Compara aciertos, falsas alarmas y omisiones. Repite cada vez que cambies el prompt o el modelo, y guarda la lista en el repositorio.

### Convierte el prompt en una skill

Una [skill](https://code.claude.com/docs/en/skills) guarda las instrucciones en el repositorio y sirve igual en tu terminal y en CI. Crea `.claude/skills/revisar-pr/SKILL.md`:

```markdown
---
name: revisar-pr
description: Revisa un pull request con los criterios del equipo
---

Revisa el pull request $ARGUMENTS.
```

En el workflow, el prompt queda en una línea: `prompt: "/revisar-pr ${{ github.event.pull_request.number }}"`. Necesita `actions/checkout` antes y no funciona con `--bare`.

### Comparte un solo workflow entre repositorios

En un repositorio central:

```yaml
name: Review central
on:
  workflow_call:
    inputs:
      modelo:
        type: string
        default: sonnet
    secrets:
      ANTHROPIC_API_KEY:
        required: true
jobs:
  revisar:
    runs-on: ubuntu-latest
    timeout-minutes: 15
    permissions:
      contents: read
      pull-requests: read
      id-token: write
    steps:
      - uses: actions/checkout@v7
      - uses: anthropics/claude-code-action@v1
        with:
          anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
          prompt: "/revisar-pr ${{ github.event.pull_request.number }}"
          claude_args: |
            --model ${{ inputs.modelo }}
            --max-turns 30
            --permission-mode dontAsk
            --allowedTools "mcp__github_inline_comment__create_inline_comment,Bash(gh pr view *),Bash(gh pr diff *),Bash(gh pr comment *)"
```

En cada proyecto:

```yaml
name: Review
on:
  pull_request:
    types: [opened, ready_for_review]
jobs:
  review:
    permissions:
      contents: read
      pull-requests: read
      id-token: write
    uses: tu-org/ci-compartido/.github/workflows/review-central.yml@v1
    secrets:
      ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
```

### Fija las versiones por SHA

La etiqueta `@v1` cambia sola. En producción usa el commit exacto y deja que Dependabot proponga las actualizaciones:

```yaml
- uses: anthropics/claude-code-action@bbf0250c9672175517039bce8e01e0ec1dfc7b23 # v1.0.298
```

### Elimina las claves fijas

Con OIDC, GitHub demuestra su identidad en cada ejecución y recibe un acceso temporal. No queda ningún secreto que robar ni rotar.

- **API de Claude:** `anthropic_federation_rule_id` y `anthropic_organization_id`, con `id-token: write`. La regla se crea en [Console](https://platform.claude.com/docs/en/manage-claude/workload-identity-federation).
- **Amazon Bedrock, Google Cloud o Microsoft Foundry:** `use_bedrock`, `use_vertex` o `use_foundry` en `"true"`. La [guía por proveedor](https://code.claude.com/docs/en/github-actions-cloud-providers) trae el workflow completo de cada uno.

### Conecta herramientas por MCP

Un servidor MCP le da a Claude acceso a tu documentación, tus tickets o tu base de errores. Pásalo en `claude_args` como JSON en línea:

```yaml
claude_args: |
  --mcp-config '{"mcpServers":{"docs":{"type":"http","url":"https://example.com/mcp"}}}'
  --allowedTools "mcp__docs__buscar"
```

No uses la ruta de un archivo en el modo `@claude`. En la versión 1.0.298, la acción agrega sus propios servidores y descarta el archivo sin avisar. Lo mismo pasa en modo automatización cuando activas alguna herramienta de GitHub.

### Llévalo a GitLab

Los scripts no dependen de GitHub. Este job hace lo mismo que el laboratorio 4; no está probado en GitLab:

```yaml
claude-gate:
  image: node:24
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
  variables:
    GIT_DEPTH: "0"
  before_script:
    - apt-get update && apt-get install -y jq
    - npm install -g @anthropic-ai/claude-code@2.1.345
  script:
    - git diff "$CI_MERGE_REQUEST_DIFF_BASE_SHA" HEAD > pr.diff
    - bash ci/preguntar.sh ci/prompts/gate.md ci/esquemas/gate.json < pr.diff > gate.json
    - bash ci/veredicto.sh gate.json
```

La [integración oficial con GitLab](https://code.claude.com/docs/en/gitlab-ci-cd) está en beta y cubre también las menciones.

### Más allá de los workflows

- **[Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview):** el mismo motor en Python o TypeScript, para cuando un script de shell se quede corto.
- **[Aprobación humana obligatoria](https://github.com/anthropics/claude-code-action/blob/main/examples/agent-approval-check.yml):** un check que exige aprobaciones extra en PR con commits de agentes.

## Ruta de práctica

Avanza de nivel cuando puedas marcar todo lo del anterior sin mirar la guía.

### Básico

- [ ] El CI base queda en verde en `main`
- [ ] `claude -p` responde en tu terminal con `--json-schema` y lees el campo con `jq`
- [ ] `@claude` resuelve un issue y abres el PR desde su enlace
- [ ] Explicas la diferencia entre `--tools`, `--allowedTools` y `--permission-mode`

### Intermedio

- [ ] Claude comenta la inyección SQL del PR de práctica
- [ ] El gate bloquea ese PR con `GATE_MODO=bloquear`
- [ ] El diagnóstico explica el CI roto y `@claude` lo arregla
- [ ] Un issue nuevo recibe sus dos etiquetas
- [ ] Adaptas el prompt del gate a las reglas de un proyecto tuyo

### Avanzado

- [ ] Mides el gate con 20 PR reales y anotas las falsas alarmas
- [ ] Cambias la clave fija por OIDC
- [ ] Fijas todas las acciones por SHA, con Dependabot activo
- [ ] Dos repositorios usan el mismo workflow reutilizable
- [ ] Explicas por qué `workflow_run` no debe ejecutar código del PR

## Fuentes

Documentación de Claude Code:

- [GitHub Actions](https://code.claude.com/docs/en/github-actions): instalación, modos y parámetros
- [Uso programático](https://code.claude.com/docs/en/headless): `claude -p`, salidas y permisos
- [Referencia del CLI](https://code.claude.com/docs/en/cli-reference): todos los flags
- [Autenticación](https://code.claude.com/docs/en/authentication): credenciales y su orden de prioridad
- [Proveedores de nube](https://code.claude.com/docs/en/github-actions-cloud-providers) y [GitLab](https://code.claude.com/docs/en/gitlab-ci-cd)
- [Code Review](https://code.claude.com/docs/en/code-review) y [precios de los modelos](https://platform.claude.com/docs/en/about-claude/pricing)

Repositorio de la acción:

- [Seguridad](https://github.com/anthropics/claude-code-action/blob/main/docs/security.md), [uso](https://github.com/anthropics/claude-code-action/blob/main/docs/usage.md), [preguntas frecuentes](https://github.com/anthropics/claude-code-action/blob/main/docs/faq.md) y [ejemplos](https://github.com/anthropics/claude-code-action/tree/main/examples)

GitHub:

- [Eventos que disparan workflows](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
- [GITHUB\_TOKEN](https://docs.github.com/en/actions/concepts/security/github_token)
- [Checks obligatorios](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks)
- [Facturación de Actions](https://docs.github.com/en/billing/concepts/product-billing/github-actions)

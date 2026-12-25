<p align="center">
  <a href="README.md">English</a> · <a href="README.ru.md">Русский</a> · <a href="README.es.md">Español</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>
</p>

<p align="center"><img src="assets/flow.svg" width="100%" alt="Task Orchestrator · Codex Skill"></p>

<h1 align="center">Task Orchestrator para Codex</h1>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml"><img src="https://github.com/RTDF8/task-orchestrator/actions/workflows/tests.yml/badge.svg?branch=main" alt="Offline tests"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%2B-326891" alt="Python 3.11+"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-0BSD-177665" alt="0BSD"></a>
</p>

<p align="center"><strong>Planifica tareas de varios pasos en Codex, prueba estrategias en la tarea en curso y reutiliza la experiencia local verificada.</strong></p>

<p align="center">
  <a href="https://rtdf8.github.io/task-orchestrator/"><strong>Instalar en Codex</strong></a> ·
  <a href="https://github.com/RTDF8/task-orchestrator/releases/latest">ZIP de la versión</a> ·
  <a href="INSTALL.md">Instalación</a> ·
  <a href="EXAMPLES.md">Ejecutar los ejemplos</a> ·
  <a href="task-orchestrator/SKILL.md">Leer la descripción de la habilidad</a>
</p>

> ¿Podemos habilitar el nuevo flujo de registro para todos los usuarios? Contrasta los criterios de aceptación con las pull requests, los resultados de las pruebas y los informes de errores. Enumera todo lo que impida el lanzamiento.

El modelo principal define qué problemas bloquearían el lanzamiento. Si compensa delegar, un agente de menor coste vincula cada criterio con las pruebas y los informes que lo respaldan y señala qué evidencias faltan. El chat principal consulta las fuentes, distingue la falta de cobertura de una prueba fallida y recomienda lanzar el nuevo flujo o posponer el lanzamiento.

Si solo hay que editar una línea, Codex hace el cambio directamente.

## Primeros pasos

La página se abre en inglés con la regla del perfil, las actualizaciones automáticas y las estadísticas locales seleccionadas. Puedes cambiar el idioma y desmarcar cualquier opción antes de enviar la solicitud.

La página de instalación abre un chat nuevo en tu aplicación local de Codex con la solicitud de instalación ya escrita. Envíala para empezar. Si la aplicación no se abre, copia la solicitud de la página y pégala en un chat nuevo de Codex. No necesitas Git.

También puedes pegar un único enlace a la [guía de instalación para agentes](INSTALL_FOR_AGENTS.md) en un chat con un agente de IA que pueda ejecutar comandos locales. El agente puede pedirte confirmación.

Si prefieres instalar la habilidad por tu cuenta, descarga **`task-orchestrator-X.Y.Z.zip`** de la [última versión](https://github.com/RTDF8/task-orchestrator/releases/latest) y descomprímelo. Necesitas Python 3.11 o posterior con venv y pip. Recomendamos la versión 3.13. Revisa el [instalador](install.py) y la [regla del perfil](task-orchestrator/scripts/activate.py) antes de ejecutarlos.

| Sistema | Desde la carpeta descomprimida |
| --- | --- |
| Windows | Haz doble clic en `Install-Windows.cmd` o ejecuta `py -3.13 -I -B install.py` |
| macOS / Linux | Ejecuta `python3 -I -B install.py` |

Para actualizar desde 4.x o versiones anteriores, revisa el instalador 5.0 y ejecútalo una vez con `--update`. Se conservan las preferencias y se protegen las instrucciones personalizadas.

De forma predeterminada, el instalador añade la habilidad, instala las bibliotecas de lectura opcionales en un entorno de Python aislado y crea una copia de seguridad de las instrucciones existentes antes de añadir una regla delimitada por marcadores a tu perfil de Codex. Usa `AGENTS.override.md` si contiene instrucciones y, en caso contrario, usa `AGENTS.md`. El cambio afecta a **todos los proyectos de ese perfil**. El chat sigue usando el modelo que elegiste.

Abre un chat nuevo en Codex y prueba esta petición sin mencionar la habilidad.

> Revisa las instrucciones de instalación de este repositorio. Compáralas con el instalador, enumera las discrepancias y redacta un párrafo corregido. Deja los archivos tal como están.

Codex trabaja directamente por defecto. Las comprobaciones locales pueden completarse sin cargar la habilidad ni iniciar agentes. Para invocarla, escribe `$task-orchestrator` al principio.

## Cómo decide qué delegar

| Petición | Qué queda en el chat principal | Qué se puede delegar |
| --- | --- | --- |
| Corregir una errata | Toda la corrección | Nada |
| Investigar un fallo intermitente | Formular la hipótesis, corregir el fallo y comprobar si hay regresiones | Buscar en los registros locales y aislar un caso que reproduzca el fallo |
| Decidir si se lanza el nuevo flujo de registro | Determinar qué bloquea el lanzamiento y recomendar si conviene seguir adelante o aplazarlo | Vincular los criterios de aceptación con las pull requests, las pruebas y los errores abiertos |
| Conciliar datos exportados | Definir las reglas de agrupación y verificar las excepciones | Un script local calcula los totales con todas las filas |

Al delegar, la habilidad tiene en cuenta los modelos y niveles de razonamiento disponibles en tu cliente y perfil de Codex. Busca opciones que cumplan los requisitos de calidad de la tarea y tengan tarifas aplicables. Sopesa el coste de los errores, la entrada en caché, la salida, la transferencia de contexto y los reintentos. La verificación final queda en el chat principal. Puedes pedirle que trabaje sin agentes o que utilice un modelo concreto.

## Novedades en la versión 5.0

**Prueba con 20 solicitudes independientes.** Ambos métodos superaron las 20 pruebas. La herramienta ahorró un 45,97 % de tokens y un 51,25 % de créditos Standard estimados. Al excluir ocho operaciones locales exactas, el ahorro fue del 22,25 % y del 38,85 %. Cuatro registros y exportaciones grandes aportaron la mayor parte del ahorro restante. Dos solicitudes costaron algo más. [Resultados y límites](BENCHMARKS.md)

**Antes de abrir un chat.** La [herramienta local](task-orchestrator/references/fast.md) responde a peticiones precisas sobre CSV, JSON y texto. Por ejemplo, `Sum column "hours".` devuelve el total exacto y el registro de uso. La herramienta funciona sin conexión de forma predeterminada. El uso de la suscripción requiere `--execute`.

**Verificación y escalado.** Con pruebas de aceptación se puede empezar con un modelo más económico. Si falla, el modelo principal dispone de un intento dentro del presupuesto. Se registran ambos intentos. Sin pruebas, las peticiones que necesitan un modelo van al principal.

**En un chat normal.** La regla del perfil favorece reutilizar resultados y verificar localmente. El primer turno ya se ha consumido. La [evaluación por pares](BENCHMARKS.md) mide la herramienta independiente. Los ahorros de los chats habituales necesitan otra medición.

**Coordinación de menor coste.** Una sesión Sol independiente integra los resultados. El modelo principal define los criterios de aceptación y comprueba la entrega.

**Control con Python.** El programa distribuye el trabajo, espera y recoge archivos. Cada sesión recibe solo el texto asignado. El consumo observado puede detener tareas opcionales y aplazar la fase siguiente. Un turno puede superar el saldo disponible.

El [ejecutor de equipos](task-orchestrator/references/team.md) requiere Codex CLI compatible y acceso con ChatGPT. La simulación no usa modelos. La ejecución real consume la cuota de suscripción.

**Menos llamadas de preparación.** Agrupa lecturas y cálculos locales y conserva las pruebas necesarias. Si una estrategia aprendida pierde calidad o deja de ahorrar tokens o créditos en una comparación verificada, se retira.

**Comprueba una estrategia en la tarea en curso.** Cuando la tarea y el presupuesto lo permiten, la habilidad propone un enfoque, lo pone a prueba de forma acotada, compone el resultado y lo coteja con los criterios de aceptación. Admite vistas previas de texto deterministas y estrategias estructuradas. El experimento no genera llamadas automáticas al modelo y debe evitar repetir acciones con efectos secundarios.

**Limita el coste del experimento.** El coste adicional estimado puede ser de hasta el 15 % del coste de referencia en Performance, el 5 % en Balanced, el 1 % en Economy y el 0 % en Critical. Adaptive aplica el límite del modo activo. Los pronósticos para varios pasos tienen en cuenta la entrada en caché y siguen siendo estimaciones.

**Reutiliza la experiencia local verificada.** Con las estadísticas locales activadas, una estrategia puede pasar a ser la preferida tras dos victorias en comparaciones por pares verificadas. Esa preferencia se puede revertir. Para registrar el consumo se necesitan valores medidos de los contadores. El aprendizaje actualiza una preferencia local y conserva los pesos del modelo.

El sistema de evaluación de Task Orchestrator es una implementación independiente inspirada en el trabajo de Google Research, sin dependencia ni afiliación con el proveedor. [Evaluación de estrategias](task-orchestrator/references/harness.md) · [Medición](task-orchestrator/references/measurement.md) · [Pronósticos](task-orchestrator/references/forecast.md) · [Repositorio de la investigación](https://github.com/google-research/harness2) · [Artículo](https://arxiv.org/abs/2610.14224)

## Modos de asignación

| Modo | Cómo funciona |
| --- | --- |
| **Adaptive** (predeterminado) | Se ajusta al uso restante en los periodos que Codex puede consultar. Si faltan los datos de la cuenta, aplica Balanced. |
| **Performance** | Da más peso a la capacidad del modelo y a la calidad. |
| **Balanced** | Equilibra la calidad esperada y el coste. |
| **Economy** | Da más peso al ahorro de cuota dentro de los requisitos de calidad. |
| **Critical** | Aplica el criterio más estricto de gasto cuando queda poca cuota. |

Las sesiones de Codex de una misma suscripción comparten la cuota. Las estimaciones en créditos de abajo corresponden a tareas individuales y son independientes del límite restante de la cuenta. Al compactarse el contexto, se conserva el estado necesario para retomar el trabajo. [Selección adaptativa](task-orchestrator/references/adaptive.md) · [Pruebas del modelo de costes](BENCHMARKS.md)

## Cómo elige la habilidad la opción de menor coste

Antes de delegar, Task Orchestrator compara automáticamente las opciones viables. Puede resolver la tarea en el chat principal o encargarla a un agente que cumpla los requisitos. Entre las opciones que alcanzan el mismo nivel de calidad exigido, elige la de menor coste total estimado. Tiene en cuenta la caché, la transferencia de contexto, la revisión y los reintentos.

En todos los modos, delegar requiere un ahorro previsto de al menos el **20 % tanto en tokens como en créditos**, incluidos la preparación, los reintentos y la verificación. Con el mismo contexto o datos insuficientes, el trabajo se queda en el chat principal. En el segundo ejemplo, un agente evita procesar de nuevo una conversación larga.

| Ejemplo | Solo el modelo principal | Con un agente | Elección de la habilidad |
| --- | ---: | ---: | --- |
| Cambiar el texto de un botón | **0.2600** | 8.2929 | Hacer el cambio en el chat principal |
| Extraer evidencias de muchos informes de pruebas | 25.8900 | **13.9894** | Delegar la extracción |

Estos ejemplos ilustran el modelo de costes de asignación. Las cifras son **estimaciones en créditos de Codex Standard obtenidas por simulación** con las [tarifas incluidas](task-orchestrator/scripts/standard.json) del 2026-12-25. El consumo real de tokens, la calidad, los límites de la cuenta y los cargos pueden variar. La calculadora simula los fallos de caché. Los aciertos de caché quedan fuera del control de la calculadora. [Reproduce ambas estimaciones](EXAMPLES.md) o consulta las [tarifas vigentes](https://learn.chatgpt.com/docs/pricing).

## Opciones de instalación y uso

Por ejemplo, ejecuta este comando desde la carpeta de la habilidad instalada para usar el modo Adaptive y activar las actualizaciones automáticas y las estadísticas locales.

```sh
python -I -B scripts/orchestrate.py configure --mode adaptive --updates auto --statistics on
```

- La instalación manual activa los avisos. `--updates auto` busca versiones compatibles con `plan --brief` o `start` como máximo una vez al día UTC. `--updates manual` desactiva la comprobación.
- **Estadísticas locales.** En la instalación manual están desactivadas de forma predeterminada. Con `--statistics on` se guardan estadísticas agregadas en el dispositivo sin guardar peticiones ni identificadores.
- **Omite el cambio en el perfil** con `--no-global-rule`. Para quitar una regla que añadió el instalador, ejecútalo con `--remove-rule`. La habilidad sigue instalada.
- **Instala sin conexión** con `--core-only`. Este modo omite las bibliotecas de lectura opcionales. La regla del perfil se añade de forma predeterminada y puedes omitirla.
- **Usa el instalador de habilidades integrado** para copiar solo [la carpeta de la habilidad](task-orchestrator). Para añadir la regla del perfil por separado, sigue [los pasos de activación](INSTALL.md#skill-only).
- **Limita la transferencia de datos.** Las búsquedas en documentos y los cálculos de totales en hojas de cálculo se hacen en local. La consulta de tarifas no envía contenido de la tarea. Codex procesa tus peticiones y los fragmentos que compartas según la configuración de tu cuenta. La auditoría de chats solo se ejecuta cuando la solicitas.

[Instalación y desinstalación](INSTALL.md) · [Herramientas locales](task-orchestrator/references/tools.md) · [Lista de comprobaciones](task-orchestrator/references/checks.md) · [Pruebas sin conexión](https://github.com/RTDF8/task-orchestrator/tree/main/tests)

## Licencia

[BSD Zero Clause (0BSD)](LICENSE) · Puedes usar, modificar y distribuir este proyecto con cualquier fin, incluido el comercial, sin obligación de atribución. Las dependencias conservan sus propias licencias.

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

<p align="center"><strong>Conserva las decisiones en el chat principal. Delega cuando compense.</strong></p>

<p align="center">
  <a href="https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip"><strong>Descargar ZIP</strong></a> ·
  <a href="INSTALL.md">Instalación</a> ·
  <a href="EXAMPLES.md">Ejecutar los ejemplos</a> ·
  <a href="task-orchestrator/SKILL.md">Leer la descripción de la habilidad</a>
</p>

Pídele a Codex que revise tres propuestas y redacte una recomendación. El modelo principal fija los criterios. Una herramienta local puede localizar los pasajes pertinentes. Si merece la pena delegar, un agente de menor coste puede extraer las condiciones para compararlas. El modelo principal verifica las fuentes y redacta la respuesta.

Si solo hay que editar una línea, Codex hace el cambio directamente.

## Primeros pasos

[Descarga y descomprime el ZIP](https://github.com/RTDF8/task-orchestrator/archive/refs/heads/main.zip). Necesitas Python 3.11 o posterior con venv y pip. Recomendamos la versión 3.13. Revisa el [instalador](install.py) y la [regla del perfil](task-orchestrator/scripts/activate.py) antes de ejecutarlos.

| Sistema | Desde la carpeta descomprimida |
| --- | --- |
| Windows | Haz doble clic en `Install-Windows.cmd` o ejecuta `py -3.13 -I -B install.py` |
| macOS / Linux | Ejecuta `python3 -I -B install.py` |

De forma predeterminada, el instalador añade la habilidad, instala las bibliotecas de lectura opcionales en un entorno de Python aislado y crea una copia de seguridad de las instrucciones existentes antes de añadir una regla delimitada por marcadores a tu perfil de Codex. Usa `AGENTS.override.md` si contiene instrucciones y, en caso contrario, usa `AGENTS.md`. El cambio afecta a **todos los proyectos de ese perfil**. El chat sigue usando el modelo que elegiste.

Abre un chat nuevo en Codex y prueba esta petición sin mencionar la habilidad.

> Revisa las instrucciones de instalación de este repositorio. Compáralas con el instalador, enumera las discrepancias y redacta un párrafo corregido. Deja los archivos tal como están.

Busca `task-orchestrator/SKILL.md` en el registro de actividad. La regla indica a Codex que cargue la habilidad para las tareas de varios pasos. El uso de agentes es opcional. Para invocarlo de forma explícita, empieza tu petición con `$task-orchestrator`. Si Codex aún no detecta la habilidad, reinícialo.

## Cómo decide qué delegar

| Petición | Qué queda en el chat principal | Qué se puede delegar |
| --- | --- | --- |
| Corregir una errata | Toda la corrección | Nada |
| Investigar un fallo intermitente | Formular la hipótesis, corregir el fallo y comprobar si hay regresiones | Buscar en los registros locales y aislar un caso que reproduzca el fallo |
| Comparar proveedores | Fijar los criterios, sopesar las ventajas e inconvenientes y tomar la decisión | Extraer fechas, precios y exclusiones con referencias |
| Conciliar datos exportados | Definir las reglas de agrupación y verificar las excepciones | Un script local calcula los totales con todas las filas |

La habilidad comprueba qué modelos y niveles de razonamiento están disponibles. Sopesa la dificultad de la tarea, el coste de los errores, la entrada en caché, la salida, la transferencia de contexto y los reintentos. La verificación final queda en el chat principal. Puedes pedirle que trabaje sin agentes o que utilice un modelo concreto. Las opciones disponibles dependen del cliente y del perfil.

## ¿Cuándo cuesta menos delegar?

Los dos escenarios reproducibles usan el mismo par de modelos y el mismo coste de delegación. Cuanto menor sea el valor, mejor.

| Ejemplo | Solo el modelo principal | Con un agente | Menor estimación |
| --- | ---: | ---: | --- |
| Edición pequeña | **0.2600** | 0.9972 | Modelo principal |
| Extracción a gran escala | 11.3900 | **5.8169** | Agente |

Las cifras son **estimaciones en créditos de Codex Standard obtenidas por simulación** con las [tarifas incluidas](task-orchestrator/scripts/standard.json) del 2026-12-25. El consumo real de tokens, la calidad, los límites de la cuenta y los cargos pueden variar. La calculadora simula los fallos de caché. Los aciertos de caché quedan fuera del control de la calculadora. [Reproduce ambas estimaciones](EXAMPLES.md) o consulta las [tarifas vigentes](https://learn.chatgpt.com/docs/pricing).

## Opciones de instalación y uso

- **Omite el cambio en el perfil** con `--no-global-rule`. Para quitar una regla que añadió el instalador, ejecútalo con `--remove-rule`. La habilidad sigue instalado.
- **Instala sin conexión** con `--core-only`. Este modo omite las bibliotecas opcionales. La regla del perfil se añade de forma predeterminada y puedes omitirla.
- **Usa el instalador de habilidades integrado** para copiar solo [la carpeta dla habilidad](task-orchestrator). Para añadir la regla del perfil por separado, sigue [los pasos de activación](INSTALL.md#skill-only).
- **Limita la transferencia de datos.** Las búsquedas en documentos y los cálculos de totales en hojas de cálculo se hacen en local. La consulta de tarifas no envía contenido de la tarea. Codex procesa tus peticiones y los fragmentos que compartas según la configuración de tu cuenta. La auditoría de chats solo se ejecuta cuando la solicitas.

[Instalación y desinstalación](INSTALL.md) · [Herramientas locales](task-orchestrator/references/tools.md) · [Lista de comprobaciones](task-orchestrator/references/checks.md) · [Pruebas sin conexión](tests)

## Licencia

[BSD Zero Clause (0BSD)](LICENSE) · Puedes usar, modificar y distribuir este proyecto con cualquier fin, incluido el comercial, sin obligación de atribución. Las dependencias conservan sus propias licencias.

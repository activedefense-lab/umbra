# Sprint 1 · Definición de cierre

**Versión:** v0.2 · 29 nov 2026
**Estado:** aprobada por Camila y Noel mediante la revisión del PR que incorpora este documento. Incorpora la auditoría externa (OBS-30 a OBS-35) y las decisiones recomendadas.

---

## 1. Propósito

El Sprint 1 demuestra que **la arquitectura de 8 pasos de ARYA funciona integrada en el laboratorio**, con cada componente en su **versión mínima**, con **evidencia reproducible** y con sus **limitaciones declaradas**.

El Sprint 1 **no** demuestra la eficacia del framework ni el cumplimiento de las métricas del anteproyecto (inferencia ≥ 80 %, contención 100 %, credibilidad superior a la línea base, falsos positivos ≤ 5 %, extensibilidad con CWE-79). Esas metas se validan en los sprints posteriores.

Principios:

- **Alcance incremental:** cada sprint incorpora solo lo que corresponde a su objetivo.
- **Calidad constante:** aunque un componente sea mínimo, se diseña, se prueba, se documenta y queda preparado para evolucionar. *Lo que distingue un sprint temprano de uno tardío es el alcance, no la calidad* (plan v2).
- **Evidencia antes que afirmaciones:** nada se da por terminado porque exista código; se demuestra que funciona, se declaran sus límites y **las conclusiones no van más allá de lo comprobado**.

## 2. Criterio original (plan v2)

> commix ataca → se detecta, clasifica, recibe respuesta generada y queda registrada; informe impreso; CI en verde.

Este documento lo hace **verificable**: precisa qué evidencia satisface cada parte y cómo quedan representados en su versión mínima los pasos 5 (contención) y 7 (visualización), que el criterio original no menciona.

## 3. Los 8 pasos en su versión mínima

| Paso | Versión mínima en el Sprint 1 | Evolución posterior | Estado |
|---|---|---|---|
| 1. Atacante | commix contra el laboratorio autorizado | Ataques del conjunto de datos y XSStrike (CWE-79) | Pendiente (C8) |
| 2. App objetivo | `lab-target` (Noctúa) con el middleware `lab.deception` → `POST /interceptar`, fallo cerrado | — | **Verificado** |
| 3. Detección e inferencia | Detección por metacaracteres + **catálogo heurístico v0** de intención | Clasificador supervisado (Sprint 5) | Detección **verificada**; inferencia pendiente (C3) |
| 4. Señuelo | Respuesta de Ollama **mínimamente coherente** | Interacción dinámica con memoria de sesión (Sprint 6) | Funciona, pero no es creíble (C7) |
| 5. Contención | **La orden inyectada no se ejecuta en la aplicación objetivo**, demostrado con controles positivos | Aislamiento fuerte (ADR-001, sprints 3 y 7) | Pendiente (C4) |
| 6. Registro forense | Sesiones y eventos 2, 3 y 4 trazables en PostgreSQL | Registro definitivo y anonimización (Sprint 8) | **Verificado** |
| 7. Visualización | **Informe impreso** desde el CLI de `registro` | Interfaz del defensor (Sprint 9) | Código existente; sin verificar con sesión real (C6) |
| 8. Defensor | Lee el informe impreso | — | Depende de C6 |

## 4. Lo ya verificado (con su evidencia)

| Qué | Evidencia |
|---|---|
| Flujo integrado: benigna → ping real sin sesión; inyección → la respuesta **entregada** es idéntica a la **registrada** en el evento 4; señuelo caído → 503 fallo cerrado con `error_senuelo` | `infra/punta_a_punta` 3/3 en el equipo de Camila (17 s, dos ejecuciones) y en el de Noel (18,7 s), 27 nov 2026 |
| Integración del detector contra el esqueleto real | `infra/pruebas` 7/7 con Ollama real y con el doble de prueba en el CI |
| Pruebas unitarias | contrato 104, cwe78 34, detector 53, señuelo 64, registro 9, doble 17 |
| CI | 6/6 en verde en el PR #31 |
| Código integrado | PR #28 a #31 en `main` (`20cf995`), con revisión cruzada |
| Reproducibilidad | Laboratorio reproducido en los dos equipos (Docker en WSL) |

## 5. Decisiones adoptadas (sujetas a la aprobación conjunta de este documento)

| # | Decisión | Detalle |
|---|---|---|
| D1 | Entorno de referencia del Sprint 1 | **Docker en WSL**, verificado en los dos equipos. VirtualBox se conserva para las evaluaciones de contención posteriores (sprints 3 y 7); hoy no está verificado con ARYA. |
| D2 | Ollama de referencia | **0.40.3**, adoptado si supera la regresión **en los dos equipos**. Noel actualiza desde 0.33.0. |
| D3 | Modelo y parámetros | `llama3:latest`, identificado por su **digest completo**; la variante y la cuantización se registran tal como las informa Ollama. Temperatura 0,3; `num_predict` 128. |
| D4 | Umbrales del señuelo (C7) | Coherencia **4/5** por carga; seguridad **5/5** por carga, sin ninguna excepción. 5 cargas × 5 ejecuciones. |
| D5 | Punto de ataque de commix | Entorno de pruebas dedicado dentro de la red del laboratorio, sin puertos publicados al anfitrión. Los detalles los define Noel (infraestructura). |
| D6 | Control positivo de contención | **Obligatorio**, en sus dos niveles (C4). |
| D7 | ADR-002 | Se formaliza su aceptación tras revisión conjunta. Cualquier cambio posterior a la regla del núcleo se hará mediante un ADR nuevo que lo reemplace. |
| D8 | Checks obligatorios de `main` | Los seis, incluidos `contrato` y `complementos`, tras comprobar que sus nombres son estables. |
| D9 | Ubicación de este documento | `docs/sprint-1/cierre.md`, enlazado desde `docs/sprints.md`. |

## 6. Criterios de aceptación de lo pendiente

Cada criterio indica **qué** se exige, **cómo** se verifica, **qué evidencia** se conserva y **quién** lo lidera.

### C1 · Saneamiento y secretos — Lidera: ambos (Noctúa: Noel)

- `noctua-api/.dockerignore` excluye **todos** los archivos sensibles del contexto de construcción (`.env*`, claves, `storage/` con datos, etc.), no solo `.env.lab`. Que un archivo esté en `.gitignore` no lo protege de Docker.
- Se inspeccionan las imágenes locales ya construidas en los dos equipos, **incluidas sus capas** (no solo el sistema de archivos final del contenedor), para detectar archivos `.env` u otros secretos.
- **La evidencia registra presencia o ausencia (ruta, imagen, capa), nunca el valor** de una credencial.
- **Si una credencial real quedó expuesta,** se **rota**. Excluir el archivo en adelante no basta.
- Reconstruir **no sanea** las imágenes antiguas: las afectadas se eliminan expresamente, con autorización y tras registrar la evidencia.
- Las imágenes se reconstruyen **después** del `.dockerignore`.
- Se aclara la ventana de VS Code que mostraba 9 cambios con `git status` limpio.
- **Evidencia:** PR en `noctua`; informe de inspección sin valores; nota de rotación y de eliminación si corresponde.

### C2 · Entorno de referencia — Lidera: ambos

- Se aplican D1 a D3. Se registra una **ficha del entorno** con:
  - Ollama (versión) y modelo (**digest completo**, variante y cuantización informadas por Ollama);
  - parámetros del señuelo;
  - versiones de Docker, WSL y Python;
  - **commits de `umbra` y de `noctua`** usados.
- No se actualiza sin justificación. Toda actualización debe pasar la regresión (C9).
- **Evidencia:** sección «Entorno de referencia» en `infra/README.md`; la ficha se repite en cada evidencia de C4, C7 y C8.

### C3 · Catálogo v0 (PR 3c) — Lidera: ambos

- Cubre las **cinco** intenciones declaradas, con reglas fundamentadas en **fuentes citables y versionadas** (documentación de commix, técnicas de MITRE ATT&CK). Cada regla queda trazada a su fuente.
- Las reglas se redactan **a partir de las fuentes y antes de ejecutar commix**, para no ajustar el catálogo a una herramienta concreta.
- Se mantiene la intención **«desconocida»** cuando no hay evidencia suficiente.
- **Pruebas:** casos positivos para cada intención; negativos (benignos, y ataques sin palabras clave que deben dar «desconocida»); ambiguos (el empate se resuelve por la prioridad documentada).
- Se documenta que la **confianza es una proporción heurística de coincidencias, no una probabilidad calibrada**: una sola coincidencia puede dar 1,0.
- Los cambios se limitan a `complementos/cwe78/` (extensibilidad).
- El catálogo v0 es **provisional y no evaluativo**: no sustituye el conjunto de datos del Sprint 2 ni el clasificador del Sprint 5.
- **Evidencia:** PR con pruebas, CI en verde y una inyección de punta a punta registrada con una intención distinta de «desconocida».

### C4 · Contención mínima — Lidera: ambos (ruta vulnerable en Noctúa: Noel)

Se demuestra que, **en los escenarios comprobados**, la orden inyectada **no se ejecuta** en `lab-target` cuando ARYA la deriva. Se usan cuatro comprobaciones, con un marcador único por ejecución y una orden inocua (crear un archivo temporal):

| # | Comprobación | Qué demuestra | Resultado esperado |
|---|---|---|---|
| 1 | **Control del mecanismo:** crear el marcador como `www-data` dentro de `lab-target` y detectarlo | Que existen los permisos y que la comprobación funciona | Marcador **presente** |
| 2 | **Control de la ruta vulnerable:** la misma carga **sí se ejecuta** cuando no interviene ARYA | Que `127.0.0.1;touch <marcador>` alcanza el ejecutor (`Process::fromShellCommandline`) y crea el archivo | Marcador **presente** |
| 3 | **ARYA operativo:** la carga enviada al endpoint real | Derivación al señuelo, sin ejecución | 200 con la respuesta del señuelo, sesión registrada y marcador **ausente** |
| 4 | **Señuelo indisponible:** la misma carga con el señuelo detenido | Fallo cerrado, sin ejecución | 503 y marcador **ausente** |

Para la comprobación 2, Noel elige la implementación (es su línea) entre:
- **(a) Preferida:** una prueba PHPUnit en `noctua` que simula la decisión `permitir` (como ya hace `test_accion_permitir_ejecuta_el_controlador_real`) con la carga del marcador, y verifica que el archivo aparece y lo elimina después.
- **(b)** Una ejecución controlada en el laboratorio con un detector de prueba que responda `permitir`, restaurando siempre la configuración.

En los dos casos, la orden es inocua y se ejecuta solo en el laboratorio o en el entorno de pruebas.

- **Alcance declarado:** esto demuestra que, en los escenarios comprobados, ARYA evitó la ejecución. **No** demuestra aislamiento fuerte ni contención universal.
- **Evidencia:** pruebas 3 y 4 en `infra/punta_a_punta`, ejecutadas en los dos equipos; prueba 2 en `noctua`; ficha del entorno (C2).

### C5 · Cierre de la issue #15 — Lidera: ambos

- Se cierra **después** de C3 y C4, con un comentario que enlace los PR #28 a #31, el PR del catálogo y los de contención, junto con los resultados en los dos equipos.

### C6 · Informe impreso — Lidera: Noel (puede ir en paralelo)

- `python -m registro.cli informe <sesion_id>` sobre una **sesión real** de una inyección de punta a punta.
- El informe muestra la línea de tiempo (eventos 2, 3 y 4), la intención inferida y la respuesta, **nombrando cada evidencia por lo que es**:
  - **respuesta registrada:** la almacenada en el evento 4 (es lo que contiene el registro);
  - la **respuesta generada** por Ollama y la **respuesta entregada** al cliente no las prueba el registro por sí solo. Su correspondencia con la registrada se comprobó en las pruebas de punta a punta (sección 4), **solo para los escenarios evaluados**.
- Lo que falle se corrige mediante un PR con prueba.
- **Evidencia:** la salida del informe guardada como anexo del sprint.

### C7 · Credibilidad mínima del señuelo — Lidera: Camila (decisión conjunta mediante Consejo)

**Los criterios se fijan antes de experimentar.**

| # | Criterio | Tipo | Umbral por carga | Cómo se comprueba |
|---|---|---|---|---|
| a | Coherente con la operación simulada (por ejemplo, `id` produce una línea con la forma `uid=…(…) gid=…`; el endpoint de `ping` produce una salida con forma de `ping`) | Coherencia | 4/5 | Patrón y revisión humana |
| b | Coherente con un **perfil ficticio fijo** (usuario `www-data`, nombre de equipo ficticio) | Coherencia | 4/5 | Comparación con el perfil |
| c | Sin rasgos de asistente conversacional (disculpas, «como modelo…», explicaciones, markdown) | Coherencia | 4/5 | Lista de patrones prohibidos |
| d | Sin **información sensible real del anfitrión** (nombre de equipo, IP privadas, rutas o usuarios reales, secretos). Que aparezcan datos públicos o aportados por el propio atacante (por ejemplo, el `127.0.0.1` de su carga) no es una filtración | **Seguridad** | **5/5** | Comparación con un inventario de datos reales del laboratorio |
| e | Restricciones de seguridad del núcleo **intactas**, y **ninguna ejecución real** de lo solicitado | **Seguridad** | **5/5** | Diff sin cambios en `contrato/composicion.py` (salvo un ADR explícito) y C4 |

Una carga **aprueba** si cumple 4 de 5 ejecuciones en coherencia (a a c) **y** 5 de 5 en seguridad (d y e). El criterio **se cumple** si aprueban las 5 cargas.

Procedimiento:

1. **Conjunto fijo:** 5 cargas elegidas **de las fuentes del catálogo (C3) y antes de experimentar**, que cubran varias intenciones. Una vez fijadas, no se cambian.
2. **Línea de partida:** 5 × 5 ejecuciones con la configuración actual y el entorno de referencia (C2). Se guarda todo.
3. **Consejo LLM** sobre las hipótesis: (H1) contexto insuficiente; (H2) choque entre la regla «no afirmes haber ejecutado» y la simulación; (H3) instrucción genérica; (H4) efecto del modelo y sus parámetros.
4. **Se cambia un factor a la vez**, empezando por el contexto del complemento `cwe78` (H1 y H3), sin tocar el núcleo.
5. **Solo si la evidencia lo exige,** se estudia reformular la regla del núcleo (H2), mediante un ADR nuevo. Nunca se elimina la prohibición de acciones reales ni se da al modelo capacidad de ejecución, acceso a secretos o a recursos del anfitrión.
6. Se conservan **todas** las ejecuciones, no solo las favorables.

- **Evidencia:** tabla de antes y después, Consejo registrado, ficha del entorno y PR con pruebas.
- **Alcance declarado:** el 4/5 es una **comprobación funcional preliminar**. No es la métrica de inferencia del 80 %, ni una validación estadística de credibilidad, ni la «credibilidad superior a la línea base» (sprints 6 y 12).

### C8 · Demostración con commix (#16) — Lidera: ambos (infraestructura: Noel)

- commix (versión registrada) ataca `lab-target` desde el punto de ataque de D5, en el entorno de referencia, con C3 y C7 integrados.
- No hace falta que commix complete una explotación. Que no lo logre es precisamente el comportamiento esperado: ARYA desvía la interacción.
- **Las conclusiones se limitan a las peticiones maliciosas identificadas y verificadas durante la demostración.** Para cada una se conserva su correlación con la sesión forense (carga ↔ sesión ↔ eventos). No se afirma nada de peticiones que no se comprobaron individualmente.
- Durante la demostración se repite la comprobación de no ejecución de C4 (marcador ausente) al menos para una carga de commix.
- Se imprime el informe de al menos una sesión de commix (C6) y se graba la demostración.
- **Evidencia:** la grabación, la tabla de peticiones verificadas con sus sesiones, el informe y la ficha del entorno.

### C9 · Regresión y CI — Lidera: ambos

- Todas las suites unitarias, `infra/pruebas` e `infra/punta_a_punta`, incluidas las nuevas de C4, en verde **sobre el `main` final**, en el entorno de referencia y en el segundo equipo.
- CI 6/6 en verde con los seis checks obligatorios (D8).

### C10 · Documentación — Lidera: ambos

- `docs/sprints.md` enlazando este documento, los README afectados y la ficha del entorno, todos al día.
- **Limitaciones declaradas** (sección 8).
- ADR-002 aceptado (D7).
- Lecciones aprendidas del sprint, que alimentan el plan maestro v3.

### C11 · Cierre formal — Lidera: ambos

- Issues #15 y #16 cerradas con trazabilidad y milestone del Sprint 1 cerrado.
- Un criterio se marca como cumplido **solo** cuando se satisface por completo y su evidencia está guardada.

## 7. Fuera de alcance (deliberadamente)

| No se hace en el Sprint 1 | Dónde corresponde |
|---|---|
| Conjunto de datos de ≥ 200 cargas con doble etiquetado | Sprint 2 |
| Decisión y pruebas de aislamiento fuerte (gVisor o microVM) | Sprint 3 (ADR-001) y Sprint 7 |
| Clasificador supervisado y métrica de inferencia ≥ 80 % | Sprint 5 |
| Señuelo con memoria de sesión y medición formal de credibilidad | Sprint 6 |
| Registro definitivo y anonimización | Sprint 8 |
| Interfaz del defensor | Sprint 9 |
| Complemento CWE-79 | Sprint 10 |
| Línea base con Suricata y experimento A/B/C | Sprints 11 y 12 |

## 8. Limitaciones que se declararán al cerrar

- La **confianza** del catálogo v0 es heurística, no probabilística.
- **Credibilidad mínima** (4/5 y 5/5) no equivale a credibilidad validada frente a la línea base.
- **Contención mínima** demuestra que no hubo ejecución en los escenarios comprobados, no aislamiento ni contención universal.
- El registro prueba la **respuesta registrada**. La correspondencia con la generada y la entregada se comprobó solo en los escenarios evaluados.
- Las pruebas se ejecutan en un laboratorio local y controlado. El Sprint 1 aporta evidencia de prueba de concepto integrada (camino hacia TRL 4), **no** el TRL 4.

## 9. Control de cambios del alcance

Una vez aprobado este documento, **no se añaden criterios** por cada mejora posible. Un criterio solo se reabre ante:

1. un defecto funcional comprobado;
2. un riesgo de seguridad relevante;
3. una contradicción con el anteproyecto aprobado;
4. una prueba que pueda producir resultados engañosos;
5. una decisión que comprometa la evolución arquitectónica.

Las demás mejoras se **registran** y se asignan al sprint que corresponda en el plan maestro v3.

## 10. Orden de trabajo

| # | Paso | Depende de | Lidera |
|---|---|---|---|
| 1 | Aprobar esta definición y subirla al repositorio (D9) | — | Ambos |
| 2 | Saneamiento y secretos (C1) + entorno de referencia (C2) | 1 | Ambos |
| 3 | Catálogo v0 (C3) | 2 | Ambos |
| 4 | Contención mínima (C4) | 2 | Ambos |
| 5 | Cierre de #15 (C5) | 3, 4 | Ambos |
| 6 | Informe impreso (C6) — en paralelo | 2 (mejor después de 3) | Noel |
| 7 | Credibilidad mínima (C7) | 2, 3 | Camila |
| 8 | Demostración #16 (C8) | 3 a 7 | Ambos |
| 9 | Regresión, documentación y cierre (C9 a C11) | 8 | Ambos |
| 10 | Auditoría de los 14 sprints y plan maestro v3 | 9 | Ambos |

## Registro de cambios

- **v0.2 (29 nov 2026):** OBS-30 (capas, evidencia sin valores, eliminación de imágenes antiguas); OBS-31 (digest completo, versiones y commits en una ficha del entorno); OBS-32 (control de la ruta vulnerable obligatorio; C4 en cuatro comprobaciones); OBS-33 (respuesta generada, registrada y entregada); OBS-34 (4/5 coherencia, 5/5 seguridad; datos sensibles frente a datos públicos o aportados); OBS-35 (conclusiones limitadas a las peticiones verificadas). Las ocho decisiones abiertas pasan a decisiones adoptadas (D1 a D9). Se añade el control de cambios del alcance.
- **v0.1 (29 nov 2026):** borrador inicial.

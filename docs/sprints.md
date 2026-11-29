# Umbra · Estado de los sprints

Framework extensible de engaño y contención activa asistido por IA para la caracterización de ataques de inyección en aplicaciones web.
Méndez Jaimes · Niño Ariza · Director: Fabián Enrique Suárez Carvajal · Codirector: Yamid Gabriel Gamba González · UNAB.

Repositorio: https://github.com/activedefense-lab/umbra · Tablero: https://github.com/orgs/activedefense-lab/projects/1
Actualizado: 2026-11-29. Sin fechas: cada sprint cierra cuando su entregable cumple el criterio de cierre.

| # | Sprint | Criterio de cierre | Lidera | Días | Estado |
|---|---|---|---|---|---|
| 0 | Casa del proyecto | Repo con estructura, `main` protegida, tablero con milestones, issues del sprint 1, primer PR integrado con revisión | Ambos | 1–2 | **Cerrado** |
| 1 | Esqueleto de punta a punta | commix ataca → se detecta, clasifica, recibe respuesta generada y queda registrada; informe impreso; CI en verde | S / C | 7–10 | En curso |
| 2 | Conjunto de datos v1 (CWE-78) | ≥ 200 cargas útiles con doble etiquetado, grado de acuerdo, desacuerdos al codirector; conjunto de control | Ambos | 6–8 | Por hacer |
| 3 | Decisión de contención | ADR-001 aprobado por el director; informe de restricciones de virtualización | Santiago | 5–7 | Por hacer |
| 4 | Requisitos y diseño detallado | Especificación 29148 revisada en cruzado; contrato de complementos v1; trazabilidad v1; plan de pruebas | Ambos | 8–10 | Por hacer |
| 5 | Clasificador de intención v1 | Inferencia ≥ 80 %; falsos positivos ≤ 5 %; pruebas cruzadas | Camila | 8–10 | Por hacer |
| 6 | Señuelo dinámico v1 | Sesión coherente en varias peticiones; latencia dentro del presupuesto | Camila | 8–10 | Por hacer |
| 7 | Contención integrada | Ninguna acción alcanza la app real ni la red, verificado con captura de tráfico | Santiago | 8–10 | Por hacer |
| 8 | Registro forense e informe | Informe automático por sesión; trazas anonimizadas | Santiago | 6–8 | Por hacer |
| 9 | Cliente de visualización | El defensor consulta sesiones e informes | Camila | 6–8 | Por hacer |
| 10 | Complemento CWE-79 | Cero líneas cambiadas fuera de `complementos/` | Ambos | 6–8 | Por hacer |
| 11 | Línea base y conjunto de control | Suricata y señuelo estático operativos; guion aprobado por el director | Santiago | 5–7 | Por hacer |
| 12 | Experimento de ablación | Resultados de las cinco métricas (Tabla 5) con análisis | Ambos | 6–8 | Por hacer |
| 13 | Informe final y sustentación | Documento final entregado; código publicado | Ambos | 10–12 | Por hacer |

Sprints 0–3 = Fase 0 del anteproyecto (evidencia TRL 3). Sprints 4–13 = diseño, construcción y validación (TRL 4). S = Santiago (infraestructura y contención); C = Camila (inteligencia).

## Sprint 1 · En curso (estado al 2026-11-29)

Definición de cierre: [`docs/sprint-1/cierre.md`](sprint-1/cierre.md). Hace verificable el criterio del plan v2 mediante 11 criterios (C1 a C11) y 9 decisiones (D1 a D9). Un criterio se marca como cumplido solo cuando su evidencia está guardada.

Integrado en `main`:

- PR #27 — pruebas de integración de `POST /interceptar` contra el esqueleto real (Santiago).
- PR #28 — señuelo: tiempos de espera configurables, `keep_alive`, calentamiento al arrancar y `/listo` (preparación) separado de `/salud` (vida).
- PR #29 — detector: `POST /interceptar` con señuelo, registro forense (eventos 2, 3 y 4) y fallo cerrado (503). Precisiones en ADR-003.
- PR #30 — CI: el check `infra` (job `compose`) ejecuta las 7 pruebas de integración con un doble de prueba de Ollama (`infra/ci/`).

Verificado el 2026-11-27 (PR #31, `infra/punta_a_punta/`): **3 de 3** contra el entorno real — Noctúa `lab-target` → `arya-lab` → detector → señuelo con Ollama (`llama3:latest`) → registro forense → respuesta al atacante, y 503 en fallo cerrado con el señuelo detenido. El laboratorio se reprodujo en los equipos de Camila y de Noel (Docker en WSL).

Pendiente según la definición de cierre (el detalle y la evidencia exigida están en `cierre.md`):

- **C1** saneamiento y secretos en las imágenes de Noctúa; **C2** entorno de referencia.
- **C3** catálogo v0 (PR 3c): hoy toda inyección sale con la intención «desconocida».
- **C4** contención mínima, con controles positivos.
- **C5** cierre de #15, después de C3 y C4.
- **C6** informe impreso de una sesión real.
- **C7** credibilidad mínima del señuelo: en la verificación, `127.0.0.1;id` recibió `$` como salida. El flujo y la evidencia son correctos; el contenido no es creíble.
- **C8** demostración con commix (#16); hasta ahora las peticiones se hicieron con `curl`.
- **C9 a C11** regresión, documentación y cierre formal.

Registrado para sprints posteriores (no amplía el alcance del Sprint 1; sección 9 de `cierre.md`):

- **Sprint 3 (contención, ADR-001):** el `Dockerfile` de `noctua` instala el cliente de Docker en todas las imágenes que construye, incluida `lab-target`. `lab-target` no monta el socket de Docker, lo que reduce el riesgo de acceso al daemon local, pero no permite afirmar que el cliente no sea aprovechable en ninguna circunstancia.

## Sprint 0 · Cerrado el 2026-10-13

- Organización `activedefense-lab` (ambos propietarios) y repositorio público `umbra`, licencia Apache-2.0.
- Estructura por contenedores del C4: `detector/`, `senuelo/`, `registro/`, `objetivo/`, `complementos/cwe78/`, `infra/`, `docs/`.
- `main` protegida (PR + 1 aprobación, sin force-push); plantillas de issue y PR; etiquetas por línea y fase; 14 milestones.
- Tablero `Umbra · Sprints` con flujo automático; issues #1–#6 (sprint 0) y #9–#16 (sprint 1) con líder asignado.
- PR #7 y #8 integrados con revisión cruzada. ADR-000 aceptado.

## Pendiente de decisión con el director

1. Aval formal del cambio del primer caso de uso a CWE-78 (ya reflejado en la Entrega 2).
2. Umbrales de las métricas de validación (Tabla 5 del anteproyecto).
3. Tecnología de contención (tras el sprint 3, ADR-001).

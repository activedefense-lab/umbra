
# infra/

Infraestructura del laboratorio y del esqueleto. Lidera: Santiago. Revisa y prueba: Camila.

| Ruta | Qué es |
|---|---|
| `docker-compose.yml` | Esqueleto integrado con PostgreSQL, detector (`127.0.0.1:8001`) y señuelo (`127.0.0.1:8002`). |
| `scripts/esqueleto.sh` | Comandos `arriba`, `estado`, `abajo`, `logs [servicio]` y `reiniciar-datos`. |
| `dev/compose.postgres.yml` | PostgreSQL independiente en `127.0.0.1:5433` para desarrollar `registro/` desde el anfitrión. |
| `pruebas/` | Pruebas de integración de `/interceptar` contra el esqueleto real. |
| `ci/` | Doble de prueba de Ollama para ejecutar esas pruebas en el CI (no sustituye las pruebas con Ollama real). |
| `punta_a_punta/` | Pruebas cruzadas del middleware a través de `lab-target` (requieren también `Kmilap/noctua`; fuera del CI). Preparadas para el paso 5 de #15. |
| `../.github/workflows/ci.yml` | Integración continua: contrato, complementos, detector, señuelo, registro y Docker Compose. |

## Uso

Desde la raíz del repositorio:

```bash
infra/scripts/esqueleto.sh arriba
```

El comando construye las imágenes, inicia los servicios, espera sus verificaciones de salud y consulta los endpoints `/salud` del detector y del señuelo.

Servicios disponibles:

| Servicio | Dirección |
|---|---|
| Detector | `http://127.0.0.1:8001/docs` |
| Señuelo | `http://127.0.0.1:8002/docs` |
| Salud del detector | `http://127.0.0.1:8001/salud` |
| Salud del señuelo | `http://127.0.0.1:8002/salud` |
| Señuelo listo para generar | `http://127.0.0.1:8002/listo` |

Para consultar el estado:

```bash
infra/scripts/esqueleto.sh estado
```

Para detener los servicios sin eliminar los datos de PostgreSQL:

```bash
infra/scripts/esqueleto.sh abajo
```

El comando `reiniciar-datos` solicita confirmación antes de eliminar el volumen de PostgreSQL.

## Requisitos del anfitrión: Ollama

El señuelo usa un modelo de lenguaje local servido por Ollama **en el anfitrión**, fuera de Docker Compose, para aprovechar la GPU. Desde el contenedor lo alcanza en `http://host.docker.internal:11434`.

- **Una sola instalación de Ollama por anfitrión.** Dos instalaciones (por ejemplo, una en Windows y otra en WSL) compiten por el puerto 11434: el señuelo hablaría con la que arranque primero, sin aviso.
- **Modelo:** `llama3:latest`.
- **Dónde corre:** en los dos equipos, como servicio systemd en WSL 2 (ver «Entorno de referencia»). Lo que debe coincidir entre equipos es la versión de Ollama y el **digest completo** del modelo (D2 y D3 de `docs/sprint-1/cierre.md`).

Comprobación desde un contenedor, con la misma resolución que usa el señuelo:

```bash
docker run --rm --add-host=host.docker.internal:host-gateway curlimages/curl:8.11.1 \
  -s http://host.docker.internal:11434/api/version
```

### Rendimiento orientativo

Mediciones orientativas de una sola ejecución en el equipo de Camila (27 nov 2026, `ollama run --verbose`), no resultados experimentales:

| | En frío | En caliente |
|---|---|---|
| Carga del modelo | 27,4 s | 0,002 s |
| Evaluación de la entrada | 2,2 tokens/s | 210 tokens/s |
| Generación | 2,1 tokens/s | 45,5 tokens/s |
| Total | 38,4 s | 2,4 s (107 tokens) |

El costo del arranque en frío depende del estado previo de Ollama, CUDA y el modelo. La primera ejecución tras arrancar WSL (tabla) superó el presupuesto de 20 s de una generación; con Ollama ya en marcha y el modelo descargado de memoria, el calentamiento del señuelo (un token) tardó 9,2 s. Son mediciones orientativas, en condiciones y operaciones distintas, y justifican el calentamiento al arrancar.

Con el modelo cargado la GPU ocupa 7,4 de 8 GB. Por eso `OLLAMA_KEEP_ALIVE` es `30m` por defecto y `-1` solo para la demostración y el experimento (ver `senuelo/README.md`).

### Antes de una demostración

```bash
OLLAMA_KEEP_ALIVE=-1 infra/scripts/esqueleto.sh arriba
curl -s http://127.0.0.1:8002/listo     # esperar "listo": true (200)
```

Si `/listo` responde 503 con `modelo no cargado en memoria` o el calentamiento `fallido`, `docker compose -f infra/docker-compose.yml restart senuelo` lo repite.

## Entorno de referencia

Ficha del criterio C2 de `docs/sprint-1/cierre.md` (decisiones D1 a D3). Registrada el 29 nov 2026 (Camila) y el 2 dic 2026 (Santiago). No se actualiza sin justificación y toda actualización debe pasar la regresión (C9). La ficha se repite en las evidencias de C4, C7 y C8.

| Elemento | Camila | Santiago |
|---|---|---|
| Entorno (D1) | Docker en WSL 2 (Ubuntu) | Docker en WSL 2 (Ubuntu) |
| Windows | 10.0.26300.9974 | 10.0.26300.9974 |
| WSL | 2.5.7.0 · núcleo 6.6.87.1-1 · WSLg 1.0.66 · MSRDC 1.2.6074 | 2.6.3.0 · núcleo 6.6.87.2-1 · WSLg 1.0.71 · MSRDC 1.2.6353 |
| Direct3D · DXCore | 1.611.1 · 10.0.26100.1 | 1.611.1 · 10.0.26100.1 |
| Docker | Docker Desktop 4.100.1 (247138) · cliente 29.9.3 · motor 29.9.3 | Docker Desktop 4.100.1 (247138) · cliente 29.9.3 · motor 29.9.3 |
| Python | 3.12.3 | 3.12.3 |
| Ollama (D2) | 0.40.3 · servicio systemd en WSL | 0.40.3 · servicio systemd en WSL (actualizado desde 0.33.0) |
| GPU (registro del 27 nov 2026) | RTX 4070 Laptop, 8 GB (controlador 621.40) | RTX 5060 Laptop, 8 GB |

**Diferencia conocida:** la versión de WSL y su núcleo. No se igualan: la regresión pasa en los dos equipos con su versión y C2 no permite actualizar sin justificación. Se tiene en cuenta en las mediciones de rendimiento.

**Modelo (D3), igual en los dos equipos**, tal como lo informa `/api/tags`: `llama3:latest`, digest `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1`, formato GGUF, familia llama, 8.0B, cuantización Q4_0, contexto 8192, *embedding* 4096, *runner* ggml.

**Parámetros del señuelo:**

- `senuelo/src/senuelo/ollama.py`: `TEMPERATURA = 0.3` y `MAX_TOKENS = 128` (`num_predict`).
- `infra/docker-compose.yml`: `OLLAMA_MODELO` `llama3:latest`, `OLLAMA_URL` `http://host.docker.internal:11434`, `OLLAMA_TIMEOUT` 20 s, `OLLAMA_TIMEOUT_CALENTAMIENTO` 90 s y `OLLAMA_KEEP_ALIVE` `30m`.
- Cadena de tiempos de espera: middleware de `lab-target` 30 s (`UMBRA_DETECTOR_TIMEOUT`) > detector → señuelo 25 s (`UMBRA_SENUELO_TIMEOUT`) > señuelo → Ollama 20 s (`OLLAMA_TIMEOUT`).

**Commits:** `activedefense-lab/umbra` `dc0def0` y `Kmilap/noctua` `453bb0c`, en los dos equipos.

**Regresión con Ollama 0.40.3 (D2):** equipo de Santiago, 2 dic 2026: `infra/punta_a_punta` 3 de 3 e `infra/pruebas` 7 de 7. Equipo de Camila, 27 nov 2026: `infra/punta_a_punta` 3 de 3; 14 dic 2026, con `lab-target` reconstruido sin caché con el `.dockerignore` (imagen `49c2053aa9b8`): `infra/punta_a_punta` 3 de 3 e `infra/pruebas` 7 de 7.

## Contrato y complementos

Las imágenes del detector y del señuelo instalan el paquete `contrato/` y los paquetes disponibles en `complementos/`.

Docker Compose utiliza contextos de construcción adicionales para incorporar estos paquetes.

La variable de entorno `UMBRA_COMPLEMENTO` selecciona el complemento activo. En el esqueleto actual se utiliza `cwe78` como complemento de referencia.

Ambos servicios exponen en `/salud` el complemento seleccionado y los complementos instalados.

## Decisiones

- **Ollama fuera de Docker Compose.** Se ejecuta en el anfitrión y el señuelo accede a él mediante `host.docker.internal:11434` (ver «Requisitos del anfitrión»).
- **PostgreSQL no se publica en el anfitrión** dentro del esqueleto; se utiliza desde los contenedores.
- **Contenedores sin privilegios.** Detector y señuelo utilizan el usuario `umbra` (UID 10001).
- **Red `arya-lab` (ADR-003).** La crea este Compose con nombre fijo. Solo el detector se une a ella; la aplicación objetivo (`lab-target`) la usa como red externa para llegar a `http://detector:8001`. Por eso el esqueleto se levanta antes que la aplicación objetivo.
- **Puertos locales.** Los endpoints HTTP del detector y del señuelo se publican únicamente en `127.0.0.1`.
- **Entorno de contención.** Su implementación queda separada del esqueleto actual, conforme a la planificación y las decisiones arquitectónicas del proyecto.

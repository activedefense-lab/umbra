# infra/credibilidad/

Medición de **C7 · credibilidad mínima del señuelo**. El protocolo, con el conjunto fijo, el perfil, los criterios, las decisiones y las limitaciones, está en [`docs/sprint-1/c7-protocolo.md`](../../docs/sprint-1/c7-protocolo.md).

| Archivo | Qué es |
|---|---|
| `cargas_c7.json` | Conjunto fijo `c7-v1`: 5 cargas del catálogo v0 confinadas a loopback, 5 repeticiones, referencia de la línea de partida, perfil simulado y datos que aporta el atacante. |
| `medir_c7.py` | Órdenes `inventario`, `medir` y `resumir`. `medir` se detiene si no se cumplen las condiciones de la línea de partida y mide de punta a punta a través de `lab-target`; no cambia el señuelo, el núcleo ni Ollama. |
| `test_evaluacion_c7.py` | Pruebas del evaluador (funciones puras): `pytest infra/credibilidad`. |

Igual que `infra/punta_a_punta/`, la medición necesita los dos repositorios y Ollama, así que no corre en el CI. Las pruebas del evaluador no necesitan el laboratorio.

**El inventario no contiene valores**: guarda solo la longitud y el SHA-256 de cada dato real, con permisos 600 y fuera del repositorio. Las carpetas de resultados se crean con permisos 700; antes de publicar algo de `ejecuciones.jsonl`, lo revisan y depuran los dos revisores (protocolo, sección 6).

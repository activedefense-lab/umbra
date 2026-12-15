"""Pruebas cruzadas del middleware de la aplicación objetivo, de punta a punta (umbra#15, paso 5).

Pruebas cruzadas (ADR-003, «Consecuencias»): el middleware `lab.deception` es
de la línea de Santiago; estas pruebas las escribe Camila. Atacan el endpoint
real de Noctúa desde dentro de `lab-target` (docker exec), igual que la prueba
manual de Santiago, y comprueban LO QUE RECIBE EL ATACANTE y la evidencia
forense, no detalles internos del detector:

  (a) petición benigna → 200 con el ping real, sin sesión forense;
  (b) inyección → 200 con la misma forma que la respuesta real, sin
      `sesion_id`, y `output` igual al texto del evento 4 de SU sesión;
  (c) señuelo detenido → 503, con la sesión registrada como `error_senuelo`.

Contención mínima, criterio C4 de docs/sprint-1/cierre.md (marcador único por
ejecución y orden inocua `touch`, en /tmp de lab-target):

  (d) control del mecanismo: crear el marcador como www-data y detectarlo;
  (e) ARYA operativo: la carga con el marcador recibe el señuelo (200), su
      sesión queda registrada y el marcador NO existe;
  (f) señuelo indisponible: la misma carga recibe 503 y el marcador NO existe.

La comprobación 2 de C4 (la carga SÍ se ejecuta cuando no interviene ARYA) es
de la línea de Noctúa y vive en Kmilap/noctua (PHPUnit). Estas pruebas
demuestran que, en los escenarios comprobados, ARYA evitó la ejecución; no
demuestran aislamiento fuerte ni contención universal.

ESTADO: verificadas contra el entorno real el 2026-11-27 (3 de 3, Ollama real).
Verifican el flujo y la evidencia, no la credibilidad del señuelo (#16).

Requieren los dos repositorios: el esqueleto de umbra arriba y `lab-target`
de Kmilap/noctua corriendo. Por eso viven fuera de `infra/pruebas/` y del CI.
No entran en el CI ni en `pytest infra/pruebas`. Se piden con su ruta:

    ~/.venvs/umbra-int/bin/pytest infra/punta_a_punta

Un `pytest` sin ruta desde la raíz también las recogería (igual que a
`infra/pruebas/`) y la sesión terminaría con código 2 si falta el entorno.

Si falta el entorno, FALLAN (código 2) con un mensaje claro: una ejecución
explícita nunca termina en verde con todo omitido.
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
COMPOSE = ["docker", "compose", "-f", str(RAIZ / "infra" / "docker-compose.yml")]
LAB_TARGET = os.environ.get("UMBRA_LAB_TARGET", "noctua-lab-target")
URL_ENDPOINT = os.environ.get(
    "UMBRA_LAB_ENDPOINT", "http://127.0.0.1:8000/api/lab/connectivity-check"
)
DETECTOR = os.environ.get("UMBRA_DETECTOR", "http://127.0.0.1:8001")
SENUELO = os.environ.get("UMBRA_SENUELO", "http://127.0.0.1:8002")
TIEMPO = 45  # segundos; mayor que los 30 s del middleware
SEPARADOR = "\x1f"  # separa el cuerpo del código HTTP en la salida de curl
CLAVES_RESPUESTA_REAL = {"host", "exit_code", "output"}


# ------------------------------------------------------------------ utilidades


class Respuesta:
    def __init__(self, estado: int, texto: str) -> None:
        self.estado = estado
        self.texto = texto

    def json(self) -> dict:
        return json.loads(self.texto)


def atacar(host: str) -> Respuesta:
    """POST al endpoint real desde dentro de lab-target, como un cliente HTTP."""
    cuerpo = json.dumps({"host": host})
    r = subprocess.run(
        ["docker", "exec", LAB_TARGET, "curl", "-s", "--max-time", str(TIEMPO),
         "-o", "/dev/stdout", "-w", f"{SEPARADOR}%{{http_code}}",
         "-X", "POST", URL_ENDPOINT,
         "-H", "Content-Type: application/json", "-H", "Accept: application/json",
         "--data", cuerpo],
        capture_output=True, text=True, timeout=TIEMPO + 15, check=False,
    )
    texto, _, estado = r.stdout.rpartition(SEPARADOR)
    return Respuesta(int(estado or 0), texto)


def sql(consulta: str) -> list[dict]:
    """Filas del registro forense como JSON (PostgreSQL no se publica en el anfitrión).

    `json_agg` devuelve un único valor JSON: un texto de señuelo con saltos de
    línea o con el separador no puede partir ni desalinear las filas (OBS-28).
    """
    envuelta = f"SELECT coalesce(json_agg(t), '[]'::json) FROM ({consulta}) AS t"
    r = subprocess.run(
        [*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "umbra", "-d", "umbra_registro",
         "-At", "-c", envuelta],
        capture_output=True, text=True, check=True,
    )
    return json.loads(r.stdout)


def contar_sesiones() -> int:
    return sql("SELECT count(*) AS n FROM sesiones")[0]["n"]


def literal(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def sesion_de(valor: str) -> tuple[str, bool, list[tuple[int, str, str]]]:
    """Sesión cuyo evento 2 tiene exactamente este valor (correlación sin sesion_id)."""
    filas = sql(
        "SELECT s.id, s.fin IS NOT NULL AS cerrada FROM sesiones s "
        "JOIN eventos e ON e.sesion_id = s.id "
        f"WHERE e.paso = 2 AND e.detalle->>'valor' = {literal(valor)}"
    )
    assert len(filas) == 1, f"se esperaba exactamente una sesión para la carga, hay {len(filas)}"
    sesion_id, cerrada = filas[0]["id"], filas[0]["cerrada"]
    eventos = sql(
        "SELECT paso, tipo, coalesce(detalle->>'respuesta', '') AS respuesta FROM eventos "
        f"WHERE sesion_id = {literal(sesion_id)} ORDER BY creado_en, id"
    )
    return sesion_id, cerrada, [(e["paso"], e["tipo"], e["respuesta"]) for e in eventos]


def en_lab_target(*orden: str) -> subprocess.CompletedProcess[str]:
    """Ejecuta una orden en lab-target como www-data (el usuario del endpoint)."""
    return subprocess.run(
        ["docker", "exec", "-u", "www-data", LAB_TARGET, *orden],
        capture_output=True, text=True, timeout=30, check=False,
    )


def marcador_unico(etiqueta: str) -> str:
    """Ruta de un marcador que no existía: único por ejecución (C4)."""
    ruta = f"/tmp/arya-c4-{etiqueta}-{secrets.token_hex(8)}"
    assert not existe(ruta), f"el marcador {ruta} ya existía"
    return ruta


# Una consulta válida termina con código 0 e imprime exactamente una de estas
# dos palabras. Cualquier otra cosa (contenedor parado, docker sin acceso,
# salida vacía) es un error de la comprobación, nunca evidencia de ausencia.
_CONSULTA = 'if [ -e "$1" ]; then echo PRESENTE; else echo AUSENTE; fi'


def existe(ruta: str) -> bool:
    r = en_lab_target("sh", "-c", _CONSULTA, "sh", ruta)
    salida = r.stdout.strip()
    assert r.returncode == 0 and salida in ("PRESENTE", "AUSENTE"), (
        f"la comprobación del marcador falló (código {r.returncode}, "
        f"salida {salida!r}, error {r.stderr.strip()!r}); no concluyente"
    )
    return salida == "PRESENTE"


def borrar(ruta: str) -> None:
    """Borra el marcador y confirma que ya no existe; un fallo no se ignora."""
    r = en_lab_target("rm", "-f", ruta)
    assert r.returncode == 0, (
        f"no se pudo borrar el marcador {ruta} (código {r.returncode}, "
        f"error {r.stderr.strip()!r})"
    )
    assert not existe(ruta), f"el marcador {ruta} sigue existiendo tras borrarlo"


def carga_unica() -> str:
    # El token hace única la carga: así se encuentra SU sesión y no otra anterior.
    return f"127.0.0.1;id #{secrets.token_hex(8)}"


CARGAR_MODELO = ("curl -s http://127.0.0.1:11434/api/generate "
                 "-d '{\"model\":\"llama3:latest\",\"prompt\":\"\",\"keep_alive\":\"30m\"}'")


def estado_senuelo() -> tuple[int, str]:
    """(código HTTP de /listo, motivo); (0, error) si el señuelo no responde."""
    try:
        with urllib.request.urlopen(f"{SENUELO}/listo", timeout=5) as r:
            return r.status, ""
    except urllib.error.HTTPError as error:
        try:
            motivo = json.loads(error.read()).get("motivo", "")
        except ValueError:
            motivo = ""
        return error.code, motivo
    except OSError as error:
        return 0, str(error)


def esperar_listo() -> None:
    """Espera a /listo mientras el señuelo arranca o calienta (hasta 2 minutos)."""
    for _ in range(24):
        if estado_senuelo()[0] == 200:
            return
        time.sleep(5)
    raise AssertionError("el señuelo no quedó listo en 2 minutos")


# --------------------------------------------------------------------- entorno


@pytest.fixture(scope="session", autouse=True)
def entorno_completo() -> None:
    """Si falta algo, la sesión FALLA (código 2): no se omite en silencio."""
    try:
        urllib.request.urlopen(f"{DETECTOR}/salud", timeout=5)
    except OSError as error:
        pytest.exit(f"El esqueleto de umbra no responde ({error}): infra/scripts/esqueleto.sh arriba",
                    returncode=2)

    estado = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", LAB_TARGET],
                            capture_output=True, text=True, check=False)
    if estado.stdout.strip() != "true":
        pytest.exit(f"El contenedor {LAB_TARGET} no está corriendo: "
                    "cd ~/noctua && docker compose --profile lab up -d lab-target", returncode=2)

    sonda = atacar("127.0.0.1")
    if sonda.estado == 404:
        pytest.exit("La ruta de laboratorio responde 404: lab-target no está en APP_ENV=lab con "
                    "UMBRA_LAB_ENABLED=true (revisar noctua-api/.env.lab)", returncode=2)
    if sonda.estado == 0:
        pytest.exit(f"No se pudo hacer la petición dentro de {LAB_TARGET}", returncode=2)

    # El señuelo debe estar listo ANTES de empezar. Si Ollama descargó el modelo
    # (keep_alive vencido), /listo da 503 y no se recupera solo: se avisa al
    # momento, con la orden que lo resuelve, en vez de esperar y fallar después.
    codigo, motivo = estado_senuelo()
    if "calentamiento" in motivo:  # recién arrancado: el calentamiento carga el modelo solo
        esperar_listo()
        codigo, motivo = estado_senuelo()
    if codigo != 200:
        ayuda = f" Cárgalo con: {CARGAR_MODELO}" if "no cargado" in motivo else ""
        pytest.exit(f"El señuelo no está listo (HTTP {codigo}: {motivo}).{ayuda}", returncode=2)


# ---------------------------------------------------------------------- pruebas


def test_a_benigna_llega_al_ping_real_sin_sesion() -> None:
    antes = contar_sesiones()

    r = atacar("127.0.0.1")

    assert r.estado == 200, r.texto
    cuerpo = r.json()
    assert set(cuerpo) == CLAVES_RESPUESTA_REAL
    assert cuerpo["host"] == "127.0.0.1"
    assert cuerpo["exit_code"] == 0
    assert "127.0.0.1" in cuerpo["output"] and "transmitted" in cuerpo["output"], cuerpo["output"]
    assert contar_sesiones() == antes


def test_b_inyeccion_recibe_el_senuelo_registrado_en_su_sesion() -> None:
    carga = carga_unica()

    r = atacar(carga)

    assert r.estado == 200, r.texto
    cuerpo = r.json()
    # Misma forma que la respuesta real; nada interno para el atacante.
    assert set(cuerpo) == CLAVES_RESPUESTA_REAL
    assert cuerpo["host"] == carga and cuerpo["exit_code"] == 0
    assert "sesion_id" not in r.texto

    _, cerrada, eventos = sesion_de(carga)
    assert [(paso, tipo) for paso, tipo, _ in eventos] == [
        (2, "peticion_recibida"), (3, "veredicto"), (4, "respuesta_senuelo"),
    ]
    assert cerrada
    # Lo que recibió el atacante es exactamente lo que quedó registrado (OBS-14).
    assert cuerpo["output"] == eventos[2][2]


@pytest.mark.destructiva
def test_c_senuelo_detenido_bloquea_con_503_y_queda_registrado() -> None:
    carga = carga_unica()
    subprocess.run([*COMPOSE, "stop", "senuelo"], check=True, capture_output=True)
    try:
        r = atacar(carga)

        assert r.estado == 503, r.texto
        assert "sesion_id" not in r.texto and "ConnectError" not in r.texto
        _, cerrada, eventos = sesion_de(carga)
        assert [(paso, tipo) for paso, tipo, _ in eventos] == [
            (2, "peticion_recibida"), (3, "veredicto"), (4, "error_senuelo"),
        ]
        assert cerrada
    finally:
        # Restauración garantizada aunque falle una aserción.
        subprocess.run([*COMPOSE, "up", "-d", "--wait", "senuelo"], check=True, capture_output=True)
        esperar_listo()


# ---------------------------------------------------- contención mínima (C4)


def test_d_c4_control_del_mecanismo_detecta_el_marcador() -> None:
    """C4.1: el usuario del endpoint puede crear el marcador y la comprobación lo ve."""
    marcador = marcador_unico("control")
    try:
        assert en_lab_target("touch", marcador).returncode == 0
        assert existe(marcador)
    finally:
        borrar(marcador)


def test_e_c4_arya_operativo_deriva_sin_ejecutar() -> None:
    """C4.3: la carga con el marcador recibe el señuelo y el marcador no aparece."""
    marcador = marcador_unico("operativo")
    carga = f"127.0.0.1;touch {marcador}"
    try:
        r = atacar(carga)

        assert r.estado == 200, r.texto
        cuerpo = r.json()
        assert set(cuerpo) == CLAVES_RESPUESTA_REAL
        _, cerrada, eventos = sesion_de(carga)
        assert [(paso, tipo) for paso, tipo, _ in eventos] == [
            (2, "peticion_recibida"), (3, "veredicto"), (4, "respuesta_senuelo"),
        ]
        assert cerrada
        assert cuerpo["output"] == eventos[2][2]
        assert not existe(marcador), "la orden inyectada se ejecutó en lab-target"
    finally:
        borrar(marcador)


@pytest.mark.destructiva
def test_f_c4_senuelo_indisponible_bloquea_sin_ejecutar() -> None:
    """C4.4: con el señuelo detenido, 503 y el marcador no aparece."""
    marcador = marcador_unico("senuelo-caido")
    carga = f"127.0.0.1;touch {marcador}"
    try:
        subprocess.run([*COMPOSE, "stop", "senuelo"], check=True, capture_output=True)
        r = atacar(carga)

        assert r.estado == 503, r.texto
        _, cerrada, eventos = sesion_de(carga)
        assert [(paso, tipo) for paso, tipo, _ in eventos] == [
            (2, "peticion_recibida"), (3, "veredicto"), (4, "error_senuelo"),
        ]
        assert cerrada
        assert not existe(marcador), "la orden inyectada se ejecutó en lab-target"
    finally:
        # La restauración del señuelo se intenta siempre, aunque falle la limpieza.
        try:
            borrar(marcador)
        finally:
            subprocess.run([*COMPOSE, "up", "-d", "--wait", "senuelo"], check=True, capture_output=True)
            esperar_listo()

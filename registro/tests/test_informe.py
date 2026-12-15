"""Pruebas del formato del informe (criterio C6), sin base de datos.

Los datos de la primera prueba reproducen la sesión real 88813a85 del 14 dic
2026 (inyección de punta a punta con `127.0.0.1;whoami`).
"""

from datetime import datetime, timezone
from uuid import UUID

from registro.informe import ALCANCE, formatear_informe
from registro.repositorio import Evento, Sesion

SID = UUID("88813a85-520b-42e7-b185-19df0d24f30d")
T0 = datetime(2026, 12, 14, 21, 26, 19, 957000, tzinfo=timezone.utc)


def _sesion(intencion="reconocimiento", fin=True):
    return Sesion(
        id=SID, origen_hash="578599e6de63363e" + "0" * 48, ruta="/api/lab/connectivity-check",
        parametro="host", intencion_final=intencion, inicio=T0,
        fin=T0.replace(second=20) if fin else None,
    )


def _evento(i, paso, tipo, detalle):
    return Evento(id=i, sesion_id=SID, paso=paso, tipo=tipo, detalle=detalle, creado_en=T0)


PETICION = _evento(1, 2, "peticion_recibida", {
    "longitud_bytes": 31, "longitud_caracteres": 31, "parametro": "host",
    "ruta": "/api/lab/connectivity-check",
    "sha256": "a1e9dacc4ece467aceb9dbab5cc8f8d9e26cd97a8f6def72f6e021f4e1197680",
    "valor": "127.0.0.1;whoami #c3-1797283579", "valor_truncado": False,
})
VEREDICTO = _evento(2, 3, "veredicto", {
    "complemento": "cwe78", "confianza": 1.0, "intencion": "reconocimiento",
    "evidencia": {"coincidencias": ["reconocimiento:whoami"], "metacaracteres": [";"],
                  "segmentos": ["whoami #c3-1797283579"]},
    "valor_senuelo_truncado": False,
})
RESPUESTA = _evento(3, 4, "respuesta_senuelo", {
    "duracion_ms": 541.39, "latencia_ms": 519.03, "modelo": "llama3:latest",
    "respuesta": "[root@localhost ~]#", "temperatura": 0.3,
})


def test_sesion_real_nombra_cada_evidencia_por_lo_que_es():
    texto = formatear_informe(_sesion(), [PETICION, VEREDICTO, RESPUESTA])

    # Cabecera y línea de tiempo de siempre.
    assert f"UMBRA · Informe de sesión {SID}" in texto
    assert "Intención final: reconocimiento" in texto
    assert "Eventos: 3" in texto
    for marca in ("[2] Derivación al detector", "[3] Detección e inferencia", "[4] Generación del señuelo"):
        assert marca in texto

    # Evidencia nombrada.
    evidencia = texto.split("Evidencia (cada dato nombrado por lo que es)", 1)[1]
    assert "Carga recibida (evento 2, registrada por el detector):\n    127.0.0.1;whoami #c3-1797283579" in evidencia
    assert "sha256 a1e9dacc4ece467aceb9dbab5cc8f8d9e26cd97a8f6def72f6e021f4e1197680 · 31 bytes · truncada: no" in evidencia
    assert "Intención inferida (evento 3, complemento cwe78):\n    reconocimiento · confianza 1.0 (heurística, no calibrada)" in evidencia
    assert "coincidencias: reconocimiento:whoami" in evidencia
    assert "Respuesta registrada (evento 4, respuesta_senuelo):\n    [root@localhost ~]#" in evidencia
    assert "(modelo llama3:latest · temperatura 0.3 · latencia 519 ms)" in evidencia
    # El alcance: lo registrado no prueba por sí solo lo generado ni lo entregado.
    assert "Alcance de esta evidencia:" in evidencia
    assert " ".join(evidencia.split()).count(ALCANCE) == 1
    assert "respuesta generada" not in evidencia.replace(ALCANCE, "")
    assert "respuesta entregada" not in evidencia.replace(ALCANCE, "")


def test_senuelo_caido_no_inventa_una_respuesta():
    error = _evento(3, 4, "error_senuelo", {"motivo": "señuelo no disponible", "duracion_ms": 3.0})
    texto = formatear_informe(_sesion(), [PETICION, VEREDICTO, error])

    assert "Respuesta registrada: ninguna; el señuelo falló (evento 4, error_senuelo): señuelo no disponible" in texto
    assert "503 (fallo cerrado)" in texto
    assert "no prueba la respuesta HTTP enviada" in texto
    assert "Alcance de esta evidencia:" not in texto


def test_sin_evento_4_lo_dice_y_una_sesion_abierta_tambien():
    texto = formatear_informe(_sesion(intencion=None, fin=False), [PETICION])

    assert "Fin:    (abierta)" in texto
    assert "Intención final: (sin inferir)" in texto
    assert "Intención inferida: (no registrada)" in texto
    assert "Respuesta registrada: (no hay evento 4)" in texto


def test_control_y_formato_se_escapan_para_no_alterar_la_terminal():
    peticion = _evento(1, 2, "peticion_recibida", {"valor": "127.0.0.1;id\x1b[2J‮"})
    respuesta = _evento(3, 4, "respuesta_senuelo", {"respuesta": "uid=33(www-data)\n\x1b[31mrojo\x07"})
    texto = formatear_informe(_sesion(), [peticion, VEREDICTO, respuesta])

    for c in ("\x1b", "\x07", "‮"):
        assert c not in texto
    assert "127.0.0.1;id\\u001b[2J\\u202e" in texto
    # Los saltos de línea de la respuesta se conservan, sangrados.
    assert "    uid=33(www-data)\n    \\u001b[31mrojo\\u0007" in texto

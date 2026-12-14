"""Informe de una sesión en texto plano (versión mínima del sprint 1).

Además de la línea de tiempo, nombra cada evidencia por lo que es (criterio C6
de docs/sprint-1/cierre.md): la carga recibida, la intención inferida y la
**respuesta registrada** (evento 4), con el alcance de lo que el registro prueba.

El informe de incidente completo, con intención inferida, línea de tiempo,
comandos y respuestas en formato definitivo, es la tarea del sprint 8.
"""

from __future__ import annotations

import json
import unicodedata
from uuid import UUID

import psycopg

from .repositorio import Evento, Sesion, eventos_de, obtener_sesion

NOMBRES_PASO = {
    1: "Petición del atacante",
    2: "Derivación al detector",
    3: "Detección e inferencia",
    4: "Generación del señuelo",
    5: "Respuesta al atacante",
    6: "Registro forense",
    7: "Consulta de visualización",
    8: "Informe al defensor",
}


ALCANCE = (
    "La respuesta registrada es la almacenada en el evento 4. Este registro, por sí "
    "solo, no prueba qué generó el modelo ni qué recibió el cliente. Las pruebas de "
    "punta a punta (infra/punta_a_punta) comprobaron, solo en los escenarios "
    "evaluados, que la respuesta entregada coincide con la registrada; la salida "
    "original del modelo no se captura de forma independiente."
)


def _seguro(texto: str) -> str:
    """Escapa caracteres de control y de formato (p. ej. secuencias ANSI o de
    dirección del texto) para que el contenido del atacante o del señuelo no
    altere la terminal de quien lee el informe. Conserva los saltos de línea."""
    return "".join(
        c if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf") else f"\\u{ord(c):04x}"
        for c in texto
    )


def _primero(eventos: list[Evento], *tipos: str) -> Evento | None:
    return next((e for e in eventos if e.tipo in tipos), None)


def _sangrar(texto: str, prefijo: str = "    ") -> list[str]:
    return [f"{prefijo}{linea}" for linea in _seguro(texto).split("\n")]


def _evidencia(eventos: list[Evento]) -> list[str]:
    lineas = ["", "Evidencia (cada dato nombrado por lo que es)", "--------------------------------------------"]

    peticion = _primero(eventos, "peticion_recibida")
    if peticion is None:
        lineas.append("Carga recibida: (no registrada)")
    else:
        d = peticion.detalle
        lineas.append(f"Carga recibida (evento {peticion.paso}, registrada por el detector):")
        lineas += _sangrar(str(d.get("valor", "(sin valor)")))
        if "sha256" in d:
            truncada = "sí" if d.get("valor_truncado") else "no"
            lineas.append(f"    sha256 {d['sha256']} · {d.get('longitud_bytes', '?')} bytes · truncada: {truncada}")

    veredicto = _primero(eventos, "veredicto")
    if veredicto is None:
        lineas.append("Intención inferida: (no registrada)")
    else:
        d = veredicto.detalle
        complemento = d.get("complemento", "?")
        lineas.append(f"Intención inferida (evento {veredicto.paso}, complemento {complemento}):")
        confianza = d.get("confianza")
        texto = _seguro(str(d.get("intencion", "(sin intención)")))
        if confianza is not None:
            texto += f" · confianza {confianza} (heurística, no calibrada)"
        lineas.append(f"    {texto}")
        coincidencias = (d.get("evidencia") or {}).get("coincidencias") or []
        if coincidencias:
            lineas.append(f"    coincidencias: {_seguro(', '.join(map(str, coincidencias)))}")

    respuesta = _primero(eventos, "respuesta_senuelo", "error_senuelo")
    if respuesta is None:
        lineas.append("Respuesta registrada: (no hay evento 4)")
    elif respuesta.tipo == "error_senuelo":
        motivo = _seguro(str(respuesta.detalle.get("motivo", "(sin motivo)")))
        lineas.append(f"Respuesta registrada: ninguna; el señuelo falló (evento {respuesta.paso}, error_senuelo): {motivo}")
        lineas.append("    Por diseño, la petición se bloquea con 503 (fallo cerrado); este registro no prueba la respuesta HTTP enviada.")
    else:
        d = respuesta.detalle
        lineas.append(f"Respuesta registrada (evento {respuesta.paso}, respuesta_senuelo):")
        lineas += _sangrar(str(d.get("respuesta", "")))
        datos = [f"modelo {d['modelo']}" if "modelo" in d else None,
                 f"temperatura {d['temperatura']}" if "temperatura" in d else None,
                 f"latencia {round(d['latencia_ms'])} ms" if isinstance(d.get("latencia_ms"), (int, float)) else None]
        datos = [x for x in datos if x]
        if datos:
            lineas.append(f"    ({_seguro(' · '.join(datos))})")
        lineas += ["", "Alcance de esta evidencia:"] + _sangrar(ALCANCE, "  ")
    return lineas


def informe_sesion(conn: psycopg.Connection, sesion_id: UUID) -> str:
    sesion = obtener_sesion(conn, sesion_id)
    if sesion is None:
        raise LookupError(f"sesión no encontrada: {sesion_id}")
    return formatear_informe(sesion, eventos_de(conn, sesion_id))


def formatear_informe(sesion: Sesion, eventos: list[Evento]) -> str:
    lineas = [
        f"UMBRA · Informe de sesión {sesion.id}",
        f"Origen (hash): {sesion.origen_hash[:16]}…",
        f"Ruta: {_seguro(sesion.ruta)}   Parámetro: {_seguro(sesion.parametro)}",
        f"Inicio: {sesion.inicio.isoformat(timespec='seconds')}",
        f"Fin:    {sesion.fin.isoformat(timespec='seconds') if sesion.fin else '(abierta)'}",
        f"Intención final: {_seguro(sesion.intencion_final or '(sin inferir)')}",
        f"Eventos: {len(eventos)}",
        "",
        "Línea de tiempo",
        "---------------",
    ]
    for e in eventos:
        hora = e.creado_en.strftime("%H:%M:%S.%f")[:-3]
        nombre = NOMBRES_PASO.get(e.paso, f"paso {e.paso}")
        detalle = json.dumps(e.detalle, ensure_ascii=False, sort_keys=True) if e.detalle else ""
        lineas.append(_seguro(f"{hora}  [{e.paso}] {nombre:<26} {e.tipo:<20} {detalle}".rstrip()))
    lineas += _evidencia(eventos)
    return "\n".join(lineas)

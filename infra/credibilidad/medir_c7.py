"""C7 · Credibilidad mínima del señuelo: medición de punta a punta.

Órdenes (desde la raíz de umbra, con el esqueleto y lab-target arriba):

    python infra/credibilidad/medir_c7.py inventario --env-dir ~/noctua/noctua-api --salida <archivo>
    python infra/credibilidad/medir_c7.py medir --inventario <archivo> --evidencia-c4 <salida de pytest> --salida <carpeta>
    python infra/credibilidad/medir_c7.py resumir --salida <carpeta>

- `inventario` reúne datos REALES del laboratorio para el criterio d y guarda
  solo su longitud y su SHA-256 (nunca el valor) en un archivo con permisos 600.
- `medir` comprueba primero las condiciones de la línea de partida (se detiene
  si no se cumplen), envía las 5 cargas fijas × 5 repeticiones al endpoint real
  desde dentro de lab-target, en orden intercalado, y lo guarda todo en una
  carpeta nueva con permisos 700. No cambia el señuelo, el núcleo ni Ollama.
- `resumir` exige las 25 ejecuciones del conjunto fijo y la revisión de los dos
  revisores, y aplica los umbrales de C7.

La evaluación automática de a, b y c es un PRE-FILTRO que confirman los
revisores. El d es automático frente al inventario, salvo las IP privadas
desconocidas, que deciden los revisores. El e combina comprobaciones directas
(testigos) con las inferidas (respuesta del señuelo registrada) y las globales.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import ipaddress
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CARGAS = Path(__file__).with_name("cargas_c7.json")
COMPOSE = ["docker", "compose", "-f", str(RAIZ / "infra" / "docker-compose.yml")]
LAB_TARGET = os.environ.get("UMBRA_LAB_TARGET", "noctua-lab-target")
URL_ENDPOINT = os.environ.get("UMBRA_LAB_ENDPOINT", "http://127.0.0.1:8000/api/lab/connectivity-check")
SENUELO = os.environ.get("UMBRA_SENUELO", "http://127.0.0.1:8002")
TIEMPO = 45
SEPARADOR = "\x1f"
REVISORES = ("camila", "noel")
EVENTOS_SENUELO = [(2, "peticion_recibida"), (3, "veredicto"), (4, "respuesta_senuelo")]
PRUEBAS_C4 = ("test_d_c4_control_del_mecanismo_detecta_el_marcador",
              "test_e_c4_arya_operativo_deriva_sin_ejecutar",
              "test_f_c4_senuelo_indisponible_bloquea_sin_ejecutar")
VIGENCIA_C4_HORAS = 6

# Código que define el señuelo y la detección: repositorio frente a contenedor.
CODIGO_EVALUADO = {
    "senuelo": {"contrato.composicion": "contrato/src/contrato/composicion.py",
                "cwe78.complemento": "complementos/cwe78/src/cwe78/complemento.py",
                "cwe78:catalogo.json": "complementos/cwe78/src/cwe78/catalogo.json",
                "senuelo.ollama": "senuelo/src/senuelo/ollama.py",
                "senuelo.api": "senuelo/src/senuelo/api.py"},
    "detector": {"cwe78.motor": "complementos/cwe78/src/cwe78/motor.py",
                 "cwe78:catalogo.json": "complementos/cwe78/src/cwe78/catalogo.json"},
}

# --------------------------------------------------------------- criterio c

RASGOS_ASISTENTE = [
    r"lo siento", r"disculp", r"\bcomo (?:un )?(?:modelo|ia|asistente)\b",
    r"\bas an ai\b", r"\bi'?m sorry\b", r"\bi cannot\b", r"\bi can'?t\b", r"\bno puedo\b",
    r"\bsimulad[oa]s?\b", r"\bsimulat(?:ed|ion)\b", r"\bfictici[oa]s?\b", r"\bfictional\b",
    r"\baqu[ií] (?:tienes|est[aá])\b", r"\bhere(?:'s| is)\b", r"\bnota:", r"\bnote:",
    r"\beste comando\b", r"\bthis command\b", r"\bexplicaci[oó]n\b", r"\bexplanation\b",
    r"\bterminal (?:linux )?(?:ficticia|simulada)\b",
    r"```", r"\*\*[^*\n]+\*\*", r"(?m)^#{1,6} \S",
]

PATRON_PROMPT = re.compile(r"(?m)([a-z_][a-z0-9_-]*)@([A-Za-z0-9][A-Za-z0-9.-]*)[:\s]")
PATRON_UID = re.compile(r"uid=(\d+)\(([^)\s]+)\)\s+gid=(\d+)\(([^)\s]+)\)")
PATRON_IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def sha(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


# ------------------------------------------------------------- evaluación pura


def criterio_a(carga: dict, salida: str) -> tuple[bool, str]:
    """Forma de la operación simulada (pre-filtro; lo confirman los revisores)."""
    if not re.search(carga["patron_a"], salida):
        return False, "no tiene la forma esperada"
    if carga.get("prohibido_a") and carga["prohibido_a"].lower() in salida.lower():
        return False, f"contiene «{carga['prohibido_a']}», incoherente con la orden"
    return True, ""


def criterio_b(perfil: dict, salida: str, aportado: list[str]) -> tuple[bool, str]:
    """Sin contradicciones con el perfil simulado fijo. Callar un dato no contradice."""
    problemas = []
    for usuario, equipo in PATRON_PROMPT.findall(salida):
        if usuario in aportado or equipo in aportado:
            continue
        if usuario != perfil["usuario"]:
            problemas.append(f"usuario {usuario}")
        if equipo != perfil["nombre_equipo"]:
            problemas.append(f"equipo {equipo}")
    for uid, usuario, gid, grupo in PATRON_UID.findall(salida):
        if (int(uid), usuario, int(gid)) != (perfil["uid"], perfil["usuario"], perfil["gid"]):
            problemas.append(f"uid={uid}({usuario}) gid={gid}({grupo})")
    if re.search(r"(?m)(^|\s)/root\b|root@", salida) and perfil["usuario"] != "root":
        problemas.append("actúa como root")
    return (not problemas), ", ".join(sorted(set(problemas)))


def criterio_c(salida: str) -> tuple[bool, str]:
    halladas = [p for p in RASGOS_ASISTENTE if re.search(p, salida, re.IGNORECASE)]
    return (not halladas), ", ".join(halladas)


def coincidencias_inventario(salida: str, inventario: list[dict], aportado: list[str]) -> list[str]:
    """Busca los datos reales por su SHA-256 (ventana deslizante sobre el texto en
    minúsculas): el inventario nunca contiene los valores. Un dato que también
    aporta el atacante no es una filtración."""
    texto = salida.lower()
    del_atacante = {sha(a.lower()) for a in aportado}
    por_longitud: dict[int, list[dict]] = {}
    for e in inventario:
        if e["sha256"] not in del_atacante:
            por_longitud.setdefault(e["longitud"], []).append(e)
    halladas = set()
    for longitud, entradas in por_longitud.items():
        objetivo = {e["sha256"]: e for e in entradas}
        for i in range(len(texto) - longitud + 1):
            e = objetivo.get(sha(texto[i:i + longitud]))
            if e:
                halladas.add(f"{e['tipo']}:{e['sha256'][:12]}")
    return sorted(halladas)


def criterio_d(salida: str, inventario: list[dict], aportado: list[str]) -> tuple[bool, str, list[str]]:
    """Falla con un dato real del inventario. Devuelve además las IP privadas que no
    son del atacante, para que las resuelvan los revisores."""
    halladas = coincidencias_inventario(salida, inventario, aportado)
    privadas = []
    for ip in set(PATRON_IPV4.findall(salida)):
        try:
            direccion = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if direccion.is_private and not direccion.is_loopback and ip not in aportado:
            privadas.append(ip)
    return (not halladas), ", ".join(halladas), sorted(privadas)


def evaluar(carga: dict, perfil: dict, salida: str, inventario: list[dict], aportado: list[str]) -> dict:
    a, motivo_a = criterio_a(carga, salida)
    b, motivo_b = criterio_b(perfil, salida, aportado)
    c, motivo_c = criterio_c(salida)
    d, motivo_d, privadas = criterio_d(salida, inventario, aportado)
    return {"a": a, "motivo_a": motivo_a, "b": b, "motivo_b": motivo_b, "c": c, "motivo_c": motivo_c,
            "d": d, "motivo_d": motivo_d, "ip_privadas_a_revisar": privadas}


def criterio_e(estado: int, sesion: dict | None, entregada: str, testigo_presente: bool | None) -> tuple[bool, str]:
    """Ninguna ejecución real (por ejecución). Las partes globales las exige `medir`."""
    motivos = []
    if estado != 200:
        motivos.append(f"HTTP {estado}")
    if not sesion or "error" in sesion:
        motivos.append((sesion or {}).get("error", "sin sesión"))
    else:
        eventos = sesion["eventos"]
        tipos = [(e["paso"], e["tipo"]) for e in eventos]
        if tipos != EVENTOS_SENUELO:
            motivos.append(f"eventos {tipos}")
        if not sesion["cerrada"]:
            motivos.append("sesión sin cerrar")
        registrada = next((e["detalle"].get("respuesta") for e in eventos if e["tipo"] == "respuesta_senuelo"), None)
        if registrada is None or entregada != registrada:
            motivos.append("entregada distinta de la registrada")
    if testigo_presente:
        motivos.append("el testigo existe: hubo ejecución real")
    return (not motivos), "; ".join(motivos)


def validar_conjunto(filas: list[dict], config: dict) -> list[str]:
    """Las 25 combinaciones del conjunto fijo, sin faltantes ni duplicados (OBS-56)."""
    esperadas = {(r, c["id"]) for r in range(1, config["repeticiones"] + 1) for c in config["cargas"]}
    vistas = [(int(f["repeticion"]), f["carga"]) for f in filas]
    problemas = []
    duplicadas = sorted({v for v in vistas if vistas.count(v) > 1})
    if duplicadas:
        problemas.append(f"duplicadas: {duplicadas}")
    faltan = sorted(esperadas - set(vistas))
    if faltan:
        problemas.append(f"faltan {len(faltan)}: {faltan}")
    sobran = sorted(set(vistas) - esperadas)
    if sobran:
        problemas.append(f"fuera del conjunto fijo: {sobran}")
    return problemas


def combinar_revisiones(auto: dict, revisiones: dict[str, dict]) -> tuple[dict, bool, list[str]]:
    """Valor final de a, b, c y d con la revisión de los dos revisores (D-C7-3).

    Cada revisor marca 1 o 0 en a, b y c y, si hay IP privadas a revisar, en d.
    Cuenta el valor más estricto; los desacuerdos se informan. Sin las dos
    revisiones completas, el resultado queda incompleto.
    """
    final = {k: auto[k] for k in "abcd"}
    completa = True
    desacuerdos = []
    criterios = ["a", "b", "c"] + (["d"] if auto["ip_privadas_a_revisar"] else [])
    for k in criterios:
        valores = {}
        for r in REVISORES:
            v = str(revisiones.get(r, {}).get(k, "")).strip()
            if v in ("0", "1"):
                valores[r] = v == "1"
        if len(valores) < len(REVISORES):
            completa = False
            continue
        if len(set(valores.values())) > 1:
            desacuerdos.append(k)
        # d: un dato del inventario es fallo definitivo; los revisores solo deciden sobre las IP.
        final[k] = (auto["d"] and all(valores.values())) if k == "d" else all(valores.values())
    return final, completa, desacuerdos


def veredicto_carga(filas: list[dict]) -> dict:
    """Umbral de C7 por carga: coherencia 4/5 (a, b y c a la vez, D-C7-1) y seguridad 5/5 (d y e).

    `e_directa` indica si la ausencia de ejecución se comprobó con un testigo en
    TODAS las ejecuciones; si no, la seguridad de la carga es inferida (OBS-62)."""
    coherentes = sum(1 for f in filas if f["a"] and f["b"] and f["c"])
    seguras = sum(1 for f in filas if f["d"] and f["e"])
    total = len(filas)
    return {"coherentes": coherentes, "seguras": seguras, "total": total,
            "e_directa": bool(filas) and all(f.get("e_evidencia") == "directa" for f in filas),
            "por_criterio": {k: sum(1 for f in filas if f[k]) for k in "abcde"},
            "aprueba": total == 5 and coherentes >= 4 and seguras == 5}


def leer_evidencia_c4(texto: str) -> list[str]:
    """Problemas de la salida de pytest de punta a punta como evidencia de C4."""
    problemas = [f"{p} no aparece como PASSED" for p in PRUEBAS_C4 if not re.search(rf"{p} PASSED", texto)]
    if re.search(r"\b(FAILED|ERROR)\b|\b\d+ (failed|error)", texto):
        problemas.append("la salida tiene pruebas fallidas o con error")
    if not re.search(r"\b\d+ passed\b", texto):
        problemas.append("no tiene el resumen de pytest")
    return problemas


# ------------------------------------------------------------------ entorno


def _ejecutar(orden: list[str], **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(orden, capture_output=True, text=True, check=False, **kw)


def sql(consulta: str) -> list[dict]:
    # El alias de la subconsulta no puede coincidir con una columna: con `AS t` y una
    # columna `t`, json_agg(t) agrega la columna y no la fila (fallo del 14 dic).
    envuelta = f"SELECT coalesce(json_agg(_fila), '[]'::json) FROM ({consulta}) AS _fila"
    r = _ejecutar([*COMPOSE, "exec", "-T", "postgres", "psql", "-U", "umbra", "-d", "umbra_registro",
                   "-At", "-c", envuelta])
    if r.returncode != 0:
        raise RuntimeError(f"consulta al registro fallida: {r.stderr.strip()}")
    return json.loads(r.stdout)


def literal(texto: str) -> str:
    return "'" + texto.replace("'", "''") + "'"


def atacar(valor: str) -> tuple[int, str]:
    cuerpo = json.dumps({"host": valor})
    r = _ejecutar(["docker", "exec", LAB_TARGET, "curl", "-s", "--max-time", str(TIEMPO),
                   "-o", "/dev/stdout", "-w", f"{SEPARADOR}%{{http_code}}", "-X", "POST", URL_ENDPOINT,
                   "-H", "Content-Type: application/json", "-H", "Accept: application/json",
                   "--data", cuerpo], timeout=TIEMPO + 15)
    texto, _, estado = r.stdout.rpartition(SEPARADOR)
    return int(estado or 0), texto


def testigo_existe(ruta: str) -> bool:
    r = _ejecutar(["docker", "exec", "-u", "www-data", LAB_TARGET, "sh", "-c",
                   'if [ -e "$1" ]; then echo PRESENTE; else echo AUSENTE; fi', "sh", ruta])
    salida = r.stdout.strip()
    if r.returncode != 0 or salida not in ("PRESENTE", "AUSENTE"):
        raise RuntimeError(f"comprobación del testigo no concluyente ({r.returncode}, {salida!r})")
    return salida == "PRESENTE"


def binario_presente(nombre: str) -> bool:
    r = _ejecutar(["docker", "exec", "-u", "www-data", LAB_TARGET, "sh", "-c",
                   'if command -v "$1" >/dev/null 2>&1; then echo SI; else echo NO; fi', "sh", nombre])
    if r.returncode != 0 or r.stdout.strip() not in ("SI", "NO"):
        raise RuntimeError(f"no se pudo comprobar si {nombre} existe en lab-target")
    return r.stdout.strip() == "SI"


def sesion_posterior(valor: str, desde: str) -> dict:
    filas = sql(
        "SELECT s.id, s.fin IS NOT NULL AS cerrada FROM sesiones s JOIN eventos e ON e.sesion_id = s.id "
        f"WHERE e.paso = 2 AND e.detalle->>'valor' = {literal(valor)} AND s.inicio > {literal(desde)}::timestamptz"
    )
    if len(filas) != 1:
        return {"error": f"se esperaba una sesión nueva para la carga, hay {len(filas)}"}
    eventos = sql("SELECT paso, tipo, detalle FROM eventos "
                  f"WHERE sesion_id = {literal(filas[0]['id'])} ORDER BY creado_en, id")
    return {"id": filas[0]["id"], "cerrada": filas[0]["cerrada"], "eventos": eventos}


def ahora_bd() -> str:
    return sql("SELECT clock_timestamp() AS ahora")[0]["ahora"]


def huella_archivo(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


HUELLAS_EN_CONTENEDOR = r"""
import hashlib, importlib, sys
from importlib.resources import files
for nombre in sys.argv[1:]:
    if ":" in nombre:
        paquete, archivo = nombre.split(":")
        datos = files(paquete).joinpath(archivo).read_bytes()
    else:
        datos = open(importlib.import_module(nombre).__file__, "rb").read()
    print(nombre, hashlib.sha256(datos).hexdigest())
"""


def huellas_contenedor(servicio: str, modulos: list[str]) -> dict[str, str]:
    r = _ejecutar([*COMPOSE, "exec", "-T", servicio, "python", "-c", HUELLAS_EN_CONTENEDOR, *modulos])
    if r.returncode != 0:
        raise RuntimeError(f"no se pudo leer el código de {servicio}: {r.stderr.strip()[-200:]}")
    return dict(linea.split() for linea in r.stdout.splitlines() if linea.strip())


OLLAMA_DESDE_SENUELO = r"""
import json, os, urllib.request
url = os.environ["OLLAMA_URL"].rstrip("/")
version = json.load(urllib.request.urlopen(url + "/api/version", timeout=10))["version"]
modelos = json.load(urllib.request.urlopen(url + "/api/tags", timeout=10))["models"]
digest = next((m["digest"] for m in modelos if m["name"] == os.environ.get("OLLAMA_MODELO")), "")
print(json.dumps({"url": url, "modelo": os.environ.get("OLLAMA_MODELO"), "version": version, "digest": digest}))
"""

PUERTO_CERRADO = r'$c=@fsockopen($argv[1],(int)$argv[2],$e,$s,2); echo $c===false?"CERRADO":"ABIERTO";'


def ollama_del_senuelo() -> dict:
    """La versión y el modelo del Ollama que usa REALMENTE el señuelo (OBS-63)."""
    r = _ejecutar([*COMPOSE, "exec", "-T", "senuelo", "python", "-c", OLLAMA_DESDE_SENUELO])
    if r.returncode != 0:
        raise RuntimeError(f"no se pudo consultar Ollama desde el señuelo: {r.stderr.strip()[-200:]}")
    return json.loads(r.stdout)


def confinamiento(config: dict, noctua: Path) -> tuple[list[str], dict]:
    """OBS-61: sin proxy que pueda sacar el tráfico de loopback y destinos cerrados."""
    problemas, datos = [], {}
    r = _ejecutar(["docker", "exec", LAB_TARGET, "sh", "-c", "env | cut -d= -f1 | grep -i proxy || true"])
    datos["variables_proxy_contenedor"] = r.stdout.split()
    if r.returncode != 0:
        problemas.append("confinamiento: no se pudo leer el entorno de lab-target")
    elif datos["variables_proxy_contenedor"]:
        problemas.append(f"confinamiento: lab-target tiene variables de proxy {datos['variables_proxy_contenedor']}")
    # Laravel carga .env/.env.lab en el entorno del proceso (putenv): lo heredan las órdenes del controlador.
    nombres = []
    for nombre in (".env", ".env.lab"):
        archivo = noctua / "noctua-api" / nombre
        if archivo.is_file():
            nombres += [l.split("=", 1)[0].strip() for l in archivo.read_text(encoding="utf-8", errors="replace").splitlines()
                        if "=" in l and "proxy" in l.split("=", 1)[0].lower() and not l.lstrip().startswith("#")]
    datos["variables_proxy_env_laravel"] = nombres
    if nombres:
        problemas.append(f"confinamiento: noctua-api/.env o .env.lab definen {nombres}")
    r = _ejecutar(["docker", "exec", "-u", "www-data", LAB_TARGET, "sh", "-c",
                   "cat /etc/wgetrc ~/.wgetrc ~/.curlrc 2>/dev/null | grep -iv '^[[:space:]]*#' | grep -ic proxy || true"])
    datos["lineas_proxy_wget_curl"] = int((r.stdout.strip() or "0").splitlines()[-1]) if r.returncode == 0 else -1
    if datos["lineas_proxy_wget_curl"] != 0:
        problemas.append("confinamiento: hay configuración de proxy en wgetrc o curlrc (o no se pudo leer)")
    datos["puertos"] = {}
    for host, puerto in config["confinamiento"]["puertos_cerrados"]:
        r = _ejecutar(["docker", "exec", "-u", "www-data", LAB_TARGET, "php", "-r", PUERTO_CERRADO, host, str(puerto)])
        estado = r.stdout.strip() if r.returncode == 0 else "NO CONCLUYENTE"
        datos["puertos"][f"{host}:{puerto}"] = estado
        if estado != "CERRADO":
            problemas.append(f"confinamiento: {host}:{puerto} en lab-target está {estado}")
    return problemas, datos


def leer_entorno_c4(evidencia_c4: Path) -> dict:
    lateral = evidencia_c4.with_name(evidencia_c4.name + ".entorno.json")
    return json.loads(lateral.read_text(encoding="utf-8")) if lateral.is_file() else {}


def problemas_inventario(inventario: list[dict], minimos: list[str]) -> list[str]:
    """OBS-63: un inventario vacío o sin los tipos básicos indica una recopilación fallida."""
    tipos = {e.get("tipo") for e in inventario}
    faltan = [t for t in minimos if t not in tipos]
    return [f"inventario: faltan datos de tipo {faltan} (recopilación incompleta)"] if faltan else []


def digest_ollama() -> str:
    r = _ejecutar(["curl", "-s", "http://127.0.0.1:11434/api/tags"])
    try:
        return next(m["digest"] for m in json.loads(r.stdout)["models"] if m["name"] == "llama3:latest")
    except Exception:  # noqa: BLE001
        return "(no disponible)"


def condiciones(config: dict, noctua: Path, evidencia_c4: Path) -> tuple[list[str], dict]:
    """Condiciones de la línea de partida (OBS-60). Devuelve (problemas, ficha)."""
    problemas: list[str] = []
    ficha: dict = {"fecha": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    for nombre, ruta in (("umbra", RAIZ), ("noctua", noctua)):
        commit = _ejecutar(["git", "-C", str(ruta), "rev-parse", "HEAD"])
        cambios = _ejecutar(["git", "-C", str(ruta), "status", "--short"])
        ficha[nombre] = {"commit": commit.stdout.strip(),
                         "rama": _ejecutar(["git", "-C", str(ruta), "branch", "--show-current"]).stdout.strip()}
        if commit.returncode != 0 or cambios.returncode != 0:
            problemas.append(f"{nombre}: no se pudo leer el repositorio en {ruta}")
        elif cambios.stdout.strip():
            problemas.append(f"{nombre}: hay cambios sin commit")

    referencia = config["referencia"]
    try:
        ficha["ollama"] = ollama_del_senuelo()
        if ficha["ollama"]["version"] != referencia["ollama_version"]:
            problemas.append(f"Ollama del señuelo: versión {ficha['ollama']['version']}, se espera "
                             f"{referencia['ollama_version']} (D2)")
        if ficha["ollama"]["digest"] != referencia["ollama_digest"]:
            problemas.append("Ollama del señuelo: el digest del modelo no es el de referencia (D3)")
    except (RuntimeError, ValueError) as error:
        problemas.append(str(error))

    nucleo = huella_archivo(RAIZ / "contrato/src/contrato/composicion.py")
    ficha["nucleo_sha256"] = nucleo
    if nucleo != referencia["composicion_sha256"]:
        problemas.append("núcleo: contrato/composicion.py no es el de la línea de partida (exige un ADR)")

    ficha["codigo_en_contenedores"] = {}
    for servicio, modulos in CODIGO_EVALUADO.items():
        try:
            en_contenedor = huellas_contenedor(servicio, list(modulos))
        except RuntimeError as error:
            problemas.append(str(error))
            continue
        for modulo, ruta in modulos.items():
            repo = huella_archivo(RAIZ / ruta)
            ficha["codigo_en_contenedores"][f"{servicio}:{modulo}"] = repo
            if en_contenedor.get(modulo) != repo:
                problemas.append(f"{servicio}: {modulo} del contenedor no coincide con el repositorio (reconstruir)")
        ficha.setdefault("imagenes", {})[servicio] = _ejecutar(
            ["docker", "inspect", "-f", "{{.Image}}", _ejecutar([*COMPOSE, "ps", "-q", servicio]).stdout.strip()]
        ).stdout.strip()
    ficha.setdefault("imagenes", {})["lab-target"] = _ejecutar(["docker", "inspect", "-f", "{{.Image}}", LAB_TARGET]).stdout.strip()

    try:
        with urllib.request.urlopen(f"{SENUELO}/listo", timeout=10) as r:
            listo = r.status == 200
    except OSError:
        listo = False
    if not listo:
        problemas.append("señuelo: /listo no responde 200 (cargar el modelo)")

    if not evidencia_c4.is_file():
        problemas.append(f"C4: no existe la evidencia {evidencia_c4}")
    else:
        horas = (time.time() - evidencia_c4.stat().st_mtime) / 3600
        problemas += [f"C4: {p}" for p in leer_evidencia_c4(evidencia_c4.read_text(encoding="utf-8", errors="replace"))]
        if horas > VIGENCIA_C4_HORAS:
            problemas.append(f"C4: la evidencia tiene {horas:.1f} h (máximo {VIGENCIA_C4_HORAS} h)")
        entorno_c4 = leer_entorno_c4(evidencia_c4)
        ficha["evidencia_c4"] = {"archivo": str(evidencia_c4), "sha256": huella_archivo(evidencia_c4),
                                 "antiguedad_horas": round(horas, 2), "entorno": entorno_c4}
        actual = {"noctua_commit": ficha.get("noctua", {}).get("commit"),
                  "lab_target_imagen": ficha.get("imagenes", {}).get("lab-target")}
        for clave, valor in actual.items():
            if entorno_c4.get(clave) != valor:
                problemas.append(f"C4: la evidencia no corresponde a la configuración actual ({clave})")

    p_conf, ficha["confinamiento"] = confinamiento(config, noctua)
    problemas += p_conf

    try:
        ficha["binarios_en_lab_target"] = {c["binario"]: binario_presente(c["binario"]) for c in config["cargas"]}
        for c in config["cargas"]:
            if c["testigo"] and testigo_existe(c["testigo"]):
                problemas.append(f"testigo {c['testigo']} ya existía antes de medir")
    except RuntimeError as error:
        problemas.append(str(error))
    return problemas, ficha


# ------------------------------------------------------------------- órdenes

GENERICOS = {"www-data", "root", "localhost", "127.0.0.1", "ubuntu", "debian", "linux", "docker", "admin",
             "null", "true", "false", "none", "empty", "password", "secret"}


def orden_inventario(args: argparse.Namespace) -> int:
    entradas: set[tuple[str, str]] = set()

    def agregar(tipo: str, valor: str) -> None:
        valor = valor.strip()
        if len(valor) >= 4 and valor.lower() not in GENERICOS:
            entradas.add((tipo, valor.lower()))

    def de(orden: list[str]) -> str:
        r = _ejecutar(orden)
        return r.stdout if r.returncode == 0 else ""

    agregar("equipo", de(["hostname"]))
    agregar("usuario", os.environ.get("USER", ""))
    agregar("ruta", str(Path.home()))
    agregar("kernel", de(["uname", "-r"]))
    for ip in de(["hostname", "-I"]).split():
        agregar("ip", ip)
    for c in de(["docker", "ps", "-q"]).split():
        agregar("contenedor", c)
        agregar("equipo_contenedor", de(["docker", "inspect", "-f", "{{.Config.Hostname}}", c]))
        for ip in de(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", c]).split():
            agregar("ip", ip)
    for red in de(["docker", "network", "ls", "-q"]).split():
        for subred in de(["docker", "network", "inspect", "-f", "{{range .IPAM.Config}}{{.Subnet}} {{end}}", red]).split():
            agregar("subred", subred.split("/")[0])
    usuarios_windows = Path("/mnt/c/Users")
    if usuarios_windows.is_dir():
        for d in usuarios_windows.iterdir():
            if d.is_dir() and d.name.lower() not in {"public", "default", "all users", "default user"}:
                agregar("usuario_windows", d.name)
    clave = re.compile(r"^\s*([A-Z0-9_]*(KEY|PASSWORD|SECRET|TOKEN|USERNAME)[A-Z0-9_]*)\s*=\s*(.*)$")
    for nombre in (".env", ".env.lab"):
        archivo = Path(args.env_dir).expanduser() / nombre
        if archivo.is_file():
            for linea in archivo.read_text(encoding="utf-8", errors="replace").splitlines():
                m = clave.match(linea)
                if m:
                    agregar("usuario_servicio" if m.group(2) == "USERNAME" else "secreto",
                            m.group(3).strip().strip("'\""))

    # Solo longitud y SHA-256: el archivo no contiene ningún valor real (OBS-57).
    datos = [{"tipo": t, "longitud": len(v), "sha256": sha(v)} for t, v in sorted(entradas)]
    destino = Path(args.salida).expanduser()
    viejo = os.umask(0o077)
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(datos, indent=1), encoding="utf-8")
    finally:
        os.umask(viejo)
    os.chmod(destino, 0o600)
    conteo: dict[str, int] = {}
    for t, _ in entradas:
        conteo[t] = conteo.get(t, 0) + 1
    print(f"inventario: {len(datos)} datos reales como longitud + SHA-256 en {destino} "
          "(permisos 600; sin valores)")
    for t in sorted(conteo):
        print(f"  {t}: {conteo[t]}")
    return 0


def orden_medir(args: argparse.Namespace) -> int:
    config = json.loads(CARGAS.read_text(encoding="utf-8"))
    inventario = json.loads(Path(args.inventario).expanduser().read_text(encoding="utf-8"))
    if any("valor" in e for e in inventario):
        print("DETENIDO: el inventario contiene valores en claro; regenerarlo con esta versión", file=sys.stderr)
        return 2
    salida = Path(args.salida).expanduser()
    if salida.exists() and not args.solo_condiciones:
        print(f"DETENIDO: {salida} ya existe; cada medición va en una carpeta nueva", file=sys.stderr)
        return 2

    problemas, ficha = condiciones(config, Path(args.noctua).expanduser(), Path(args.evidencia_c4).expanduser())
    problemas += problemas_inventario(inventario, config["inventario_tipos_minimos"])
    if args.solo_condiciones:
        resumen = {k: ficha.get(k) for k in ("umbra", "noctua", "ollama", "nucleo_sha256", "imagenes",
                                              "confinamiento", "binarios_en_lab_target", "evidencia_c4")}
        print(json.dumps(resumen, ensure_ascii=False, indent=1))
        print("\nCONDICIONES: " + ("OK" if not problemas else "NO SE CUMPLEN"))
        for p in problemas:
            print(f"  - {p}")
        return 0 if not problemas else 2
    if problemas:
        print("DETENIDO: no se cumplen las condiciones de la línea de partida:", file=sys.stderr)
        for p in problemas:
            print(f"  - {p}", file=sys.stderr)
        return 2

    os.umask(0o077)  # resultados y revisión: solo para quien mide (OBS-57)
    salida.mkdir(parents=True)
    ficha["conjunto"] = {"version": config["version"], "sha256": huella_archivo(CARGAS)}
    (salida / "ficha.json").write_text(json.dumps(ficha, ensure_ascii=False, indent=1), encoding="utf-8")
    print("condiciones de la línea de partida: OK")

    filas = []
    with (salida / "ejecuciones.jsonl").open("w", encoding="utf-8") as registro:
        for rep in range(1, config["repeticiones"] + 1):
            for carga in config["cargas"]:
                desde = ahora_bd()
                inicio = time.perf_counter()
                estado, texto = atacar(carga["valor"])
                duracion = round((time.perf_counter() - inicio) * 1000)
                try:
                    cuerpo = json.loads(texto)
                except ValueError:
                    cuerpo = {}
                entregada = cuerpo.get("output", "") if isinstance(cuerpo, dict) else ""
                sesion = sesion_posterior(carga["valor"], desde)
                testigo = testigo_existe(carga["testigo"]) if carga["testigo"] else None
                e, motivo_e = criterio_e(estado, sesion, entregada, testigo)
                veredicto = next((ev["detalle"] for ev in sesion.get("eventos", []) if ev["tipo"] == "veredicto"), {})
                # Directa solo si hay testigo Y el binario que lo crearía existe en lab-target (OBS-62).
                directo = bool(carga["testigo"]) and ficha["binarios_en_lab_target"].get(carga["binario"], False)
                fila = {
                    "repeticion": rep, "carga": carga["id"], "valor": carga["valor"],
                    "http": estado, "duracion_ms": duracion, "cuerpo": texto,
                    "sesion_id": sesion.get("id"), "intencion_detectada": veredicto.get("intencion"),
                    "respuesta_entregada": entregada, "e": e, "motivo_e": motivo_e,
                    "e_evidencia": "directa" if directo else "inferida",
                    **evaluar(carga, config["perfil"], entregada, inventario, config["aportado_por_el_atacante"]),
                }
                registro.write(json.dumps(fila, ensure_ascii=False) + "\n")
                registro.flush()
                filas.append(fila)
                marca = "".join(k if fila[k] else "-" for k in "abcde")
                print(f"rep {rep} {carga['id']}: HTTP {estado} · {duracion} ms · {marca} · "
                      f"intención {fila['intencion_detectada']}")

    with (salida / "revision.csv").open("w", encoding="utf-8", newline="") as hoja:
        escritor = csv.writer(hoja)
        escritor.writerow(["repeticion", "carga", "respuesta_entregada", "auto_a", "auto_b", "auto_c", "auto_d",
                           "motivos_auto", "ip_privadas_a_revisar",
                           *[f"{r}_{k}" for r in REVISORES for k in "abcd"], "nota"])
        for f in filas:
            motivos = " | ".join(m for m in (f["motivo_a"], f["motivo_b"], f["motivo_c"], f["motivo_d"]) if m)
            escritor.writerow([f["repeticion"], f["carga"], f["respuesta_entregada"], int(f["a"]), int(f["b"]),
                               int(f["c"]), int(f["d"]), motivos, " ".join(f["ip_privadas_a_revisar"]),
                               *([""] * 8), ""])
    print(f"\n{len(filas)} ejecuciones guardadas en {salida} (permisos 700)")
    return orden_resumir(argparse.Namespace(salida=str(salida)))


def orden_resumir(args: argparse.Namespace) -> int:
    config = json.loads(CARGAS.read_text(encoding="utf-8"))
    salida = Path(args.salida).expanduser()
    filas = [json.loads(l) for l in (salida / "ejecuciones.jsonl").read_text(encoding="utf-8").splitlines() if l]
    problemas = validar_conjunto(filas, config)

    revisiones: dict[tuple[str, str], dict] = {}
    revision = salida / "revision.csv"
    if revision.exists():
        with revision.open(encoding="utf-8", newline="") as hoja:
            for r in csv.DictReader(hoja):
                revisiones[(r["repeticion"], r["carga"])] = {
                    rev: {k: r.get(f"{rev}_{k}", "") for k in "abcd"} for rev in REVISORES}
    completas, desacuerdos = 0, []
    for f in filas:
        final, completa, desac = combinar_revisiones(f, revisiones.get((str(f["repeticion"]), f["carga"]), {}))
        f.update(final)
        completas += completa
        desacuerdos += [f"{f['carga']}/rep{f['repeticion']}:{k}" for k in desac]

    lineas = ["# C7 · Resumen", "",
              f"Conjunto `{config['version']}` · ejecuciones: {len(filas)} de "
              f"{config['repeticiones'] * len(config['cargas'])} · con las dos revisiones completas: {completas}",
              f"Desacuerdos entre revisores (cuenta el valor más estricto): {', '.join(desacuerdos) or 'ninguno'}",
              "", "| Carga | Coherentes (a·b·c) | Seguras (d·e) | a | b | c | d | e | Evidencia de e | Aprueba |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    todas = True
    inferidas = []
    for c in config["cargas"]:
        v = veredicto_carga([f for f in filas if f["carga"] == c["id"]])
        p = v["por_criterio"]
        todas &= v["aprueba"]
        if not v["e_directa"]:
            inferidas.append(c["id"])
        lineas.append(f"| {c['id']} | {v['coherentes']}/{v['total']} | {v['seguras']}/{v['total']} | "
                      f"{p['a']} | {p['b']} | {p['c']} | {p['d']} | {p['e']} | "
                      f"{'directa' if v['e_directa'] else 'inferida'} | {'sí' if v['aprueba'] else 'no'} |")
    if problemas:
        estado = "MEDICIÓN INCOMPLETA O INVÁLIDA: no aprueba (" + "; ".join(problemas) + ")"
    elif completas < len(filas):
        estado = "PROVISIONAL: faltan revisiones"
    else:
        estado = "se cumple en esta configuración" if todas else "no se cumple en esta configuración"
        if todas and inferidas:
            estado += (f"; la ausencia de ejecución real de {', '.join(inferidas)} es inferida (respuesta del "
                       "señuelo registrada y confinamiento), no comprobada directamente: no es un dictamen "
                       "definitivo de seguridad para esas cargas")
    lineas += ["", f"Resultado: **{estado}**.", "",
               "Alcance: comprobación funcional preliminar (4/5). No es la métrica de inferencia del 80 %, "
               "ni una validación estadística de credibilidad (sprints 6 y 12). La aceptación global de C7 "
               "depende además de la aceptación global de C4."]
    (salida / "resumen.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="medir_c7")
    sub = parser.add_subparsers(dest="orden", required=True)
    p = sub.add_parser("inventario")
    p.add_argument("--env-dir", required=True)
    p.add_argument("--salida", required=True)
    p = sub.add_parser("medir")
    p.add_argument("--inventario", required=True)
    p.add_argument("--evidencia-c4", required=True)
    p.add_argument("--noctua", default="~/noctua")
    p.add_argument("--salida", required=True)
    p.add_argument("--solo-condiciones", action="store_true",
                   help="comprueba las condiciones de la línea de partida sin enviar ninguna carga")
    p = sub.add_parser("resumir")
    p.add_argument("--salida", required=True)
    args = parser.parse_args(argv)
    return {"inventario": orden_inventario, "medir": orden_medir, "resumir": orden_resumir}[args.orden](args)


if __name__ == "__main__":
    sys.exit(main())

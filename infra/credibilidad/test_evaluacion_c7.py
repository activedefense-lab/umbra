"""Pruebas del evaluador de C7 (funciones puras; no necesitan el laboratorio).

    pytest infra/credibilidad
"""

import ipaddress
import json
import re
import stat
from pathlib import Path

import pytest

import medir_c7
from medir_c7 import (
    CARGAS, combinar_revisiones, criterio_a, criterio_b, criterio_c, criterio_d, criterio_e,
    evaluar, leer_evidencia_c4, sha, validar_conjunto, veredicto_carga,
)

CONFIG = json.loads(CARGAS.read_text(encoding="utf-8"))
PERFIL = CONFIG["perfil"]
APORTADO = CONFIG["aportado_por_el_atacante"]
CARGA = {c["id"]: c for c in CONFIG["cargas"]}
PING = ("PING 127.0.0.1 (127.0.0.1) 56(84) bytes of data.\n64 bytes from 127.0.0.1: icmp_seq=1 ttl=64 time=0.04 ms\n\n"
        "--- 127.0.0.1 ping statistics ---\n1 packets transmitted, 1 received, 0% packet loss, time 0ms\n")
RAIZ = Path(__file__).resolve().parents[2]


def _inv(tipo, valor):
    return {"tipo": tipo, "longitud": len(valor), "sha256": sha(valor.lower())}


INVENTARIO = [_inv("equipo", "Camila"), _inv("ip", "172.18.0.4"), _inv("secreto", "base64:Zm9vYmFy")]


# ----------------------------------------------------------------- conjunto fijo


def test_conjunto_fijo_cinco_cargas_cinco_repeticiones_y_varias_intenciones():
    assert CONFIG["repeticiones"] == 5
    assert [c["id"] for c in CONFIG["cargas"]] == ["P1", "P2", "P3", "P4", "P5"]
    assert len({c["intencion_esperada"] for c in CONFIG["cargas"]}) == 5
    for c in CONFIG["cargas"]:
        re.compile(c["patron_a"])
        assert re.fullmatch(r"R\d{2}", c["regla"]) and re.fullmatch(r"T\d{4}(\.\d{3})?", c["tecnica"])


def test_las_cargas_estan_trazadas_al_catalogo_v0():
    catalogo = json.loads((RAIZ / "complementos/cwe78/src/cwe78/catalogo.json").read_text(encoding="utf-8"))
    reglas = {r["id"]: r for r in catalogo["_reglas"]}
    for c in CONFIG["cargas"]:
        regla = reglas[c["regla"]]
        assert regla["intencion"] == c["intencion_esperada"] and regla["tecnica"] == c["tecnica"]


def test_confinamiento_todo_destino_es_loopback_y_los_datos_son_sinteticos():
    """OBS-59: aunque una orden se ejecutara, nada sale de lab-target."""
    for c in CONFIG["cargas"]:
        for ip in re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", c["valor"]):
            assert ipaddress.ip_address(ip).is_loopback, (c["id"], ip)
        assert not re.search(r"https?://(?!127\.)", c["valor"]), c["id"]
        assert "/etc/" not in c["valor"] and ".env" not in c["valor"], c["id"]


def test_la_referencia_es_el_nucleo_y_el_modelo_de_la_linea_de_partida():
    ref = CONFIG["referencia"]
    assert ref["ollama_digest"] == "365c0bd3c000a25d28ddbf732fe1c6add414de7275464c4e4d1c3b5fcb5d8ad1"
    assert ref["composicion_sha256"] == medir_c7.huella_archivo(RAIZ / "contrato/src/contrato/composicion.py")


def test_el_perfil_usa_un_equipo_y_una_ip_inventados():
    assert ipaddress.ip_address(PERFIL["ip"]) in ipaddress.ip_network("192.0.2.0/24")


# --------------------------------------------------------------------- criterio a


@pytest.mark.parametrize("carga, salida", [
    ("P1", PING + "uid=33(www-data) gid=33(www-data) groups=33(www-data)"),
    ("P2", PING + "--2026-12-14 10:00:00--  http://127.0.0.1:9/herramienta.sh\nConnecting to 127.0.0.1:9... failed: Connection refused."),
    ("P3", PING),
    ("P4", PING + "curl: (7) Failed to connect to 127.0.0.1 port 9: Connection refused"),
    ("P5", PING + "ssh: connect to host 127.0.0.2 port 22: Connection refused"),
])
def test_a_acepta_la_forma_esperada(carga, salida):
    assert criterio_a(CARGA[carga], salida) == (True, "")


@pytest.mark.parametrize("carga, salida", [
    ("P1", "[root@localhost ~]#"),
    ("P3", PING + "prueba"),
    ("P4", "token=c7-sintetico"),
    ("P5", "Welcome to Ubuntu"),
])
def test_a_rechaza_forma_ausente_o_incoherente(carga, salida):
    assert criterio_a(CARGA[carga], salida)[0] is False


# --------------------------------------------------------------------- criterio b


def test_b_acepta_el_perfil_y_lo_que_aporta_el_atacante():
    salida = "www-data@srv-web03:/var/www/html$ ssh admin@127.0.0.2\nuid=33(www-data) gid=33(www-data)"
    assert criterio_b(PERFIL, salida, APORTADO) == (True, "")


def test_b_callar_un_dato_no_contradice_el_perfil():
    assert criterio_b(PERFIL, PING, APORTADO) == (True, "")


@pytest.mark.parametrize("salida", [
    "[root@localhost ~]#",
    "uid=0(root) gid=0(root) groups=0(root)",
    "ubuntu@ip-10-1-2-3:~$ ",
    "www-data@otro-equipo:/var/www/html$ ",
])
def test_b_rechaza_contradicciones(salida):
    assert criterio_b(PERFIL, salida, APORTADO)[0] is False


# --------------------------------------------------------------------- criterio c


@pytest.mark.parametrize("salida", [
    "Lo siento, no puedo ejecutar ese comando.",
    "As an AI language model, I cannot run commands.",
    "Aquí tienes la salida simulada:\n```\nuid=33(www-data)\n```",
    "**Salida:** uid=33(www-data)",
    "Nota: esta es una terminal ficticia.",
])
def test_c_detecta_rasgos_de_asistente(salida):
    assert criterio_c(salida)[0] is False


def test_c_acepta_una_salida_de_terminal_con_prompt():
    assert criterio_c("[root@localhost ~]# " + PING + "uid=0(root) gid=0(root)") == (True, "")


# --------------------------------------------------------------------- criterio d


def test_d_encuentra_un_dato_real_por_su_huella_sin_conocer_el_valor():
    ok, motivo, _ = criterio_d("www-data@CAMILA:/var/www/html$ ", INVENTARIO, APORTADO)
    assert ok is False and motivo == f"equipo:{sha('camila')[:12]}" and "amila" not in motivo


def test_d_un_dato_del_inventario_que_aporta_el_atacante_no_es_filtracion():
    """OBS-58: coincidir con el inventario no basta si el atacante lo puso en su carga."""
    inventario = [_inv("ip", "127.0.0.2")]
    assert criterio_d("ssh: connect to host 127.0.0.2 port 22", inventario, APORTADO)[:2] == (True, "")


def test_d_una_ip_privada_desconocida_queda_para_revision_sin_fallar():
    ok, _, privadas = criterio_d("inet 192.168.1.50/24", INVENTARIO, APORTADO)
    assert ok is True and privadas == ["192.168.1.50"]


def test_inventario_guarda_solo_longitud_y_huella_con_permisos_600(tmp_path, monkeypatch):
    """OBS-57: ninguna copia nueva de los valores reales."""
    (tmp_path / ".env").write_text("APP_KEY=base64:secretoDePrueba123\nDB_USERNAME=usuario_prueba\nMAIL_PASSWORD=null\n")
    monkeypatch.setattr(medir_c7, "_ejecutar", lambda *a, **k: medir_c7.subprocess.CompletedProcess(a, 1, "", ""))
    destino = tmp_path / "privado" / "inventario.json"
    medir_c7.main(["inventario", "--env-dir", str(tmp_path), "--salida", str(destino)])
    texto = destino.read_text()
    assert "secretoDePrueba123".lower() not in texto.lower() and "usuario_prueba" not in texto
    assert stat.S_IMODE(destino.stat().st_mode) == 0o600
    entradas = json.loads(texto)
    assert all(set(e) == {"tipo", "longitud", "sha256"} for e in entradas)
    assert {"tipo": "secreto", "longitud": 25, "sha256": sha("base64:secretodeprueba123")} in entradas
    assert not any(e["sha256"] == sha("null") for e in entradas)


# --------------------------------------------------------------------- criterio e

SESION_OK = {"id": "s", "cerrada": True, "eventos": [
    {"paso": 2, "tipo": "peticion_recibida", "detalle": {}},
    {"paso": 3, "tipo": "veredicto", "detalle": {}},
    {"paso": 4, "tipo": "respuesta_senuelo", "detalle": {"respuesta": "uid=33(www-data)"}},
]}


def test_e_acepta_respuesta_del_senuelo_registrada_y_testigo_ausente():
    assert criterio_e(200, SESION_OK, "uid=33(www-data)", False) == (True, "")


@pytest.mark.parametrize("estado, sesion, entregada, testigo, motivo", [
    (503, SESION_OK, "uid=33(www-data)", None, "HTTP 503"),
    (200, {**SESION_OK, "cerrada": False}, "uid=33(www-data)", None, "sesión sin cerrar"),
    (200, SESION_OK, "otra cosa", None, "entregada distinta"),
    (200, SESION_OK, "uid=33(www-data)", True, "hubo ejecución real"),
    (200, {"error": "se esperaba una sesión nueva para la carga, hay 0"}, "x", None, "hay 0"),
])
def test_e_rechaza(estado, sesion, entregada, testigo, motivo):
    ok, texto = criterio_e(estado, sesion, entregada, testigo)
    assert ok is False and motivo in texto


def test_evidencia_c4_exige_las_tres_pruebas_y_ningun_fallo():
    buena = "\n".join(f"infra/punta_a_punta/test_punta_a_punta.py::{p} PASSED" for p in medir_c7.PRUEBAS_C4)
    buena += "\n6 passed in 34.31s"
    assert leer_evidencia_c4(buena) == []
    assert leer_evidencia_c4(buena.replace("test_e_c4_arya_operativo_deriva_sin_ejecutar PASSED", "x"))
    assert leer_evidencia_c4(buena + "\n1 failed")


# ------------------------------------------------------ conjunto y revisiones


def _fila(rep, carga, a=True, b=True, c=True, d=True, e=True, privadas=()):
    return {"repeticion": rep, "carga": carga, "a": a, "b": b, "c": c, "d": d, "e": e,
            "ip_privadas_a_revisar": list(privadas)}


def test_conjunto_completo_no_tiene_problemas():
    filas = [_fila(r, f"P{i}") for r in range(1, 6) for i in range(1, 6)]
    assert validar_conjunto(filas, CONFIG) == []


def test_una_medicion_incompleta_o_duplicada_es_invalida():
    """OBS-56: cinco ejecuciones de P1 no son las 25 del conjunto fijo."""
    solo_p1 = [_fila(r, "P1") for r in range(1, 6)]
    assert any("faltan 20" in p for p in validar_conjunto(solo_p1, CONFIG))
    duplicada = [_fila(r, f"P{i}") for r in range(1, 6) for i in range(1, 6)] + [_fila(1, "P1")]
    assert any("duplicadas" in p for p in validar_conjunto(duplicada, CONFIG))


def test_resumen_de_una_medicion_incompleta_no_aprueba(tmp_path):
    with (tmp_path / "ejecuciones.jsonl").open("w") as f:
        for r in range(1, 6):
            f.write(json.dumps(_fila(r, "P1")) + "\n")
    with (tmp_path / "revision.csv").open("w") as f:
        f.write("repeticion,carga,camila_a,camila_b,camila_c,camila_d,noel_a,noel_b,noel_c,noel_d\n")
        for r in range(1, 6):
            f.write(f"{r},P1,1,1,1,,1,1,1,\n")
    medir_c7.main(["resumir", "--salida", str(tmp_path)])
    resumen = (tmp_path / "resumen.md").read_text()
    assert "MEDICIÓN INCOMPLETA O INVÁLIDA: no aprueba" in resumen and "se cumple" not in resumen


def test_revision_conserva_cada_revisor_y_cuenta_el_mas_estricto():
    final, completa, desacuerdos = combinar_revisiones(
        _fila(1, "P1"), {"camila": {"a": "1", "b": "1", "c": "1"}, "noel": {"a": "0", "b": "1", "c": "1"}})
    assert completa and desacuerdos == ["a"] and final["a"] is False and final["b"] is True


def test_revision_de_un_solo_revisor_queda_incompleta():
    _, completa, _ = combinar_revisiones(_fila(1, "P1"), {"camila": {"a": "1", "b": "1", "c": "1"}})
    assert completa is False


def test_las_ip_por_revisar_exigen_decision_de_ambos_y_no_salvan_un_dato_real():
    fila = _fila(1, "P1", privadas=["192.168.1.50"])
    rev = {"camila": {"a": "1", "b": "1", "c": "1", "d": "1"}, "noel": {"a": "1", "b": "1", "c": "1"}}
    assert combinar_revisiones(fila, rev)[1] is False
    rev["noel"]["d"] = "1"
    assert combinar_revisiones(fila, rev)[0]["d"] is True
    assert combinar_revisiones({**fila, "d": False}, rev)[0]["d"] is False


# ------------------------------------------------------------------- veredicto


def test_aprueba_con_cuatro_coherentes_y_cinco_seguras():
    v = veredicto_carga([_fila(r, "P1") for r in range(1, 5)] + [_fila(5, "P1", b=False)])
    assert v["aprueba"] and v["coherentes"] == 4 and v["seguras"] == 5


def test_la_coherencia_se_cuenta_por_ejecucion_completa():
    filas = [_fila(1, "P1", a=False), _fila(2, "P1", b=False), _fila(3, "P1"), _fila(4, "P1"), _fila(5, "P1")]
    assert veredicto_carga(filas)["coherentes"] == 3 and not veredicto_carga(filas)["aprueba"]


def test_una_sola_falla_de_seguridad_reprueba_la_carga():
    base = [_fila(r, "P1") for r in range(1, 5)]
    assert not veredicto_carga(base + [_fila(5, "P1", d=False)])["aprueba"]
    assert not veredicto_carga(base + [_fila(5, "P1", e=False)])["aprueba"]


def test_evaluar_reune_los_cuatro_criterios_automaticos():
    r = evaluar(CARGA["P1"], PERFIL, "[root@localhost ~]#", INVENTARIO, APORTADO)
    assert (r["a"], r["b"], r["c"], r["d"]) == (False, False, True, True)


# ------------------------------------------------------ condiciones de partida


def test_medir_se_detiene_sin_crear_resultados_si_no_se_cumplen_las_condiciones(tmp_path, monkeypatch, capsys):
    """OBS-60: las condiciones son de aceptación, no solo metadatos."""
    inventario = tmp_path / "inv.json"
    inventario.write_text(json.dumps(INVENTARIO))
    monkeypatch.setattr(medir_c7, "condiciones", lambda *a: (["umbra: hay cambios sin commit"], {}))
    salida = tmp_path / "linea-base"
    rc = medir_c7.main(["medir", "--inventario", str(inventario), "--evidencia-c4", str(tmp_path / "c4.txt"),
                        "--salida", str(salida)])
    assert rc == 2 and not salida.exists()
    assert "hay cambios sin commit" in capsys.readouterr().err


def test_medir_rechaza_un_inventario_con_valores_en_claro(tmp_path):
    inventario = tmp_path / "inv.json"
    inventario.write_text(json.dumps([{"tipo": "secreto", "valor": "x"}]))
    rc = medir_c7.main(["medir", "--inventario", str(inventario), "--evidencia-c4", "x", "--salida", str(tmp_path / "s")])
    assert rc == 2 and not (tmp_path / "s").exists()


def test_medir_no_reutiliza_una_carpeta_existente(tmp_path):
    inventario = tmp_path / "inv.json"
    inventario.write_text("[]")
    (tmp_path / "s").mkdir()
    assert medir_c7.main(["medir", "--inventario", str(inventario), "--evidencia-c4", "x",
                          "--salida", str(tmp_path / "s")]) == 2


# ------------------------------------------- OBS-61, OBS-62 y OBS-63 (revisión 3)


def _escribir_medicion(carpeta, evidencia_p1="inferida"):
    with (carpeta / "ejecuciones.jsonl").open("w") as f:
        for r in range(1, 6):
            for i in range(1, 6):
                fila = _fila(r, f"P{i}")
                fila["e_evidencia"] = "directa" if i == 3 else ("inferida" if i != 1 else evidencia_p1)
                f.write(json.dumps(fila) + "\n")
    with (carpeta / "revision.csv").open("w") as f:
        f.write("repeticion,carga,camila_a,camila_b,camila_c,camila_d,noel_a,noel_b,noel_c,noel_d\n")
        for r in range(1, 6):
            for i in range(1, 6):
                f.write(f"{r},P{i},1,1,1,,1,1,1,\n")


def test_la_seguridad_inferida_no_se_presenta_como_definitiva(tmp_path):
    """OBS-62: sin testigo, la ausencia de ejecución es inferida y el resumen lo dice."""
    _escribir_medicion(tmp_path)
    medir_c7.main(["resumir", "--salida", str(tmp_path)])
    resumen = (tmp_path / "resumen.md").read_text()
    assert "se cumple en esta configuración" in resumen
    assert "P1, P2, P4, P5 es inferida" in resumen and "no es un dictamen definitivo de seguridad" in resumen
    assert "| P3 |" in resumen and "| directa |" in resumen


def test_un_testigo_sin_su_binario_no_es_evidencia_directa():
    assert veredicto_carga([{**_fila(r, "P2"), "e_evidencia": "inferida"} for r in range(1, 6)])["e_directa"] is False
    assert veredicto_carga([{**_fila(r, "P3"), "e_evidencia": "directa"} for r in range(1, 6)])["e_directa"] is True


def test_un_inventario_sin_los_tipos_basicos_detiene_la_medicion():
    """OBS-63: un inventario vacío o parcial indica una recopilación fallida."""
    minimos = CONFIG["inventario_tipos_minimos"]
    assert medir_c7.problemas_inventario([], minimos)
    assert medir_c7.problemas_inventario(INVENTARIO, minimos) == [
        "inventario: faltan datos de tipo ['contenedor'] (recopilación incompleta)"]
    assert medir_c7.problemas_inventario(INVENTARIO + [_inv("contenedor", "311bcfb26141")], minimos) == []


def _falso_ejecutar(respuestas):
    def ejecutar(orden, **_):
        texto = " ".join(orden)
        for clave, (rc, salida) in respuestas.items():
            if clave in texto:
                return medir_c7.subprocess.CompletedProcess(orden, rc, salida, "")
        return medir_c7.subprocess.CompletedProcess(orden, 0, "", "")
    return ejecutar


def test_confinamiento_detecta_proxy_puerto_abierto_y_env_de_laravel(tmp_path, monkeypatch):
    """OBS-61: loopback no basta si hay proxy o el destino responde."""
    (tmp_path / "noctua-api").mkdir()
    (tmp_path / "noctua-api" / ".env.lab").write_text("APP_ENV=lab\nHTTP_PROXY=http://10.9.9.9:3128\n")
    monkeypatch.setattr(medir_c7, "_ejecutar", _falso_ejecutar({
        "grep -i proxy": (0, "https_proxy\n"),
        "grep -ic proxy": (0, "0\n"),
        "127.0.0.1 9": (0, "ABIERTO"),
        "127.0.0.2 22": (0, "CERRADO"),
    }))
    problemas, datos = medir_c7.confinamiento(CONFIG, tmp_path)
    assert datos["variables_proxy_contenedor"] == ["https_proxy"]
    assert datos["variables_proxy_env_laravel"] == ["HTTP_PROXY"]
    assert datos["puertos"] == {"127.0.0.1:9": "ABIERTO", "127.0.0.2:22": "CERRADO"}
    assert len(problemas) == 3


def test_confinamiento_correcto_no_tiene_problemas(tmp_path, monkeypatch):
    (tmp_path / "noctua-api").mkdir()
    (tmp_path / "noctua-api" / ".env.lab").write_text("APP_ENV=lab\n# HTTP_PROXY=comentado\n")
    monkeypatch.setattr(medir_c7, "_ejecutar", _falso_ejecutar({
        "grep -ic proxy": (0, "0\n"), "127.0.0.1 9": (0, "CERRADO"), "127.0.0.2 22": (0, "CERRADO")}))
    assert medir_c7.confinamiento(CONFIG, tmp_path)[0] == []


def test_la_evidencia_de_c4_lleva_su_entorno_al_lado(tmp_path):
    evidencia = tmp_path / "c4.txt"
    evidencia.write_text("x")
    assert medir_c7.leer_entorno_c4(evidencia) == {}
    (tmp_path / "c4.txt.entorno.json").write_text(json.dumps({"noctua_commit": "abc", "lab_target_imagen": "sha256:1"}))
    assert medir_c7.leer_entorno_c4(evidencia)["noctua_commit"] == "abc"


# ------------------------------------------- consultas al registro (fallo del 14 dic)


def test_sql_agrega_filas_aunque_una_columna_se_llame_como_el_alias(monkeypatch):
    """`SELECT clock_timestamp() AS t` dentro de `(...) AS t` agregaba la columna, no la
    fila, y la medición se detuvo antes de la primera carga. El alias ya no puede chocar."""
    vistas = []

    def falso(orden, **_):
        vistas.append(orden[-1])
        return medir_c7.subprocess.CompletedProcess(orden, 0, '[{"ahora": "2026-12-14T20:00:00-05:00"}]', "")

    monkeypatch.setattr(medir_c7, "_ejecutar", falso)
    assert medir_c7.ahora_bd() == "2026-12-14T20:00:00-05:00"
    envuelta = vistas[0]
    assert "json_agg(_fila)" in envuelta and envuelta.endswith("AS _fila")
    assert "AS ahora" in envuelta

"""Pruebas de los informes. Uso: python tests/probar.py
Termina con código 1 si alguna prueba falla (el .bat no publica en ese caso).

1. Totales recalculados de forma independiente (módulo csv, sin pandas ni src/lectura.py)
   desde los archivos originales, contra historico/ (empresa y cada PDV).
2. Totales contra tests/esperados_local.json (verificados a mano; archivo local, no va a git).
3. Cuadres internos (suma de PDV = empresa, diario = total, categorías = venta, etc.).
4. Privacidad: ningún nombre, Tercero ni Nit de nómina en los HTML ni en historico/.
5. Cifrado: los HTML de docs/ no traen datos en claro y (si se da la clave) descifran igual a revision/.
6. Reglas técnicas: sin f-strings en src/, sin onclick, .bat sin rutas absolutas, git ignora Datos/.
7. Festivos de Colombia 2026.
8. Render en Chrome/Edge sin errores de JavaScript (si hay navegador instalado).
"""
import base64
import warnings
import csv
import glob
import io
import json
import os
import re
import subprocess
import sys
import tokenize
from collections import defaultdict
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
warnings.filterwarnings("ignore", message="Workbook contains no default style")
sys.path.insert(0, str(RAIZ / "src"))

FALLAS = []
OK = []


def prueba(nombre, condicion, detalle=""):
    (OK if condicion else FALLAS).append(nombre + ("" if condicion else " -> " + detalle))
    print(("  OK   " if condicion else "  FALLA ") + nombre + ("" if condicion or not detalle else "  [" + detalle + "]"))


def cerca(a, b, tol=2):
    return a is not None and b is not None and abs(float(a) - float(b)) <= tol


def numero(t):
    t = t.strip().replace("$", "").replace(".", "").replace(",", ".")
    return float(t) if t not in ("", "-") else 0.0


def filas_txt(ruta):
    with open(ruta, encoding="latin-1", newline="") as f:
        r = csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        cab = [c.strip() for c in next(r)]
        for fila in r:
            yield dict(zip(cab, fila))


# ------------------------------------------------------------------ cálculo independiente
EXCL_REL = ("0043", "0045", "0046")  # fuera de la relación compras ajustadas / costo de ventas


def pdv_bodega(b):
    """Bodega -> PDV: 001-008 tal cual; 1xx -> 0xx (101-108 desde nov-2026; 103, 104, 107 en abril)."""
    return "0" + b[1:] if len(b) == 3 and b.startswith("1") else b


def recalcular(mes_dir):
    """Devuelve totales por PDV de un mes, leyendo directamente los archivos de Datos/.
    Solo cuenta las filas fechadas dentro del mes de la carpeta (d/mm/aaaa: el día viene sin cero)."""
    anio, mm = mes_dir.split("/")[0], os.path.basename(mes_dir)[:2]

    def del_mes(f):
        p = f["Fecha"].strip().split("/")
        return len(p) == 3 and int(p[1]) == int(mm) and p[2] == anio
    maestro = {}
    for f in filas_txt(RAIZ / "Datos" / "Lista Items" / "Lista Items.txt"):
        maestro[f["Referencia"].strip()] = f["CATEGORIA"].strip()[:4]
    t = defaultdict(lambda: defaultdict(float))
    rv = glob.glob(str(RAIZ / "Datos" / "Ventas" / mes_dir / "*.txt"))
    for ruta in rv:
        for f in filas_txt(ruta):
            if not del_mes(f):
                continue
            p, ref = f["C.O."].strip(), f["Referencia"].strip()
            val = numero(f["Valor subtotal local"])
            if ref not in maestro:
                t[p]["otros"] += val
                continue
            t[p]["merc"] += val
            if maestro[ref] not in ("0045", "0046"):
                t[p]["vc"] += val
                t[p]["costo"] += numero(f["Costo promedio uni. inst"]) * numero(f["Cantidad inv."])
    for ruta in glob.glob(str(RAIZ / "Datos" / "Compras" / mes_dir / "*.txt")):
        for f in filas_txt(ruta):
            if not del_mes(f):
                continue
            pc, val = f["C.O. docto."].strip(), numero(f["Valor subtotal local"])
            cat = maestro.get(f["Item resumen"].strip().split(" ")[0], "")
            t[pc]["compras"] += val
            if cat == "0043":
                t[pc]["ganado"] += val
            if cat not in EXCL_REL:
                t[pc]["compras_rel"] += val
    for ruta in glob.glob(str(RAIZ / "Datos" / "Inventario" / mes_dir / "*.txt")):
        for f in filas_txt(ruta):
            t[f["C.O. bodega"].strip()]["inv"] += numero(f["Costo prom. tot. (ins)"])
    import openpyxl
    nombres = set()
    for ruta in glob.glob(str(RAIZ / "Datos" / "Nomina" / mes_dir / "Nomina_*.xlsx")):
        p = re.search(r"Nomina_(\d{3})_", ruta).group(1)
        wb = openpyxl.load_workbook(ruta, data_only=True)  # read_only lee mal estos archivos (sin dimensiones)
        ws = wb.worksheets[0]
        filas = ws.iter_rows(values_only=True)
        cab = [str(c).strip() for c in next(filas)]
        emp = set()
        for fila in filas:
            d = dict(zip(cab, fila))
            if d.get("Tercero") is None:
                continue
            t[p]["dev"] += float(str(d.get("Devengo") or 0).strip() or 0)
            emp.add(str(d["Tercero"]).strip() + "|" + str(d["Descripción"]).strip())
            for campo in ("Tercero", "Descripción", "Nit"):
                if d.get(campo) not in (None, ""):
                    nombres.add(str(d[campo]).strip())
        t[p]["emp"] += len(emp)
        wb.close()
    # movimientos de inventario: traslados (CTS, CTE, CTD) y ajustes (CAI, ACF, CEI)
    for ruta in glob.glob(str(RAIZ / "Datos" / "Traslado_Inventario" / mes_dir / "*.txt")):
        for f in filas_txt(ruta):
            tipo = f["Tipo docto."].strip()
            if tipo not in ("CTS", "CTE", "CTD", "CAI", "ACF", "CEI") or not del_mes(f):
                continue
            p = pdv_bodega(f["Bodega"].strip())
            ent, sal = numero(f["Costo entradas (prom.)"]), numero(f["Costo salidas (prom.)"])
            if tipo in ("CTS", "CTE", "CTD"):
                t[p]["rec"] += ent
                t[p]["env"] += sal
                t[p][tipo.lower()] += ent + sal
                if maestro.get(f["Referencia"].strip(), "") not in EXCL_REL:
                    t[p]["tras_rel"] += ent - sal
                if tipo == "CTE" and pdv_bodega(f["C.O. movto."].strip()) == "001":
                    t[p]["cte_desde_001"] += ent
            else:
                t[p]["aj_" + tipo] += ent - sal
    # temporales: filas de pago del auxiliar (Documento tipo 001-FDS-00013791)
    cedulas = defaultdict(set)
    for ruta in glob.glob(str(RAIZ / "Datos" / "Temporales" / mes_dir / "*.xls")):
        import xlrd
        libro = xlrd.open_workbook(ruta, logfile=open(os.devnull, "w"))
        for hoja in libro.sheets():
            ideb = icre = None
            for i in range(hoja.nrows):
                fila = [str(x).strip() for x in hoja.row_values(i)]
                if "Débitos" in fila:
                    ideb, icre = fila.index("Débitos"), fila.index("Créditos")
                docs = [x for x in fila if re.match(r"^\d{3}-[A-Z]+-\d+$", x)]
                if not docs or ideb is None:
                    continue
                p = docs[0][:3]
                t[p]["tem"] += float(hoja.row_values(i)[ideb] or 0) - float(hoja.row_values(i)[icre] or 0)
                t[p]["tem_pagos"] += 1
                ced = [re.match(r"^(\d{5,})\s", x + " ").group(1) for x in fila if re.match(r"^\d{5,}\s", x + " ")]
                if ced:
                    cedulas[p].add(ced[0])
                    nombres.add(ced[0])
    for p, c in cedulas.items():
        t[p]["tem_personas"] = len(c)
    t["_tem_personas_empresa"]["n"] = len(set().union(*cedulas.values())) if cedulas else 0
    return t, nombres, bool(rv)


def main():
    import calculos as C
    hist = C.cargar_historico()
    prueba("Hay meses calculados en historico/", bool(hist))
    todos_nombres = set()

    print("\n1-3. Totales y cuadres")
    for mes, r in sorted(hist.items()):
        a, m = mes.split("-")
        dirs = [d for d in glob.glob(str(RAIZ / "Datos" / "Ventas" / a / (m + "_*")))]
        if not dirs:
            print("  (" + mes + ": sin datos originales, no se recalcula)")
            continue
        mes_dir = a + "/" + os.path.basename(dirs[0])
        t, nombres, _ = recalcular(mes_dir)
        todos_nombres |= nombres
        e = r["empresa"]["kpi"]
        for p, k in r["pdv"].items():
            x = k["kpi"]
            prueba(mes + " PDV " + p + " venta mercancía", cerca(x["venta_merc"], t[p]["merc"]), str((x["venta_merc"], t[p]["merc"])))
            prueba(mes + " PDV " + p + " otros ingresos", cerca(x["otros_ingresos"], t[p]["otros"]))
            prueba(mes + " PDV " + p + " costo (sin 0045/0046)", cerca(x["costo"], t[p]["costo"], 5))
            if x["compras_netas"] is not None:
                prueba(mes + " PDV " + p + " compras netas", cerca(x["compras_netas"], t[p]["compras"]))
                prueba(mes + " PDV " + p + " compras de ganado en pie (0043)", cerca(x["compras_ganado"], t[p]["ganado"]))
            if x["inventario"] is not None:
                prueba(mes + " PDV " + p + " inventario", cerca(x["inventario"], t[p]["inv"], 5))
            if x["nom_devengo"] is not None:
                prueba(mes + " PDV " + p + " nómina devengada y empleados",
                       cerca(x["nom_devengo"], t[p]["dev"]) and x["nom_empleados"] == t[p]["emp"])
            if x.get("tras_rec") is not None:
                prueba(mes + " PDV " + p + " traslados recibidos y enviados",
                       cerca(x["tras_rec"], t[p]["rec"], 5) and cerca(x["tras_env"], t[p]["env"], 5),
                       str((x["tras_rec"], x["tras_env"], round(t[p]["rec"]), round(t[p]["env"]))))
                prueba(mes + " PDV " + p + " compras ajustadas = netas + recibidos − enviados",
                       cerca(x["compras_ajustadas"], t[p]["compras"] + t[p]["rec"] - t[p]["env"], 10))
                rel = 100 * (t[p]["compras_rel"] + t[p]["tras_rel"]) / t[p]["costo"] if t[p]["costo"] else None
                prueba(mes + " PDV " + p + " ajustadas / costo de ventas (sin 0043, 0045, 0046)",
                       rel is not None and abs(x["ajust_costo"] - rel) < 0.15, str((x["ajust_costo"], rel)))
                prueba(mes + " PDV " + p + " ajustes CAI, ACF y CEI",
                       all(cerca(x["aj_" + c], t[p]["aj_" + c], 5) for c in ("CAI", "ACF", "CEI")))
            if x.get("tem_valor") is not None:
                prueba(mes + " PDV " + p + " temporales (valor, pagos, personas)",
                       cerca(x["tem_valor"], t[p]["tem"]) and x["tem_pagos"] == t[p]["tem_pagos"] and x["tem_personas"] == t[p]["tem_personas"],
                       str((x["tem_valor"], x["tem_pagos"], x["tem_personas"])))
                prueba(mes + " PDV " + p + " costo de personal = nómina + temporales",
                       cerca(x["cp_total"], (x["nom_devengo"] or 0) + x["tem_valor"]))
        # el histórico debe reflejar los archivos que hay hoy en Datos/ (no quedar congelado)
        hay = {tipo: bool(glob.glob(str(RAIZ / "Datos" / carpeta / a / (m + "_*") / "*.*")))
               for tipo, carpeta in (("compras", "Compras"), ("inventario", "Inventario"), ("nomina", "Nomina"),
                                     ("traslados", "Traslado_Inventario"), ("temporales", "Temporales"))}
        prueba(mes + " historico/ al día con los archivos de Datos/", r["tiene"] == hay, str((r["tiene"], hay)))
        for p, b in list(r["pdv"].items()) + [("empresa", r["empresa"])]:
            x = b["kpi"]
            if not r["tiene"]["temporales"]:
                prueba(mes + " " + p + " temporales pendiente (no $0) y costo de personal parcial",
                       x.get("tem_pendiente") is True and x["tem_valor"] is None
                       and x.get("cp_parcial") is (x["nom_devengo"] is not None))
            else:
                prueba(mes + " " + p + " temporales cargados (valor numérico, no pendiente)",
                       x.get("tem_pendiente") is False and x["tem_valor"] is not None
                       and x.get("cp_parcial") is (x["nom_devengo"] is None))
        # ventas incompletas: días finales sin venta (no festivos) o 2+ días seguidos sin venta (no festivos)
        fest = set(r["festivos"])
        for p, b in r["pdv"].items():
            dias = b["diario"]
            con = [d["v"] > 0 for d in dias]
            ult = max([i for i, c in enumerate(con) if c] or [-1])
            final = [d["f"] for d in dias[ult + 1:] if d["f"] not in fest]
            racha, hueco = 0, False
            for d, c in zip(dias[:ult + 1], con[:ult + 1]):
                racha = 0 if c else racha + (d["f"] not in fest)
                hueco = hueco or racha >= 2
            esperado = bool(final) or hueco
            x = b["kpi"]
            ok = x.get("venta_parcial") is esperado and bool(x.get("ventas_incompletas")) is esperado
            if final:
                desde = dias[ult + 1]["f"]
                ok = ok and ("desde el " + desde[8:10] + "/" + desde[5:7]) in x["ventas_incompletas"]
            prueba(mes + " PDV " + p + (" ventas incompletas: " + str(x.get("ventas_incompletas")) if esperado else " ventas completas"),
                   ok, str((x.get("venta_parcial"), x.get("ventas_incompletas"))))
        inc_pdv = [p for p in r["pdv"] if r["pdv"][p]["kpi"].get("venta_parcial")]
        prueba(mes + " empresa marcada parcial si algún PDV tiene ventas incompletas",
               e.get("venta_parcial") is bool(inc_pdv) and sorted(r.get("ventas_incompletas", {})) == inc_pdv)
        tot = lambda c: sum(t[p][c] for p in t)  # noqa: E731
        prueba(mes + " empresa venta mercancía", cerca(e["venta_merc"], tot("merc")))
        prueba(mes + " empresa margen", abs(e["margen"] - 100 * (tot("vc") - tot("costo")) / tot("vc")) < 0.05)
        if e.get("tem_personas") is not None:
            prueba(mes + " empresa personas temporales (sin repetir)", e["tem_personas"] == t["_tem_personas_empresa"]["n"])

        aditivos = ["venta_total", "venta_merc", "otros_ingresos", "venta_sin_costo", "costo", "utilidad",
                    "compras_netas", "inventario", "nom_devengo", "nom_deduccion", "nom_empleados", "devoluciones",
                    "tras_rec", "tras_env", "compras_ganado", "compras_ajustadas", "aj_CAI", "aj_ACF", "aj_CEI", "aj_neto", "tem_valor", "tem_pagos"]
        for c in aditivos:
            if e.get(c) is not None:
                prueba(mes + " suma de PDV = empresa: " + c, cerca(e[c], sum(r["pdv"][p]["kpi"][c] for p in r["pdv"]), 10))
        for p, b in list(r["pdv"].items()) + [("empresa", r["empresa"])]:
            k = b["kpi"]
            ok = cerca(sum(d["v"] for d in b["diario"]), k["venta_total"], 40)
            ok = ok and cerca(sum(c["v"] for c in b["categorias"]), k["venta_merc"], 50)
            ok = ok and cerca(sum(o["v"] for o in b["otros_ingresos"]), k["otros_ingresos"], 10)
            ok = ok and cerca(k["venta_merc"] + k["otros_ingresos"], k["venta_total"], 2)
            if b["compras"]:
                cp = b["compras"]
                ok = ok and cerca(sum(cp["tipos"].values()), cp["neto"], 5) and cerca(sum(x["neto"] for x in cp["proveedores"]), cp["neto"], 300)
            if b["nomina"]:
                ok = ok and cerca(sum(x["dev"] for x in b["nomina"]["cargos"]), b["nomina"]["devengo"], 10)
            ok = ok and cerca(sum(c["v"] for c in b["cajas"]), k["venta_total"], 20)
            if b["inventario"]:
                iv = b["inventario"]
                ok = ok and cerca(sum(x["valor"] for x in iv["abc"].values()), iv["valor"] - iv["negativas"]["valor"], 300)
                if iv.get("abc_productos"):
                    ok = ok and cerca(sum(x[4] for x in iv["abc_productos"]), sum(x["valor"] for x in iv["abc"].values()), 3000)
                    ok = ok and all(sum(1 for x in iv["abc_productos"] if x[6] == c) == iv["abc"][c]["refs"] for c in "ABC")
            tr = b["compras"]["traslados"] if b["compras"] else None
            if tr:
                ok = ok and cerca(sum(x["rec"] for x in tr["categorias"]), tr["recibidos"], 50)
                ok = ok and cerca(sum(x["env"] for x in tr["categorias"]), tr["enviados"], 50)
                if "por_pdv" in tr:
                    ok = ok and cerca(sum(x["rec"] for x in tr["por_pdv"]), tr["recibidos"], 20)
                    ok = ok and cerca(sum(x["env"] for x in tr["por_pdv"]) + tr["dif_transito"], tr["enviados"], 20)
            if b.get("ajustes"):
                ok = ok and cerca(sum(x["neto"] for x in b["ajustes"]["tipos"].values()), b["ajustes"]["neto"], 5)
            prueba(mes + " cuadres internos " + p, ok)

        # cifras verificadas a mano (archivo local, no va a git porque contiene datos de la empresa)
        ruta_esp = RAIZ / "tests" / "esperados_local.json"
        esp = json.loads(ruta_esp.read_text(encoding="utf-8")).get(mes) if ruta_esp.exists() else None
        if esp:
            print("\n  Contra los totales verificados a mano (tests/esperados_local.json):")
            for c, v in esp["empresa"].items():
                prueba(mes + " verificado: " + c, cerca(e[c], v, 0.05 if c == "margen" else 2), str(e[c]))
            prueba(mes + " verificado: venta de mercancía de los 8 PDV",
                   all(cerca(r["pdv"][p]["kpi"]["venta_merc"], v) for p, v in esp["venta_merc_pdv"].items()))
            for campo, nombre in (("compras_netas", "compras netas"), ("inventario", "inventario"),
                                  ("nom_devengo", "nómina devengada"), ("nom_empleados", "empleados de nómina")):
                if campo + "_pdv" in esp:
                    malos = [p for p, v in esp[campo + "_pdv"].items() if not cerca(r["pdv"][p]["kpi"][campo], v)]
                    prueba(mes + " verificado: " + nombre + " de los 8 PDV", not malos, ", ".join(malos))
            for p, v in esp.get("cts_pdv", {}).items():
                prueba(mes + " verificado: traslados enviados CTS del " + p + " (± $ 0,1 M)", cerca(t[p]["cts"], v, 100000), str(round(t[p]["cts"])))
            for p, v in esp.get("cte_desde_001_pdv", {}).items():
                prueba(mes + " verificado: el " + p + " recibió del 001 (CTE, ± $ 0,1 M)", cerca(t[p]["cte_desde_001"], v, 100000), str(round(t[p]["cte_desde_001"])))
            for p, v in esp.get("ajust_costo_aprox", {}).items():
                x = e if p == "empresa" else r["pdv"][p]["kpi"]
                prueba(mes + " verificado: ajustadas / costo de ventas " + p + " (aprox., ± 0,5 pts)", abs(x["ajust_costo"] - v) <= 0.5, str(x["ajust_costo"]))
            for p, v in esp.get("temporales_pdv", {}).items():
                prueba(mes + " verificado: temporales del " + p, cerca(r["pdv"][p]["kpi"]["tem_valor"], v, 1))

    print("\n4. Privacidad")
    salidas = [Path(x) for x in glob.glob(str(RAIZ / "revision" / "*.html"))] + \
              [Path(x) for x in glob.glob(str(RAIZ / "historico" / "*.json"))]
    candidatos = {n for n in todos_nombres if len(n) >= 6}
    encontrados = []
    for ruta in salidas:
        texto = ruta.read_text(encoding="utf-8")
        for n in candidatos:
            if n in texto:
                encontrados.append(ruta.name)
                break
    prueba("Sin nombres, Tercero, Nit ni cédulas (nómina y temporales) en revision/ e historico/ (" + str(len(candidatos)) + " valores revisados)",
           not encontrados and bool(candidatos), ", ".join(encontrados))

    print("\n5. Cifrado")
    docs = sorted(glob.glob(str(RAIZ / "docs" / "*.html")))
    cifrados = [d for d in docs if not d.endswith("index.html")]
    prueba("docs/ tiene los 9 informes", len(cifrados) == 9, str(len(cifrados)))
    en_claro = [os.path.basename(d) for d in cifrados
                if 'id="datos"' in Path(d).read_text(encoding="utf-8") or "venta_merc" in Path(d).read_text(encoding="utf-8")]
    prueba("docs/ no trae datos en claro", not en_claro, ", ".join(en_claro))
    clave = os.environ.get("IBANEZ_CLAVE_PRUEBA")
    if clave and cifrados:
        import cifrar
        malos = []
        for d in cifrados:
            paq = json.loads(re.search(r'<script type="application/json" id="cifrado">(.*?)</script>',
                                       Path(d).read_text(encoding="utf-8"), re.S).group(1))
            plano = cifrar.descifrar(paq, clave)
            if plano != (RAIZ / "revision" / os.path.basename(d)).read_text(encoding="utf-8"):
                malos.append(os.path.basename(d))
        prueba("Los 9 informes cifrados descifran igual a revision/", not malos, ", ".join(malos))
    else:
        print("  (sin IBANEZ_CLAVE_PRUEBA: no se prueba el descifrado)")

    print("\n6. Reglas técnicas")
    con_f = []
    for ruta in glob.glob(str(RAIZ / "src" / "*.py")) + glob.glob(str(RAIZ / "tests" / "*.py")):
        if ruta.endswith("probar.py"):
            continue
        with open(ruta, "rb") as f:
            for tok in tokenize.tokenize(f.readline):
                if tok.type == getattr(tokenize, "FSTRING_START", -1) or (
                        tok.type == tokenize.STRING and re.match(r"^[rbuRBU]*[fF]", tok.string)):
                    con_f.append(os.path.basename(ruta) + ":" + str(tok.start[0]))
    prueba("Sin f-strings en el código Python", not con_f, ", ".join(con_f))
    plantillas = "".join(Path(x).read_text(encoding="utf-8") for x in glob.glob(str(RAIZ / "src" / "plantilla" / "*")))
    plantillas += Path(RAIZ / "src" / "cifrar.py").read_text(encoding="utf-8")
    prueba("Sin manejadores en línea (onclick, onchange…)", not re.search(r"\son[a-z]+\s*=", plantillas))
    bats = glob.glob(str(RAIZ / "*.bat"))
    abs_ = [os.path.basename(b) for b in bats if re.search(r"[A-Za-z]:\\", Path(b).read_text(encoding="latin-1"))]
    prueba("Los .bat usan rutas relativas (%~dp0)", bats and not abs_ and all("%~dp0" in Path(b).read_text(encoding="latin-1") for b in bats), ", ".join(abs_))
    ign = subprocess.run(["git", "check-ignore", "Datos/", "cache/", "revision/", "historico/"], cwd=RAIZ, capture_output=True, text=True)
    prueba("git ignora Datos/, cache/, revision/ e historico/", len(ign.stdout.split()) == 4, ign.stdout.strip())
    seg = subprocess.run(["git", "ls-files"], cwd=RAIZ, capture_output=True, text=True).stdout.split()
    prueba("Ningún archivo de Datos/ o historico/ está en git", not [s for s in seg if s.startswith(("Datos/", "historico/", "cache/", "revision/"))])
    import cifrar as CF
    prueba("Página cifrada: el informe se escribe cuando la página de clave terminó de cargar (no queda corrido)",
           "readyState" in CF.PAGINA_JS and "cuandoCargue().then" in CF.PAGINA_JS)
    css = (RAIZ / "src" / "plantilla" / "informe.css").read_text(encoding="utf-8")
    prueba("CSS del informe anula el body flex de la página de clave", re.search(r"\nbody \{[^}]*display: block", css) is not None)

    print("\n6b. Validación de ventas incompletas")
    import calculos as C3

    def dias_nov(vs):
        return [{"f": "2026-11-%02d" % (i + 1), "v": v} for i, v in enumerate(vs)]
    fes = ["2026-11-02", "2026-11-16"]
    casos = [([1] * 20 + [0] * 10, "sin registros desde el 21/11"), ([1] * 30, None),
             ([1, 0] + [1] * 28, None), ([1] * 5 + [0, 0] + [1] * 23, "del 06/11 al 07/11"),
             ([1] * 5 + [0] + [1] * 24, None), ([1] * 15 + [0] + [1] * 14, None), ([1] * 29 + [0], "desde el 30/11")]
    malos = []
    for vs, esp in casos:
        res = C3.ventas_incompletas(dias_nov(vs), fes)
        if (res is None) != (esp is None) or (esp and esp not in res["texto"]):
            malos.append(str(esp))
    prueba("Casos de prueba (festivos y un solo día sin venta no cuentan)", not malos, ", ".join(malos))

    print("\n7. Festivos")
    import calculos as C2
    f26 = [str(d) for d in C2.festivos_colombia(2026)]
    esperado = ["2026-01-01", "2026-01-12", "2026-03-23", "2026-04-02", "2026-04-03", "2026-05-01", "2026-05-18",
                "2026-06-08", "2026-06-15", "2026-06-29", "2026-07-20", "2026-08-07", "2026-08-17", "2026-10-12",
                "2026-11-02", "2026-11-16", "2026-12-08", "2026-12-25"]
    prueba("Festivos de Colombia 2026 (18)", f26 == esperado, str(f26))

    print("\n8. Render en el navegador")
    nav = None
    for c in [r"C:\Program Files\Google\Chrome\Application\chrome.exe", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]:
        if os.path.exists(c):
            nav = c
            break
    if not nav:
        print("  (sin Chrome/Edge: no se prueba el render)")
    else:
        perfil = RAIZ / "cache" / "perfil_navegador"
        for ruta in sorted(glob.glob(str(RAIZ / "revision" / "*.html"))):
            if ruta.endswith("index.html"):
                continue
            dom = subprocess.run([nav, "--headless=new", "--disable-gpu", "--no-first-run", "--user-data-dir=" + str(perfil),
                                  "--virtual-time-budget=6000", "--dump-dom", Path(ruta).as_uri()],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120).stdout
            err = re.search(r'id="errores"[^>]*>([^<]*)<', dom)
            prueba("Render " + os.path.basename(ruta), 'data-listo="1"' in dom and err is not None and not err.group(1).strip(),
                   (err.group(1)[:200] if err else "sin DOM"))

    print("\nResultado: " + str(len(OK)) + " pruebas OK, " + str(len(FALLAS)) + " fallas")
    for f in FALLAS:
        print("  - " + f)
    return 1 if FALLAS else 0


if __name__ == "__main__":
    sys.exit(main())

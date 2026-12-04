"""Genera los 9 informes.

Uso:
  python src/generar.py             -> calcula los meses y deja los HTML sin cifrar en revision/
  python src/generar.py --cifrar    -> además pide la clave y deja los HTML cifrados en docs/

Los HTML se arman por concatenación (sin f-strings), con los datos en
<script type="application/json"> separados del código JS.
"""
import argparse
import getpass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calculos as C  # noqa: E402
import cifrar  # noqa: E402
import lectura as L  # noqa: E402
from resumen import guardar_estado  # noqa: E402

PLANTILLA = L.RAIZ / "src" / "plantilla"
REVISION = L.RAIZ / "revision"
DOCS = L.RAIZ / "docs"
# la tabla de productos ABC es grande (miles de filas por PDV): solo va en los últimos N meses
MESES_DETALLE_ABC = 3
# etapa en curso: si algo falla, el resumen final dice dónde (src/resumen.py)
ETAPA = {"texto": ""}


# ------------------------------------------------------------- datos por informe
def datos_general(meses):
    salida = {}
    for mes, r in meses.items():
        e = r["empresa"]
        d = {"kpi": e["kpi"], "diario": e["diario"], "categorias": e["categorias"],
             "compras": None, "nomina": e["nomina"], "temporales": e.get("temporales"),
             "ajustes": {"tipos": e["ajustes"]["tipos"], "neto": e["ajustes"]["neto"]} if e.get("ajustes") else None}
        if e["compras"]:
            c = e["compras"]
            d["compras"] = {"tipos": c["tipos"], "neto": c["neto"], "n_proveedores": c["n_proveedores"],
                            "proveedores": c["proveedores"][:20], "traslados": c.get("traslados")}
        salida[mes] = {"mes": mes, "dias_mes": r["dias_mes"], "festivos": r["festivos"], "tiene": r["tiene"],
                       "generado": r["generado"], "d": d, "correcciones": r["correcciones"],
                       "pdv_kpi": {p: r["pdv"][p]["kpi"] for p in r["pdv"]},
                       "ventas_incompletas": r.get("ventas_incompletas", {})}
    return salida


def datos_pdv(meses, pdv):
    salida = {}
    recientes = sorted(meses)[-MESES_DETALLE_ABC:]
    for mes, r in meses.items():
        d = r["pdv"][pdv]
        if mes not in recientes and d.get("inventario"):
            d = dict(d, inventario=dict(d["inventario"], abc_productos=None))
        salida[mes] = {"mes": mes, "dias_mes": r["dias_mes"], "festivos": r["festivos"], "tiene": r["tiene"],
                       "generado": r["generado"], "d": d, "emp": r["empresa"]["kpi"],
                       "correcciones": [x for x in r["correcciones"] if x["pdv"] == pdv]}
    return salida


# ------------------------------------------------------------------- HTML
def json_seguro(obj):
    # evita que un texto de los datos cierre la etiqueta <script>
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def armar_html(titulo, carga):
    css = (PLANTILLA / "informe.css").read_text(encoding="utf-8")
    js = (PLANTILLA / "informe.js").read_text(encoding="utf-8")
    return ("<!doctype html>\n<html lang=\"es\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<meta name=\"robots\" content=\"noindex, nofollow\">\n"
            "<title>" + titulo + "</title>\n<style>\n" + css + "</style>\n</head>\n<body>\n"
            "<div id=\"errores\" role=\"alert\"></div>\n<div id=\"app\"></div>\n"
            "<script type=\"application/json\" id=\"datos\">" + json_seguro(carga) + "</script>\n"
            "<script>\n" + js + "</script>\n</body>\n</html>\n")


def armar_indice(meses):
    ultimo = sorted(meses)[-1] if meses else ""
    filas = ["<li><a href=\"general.html\"><b>Informe general</b> · resumen de la empresa</a></li>"]
    for p, nombre in L.PDVS.items():
        filas.append("<li><a href=\"pdv-" + p + ".html\">PDV " + p + " · " + nombre + "</a></li>")
    return ("<!doctype html>\n<html lang=\"es\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<meta name=\"robots\" content=\"noindex, nofollow\">\n<title>Informes Los Ibáñez</title>\n<style>\n"
            ":root{color-scheme:light dark;--bg:#f4f3ef;--card:#fcfcfb;--text:#0b0b0b;--muted:#52514e;--border:#dcdad3;--accent:#1c5cab}\n"
            "@media (prefers-color-scheme: dark){:root{--bg:#121211;--card:#1a1a19;--text:#f0efec;--muted:#c3c2b7;--border:#363532;--accent:#6da7ec}}\n"
            "body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 'Segoe UI',system-ui,Arial,sans-serif;padding:16px}\n"
            "main{max-width:560px;margin:40px auto}h1{font-size:22px;margin:0 0 4px}p{color:var(--muted);margin:0 0 18px}\n"
            "ul{list-style:none;padding:0;margin:0;display:grid;gap:8px}a{display:block;padding:12px 14px;background:var(--card);"
            "border:1px solid var(--border);border-radius:10px;color:var(--accent);text-decoration:none}a:hover{border-color:var(--accent)}\n"
            "</style>\n</head>\n<body>\n<main>\n<h1>Supermercados Los Ibáñez</h1>\n"
            "<p>Informes mensuales" + (" · último mes: " + ultimo if ultimo else "") + ". Los informes piden clave.</p>\n"
            "<ul>\n" + "\n".join(filas) + "\n</ul>\n</main>\n</body>\n</html>\n")


def informes(meses):
    """[(nombre_archivo, titulo, html)] de los 9 informes."""
    base = {"pdvs": L.PDVS}
    salida = [("general.html", "Informe general · Los Ibáñez",
               armar_html("Informe general · Los Ibáñez", dict(base, tipo="general", pdv=None, meses=datos_general(meses))))]
    for p, nombre in L.PDVS.items():
        t = "PDV " + p + " " + nombre + " · Los Ibáñez"
        salida.append(("pdv-" + p + ".html", t, armar_html(t, dict(base, tipo="pdv", pdv=p, meses=datos_pdv(meses, p)))))
    return salida


# ------------------------------------------------------------------- principal
def calcular_todo():
    meses_datos = sorted({a + "-" + m for a, m, _ in L.meses_disponibles("Ventas")})
    for am in meses_datos:
        a, m = am.split("-")
        print("Calculando " + am + "…")
        ETAPA["texto"] = "calculando " + am
        r = C.calcular_mes(a, m)
        C.guardar_mes(r)
        k = r["empresa"]["kpi"]
        print("  venta mercancía $ {:,.0f} | margen {} % | otros ingresos $ {:,.0f}".format(
            k["venta_merc"], k["margen"], k["otros_ingresos"]).replace(",", "."))
        faltan = [t for t, ok in r["tiene"].items() if not ok]
        if faltan:
            print("  sin datos de: " + ", ".join(faltan))
        for p, texto in r.get("ventas_incompletas", {}).items():
            print("  AVISO: PDV " + p + " " + L.PDVS[p] + ": " + texto
                  + " -> venta, días de inventario, compras ajustadas / costo de ventas y costo de personal / venta marcados como parciales")
        if not r["tiene"]["temporales"]:
            print("  AVISO: temporales pendiente -> costo de personal marcado como parcial (sin temporales)")
        for tipo, x in r.get("fuera_mes", {}).items():
            print("  AVISO: " + tipo + ": se descartaron " + str(x["filas"]) + " filas fechadas fuera del mes ("
                  + ", ".join(x["fechas"]) + ")")
    return C.cargar_historico()


def pedir_clave():
    clave = os.environ.get("IBANEZ_CLAVE")
    if clave:
        return clave
    while True:
        c1 = getpass.getpass("Clave de los informes (no se muestra al escribir): ")
        if len(c1) < 8:
            print("La clave debe tener al menos 8 caracteres.")
            continue
        c2 = getpass.getpass("Repita la clave: ")
        if c1 == c2:
            return c1
        print("Las claves no coinciden. Intente de nuevo.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cifrar", action="store_true", help="genera también docs/ cifrado (pide la clave)")
    args = ap.parse_args()

    meses = calcular_todo()
    if not meses:
        print("No hay meses con datos de ventas.")
        guardar_estado("generar", {"mensaje": "No hay ningún mes con archivo de ventas en Datos\\Ventas.",
                                   "accion": "Copie Ventas_MM.txt en Datos\\Ventas\\<AAAA>\\<MM_Mes>\\ y vuelva a correr."})
        return 1
    print("Meses en los informes: " + ", ".join(sorted(meses)))
    ETAPA["texto"] = "armando los informes"
    lista = informes(meses)

    REVISION.mkdir(exist_ok=True)
    for nombre, _, html in lista:
        (REVISION / nombre).write_text(html, encoding="utf-8")
    (REVISION / "index.html").write_text(armar_indice(meses), encoding="utf-8")
    print("HTML sin cifrar (solo para revisar en este equipo): " + str(REVISION))

    if args.cifrar:
        ETAPA["texto"] = "pidiendo la clave"
        clave = pedir_clave()
        ETAPA["texto"] = "cifrando los informes"
        sal = os.urandom(16)
        llave = cifrar.derivar_llave(clave, sal)
        DOCS.mkdir(exist_ok=True)
        for nombre, titulo, html in lista:
            (DOCS / nombre).write_text(cifrar.pagina_cifrada(titulo, cifrar.cifrar(html, llave, sal)), encoding="utf-8")
        (DOCS / "index.html").write_text(armar_indice(meses), encoding="utf-8")
        (DOCS / ".nojekyll").write_text("", encoding="utf-8")
        # autoverificación: el primer informe cifrado debe descifrar igual al original
        import re
        pagina = (DOCS / lista[0][0]).read_text(encoding="utf-8")
        paq = json.loads(re.search(r'id="cifrado">(.*?)</script>', pagina, re.S).group(1))
        if cifrar.descifrar(paq, clave) != lista[0][2]:
            print("ERROR: la verificación del cifrado falló.")
            guardar_estado("generar", {"mensaje": "El informe cifrado no se pudo descifrar igual al original.",
                                       "accion": "Vuelva a correr el .bat. Si se repite, es un problema del programa."})
            return 1
        print("HTML cifrados para publicar: " + str(DOCS))
    return 0


def principal():
    try:
        return main()
    except BaseException as e:  # noqa: BLE001 - se guarda para el resumen final y se muestra el detalle
        if isinstance(e, SystemExit):
            raise
        guardar_estado("generar", {"etapa": ETAPA["texto"], "error": [type(e).__name__, str(e)[:300]]})
        if isinstance(e, KeyboardInterrupt):
            print("")
            print("Cancelado.")
            return 1
        raise


if __name__ == "__main__":
    sys.exit(principal())

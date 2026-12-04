"""Lectura de los exports de SIESA y de la nómina, con caché en CSV.

- Los .txt de SIESA vienen separados por tabulación, en Latin-1, con números en
  formato colombiano ($5.800,00) y una columna vacía al final.
- El mes de cada archivo se toma de la carpeta Datos/<Tipo>/<AAAA>/<MM_Mes>/.
- Cada archivo se convierte una vez a cache/<tipo>/<AAAA>-<MM>.csv; se reconvierte
  solo si el original cambió (tamaño o fecha de modificación).
"""
import json
import os
import re
from pathlib import Path

import warnings

import pandas as pd

warnings.filterwarnings("ignore", message="Workbook contains no default style")

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "Datos"
CACHE = RAIZ / "cache"
VERSION_CACHE = 1  # subir si cambia la lógica de conversión

PDVS = {
    "001": "Ortiz", "002": "Carepa", "003": "Obrero", "004": "Nueva Colonia",
    "005": "Chigorodó", "006": "Terminal", "007": "López", "008": "Turbo",
}


# ---------------------------------------------------------------- utilidades
def num(serie):
    """'$5.800,00' / '-$0,02' / '1,0000' -> float."""
    s = serie.astype(str).str.strip()
    s = s.str.replace("$", "", regex=False).str.replace(".", "", regex=False)
    s = s.str.replace(",", ".", regex=False)
    return pd.to_numeric(s.replace("", "0"), errors="coerce").fillna(0.0)


def limpiar(df):
    """Quita la columna vacía final y los espacios sobrantes de todos los campos."""
    df = df.loc[:, [c for c in df.columns if c.strip() and not c.startswith("Unnamed")]]
    df.columns = [c.strip() for c in df.columns]
    for c in df.columns:
        df[c] = df[c].astype(str).str.strip()
    return df


def leer_txt(ruta):
    df = pd.read_csv(ruta, sep="\t", encoding="latin-1", dtype=str,
                     keep_default_na=False, quoting=3)
    return limpiar(df)


def solo_mes(df, anio, mes):
    """Deja solo las filas fechadas en el mes de la carpeta. Algunos exports traen días del mes
    siguiente (p. ej. ventas de noviembre con el 1 y 2 de diciembre): si se dejaran, esos días se
    contarían dos veces cuando llegue el archivo del mes siguiente.
    Devuelve (df_filtrado, {"filas", "fechas"} de lo descartado o None)."""
    if df is None:
        return None, None
    dentro = df["fecha"].str.startswith(anio + "-" + mes)
    if dentro.all():
        return df, None
    fuera = df[~dentro]
    return df[dentro].reset_index(drop=True), {"filas": int(len(fuera)),
                                                 "fechas": sorted(fuera["fecha"].unique().tolist())}


def meses_disponibles(tipo):
    """[(AAAA, MM, ruta_carpeta)] de las carpetas de mes que tienen archivos."""
    base = DATOS / tipo
    salida = []
    if not base.exists():
        return salida
    for anio in sorted(p for p in base.iterdir() if p.is_dir()):
        for mes in sorted(p for p in anio.iterdir() if p.is_dir()):
            m = re.match(r"(\d{2})_", mes.name)
            if m and any(f.is_file() for f in mes.iterdir()):
                salida.append((anio.name, m.group(1), mes))
    return salida


# --------------------------------------------------------------------- caché
NUMERICAS = {"cantidad", "precio_unit", "costo_unit", "valor", "costo", "valor_bruto",
             "existencia", "horas", "devengo", "deduccion", "q_ent", "q_sal", "costo_ent", "costo_sal",
             "debito", "credito"}

def _firma(rutas):
    return [[str(r.name), r.stat().st_size, int(r.stat().st_mtime)] for r in rutas] + [VERSION_CACHE]


def con_cache(tipo, anio, mes, rutas, convertir, columnas=None):
    """columnas: si se da, solo se leen esas columnas de la caché (la revisión de archivos solo
    necesita fechas, PDV y valores); si hay que convertir, se convierte y guarda todo igual."""
    destino = CACHE / tipo / (anio + "-" + mes + ".csv")
    meta = destino.with_suffix(".json")
    firma = _firma(rutas)
    if destino.exists() and meta.exists():
        if json.loads(meta.read_text(encoding="utf-8")) == firma:
            df = pd.read_csv(destino, dtype=str, keep_default_na=False, encoding="utf-8", usecols=columnas)
            for c in NUMERICAS:
                if c in df.columns:
                    df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
            return df
    df = convertir()
    destino.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(destino, index=False, encoding="utf-8")
    meta.write_text(json.dumps(firma), encoding="utf-8")
    return df[columnas] if columnas else df


# ------------------------------------------------------------------- maestro
def leer_maestro():
    """Maestro de ítems. El archivo está en Latin-1 (no UTF-8); en SUBCATEGORIA y
    PROVEEDOR la Ñ viene en página de códigos 850 (byte A5 -> '¥') y la Ü como 0x81."""
    df = leer_txt(DATOS / "Lista Items" / "Lista Items.txt")
    for c in df.columns:
        df[c] = df[c].str.replace("¥", "Ñ", regex=False).str.replace("\x81", "Ü", regex=False)
    df = df.rename(columns={"Referencia": "referencia", "Desc. item": "descripcion",
                            "CATEGORIA": "categoria", "SUBCATEGORIA": "subcategoria",
                            "PROVEEDOR": "proveedor", "U.M. invent.": "um"})
    cb = [c for c in df.columns if c.startswith("C") and "barra" in c][0]
    df = df.rename(columns={cb: "codigo_barras"})
    return df[["referencia", "Item", "descripcion", "categoria", "subcategoria",
               "proveedor", "um", "codigo_barras"]]


# -------------------------------------------------------------------- ventas
def _conv_ventas(ruta):
    df = leer_txt(ruta)
    cols = {c.lower(): c for c in df.columns}
    desc = [c for c in df.columns if c.startswith("Desc")][0]
    razon = [c for c in df.columns if c.startswith("Raz")][0]
    out = pd.DataFrame({
        "pdv": df["C.O."],
        "bodega": df["Bodega"],
        "fecha": pd.to_datetime(df["Fecha"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d"),
        "documento": df["Nro documento"],
        "caja": df["Nro documento"].str.split("-").str[0],
        "estado": df["Estado"],
        "cliente": df[razon],
        "referencia": df["Referencia"],
        "descripcion": df[desc],
        "um": df["U.M. inv."],
        "cantidad": num(df["Cantidad inv."]),
        "precio_unit": num(df["Precio unit."]),
        "costo_unit": num(df["Costo promedio uni. inst"]),
        "valor": num(df["Valor subtotal local"]),
        "causal_dev": df["Notas causal dev."],
    })
    out["costo"] = out["costo_unit"] * out["cantidad"]
    return out


def leer_ventas(anio, mes, carpeta, columnas=None):
    rutas = sorted(carpeta.glob("*.txt"))
    return con_cache("ventas", anio, mes, rutas,
                     lambda: pd.concat([_conv_ventas(r) for r in rutas], ignore_index=True),
                     columnas)


# ------------------------------------------------------------------- compras
def _conv_compras(ruta):
    df = leer_txt(ruta)
    razon = [c for c in df.columns if c.startswith("Raz")][0]
    out = pd.DataFrame({
        "pdv": df["C.O. docto."],
        "bodega": df["Bodega"],
        "fecha": pd.to_datetime(df["Fecha"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d"),
        "documento": df["Documento"],
        "tipo_doc": df["Documento"].str.split("-").str[0],
        "proveedor_doc": df[razon],
        "referencia": df["Item resumen"].str.split(" ").str[0],
        "item_resumen": df["Item resumen"],
        "cantidad": num(df["Cantidad"]),
        "um": df["U.M."],
        "valor_bruto": num(df["Valor bruto local"]),
        "valor": num(df["Valor subtotal local"]),
    })
    return out


def leer_compras(anio, mes, carpeta, columnas=None):
    rutas = sorted(carpeta.glob("*.txt"))
    return con_cache("compras", anio, mes, rutas,
                     lambda: pd.concat([_conv_compras(r) for r in rutas], ignore_index=True),
                     columnas)


# ---------------------------------------------------------------- inventario
def _conv_inventario(ruta):
    df = leer_txt(ruta)
    out = pd.DataFrame({
        "pdv": df["C.O. bodega"],
        "bodega": df["Bodega"],
        "referencia": df["Referencia"],
        "descripcion": df["Desc. item"],
        "um": df["U.M."],
        "existencia": num(df["Existencia"]),
        "valor": num(df["Costo prom. tot. (ins)"]),
    })
    # Ubicación y Lote se ignoran: se consolida por PDV, bodega y referencia
    return out.groupby(["pdv", "bodega", "referencia", "descripcion", "um"],
                       as_index=False)[["existencia", "valor"]].sum()


def leer_inventario(anio, mes, carpeta, columnas=None):
    rutas = sorted(carpeta.glob("*.txt"))
    return con_cache("inventario", anio, mes, rutas,
                     lambda: pd.concat([_conv_inventario(r) for r in rutas], ignore_index=True),
                     columnas)


# ------------------------------------------------------ movimientos de inventario
# Del export de movimientos solo se guardan los tipos que usa el informe:
# traslados (CTS, CTE, CTD) y ajustes (CAI, ACF, CEI). CEA/CDC/CAV ya vienen en compras;
# R11-R84 son ventas, D11-D84 devoluciones de clientes; CEN, CRN y CRM no se usan.
TIPOS_TRASLADO = ("CTS", "CTE", "CTD")
TIPOS_AJUSTE = ("CAI", "ACF", "CEI")


def pdv_de_bodega(serie):
    """Bodega -> PDV: '005' -> '005'; bodegas 1xx -> 0xx (103 -> 003). Desde noviembre 2026 todas
    las bodegas vienen como 101-108; en abril eran 001-008 más las auxiliares 103, 104 y 107."""
    b = serie.astype(str).str.strip()
    alterna = "0" + b.str[1:]
    return b.where(b.isin(list(PDVS)), alterna.where(b.str.startswith("1") & alterna.isin(list(PDVS)), b))


def _conv_movimientos(ruta):
    df = leer_txt(ruta)
    df = df[df["Tipo docto."].isin(TIPOS_TRASLADO + TIPOS_AJUSTE)]
    return pd.DataFrame({
        "tipo": df["Tipo docto."],
        "bodega": df["Bodega"],
        "pdv": pdv_de_bodega(df["Bodega"]),
        "co_movto": pdv_de_bodega(df["C.O. movto."]),
        "fecha": pd.to_datetime(df["Fecha"], format="%d/%m/%Y").dt.strftime("%Y-%m-%d"),
        "referencia": df["Referencia"],
        "descripcion": df["Desc. item"],
        "q_ent": num(df["Entradas (inv.)"]),
        "q_sal": num(df["Salidas (inv.)"]),
        "costo_ent": num(df["Costo entradas (prom.)"]),
        "costo_sal": num(df["Costo salidas (prom.)"]),
    })


def leer_movimientos(anio, mes, carpeta, columnas=None):
    rutas = sorted(carpeta.glob("*.txt"))
    return con_cache("movimientos", anio, mes, rutas,
                     lambda: pd.concat([_conv_movimientos(r) for r in rutas], ignore_index=True),
                     columnas)


# ---------------------------------------------------------------- temporales
DOC_PAGO = re.compile(r"^\d{3}-[A-Z]+-\d+$")


def _conv_temporales(rutas):
    """Auxiliar contable de la cuenta 51351001 TEMPORALES (.xls con formato de informe).
    Solo se leen las filas de pago (Documento tipo '001-FDS-00013791'); los saldos inicial
    y final son acumulados del año y no se usan."""
    import xlrd
    filas = []
    for ruta in rutas:
        libro = xlrd.open_workbook(str(ruta), logfile=open(os.devnull, "w"))
        for hoja in libro.sheets():
            col = {}
            for i in range(hoja.nrows):
                r = hoja.row_values(i)
                textos = [str(x).strip() for x in r]
                if "Documento" in textos and "Fecha" in textos:
                    col = {t: j for j, t in enumerate(textos) if t}
                    continue
                if not col:
                    continue
                doc = textos[col["Documento"]]
                if not DOC_PAGO.match(doc):
                    continue
                f = r[col["Fecha"]]
                fecha = (xlrd.xldate_as_datetime(f, libro.datemode).strftime("%Y-%m-%d")
                         if isinstance(f, float) else pd.to_datetime(str(f), dayfirst=True).strftime("%Y-%m-%d"))
                co = r[col["C.O."]]
                co = "%03d" % int(co) if isinstance(co, float) else str(co).strip()
                # tercero/detalle: primera celda de texto que empieza por un número de documento
                ter = next((t for j, t in enumerate(textos) if j > col["C.O."] and re.match(r"^\d{5,}\s", t + " ")), "")
                m = re.match(r"^(\d+)\s*(.*)$", ter)
                detalle = m.group(2) if m else ""
                if " - " in detalle:
                    detalle = detalle.split(" - ", 1)[1]
                filas.append({"pdv": co, "fecha": fecha, "documento": doc,
                              "cedula": m.group(1) if m else "", "detalle": detalle.strip(),
                              "debito": float(r[col["Débitos"]] or 0), "credito": float(r[col["Créditos"]] or 0)})
    return pd.DataFrame(filas, columns=["pdv", "fecha", "documento", "cedula", "detalle", "debito", "credito"])


def leer_temporales(anio, mes, carpeta, columnas=None):
    """Pagos a temporales (con cédulas): solo para cálculos locales, nunca se publica."""
    rutas = sorted(list(carpeta.glob("*.xls")) + list(carpeta.glob("*.xlsx")))
    return con_cache("temporales", anio, mes, rutas, lambda: _conv_temporales(rutas), columnas)


# -------------------------------------------------------------------- nómina
def _conv_nomina(rutas):
    partes = []
    for r in rutas:
        m = re.match(r"Nomina_(\d{3})_", r.name)
        if not m:
            continue
        df = pd.read_excel(r, dtype=str).fillna("")
        df.columns = [str(c).strip() for c in df.columns]
        for c in df.columns:
            df[c] = df[c].astype(str).str.strip().replace("nan", "")
        out = pd.DataFrame({
            "pdv": m.group(1),
            # empleado = Tercero + Descripción (solo para agrupar; nunca se publica)
            "empleado": df["Tercero"] + "|" + df["Descripción"],
            "concepto": df["Concepto"],
            "concepto_desc": df["Descripción Concepto"],
            "horas": pd.to_numeric(df["Horas Movto."], errors="coerce").fillna(0),
            "devengo": pd.to_numeric(df["Devengo"], errors="coerce").fillna(0),
            "deduccion": pd.to_numeric(df["Deducción"], errors="coerce").fillna(0),
            "cargo_mov": df["Cargo movimiento"],
        })
        # cada empleado toma el cargo que aparezca en sus filas (el más frecuente)
        cargos = (out[out["cargo_mov"] != ""].groupby("empleado")["cargo_mov"]
                  .agg(lambda s: s.value_counts().index[0]))
        out["cargo"] = out["empleado"].map(cargos).fillna("SIN CARGO")
        partes.append(out)
    return pd.concat(partes, ignore_index=True)


def leer_nomina(anio, mes, carpeta, columnas=None):
    """Nómina cruda (con nombres): solo para cálculos locales, nunca se publica."""
    rutas = sorted(carpeta.glob("Nomina_*.xlsx"))
    return con_cache("nomina", anio, mes, rutas, lambda: _conv_nomina(rutas), columnas)

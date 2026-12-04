"""Cálculo de indicadores de un mes -> historico/AAAA-MM.json (agregado, sin nombres).

Estructura: {"mes", "dias_mes", "festivos", "tiene", "empresa": {...}, "pdv": {"001": {...}}}
El bloque "empresa" y cada PDV se calculan con la misma función (alcance distinto).
"""
import calendar
import datetime as dt
import json
from pathlib import Path

import numpy as np
import pandas as pd

import lectura as L

HISTORICO = L.RAIZ / "historico"
SIN_COSTO = ("0045", "0046")          # carnicería y panadería: sin costo real
GANADO = "0043"                         # ganado en pie: insumo de la carnicería
# compras ajustadas / costo de ventas: fuera ganado en pie, panadería y carnicería (y sus traslados)
EXCL_RELACION = (GANADO,) + SIN_COSTO
UMBRAL_ALERTA_VENTA = 300000          # venta mínima del producto en el mes
ALERTA_MIN, ALERTA_MAX, ALERTA_SOBRE_SUB = 0.0, 40.0, 15.0
CORRECCION_VALOR = 1000000            # anulación de digitación: valor negativo >= $1 M
CORRECCION_VECES_MEDIANA = 20         # ... o cantidad >= 20 veces la mediana del ítem
SOBRESTOCK_DIAS = 90
QUIEBRE_DIAS = 5
TOP = 25


# ------------------------------------------------------------------ festivos
def _pascua(anio):
    a, b, c = anio % 19, anio // 100, anio % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    mes = (h + l_ - 7 * m + 114) // 31
    dia = ((h + l_ - 7 * m + 114) % 31) + 1
    return dt.date(anio, mes, dia)


def _lunes(fecha):
    return fecha + dt.timedelta(days=(7 - fecha.weekday()) % 7)


def festivos_colombia(anio):
    """Festivos de Colombia (Ley 51 de 1983, 'Ley Emiliani')."""
    fijos = [(1, 1), (5, 1), (7, 20), (8, 7), (12, 8), (12, 25)]
    trasladables = [(1, 6), (3, 19), (6, 29), (8, 15), (10, 12), (11, 1), (11, 11)]
    p = _pascua(anio)
    s = {dt.date(anio, m, d) for m, d in fijos}
    s |= {_lunes(dt.date(anio, m, d)) for m, d in trasladables}
    s |= {p - dt.timedelta(days=3), p - dt.timedelta(days=2)}                 # Jueves y Viernes Santo
    s |= {_lunes(p + dt.timedelta(days=n)) for n in (39, 60, 68)}             # Ascensión, Corpus, S. Corazón
    return sorted(s)


# ----------------------------------------------------------------- utilidades
def r0(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else int(round(float(x)))


def r1(x):
    return None if x is None or (isinstance(x, float) and (np.isnan(x) or np.isinf(x))) else round(float(x), 1)


def margen(v, c):
    return r1(100.0 * (v - c) / v) if v else None


def registros(df, columnas):
    """DataFrame -> lista de dicts con nombres cortos {col_df: clave_json}."""
    salida = []
    for fila in df.itertuples(index=False):
        d = {}
        for col, clave in columnas.items():
            val = getattr(fila, col)
            if isinstance(val, (float, np.floating)):
                val = None if np.isnan(val) else (round(float(val), 1) if abs(val) < 1000 else int(round(float(val))))
            elif isinstance(val, (np.integer,)):
                val = int(val)
            d[clave] = val
        salida.append(d)
    return salida


def carpeta_de(tipo, anio, mes):
    for a, m, c in L.meses_disponibles(tipo):
        if a == anio and m == mes:
            return c
    return None


def mes_anterior(anio, mes):
    a, m = int(anio), int(mes) - 1
    if m == 0:
        a, m = a - 1, 12
    return str(a), "%02d" % m


# ------------------------------------------------------------ preparar datos
def preparar_ventas(v, maestro):
    v = v.merge(maestro[["referencia", "cat", "categoria", "subcategoria"]], on="referencia", how="left")
    v["otros"] = v["cat"].isna()                    # no está en el maestro -> Otros ingresos
    v["sin_costo"] = v["cat"].isin(SIN_COSTO)
    v["correccion"] = False
    v["anul_caja"] = False
    neg = v.index[v["valor"] < 0]
    if len(neg):
        pos = v[v["valor"] > 0]
        clave = ["pdv", "fecha", "caja", "referencia"]
        qmax = pos.groupby(clave)["cantidad"].max().rename("qmax")
        mediana = pos.groupby(["pdv", "referencia"])["cantidad"].median().rename("qmed")
        n = v.loc[neg, clave].join(qmax, on=clave).join(mediana, on=["pdv", "referencia"])
        q = v.loc[neg, "cantidad"].abs()
        emparejada = n["qmax"].fillna(0) >= 0.9 * q
        anomala = ((-v.loc[neg, "valor"]) >= CORRECCION_VALOR) | (
            (q >= CORRECCION_VECES_MEDIANA * n["qmed"].fillna(np.inf)) & (q >= 10))
        v.loc[neg, "correccion"] = (emparejada & anomala).values
        v.loc[neg, "anul_caja"] = (emparejada & ~anomala).values
    return v


def detalle_correcciones(v):
    c = v[v["correccion"]]
    salida = []
    for fila in c.itertuples(index=False):
        par = v[(v.pdv == fila.pdv) & (v.fecha == fila.fecha) & (v.caja == fila.caja)
                & (v.referencia == fila.referencia) & (v.valor > 0)].sort_values("cantidad").iloc[-1]
        salida.append({"pdv": fila.pdv, "f": fila.fecha, "ref": fila.referencia, "d": fila.descripcion,
                       "doc_v": par["documento"], "q_v": r1(par["cantidad"]), "v_v": r0(par["valor"]),
                       "doc_a": fila.documento, "q_a": r1(fila.cantidad), "v_a": r0(fila.valor),
                       "neto_q": r1(par["cantidad"] + fila.cantidad)})
    return salida


def venta_por_terminal(v):
    """Prefijo del documento = letra + PDV + terminal (M13, F13 y N13 = PDV 1, terminal 3).
    M = tiquetes POS, F = facturas, N = notas crédito. CFE = facturación electrónica (oficina)."""
    caja = v.caja.astype(str)
    patron = caja.str.match(r"^[A-Z]\d\d+$")
    x = pd.DataFrame({
        "pdv": v.pdv.values, "valor": v.valor.values, "fecha": v.fecha.values,
        "tpv": np.where(caja == "CFE", "CFE", np.where(patron, "TPV " + caja.str[2:].str.zfill(2), caja)),
        "letra": np.where(patron & caja.str[0].isin(["M", "F", "N"]), caja.str[0], "O"),
    })
    pv = x.pivot_table(index=["pdv", "tpv"], columns="letra", values="valor", aggfunc="sum", fill_value=0)
    for c in ("M", "F", "N", "O"):
        if c not in pv:
            pv[c] = 0.0
    pv["total"] = pv[["M", "F", "N", "O"]].sum(axis=1)
    pv["dias"] = x.groupby(["pdv", "tpv"]).fecha.nunique()
    pv = pv.reset_index()
    pv["orden"] = np.where(pv.tpv == "CFE", "~", pv.tpv)
    pv["nombre"] = np.where(pv.tpv == "CFE", "Facturación electrónica (oficina)", pv.tpv)
    return registros(pv.sort_values(["pdv", "orden"]), {"pdv": "pdv", "nombre": "tpv", "M": "m", "F": "f", "N": "n",
                                                        "O": "o", "total": "v", "dias": "dias"})


# ------------------------------------------------- validación: ventas incompletas
def _ddmm(f):
    return f[8:10] + "/" + f[5:7]


def ventas_incompletas(diario, festivos):
    """Revisa la venta diaria de un PDV: días finales sin venta (que no sean festivos) o 2+ días
    seguidos sin venta que no sean festivos. Devuelve None si está completa o
    {"texto", "desde" (primer día sin registros al final del mes, o None), "huecos": [[desde, hasta], ...]}."""
    fest = set(festivos)
    con = [d["v"] > 0 for d in diario]
    if not any(con):
        return {"texto": "Ventas incompletas: sin registros de venta en el mes", "desde": diario[0]["f"] if diario else None, "huecos": []}
    ultimo = max(i for i, c in enumerate(con) if c)
    desde = None
    if any(diario[i]["f"] not in fest for i in range(ultimo + 1, len(diario))):
        desde = diario[ultimo + 1]["f"]
    huecos, i = [], 0
    while i <= ultimo:
        if con[i]:
            i += 1
            continue
        j = i
        while not con[j + 1]:
            j += 1
        if sum(1 for x in range(i, j + 1) if diario[x]["f"] not in fest) >= 2:
            huecos.append([diario[i]["f"], diario[j]["f"]])
        i = j + 1
    if desde is None and not huecos:
        return None
    partes = (["sin registros desde el " + _ddmm(desde)] if desde else []) +              ["sin registros del " + _ddmm(a) + " al " + _ddmm(b) for a, b in huecos]
    return {"texto": "Ventas incompletas: " + "; ".join(partes), "desde": desde, "huecos": huecos}



# ---------------------------------------------------------- bloque de ventas
def bloque_ventas(v, v_ant, dias_mes, festivos):
    merc = v[~v.otros]
    conc = merc[~merc.sin_costo]
    venta_merc, venta_cc, costo = merc.valor.sum(), conc.valor.sum(), conc.costo.sum()
    out = {"kpi": {
        "venta_total": r0(v.valor.sum()), "venta_merc": r0(venta_merc), "otros_ingresos": r0(v[v.otros].valor.sum()),
        "venta_sin_costo": r0(merc[merc.sin_costo].valor.sum()), "venta_con_costo": r0(venta_cc),
        "costo": r0(costo), "utilidad": r0(venta_cc - costo), "margen": margen(venta_cc, costo),
        "refs_vendidas": int(merc[merc.valor > 0].referencia.nunique()),
        "devoluciones": r0(v[(v.valor < 0) & ~v.correccion].valor.sum()),
        "correcciones": int(v.correccion.sum()),
        "dias_venta": int(v[v.valor > 0].fecha.nunique()),
    }}

    # diario (venta total de mercancía + otros) con marcas de fin de semana y festivos
    d = v.groupby("fecha").agg(v=("valor", "sum")).reindex(
        [str(x) for x in pd.date_range(festivos["inicio"], periods=dias_mes).date], fill_value=0)
    dc = conc.groupby("fecha").agg(vc=("valor", "sum"), c=("costo", "sum"))
    d = d.join(dc).fillna(0)
    fest = set(festivos["lista"])
    out["diario"] = [{"f": f, "v": r0(r.v), "u": r0(r.vc - r.c), "m": margen(r.vc, r.c),
                      "dow": dt.date.fromisoformat(f).weekday(), "fest": f in fest}
                     for f, r in d.iterrows()]

    inc = ventas_incompletas(out["diario"], festivos["lista"])
    out["kpi"]["ventas_incompletas"] = inc["texto"] if inc else None
    # con ventas incompletas, los indicadores que dependen de la venta son parciales (no se comparan)
    out["kpi"]["venta_parcial"] = inc is not None
    out["ventas_incompletas"] = inc
    out["cajas"] = venta_por_terminal(v)

    # categorías y subcategorías
    def por(grupo):
        g = merc.groupby(grupo).agg(v=("valor", "sum"), q=("cantidad", "sum"))
        gc = conc.groupby(grupo).agg(vc=("valor", "sum"), c=("costo", "sum"))
        g = g.join(gc).reset_index()
        g["m"] = np.where(g.vc.fillna(0) != 0, 100 * (g.vc - g.c) / g.vc, np.nan)
        g["u"] = g.vc - g.c
        g["part"] = 100 * g.v / venta_merc if venta_merc else np.nan
        return g.sort_values("v", ascending=False)

    cats = por(["cat", "categoria"])
    if v_ant is not None:
        ant = v_ant[~v_ant.otros].groupby("cat").valor.sum()
        cats["v_ant"] = cats.cat.map(ant)
    else:
        cats["v_ant"] = np.nan
    out["categorias"] = registros(cats, {"cat": "cod", "categoria": "nom", "v": "v", "u": "u", "m": "m",
                                         "part": "part", "v_ant": "v_ant"})
    subs = por(["cat", "subcategoria"])
    out["subcategorias"] = registros(subs, {"cat": "cat", "subcategoria": "nom", "v": "v", "u": "u",
                                            "m": "m", "part": "part"})

    # productos
    prod = merc.groupby(["referencia", "descripcion", "cat", "subcategoria"]).agg(
        v=("valor", "sum"), q=("cantidad", "sum"), c=("costo", "sum")).reset_index()
    prod["sin_costo"] = prod.cat.isin(SIN_COSTO)
    prod["m"] = np.where(prod.sin_costo | (prod.v == 0), np.nan, 100 * (prod.v - prod.c) / prod.v.replace(0, np.nan))
    prod["u"] = np.where(prod.sin_costo, np.nan, prod.v - prod.c)
    cols = {"referencia": "ref", "descripcion": "d", "cat": "cat", "v": "v", "q": "q", "m": "m", "u": "u"}
    out["top_venta"] = registros(prod.nlargest(TOP, "v"), cols)
    out["top_utilidad"] = registros(prod[~prod.sin_costo].nlargest(TOP, "u"), cols)
    out["menor_utilidad"] = registros(prod[~prod.sin_costo].nsmallest(15, "u"), cols)
    out["carn_pan"] = registros(prod[prod.sin_costo].nlargest(TOP, "v"), cols)

    if v_ant is not None:
        pa = v_ant[~v_ant.otros].groupby(["referencia"]).valor.sum().rename("v_ant")
        pv = prod.set_index("referencia").join(pa, how="outer").reset_index()
        pv["v"] = pv["v"].fillna(0)
        pv["v_ant"] = pv["v_ant"].fillna(0)
        desc = pd.concat([prod.set_index("referencia").descripcion,
                          v_ant.drop_duplicates("referencia").set_index("referencia").descripcion])
        pv["descripcion"] = pv.referencia.map(desc[~desc.index.duplicated()])
        pv["dif"] = pv.v - pv.v_ant
        c2 = {"referencia": "ref", "descripcion": "d", "v": "v", "v_ant": "v_ant", "dif": "dif"}
        out["variaciones"] = {"suben": registros(pv.nlargest(15, "dif"), c2),
                              "bajan": registros(pv.nsmallest(15, "dif"), c2)}
    else:
        out["variaciones"] = None

    # alertas de posible costo mal cargado
    sub_m = conc.groupby("subcategoria").agg(vc=("valor", "sum"), c=("costo", "sum"))
    sub_m = 100 * (sub_m.vc - sub_m.c) / sub_m.vc.replace(0, np.nan)
    a = prod[~prod.sin_costo & (prod.v > UMBRAL_ALERTA_VENTA)].copy()
    a["m_sub"] = a.subcategoria.map(sub_m)
    motivos = []
    for r in a.itertuples():
        if r.m < ALERTA_MIN:
            motivos.append("Margen negativo")
        elif r.m > ALERTA_MAX:
            motivos.append("Margen mayor a 40 %")
        elif r.m > r.m_sub + ALERTA_SOBRE_SUB:
            motivos.append("15+ puntos sobre su subcategoría")
        else:
            motivos.append("")
    a["motivo"] = motivos
    a = a[a.motivo != ""].sort_values("v", ascending=False)
    out["alertas_costo"] = registros(a, {"referencia": "ref", "descripcion": "d", "subcategoria": "sub",
                                         "v": "v", "m": "m", "m_sub": "m_sub", "motivo": "motivo"})
    out["kpi"]["alertas_costo"] = len(a)

    # otros ingresos y devoluciones
    oi = v[v.otros].groupby(["referencia", "descripcion"]).agg(v=("valor", "sum"), n=("valor", "size")).reset_index()
    out["otros_ingresos"] = registros(oi.sort_values("v", ascending=False),
                                      {"referencia": "ref", "descripcion": "d", "v": "v", "n": "n"})
    dv = v[(v.valor < 0) & ~v.correccion]
    out["devoluciones"] = {
        "total": r0(dv.valor.sum()), "lineas": int(len(dv)),
        "anul_caja": r0(dv[dv.anul_caja].valor.sum()), "anul_caja_lineas": int(dv.anul_caja.sum()),
        "otras": r0(dv[~dv.anul_caja].valor.sum()), "otras_lineas": int((~dv.anul_caja).sum()),
        "top": registros(dv.groupby(["referencia", "descripcion"]).agg(v=("valor", "sum"), q=("cantidad", "sum"))
                         .reset_index().nsmallest(15, "v"),
                         {"referencia": "ref", "descripcion": "d", "v": "v", "q": "q"}),
    }
    out["_prod"] = prod   # uso interno (inventario); se elimina antes de guardar
    return out


# --------------------------------------------------------- bloque de compras
def bloque_compras(c, maestro, traslados):
    if c is None:
        return None
    tipos = {t: r0(c[c.tipo_doc == t].valor.sum()) for t in ("CEA", "CDC", "CAV")}
    otros_tipos = sorted(set(c.tipo_doc) - {"CEA", "CDC", "CAV"})
    tipos["OTROS"] = r0(c[c.tipo_doc.isin(otros_tipos)].valor.sum())
    neto = r0(c.valor.sum())
    pv = c.pivot_table(index="proveedor_doc", columns="tipo_doc", values="valor", aggfunc="sum", fill_value=0)
    for t in ("CEA", "CDC", "CAV"):
        if t not in pv:
            pv[t] = 0.0
    pv["neto"] = c.groupby("proveedor_doc").valor.sum()
    pv["docs"] = c.groupby("proveedor_doc").documento.nunique()
    pv = pv.reset_index().sort_values("neto", ascending=False)
    cat = c.groupby(["cat", "categoria"], dropna=False).agg(neto=("valor", "sum")).reset_index().sort_values("neto", ascending=False)
    cat["categoria"] = cat.categoria.fillna("SIN CATEGORÍA (no está en el maestro)")
    out = {"tipos": tipos, "otros_tipos": otros_tipos, "neto": neto,
           "proveedores": registros(pv, {"proveedor_doc": "p", "CEA": "cea", "CDC": "cdc", "CAV": "cav",
                                         "neto": "neto", "docs": "docs"}),
           "categorias": registros(cat, {"cat": "cod", "categoria": "nom", "neto": "neto"}),
           "n_proveedores": int(c.proveedor_doc.nunique()), "documentos": int(c.documento.nunique()),
           "traslados": traslados}
    return out


# ------------------------------------------------------ bloque de inventario
def bloque_inventario(i, prod, maestro, dias_mes, costo_mes_cc, cats_costo, detalle=True):
    if i is None:
        return None
    i = i.merge(maestro[["referencia", "cat", "categoria"]], on="referencia", how="left")
    g = i.groupby(["referencia", "cat", "categoria"], dropna=False).agg(
        d=("descripcion", "first"), e=("existencia", "sum"), val=("valor", "sum")).reset_index()
    p = prod.set_index("referencia")[["q", "c", "v"]]
    g = g.join(p, on="referencia")
    g[["q", "c", "v"]] = g[["q", "c", "v"]].fillna(0)
    g["sin_costo"] = g.cat.isin(SIN_COSTO)
    g["cob"] = np.where(g.q > 0, g.e / (g.q / dias_mes), np.nan)   # días de cobertura por unidades

    # ABC por valor de inventario (Pareto). Los productos con existencia negativa van en "negativas" aunque
    # SIESA les dé valor positivo (dato inconsistente que avisa la revisión de archivos): no van también en el ABC.
    pos = g[(g.val > 0) & (g.e >= 0)].sort_values("val", ascending=False).copy()
    tot = pos.val.sum()
    pos["acum"] = 100 * pos.val.cumsum() / tot if tot else 0
    pos["abc"] = np.where(pos.acum <= 80, "A", np.where(pos.acum <= 95, "B", "C"))
    abc = {k: {"refs": int((pos.abc == k).sum()), "valor": r0(pos[pos.abc == k].val.sum())} for k in "ABC"}

    valor_total = g.val.sum()
    valor_cc = g[~g.sin_costo].val.sum()
    dias_inv = r1(valor_cc / costo_mes_cc * dias_mes) if costo_mes_cc else None
    cat = g.groupby(["cat", "categoria"]).val.sum().rename("inv").reset_index()
    cat["costo_mes"] = cat.cat.map(cats_costo)
    cat["dias"] = np.where(cat.cat.isin(SIN_COSTO) | (cat.costo_mes.fillna(0) <= 0), np.nan,
                           cat.inv / cat.costo_mes * dias_mes)

    # tabla de productos con su clase (formato compacto: listas en vez de objetos)
    abc_filas = []
    if detalle:
        for r in pos.itertuples(index=False):
            abc_filas.append([r.referencia, r.d, r.cat if isinstance(r.cat, str) else "", round(float(r.e), 1),
                              int(round(float(r.val))), round(float(r.acum), 1), r.abc])

    cols = {"referencia": "ref", "d": "d", "e": "e", "val": "val", "q": "q", "cob": "cob"}
    con = g[~g.sin_costo]
    sobre = con[(con.cob > SOBRESTOCK_DIAS) & (con.val > 0)].sort_values("val", ascending=False)
    # riesgo de quiebre: productos que hacen el 80 % de la venta con cobertura < 5 días
    vend = con[con.v > 0].sort_values("v", ascending=False)
    vend = vend[(100 * vend.v.cumsum() / vend.v.sum()) <= 80] if len(vend) else vend
    quiebre = vend[vend.cob < QUIEBRE_DIAS].sort_values("v", ascending=False)
    sin_venta = g[(g.e > 0) & (g.q <= 0)].sort_values("val", ascending=False)
    neg = g[g.e < 0].sort_values("val")

    return {
        "valor": r0(valor_total), "valor_con_costo": r0(valor_cc), "dias_inv": dias_inv,
        "refs": int((g.e > 0).sum()), "abc": abc,
        "abc_productos": abc_filas,  # [ref, producto, cat, existencia, valor, % acumulado, clase]
        "categorias": registros(cat.sort_values("inv", ascending=False),
                                {"cat": "cod", "categoria": "nom", "inv": "inv", "dias": "dias"}),
        "sobrestock": {"refs": int(len(sobre)), "valor": r0(sobre.val.sum()),
                       "top": registros(sobre.head(TOP), cols)},
        "quiebre": {"refs": int(len(quiebre)), "top": registros(quiebre.head(TOP), cols | {"v": "v"})},
        "sin_venta": {"refs": int(len(sin_venta)), "valor": r0(sin_venta.val.sum()),
                      "top": registros(sin_venta.head(TOP), cols)},
        "negativas": {"refs": int(len(neg)), "valor": r0(neg.val.sum()), "top": registros(neg.head(TOP), cols)},
    }


# ------------------------------------------------ traslados entre PDV y ajustes
def preparar_movimientos(mov, maestro):
    """Agrega categoría y la contraparte de cada traslado:
    CTE -> PDV que envió (C.O. movto.); CTD -> PDV del otro lado (misma fecha, referencia y cantidad).
    Si con la misma llave hay varios PDV del otro lado (p. ej. 001 envía dos veces 20 unidades al 007 y el 007
    devuelve 20 el mismo día), se prefiere un PDV distinto al propio: el mismo PDV solo cuando no hay otro.
    "interno" = traslado entre bodegas del mismo PDV (p. ej. 006 -> 106): no es un traslado entre PDV."""
    mov = mov.merge(maestro[["referencia", "cat", "categoria"]], on="referencia", how="left")
    mov["contra"] = np.where(mov.tipo == "CTE", mov.co_movto, "")
    ctd = mov[mov.tipo == "CTD"]
    if len(ctd):
        sal = ctd[ctd.q_sal > 0]
        ent = ctd[ctd.q_ent > 0]
        de_sal, de_ent = {}, {}
        for f, r, q, p in zip(sal.fecha, sal.referencia, sal.q_sal, sal.pdv):
            de_sal.setdefault((f, r, q), set()).add(p)
        for f, r, q, p in zip(ent.fecha, ent.referencia, ent.q_ent, ent.pdv):
            de_ent.setdefault((f, r, q), set()).add(p)

        def otro_lado(lados, k, propio):
            pdvs = lados.get(k, set())
            otros = sorted(x for x in pdvs if x != propio)
            return otros[0] if otros else (propio if propio in pdvs else "")
        mov.loc[ent.index, "contra"] = [otro_lado(de_sal, k, p) for k, p in
                                        zip(zip(ent.fecha, ent.referencia, ent.q_ent), ent.pdv)]
        mov.loc[sal.index, "contra"] = [otro_lado(de_ent, k, p) for k, p in
                                        zip(zip(sal.fecha, sal.referencia, sal.q_sal), sal.pdv)]
    mov["interno"] = mov.tipo.isin(("CTE", "CTD")) & (mov.contra == mov.pdv)
    return mov


def bloque_traslados(mov, p, c, costo_cc):
    """Traslados de un PDV (p) o de la empresa (p=None) y compras ajustadas.
    Compras ajustadas = compras netas + traslados recibidos - traslados enviados."""
    if mov is None:
        return None
    # los traslados entre bodegas del mismo PDV no son traslados entre PDV: se excluyen de recibidos y enviados
    tr = mov[mov.tipo.isin(L.TIPOS_TRASLADO) & ~mov.interno]
    propio = tr if p is None else tr[tr.pdv == p]
    rec, env = propio.costo_ent.sum(), propio.costo_sal.sum()
    neto = c.valor.sum() if c is not None else 0.0
    # relación con el costo de ventas: sin ganado en pie, panadería ni carnicería (el costo de
    # ventas no las incluye)
    sc = propio.cat.isin(EXCL_RELACION)
    comp_cc = c[~c.cat.isin(EXCL_RELACION)].valor.sum() if c is not None else 0.0
    ajust_cc = comp_cc + propio[~sc].costo_ent.sum() - propio[~sc].costo_sal.sum()
    out = {"recibidos": r0(rec), "enviados": r0(env), "neto": r0(rec - env), "ajustadas": r0(neto + rec - env),
           "ajustadas_cc": r0(ajust_cc), "costo_ventas": r0(costo_cc),
           "ajust_costo": r1(100 * ajust_cc / costo_cc) if costo_cc else None,
           "lineas": int(len(propio))}
    cat = propio.groupby(["cat", "categoria"], dropna=False).agg(rec=("costo_ent", "sum"), env=("costo_sal", "sum")).reset_index()
    cat["categoria"] = cat.categoria.fillna("SIN CATEGORÍA (no está en el maestro)")
    cat["neto"] = cat.rec - cat.env
    cat["mov"] = cat.rec + cat.env
    out["categorias"] = registros(cat.sort_values("mov", ascending=False),
                                  {"categoria": "nom", "rec": "rec", "env": "env", "neto": "neto"})
    if p is not None:
        # recibidos: según el propio registro de entrada (CTE/CTD), por PDV de origen
        rec_por = propio[propio.costo_ent > 0].groupby("contra").costo_ent.sum()
        # enviados: el CTS no dice el destino; se toma de los registros de entrada de los demás PDV
        env_por = tr[(tr.contra == p) & (tr.pdv != p)].groupby("pdv").costo_ent.sum()
        filas = []
        for q in L.PDVS:
            if q != p and (q in rec_por.index or q in env_por.index):
                filas.append({"pdv": q + " " + L.PDVS[q], "rec": r0(rec_por.get(q, 0.0)), "env": r0(env_por.get(q, 0.0))})
        if "" in rec_por.index:
            filas.append({"pdv": "Origen sin identificar", "rec": r0(rec_por[""]), "env": 0})
        out["por_pdv"] = filas
        out["env_identificado"] = r0(env_por.sum())
        out["dif_transito"] = r0(env - env_por.sum())
    return out


def bloque_ajustes(mov):
    """Ajustes de inventario: CAI (por costo), ACF (físico) y CEI (entradas directas)."""
    if mov is None:
        return None
    a = mov[mov.tipo.isin(L.TIPOS_AJUSTE)]
    tipos = {}
    for t in L.TIPOS_AJUSTE:
        x = a[a.tipo == t]
        tipos[t] = {"ent": r0(x.costo_ent.sum()), "sal": r0(x.costo_sal.sum()),
                    "neto": r0(x.costo_ent.sum() - x.costo_sal.sum()), "lineas": int(len(x))}
    prod = a.groupby(["pdv", "tipo", "referencia", "descripcion"]).agg(
        ent=("costo_ent", "sum"), sal=("costo_sal", "sum"), qe=("q_ent", "sum"), qs=("q_sal", "sum")).reset_index()
    prod["neto"] = prod.ent - prod.sal
    prod["q"] = prod.qe - prod.qs
    prod["mov"] = prod.ent + prod.sal
    return {"tipos": tipos, "neto": r0(a.costo_ent.sum() - a.costo_sal.sum()),
            "top": registros(prod.nlargest(40, "mov"), {"pdv": "pdv", "tipo": "tipo", "referencia": "ref", "descripcion": "d",
                                                         "q": "q", "ent": "ent", "sal": "sal", "neto": "neto"})}


def bloque_temporales(t):
    """Pagos a temporales del mes = débitos - créditos de las filas de pago (sin saldos)."""
    if t is None:
        return None
    return {"valor": r0((t.debito - t.credito).sum()), "personas": int(t.cedula.nunique()), "pagos": int(len(t))}


# ---------------------------------------------------------- bloque de nómina
def bloque_nomina(n, venta_merc):
    if n is None or len(n) == 0:
        return None
    emp = n.empleado.nunique()
    dev, ded = n.devengo.sum(), n.deduccion.sum()
    cg = n.groupby("cargo").agg(emp=("empleado", "nunique"), dev=("devengo", "sum"), ded=("deduccion", "sum")).reset_index()
    cc = n.groupby(["concepto", "concepto_desc"]).agg(
        horas=("horas", "sum"), dev=("devengo", "sum"), ded=("deduccion", "sum"),
        emp=("empleado", "nunique")).reset_index()
    cc["tipo"] = np.where(cc.ded > 0, "Deducción", np.where(cc.dev > 0, "Devengo", "Sin valor"))
    cc["valor"] = cc.dev + cc.ded
    ex = n[n.concepto_desc.str.contains("HORA EXTRA|RECARGO|DOMINICAL", regex=True)]
    return {
        "empleados": int(emp), "devengo": r0(dev), "deduccion": r0(ded), "neto": r0(dev - ded),
        "nomina_venta": r1(100 * dev / venta_merc) if venta_merc else None,
        "venta_empleado": r0(venta_merc / emp) if emp else None,
        "extras": {"horas": r1(ex.horas.sum()), "valor": r0(ex.devengo.sum())},
        "cargos": registros(cg.sort_values("dev", ascending=False), {"cargo": "cargo", "emp": "emp", "dev": "dev", "ded": "ded"}),
        "conceptos": registros(cc.sort_values(["tipo", "valor"], ascending=[False, False]),
                               {"concepto": "cod", "concepto_desc": "desc", "tipo": "tipo", "horas": "horas",
                                "valor": "valor", "emp": "emp"}),
    }


# ------------------------------------------------------------- orquestación
def alcance(v, v_ant, c, i, n, maestro, dias_mes, festivos, mov=None, p=None, t=None):
    """Indicadores de un PDV (p) o de la empresa (p=None). mov es el de toda la empresa."""
    out = bloque_ventas(v, v_ant, dias_mes, festivos)
    prod = out.pop("_prod")
    conc = v[~v.otros & ~v.sin_costo]
    cats_costo = conc.groupby("cat").costo.sum()
    mov_p = None if mov is None else (mov if p is None else mov[mov.pdv == p])
    out["compras"] = bloque_compras(c, maestro, bloque_traslados(mov, p, c, conc.costo.sum()))
    out["ajustes"] = bloque_ajustes(mov_p)
    out["inventario"] = bloque_inventario(i, prod, maestro, dias_mes, conc.costo.sum(), cats_costo, detalle=p is not None)
    out["nomina"] = bloque_nomina(n, out["kpi"]["venta_merc"])
    out["temporales"] = bloque_temporales(t)
    k = out["kpi"]
    k["compras_netas"] = out["compras"]["neto"] if out["compras"] else None
    k["compras_ganado"] = r0(c[c.cat == GANADO].valor.sum()) if c is not None else None
    tr = out["compras"]["traslados"] if out["compras"] else None
    k["tras_rec"] = tr["recibidos"] if tr else None
    k["tras_env"] = tr["enviados"] if tr else None
    k["compras_ajustadas"] = tr["ajustadas"] if tr else None
    k["ajust_costo"] = tr["ajust_costo"] if tr else None
    for tipo in L.TIPOS_AJUSTE:
        k["aj_" + tipo] = out["ajustes"]["tipos"][tipo]["neto"] if out["ajustes"] else None
    k["aj_neto"] = out["ajustes"]["neto"] if out["ajustes"] else None
    k["inventario"] = out["inventario"]["valor"] if out["inventario"] else None
    k["dias_inv"] = out["inventario"]["dias_inv"] if out["inventario"] else None
    for campo in ("empleados", "devengo", "deduccion", "nomina_venta", "venta_empleado"):
        k["nom_" + campo] = out["nomina"][campo] if out["nomina"] else None
    # costo de personal total = nómina devengada + temporales
    tm = out["temporales"]
    for campo in ("valor", "personas", "pagos"):
        k["tem_" + campo] = tm[campo] if tm else None
    # sin archivo de temporales el mes queda "pendiente" (no $0): el costo de personal es parcial.
    # Si el archivo existe y el PDV no tiene pagos, sus temporales sí son $0 (t es un DataFrame vacío).
    k["tem_pendiente"] = t is None
    k["cp_parcial"] = (bool(out["nomina"]) and t is None) or (not out["nomina"] and t is not None)
    if out["nomina"] or tm:
        k["cp_total"] = (k["nom_devengo"] or 0) + (k["tem_valor"] or 0)
        k["cp_personas"] = (k["nom_empleados"] or 0) + (k["tem_personas"] or 0)
        vm = k["venta_merc"]
        k["cp_venta"] = r1(100 * k["cp_total"] / vm) if vm else None
        k["cp_venta_persona"] = r0(vm / k["cp_personas"]) if k["cp_personas"] else None
    else:
        k["cp_total"] = k["cp_personas"] = k["cp_venta"] = k["cp_venta_persona"] = None
    if out["inventario"]:
        k["sobrestock"] = out["inventario"]["sobrestock"]["refs"]
        k["quiebre"] = out["inventario"]["quiebre"]["refs"]
        k["negativas"] = out["inventario"]["negativas"]["refs"]
    return out


def cargar_mes(anio, mes):
    cv = carpeta_de("Ventas", anio, mes)
    if cv is None:
        return None
    maestro = L.leer_maestro()
    maestro["cat"] = maestro["categoria"].str[:4]
    fuera = {}  # filas fechadas fuera del mes, descartadas (por tipo de archivo)
    v, fuera["ventas"] = L.solo_mes(L.leer_ventas(anio, mes, cv), anio, mes)
    v = preparar_ventas(v, maestro)
    # "vs mes anterior" es siempre el mes calendario inmediatamente anterior: si no está cargado, no hay comparación
    aa, ma = mes_anterior(anio, mes)
    cva = carpeta_de("Ventas", aa, ma)
    v_ant = preparar_ventas(L.solo_mes(L.leer_ventas(aa, ma, cva), aa, ma)[0], maestro) if cva else None
    cc, ci, cn, ct, ctm = (carpeta_de(t, anio, mes) for t in
                           ("Compras", "Inventario", "Nomina", "Traslado_Inventario", "Temporales"))
    c, fuera["compras"] = L.solo_mes(L.leer_compras(anio, mes, cc) if cc else None, anio, mes)
    if c is not None:
        c = c.merge(maestro[["referencia", "cat", "categoria"]], on="referencia", how="left")
    i = L.leer_inventario(anio, mes, ci) if ci else None
    n = L.leer_nomina(anio, mes, cn) if cn else None
    mov, fuera["movimientos"] = L.solo_mes(L.leer_movimientos(anio, mes, ct) if ct else None, anio, mes)
    mov = preparar_movimientos(mov, maestro) if mov is not None else None
    tm = L.leer_temporales(anio, mes, ctm) if ctm else None
    return maestro, v, v_ant, c, i, n, mov, tm, {k: x for k, x in fuera.items() if x}


def calcular_mes(anio, mes):
    datos = cargar_mes(anio, mes)
    if datos is None:
        return None
    maestro, v, v_ant, c, i, n, mov, tm, fuera_mes = datos
    dias_mes = calendar.monthrange(int(anio), int(mes))[1]
    fest = [str(d) for d in festivos_colombia(int(anio)) if d.month == int(mes)]
    festivos = {"inicio": "%s-%s-01" % (anio, mes), "lista": fest}

    def filtro(df, p):
        return None if df is None else df[df.pdv == p]

    res = {
        "mes": anio + "-" + mes, "dias_mes": dias_mes, "festivos": fest,
        "generado": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "tiene": {"compras": c is not None, "inventario": i is not None, "nomina": n is not None,
                  "traslados": mov is not None, "temporales": tm is not None},
        "fuera_mes": fuera_mes,
        "correcciones": detalle_correcciones(v),
        "empresa": alcance(v, v_ant, c, i, n, maestro, dias_mes, festivos, mov, None, tm),
        "pdv": {},
    }
    for p in L.PDVS:
        res["pdv"][p] = alcance(filtro(v, p), filtro(v_ant, p), filtro(c, p), filtro(i, p), filtro(n, p),
                                maestro, dias_mes, festivos, mov, p, filtro(tm, p))
    # en la empresa, los conteos de inventario son la suma de los PDV (no el neto entre puntos)
    ke = res["empresa"]["kpi"]
    # la empresa no se valida por días (los demás PDV tapan el hueco): es parcial si algún PDV lo es
    inc = {p: res["pdv"][p]["kpi"]["ventas_incompletas"] for p in L.PDVS if res["pdv"][p]["kpi"]["ventas_incompletas"]}
    res["ventas_incompletas"] = inc
    ke["ventas_incompletas"] = ("Ventas incompletas en " + ", ".join(p + " " + L.PDVS[p] for p in inc)) if inc else None
    ke["venta_parcial"] = bool(inc)
    res["empresa"]["ventas_incompletas"] = None
    for campo in ("sobrestock", "quiebre", "negativas"):
        if campo in ke:
            ke[campo] = sum(res["pdv"][p]["kpi"].get(campo) or 0 for p in L.PDVS)
    return res


def guardar_mes(res):
    HISTORICO.mkdir(exist_ok=True)
    ruta = HISTORICO / (res["mes"] + ".json")
    ruta.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return ruta


def cargar_historico():
    meses = {}
    for r in sorted(HISTORICO.glob("????-??.json")):
        meses[r.stem] = json.loads(r.read_text(encoding="utf-8"))
    return meses

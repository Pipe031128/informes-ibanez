"""Revisión de calidad de datos de un mes. Uso: python scripts/revision_mes.py 2026 04
Imprime solo totales, conteos y pocas filas (nunca nombres ni cédulas de nómina)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import pandas as pd  # noqa: E402
import lectura as L  # noqa: E402

pd.set_option("display.width", 220)
pd.set_option("display.max_columns", 30)
pd.set_option("display.float_format", lambda v: f"{v:,.0f}")

ANIO, MES = (sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else ("2026", "04")
SIN_COSTO = ("0045", "0046")


def carpeta(tipo):
    for a, m, c in L.meses_disponibles(tipo):
        if a == ANIO and m == MES:
            return c
    return None


def titulo(t):
    print("\n" + "=" * 90 + "\n" + t + "\n" + "=" * 90)


def solo_mes(df, nombre):
    """Igual que el informe: descarta las filas fechadas fuera del mes y lo avisa."""
    print("filas", len(df), "| fechas", df.fecha.min(), "a", df.fecha.max())
    df2, fuera = L.solo_mes(df, ANIO, MES)
    if fuera:
        valor = df.loc[~df.fecha.str.startswith(ANIO + "-" + MES), "valor"].sum()
        print("  AVISO " + nombre + ": " + str(fuera["filas"]) + " filas fuera del mes (" + ", ".join(fuera["fechas"])
              + "), valor {:,.0f}: se descartan (el informe también)".format(valor))
    return df2


maestro = L.leer_maestro()
maestro["cat_cod"] = maestro["categoria"].str[:4]
refs = set(maestro["referencia"])

# ------------------------------------------------------------------- VENTAS
titulo("VENTAS")
v = solo_mes(L.leer_ventas(ANIO, MES, carpeta("Ventas")), "ventas")
print("Estado:", v.estado.value_counts().to_dict())
print("Bodega != C.O.:", (v.bodega != v.pdv).sum())
v["en_maestro"] = v.referencia.isin(refs)
print("\nPorcentaje que cruza con el maestro: filas {:.2f}% | valor {:.2f}%".format(
    100 * v.en_maestro.mean(), 100 * v.loc[v.en_maestro, "valor"].sum() / v.valor.sum()))
print("\nÍtems de ventas que NO están en el maestro (candidatos a 'Otros ingresos'):")
fuera = (v[~v.en_maestro].groupby(["referencia", "descripcion"])
         .agg(filas=("valor", "size"), valor=("valor", "sum"), costo=("costo", "sum"))
         .sort_values("valor", ascending=False))
print(fuera.to_string())

v = v.merge(maestro[["referencia", "cat_cod", "categoria"]], on="referencia", how="left")
v["tipo"] = "Mercancía"
v.loc[~v.en_maestro, "tipo"] = "Otros ingresos"
merc = v[v.tipo == "Mercancía"]
conm = merc[~merc.cat_cod.isin(SIN_COSTO)]

print("\nTotales por PDV (valores sin IVA):")
t = pd.DataFrame({
    "venta_total": v.groupby("pdv").valor.sum(),
    "venta_mercancia": merc.groupby("pdv").valor.sum(),
    "otros_ingresos": v[v.tipo == "Otros ingresos"].groupby("pdv").valor.sum(),
    "carniceria+panaderia": merc[merc.cat_cod.isin(SIN_COSTO)].groupby("pdv").valor.sum(),
    "devoluciones": v[v.valor < 0].groupby("pdv").valor.sum(),
    "facturas": v.groupby("pdv").documento.nunique(),
    "venta_con_costo": conm.groupby("pdv").valor.sum(),
    "costo": conm.groupby("pdv").costo.sum(),
}).fillna(0)
t["margen_%"] = 100 * (t.venta_con_costo - t.costo) / t.venta_con_costo
t.loc["TOTAL"] = t.sum()
t.loc["TOTAL", "margen_%"] = 100 * (t.loc["TOTAL", "venta_con_costo"] - t.loc["TOTAL", "costo"]) / t.loc["TOTAL", "venta_con_costo"]
print(t.to_string(float_format=lambda x: f"{x:,.1f}" if abs(x) < 100 else f"{x:,.0f}"))

print("\nCajas (prefijo de documento) por PDV:")
print(v.groupby("pdv").caja.unique().apply(lambda a: ", ".join(sorted(a))).to_string())

print("\nCalidad de líneas de mercancía:")
print("  costo unitario 0:", (merc.costo_unit == 0).sum(), "filas, venta", f"{merc.loc[merc.costo_unit == 0, 'valor'].sum():,.0f}")
print("  costo unitario negativo:", (merc.costo_unit < 0).sum())
print("  cantidad 0 con valor != 0:", ((merc.cantidad == 0) & (merc.valor != 0)).sum())
print("  signo valor distinto al de cantidad:", ((merc.cantidad * merc.valor) < 0).sum())
print("  causales de devolución:", v.loc[v.valor < 0, "causal_dev"].replace("", "(vacío)").value_counts().head(8).to_dict())
print("  ventas por categoría sin código (no en maestro):", merc.cat_cod.isna().sum())

# Margen por producto: alerta de costo posiblemente mal cargado
prod = (conm.groupby(["referencia"]).agg(valor=("valor", "sum"), costo=("costo", "sum"))
        .join(maestro.set_index("referencia")[["descripcion", "categoria"]]))
prod["margen_%"] = 100 * (prod.valor - prod.costo) / prod.valor
rel = prod[prod.valor > 500000]
print("\nProductos con venta > $500.000 y margen < 0%:", (rel["margen_%"] < 0).sum(),
      "| margen > 45%:", (rel["margen_%"] > 45).sum())
print(rel[rel["margen_%"] < 0].sort_values("valor", ascending=False).head(12)[["descripcion", "valor", "margen_%"]].to_string(float_format=lambda x: f"{x:,.1f}"))
arroz = prod[prod.descripcion.str.contains("ARROZ", na=False) & (prod.valor > 1_000_000)]
print("\nEjemplo arroz (venta > $1M):")
print(arroz.sort_values("valor", ascending=False).head(10)[["descripcion", "valor", "margen_%"]].to_string(float_format=lambda x: f"{x:,.1f}"))

# ------------------------------------------------------------------ COMPRAS
titulo("COMPRAS")
c = solo_mes(L.leer_compras(ANIO, MES, carpeta("Compras")), "compras")
print("Tipos de documento:\n", c.groupby("tipo_doc").agg(filas=("valor", "size"), valor=("valor", "sum"),
                                                       negativos=("valor", lambda s: (s < 0).sum())).to_string())
print("Bodega != C.O. docto.:", (c.bodega != c.pdv).sum())
c["en_maestro"] = c.referencia.isin(refs)
print("cruza con maestro: filas %.2f%% | valor %.2f%%" % (100 * c.en_maestro.mean(), 100 * c.loc[c.en_maestro, "valor"].sum() / c.valor.sum()))
print("no cruzan:", c[~c.en_maestro].item_resumen.unique()[:10])
tc = pd.DataFrame({"compras_brutas": c[c.valor > 0].groupby("pdv").valor.sum(),
                   "devoluciones_CDC": c[c.tipo_doc == "CDC"].groupby("pdv").valor.sum(),
                   "compras_netas": c.groupby("pdv").valor.sum(),
                   "proveedores": c.groupby("pdv").proveedor_doc.nunique()}).fillna(0)
tc.loc["TOTAL"] = tc.sum()
tc.loc["TOTAL", "proveedores"] = c.proveedor_doc.nunique()
print(tc.to_string())

# --------------------------------------------------------------- INVENTARIO
titulo("INVENTARIO")
ci = carpeta("Inventario")
i = L.leer_inventario(ANIO, MES, ci)
print("filas (consolidando ubicación/lote)", len(i))
print("Bodegas por PDV:", i.groupby("pdv").bodega.unique().apply(lambda a: ",".join(sorted(a))).to_dict())
i["en_maestro"] = i.referencia.isin(refs)
print("cruza con maestro: filas %.2f%% | valor %.2f%%" % (100 * i.en_maestro.mean(), 100 * i.loc[i.en_maestro, "valor"].sum() / i.valor.sum()))
ti = pd.DataFrame({
    "valor_inventario": i.groupby("pdv").valor.sum(),
    "valor_positivo": i[i.existencia > 0].groupby("pdv").valor.sum(),
    "refs_con_existencia": i[i.existencia > 0].groupby("pdv").referencia.nunique(),
    "refs_exist_negativa": i[i.existencia < 0].groupby("pdv").referencia.nunique(),
    "valor_exist_negativa": i[i.existencia < 0].groupby("pdv").valor.sum(),
    "exist>0_valor<=0": i[(i.existencia > 0) & (i.valor <= 0)].groupby("pdv").size(),
}).fillna(0)
ti.loc["TOTAL"] = ti.sum()
print(ti.to_string())

# ------------------------------------------------------------------- NÓMINA
titulo("NÓMINA (agregada)")
n = L.leer_nomina(ANIO, MES, carpeta("Nomina"))
tn = pd.DataFrame({
    "empleados": n.groupby("pdv").empleado.nunique(),
    "devengos": n.groupby("pdv").devengo.sum(),
    "deducciones": n.groupby("pdv").deduccion.sum(),
    "sin_cargo": n[n.cargo == "SIN CARGO"].groupby("pdv").empleado.nunique(),
}).fillna(0)
tn["neto"] = tn.devengos - tn.deducciones
tn.loc["TOTAL"] = tn.sum()
print(tn.to_string())
print("Empleados en más de un PDV:", (n.groupby("empleado").pdv.nunique() > 1).sum())
print("Empleados con más de un cargo distinto en sus filas:",
      (n[n.cargo_mov != ""].groupby("empleado").cargo_mov.nunique() > 1).sum())
print("Filas con devengo y deducción a la vez:", ((n.devengo != 0) & (n.deduccion != 0)).sum(),
      "| valores negativos:", ((n.devengo < 0) | (n.deduccion < 0)).sum())
print("\nCargos (empleados):", n.groupby("cargo").empleado.nunique().sort_values(ascending=False).to_dict())
print("\nConceptos:")
print(n.groupby(["concepto", "concepto_desc"]).agg(devengo=("devengo", "sum"), deduccion=("deduccion", "sum"),
                                                  empleados=("empleado", "nunique")).to_string())

# Indicadores cruzados
titulo("CRUCES")
x = pd.DataFrame({"venta_merc": t.venta_mercancia, "compras_netas": tc.compras_netas,
                  "inventario": ti.valor_inventario, "nomina_dev": tn.devengos})
x["compras/venta_%"] = 100 * x.compras_netas / x.venta_merc
x["nomina/venta_%"] = 100 * x.nomina_dev / x.venta_merc
x["dias_inv"] = x.inventario / (t.costo + 0.0001) * 30
print(x.to_string(float_format=lambda v: f"{v:,.1f}" if abs(v) < 1000 else f"{v:,.0f}"))

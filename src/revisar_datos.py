"""Paso [0]: revisión de los archivos de Datos/ ANTES de calcular.

Uso: python src/revisar_datos.py      (termina con código 1 si hay algún ERROR)

ERROR (no se genera ni se publica nada):
  - nombre de archivo o de carpeta que no sigue la convención (el programa no lo leería bien);
  - archivo con la mayoría de sus filas fechadas en otro mes ("parece ser de junio, no de julio");
  - archivo idéntico (mismo contenido) a otro de otro mes;
  - nómina: un PDV con más del doble de empleados o de devengado que su promedio de los otros meses;
  - archivo que no se puede leer (columnas distintas, export equivocado).
AVISO (se publica igual): archivos faltantes por mes, PDV con ventas incompletas, filas fuera del mes
que se descartan, empleado en la nómina de dos PDV el mismo mes, producto del inventario con existencia y valor
de signos opuestos.

El resultado queda en cache/estado/revision.json para el resumen final (src/resumen.py).
Las funciones revisar_* son puras (reciben datos ya leídos) para poder probarlas con datos sintéticos.
"""
import hashlib
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lectura as L  # noqa: E402

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
# carpeta -> (qué es, en plural legible; patrón del nombre; ejemplo con MM)
TIPOS = {
    "Ventas": ("las ventas", r"^Ventas_(\d{2})\.txt$", "Ventas_MM.txt"),
    "Compras": ("las compras", r"^Compras_(\d{2})\.txt$", "Compras_MM.txt"),
    "Inventario": ("el inventario", r"^Inventario_(\d{2})\.txt$", "Inventario_MM.txt"),
    "Traslado_Inventario": ("los movimientos de inventario", r"^Traslado_Inventario_(\d{2})\.txt$",
                            "Traslado_Inventario_MM.txt"),
    "Nomina": ("la nómina", r"^Nomina_(\d{3})_(\d{2})\.xlsx$", "Nomina_PPP_MM.xlsx"),
    "Temporales": ("los temporales", r"^Temporales_(\d{2})\.xlsx?$", "Temporales_MM.xls"),
}
# tipos con fecha por fila: se revisa que las fechas sean del mes de la carpeta
CON_FECHA = ("Ventas", "Compras", "Traslado_Inventario", "Temporales")
IGNORAR = ("desktop.ini", "thumbs.db", ".ds_store")
VECES_NOMINA = 2  # más del doble del promedio de los otros meses -> ERROR
SIGNO_INVENTARIO_MIN = 10000  # valor mínimo ($) para avisar de existencia y valor con signos opuestos


# ------------------------------------------------------------------ utilidades
def nombre_mes(am):
    """'2026-07' -> 'julio 2026'."""
    a, m = am.split("-")
    return MESES[int(m) - 1] + " " + a


def mes_mayus(am):
    return MESES[int(am[5:7]) - 1].upper()


def ruta_txt(ruta, base=None):
    """Ruta como la ve el usuario en el Explorador: Datos\\Ventas\\2026\\07_Julio\\Ventas_07.txt."""
    base = base or L.RAIZ
    try:
        return str(Path(ruta).relative_to(base)).replace("/", "\\")
    except ValueError:
        return str(ruta)


def sin_tildes(t):
    return "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()


def miles(n):
    return "{:,.0f}".format(n).replace(",", ".")


def millones(v):
    return "$ " + miles(v / 1e6) + " M"


def describir_excepcion(e):
    """Explicación corta en español de un error al leer un archivo."""
    if isinstance(e, KeyError):
        return "le falta la columna " + str(e) + " (¿es el export correcto de SIESA, con las mismas columnas de siempre?)"
    if isinstance(e, PermissionError):
        return "está abierto en otro programa (ciérrelo, por ejemplo en Excel, y vuelva a intentar)"
    if isinstance(e, UnicodeDecodeError):
        return "tiene caracteres que no se pueden leer (¿se guardó con otra codificación?)"
    if isinstance(e, ValueError) and "time data" in str(e):
        return "tiene fechas en un formato distinto al de siempre (" + str(e)[:120] + ")"
    return type(e).__name__ + ": " + str(e)[:200]


def md5(ruta):
    h = hashlib.md5()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


class Resultado:
    """Errores agrupados por archivo (un archivo = un punto de la lista, aunque tenga varios problemas)
    y avisos."""

    def __init__(self):
        self.errores = {}
        self.avisos = []

    def error(self, archivo, problema, accion):
        if archivo in self.errores:
            e = self.errores[archivo]
            if problema not in e["problema"]:
                e["problema"] += " Además, " + problema[0].lower() + problema[1:]
        else:
            self.errores[archivo] = {"archivo": archivo, "problema": problema, "accion": accion}

    def aviso(self, texto, accion=""):
        self.avisos.append({"texto": texto, "accion": accion})

    def como_dict(self, meses=()):
        return {"errores": list(self.errores.values()), "avisos": self.avisos, "meses": sorted(meses)}


# ------------------------------------------------------- 1. nombres y carpetas
def revisar_nombres(datos, res, base=None):
    """Recorre datos/<Tipo>/<AAAA>/<MM_Mes>/ y marca como ERROR lo que no sigue la convención.
    Devuelve {(tipo, 'AAAA-MM'): [rutas válidas]}."""
    base = base or datos.parent
    validos = defaultdict(list)
    if not datos.exists():
        res.error(ruta_txt(datos, base), "No existe la carpeta de datos.", "Cree la carpeta Datos con los archivos de SIESA.")
        return validos
    maestro = datos / "Lista Items" / "Lista Items.txt"
    if not maestro.exists():
        res.error(ruta_txt(maestro, base), "Falta el maestro de ítems (Lista Items.txt): sin él no se puede calcular nada.",
                  "Descargue la lista de ítems de SIESA y guárdela como " + ruta_txt(maestro, base) + ".")
    for tipo_dir in sorted(p for p in datos.iterdir() if p.is_dir()):
        tipo = tipo_dir.name
        if tipo == "Lista Items":
            continue
        if tipo not in TIPOS:
            res.aviso("La carpeta " + ruta_txt(tipo_dir, base) + " no es de ningún tipo conocido: no se usa.")
            continue
        que, patron, ejemplo = TIPOS[tipo]
        for anio_dir in sorted(tipo_dir.iterdir()):
            if anio_dir.is_file():
                if anio_dir.name.lower() not in IGNORAR and not anio_dir.name.startswith(("~$", ".")):
                    res.error(ruta_txt(anio_dir, base), "Está suelto en la carpeta " + tipo + ", fuera de una carpeta de año y mes: no se lee.",
                              "Muévalo a " + ruta_txt(tipo_dir, base) + "\\<AAAA>\\<MM_Mes>\\ (ej.: 2026\\07_Julio).")
                continue
            if not re.match(r"^\d{4}$", anio_dir.name):
                res.error(ruta_txt(anio_dir, base), "La carpeta de año debe llamarse con 4 dígitos (ej.: 2026): sus archivos no se leen.",
                          "Renombre la carpeta con el año (ej.: 2026).")
                continue
            for mes_dir in sorted(anio_dir.iterdir()):
                archivos = [f for f in (mes_dir.iterdir() if mes_dir.is_dir() else [mes_dir])
                            if f.is_file() and f.name.lower() not in IGNORAR and not f.name.startswith(("~$", "."))]
                if mes_dir.is_file():
                    if archivos:
                        res.error(ruta_txt(mes_dir, base), "Está suelto en la carpeta del año, fuera de una carpeta de mes: no se lee.",
                                  "Muévalo a la carpeta del mes (ej.: " + ruta_txt(anio_dir, base) + "\\07_Julio\\).")
                    continue
                m = re.match(r"^(\d{2})_(.+)$", mes_dir.name)
                if not m or not 1 <= int(m.group(1)) <= 12:
                    if archivos:
                        res.error(ruta_txt(mes_dir, base), "La carpeta de mes no sigue el formato MM_Mes (ej.: 07_Julio): sus archivos no se leen.",
                                  "Renombre la carpeta con el número y el nombre del mes (ej.: 07_Julio).")
                    continue
                mm = m.group(1)
                if sin_tildes(m.group(2)) not in (MESES[int(mm) - 1], "setiembre" if mm == "09" else "-"):
                    if archivos:
                        res.error(ruta_txt(mes_dir, base), "La carpeta dice " + mm + " (" + MESES[int(mm) - 1] + ") pero se llama "
                                  + m.group(2) + ": no se sabe de qué mes son sus archivos.",
                                  "Corrija el nombre de la carpeta (ej.: " + mm + "_" + MESES[int(mm) - 1].capitalize()
                                  + ") o mueva los archivos a la carpeta del mes correcto.")
                    continue
                am = anio_dir.name + "-" + mm
                for f in archivos:
                    ok = re.match(patron, f.name)
                    if ok and tipo == "Nomina" and ok.group(1) not in L.PDVS:
                        ok = None
                    if not ok:
                        sugerido = sugerir_nombre(tipo, f.name, mm)
                        res.error(ruta_txt(f, base), "El nombre no sigue la convención (" + ejemplo + ", ej.: "
                                  + ejemplo.replace("PPP", "001").replace("MM", mm) + "): el programa no lo lee o lo lee mal.",
                                  ("Renómbrelo a " + sugerido + "." if sugerido else
                                   "Renómbrelo como " + ejemplo.replace("MM", mm) + " o, si sobra, sáquelo de la carpeta."))
                        continue
                    mm_archivo = ok.group(ok.lastindex)
                    if mm_archivo != mm:
                        res.error(ruta_txt(f, base), "El nombre dice mes " + mm_archivo + " (" + MESES[int(mm_archivo) - 1]
                                  + ") pero está en la carpeta de " + MESES[int(mm) - 1] + ".",
                                  "Si el archivo es de " + MESES[int(mm) - 1] + ", renómbrelo con " + mm + "; si es de "
                                  + MESES[int(mm_archivo) - 1] + ", muévalo a la carpeta de ese mes.")
                        continue
                    validos[(tipo, am)].append(f)
    return validos


def sugerir_nombre(tipo, nombre, mm):
    """Nombre correcto cuando se puede deducir (Nomina_01_08.xlsx -> Nomina_001_08.xlsx)."""
    base, ext = os.path.splitext(nombre)
    if tipo == "Nomina":
        m = re.match(r"(?i)^n[oó]mina[ _-]*(\d{1,3})[ _-]+(\d{1,2})$", base.strip())
        if m and "%03d" % int(m.group(1)) in L.PDVS and ext.lower() == ".xlsx":
            return "Nomina_%03d_%02d.xlsx" % (int(m.group(1)), int(m.group(2)))
        return None
    if tipo == "Temporales":
        esperado = "Temporales_" + mm + (ext if ext.lower() in (".xls", ".xlsx") else ".xls")
    else:
        esperado = TIPOS[tipo][2].replace("MM", mm)
    pref = esperado.split("_" + mm)[0].lower()
    if base.lower().replace(" ", "_").startswith(pref) and ext.lower() == os.path.splitext(esperado)[1].lower():
        return esperado
    return None


# ------------------------------------------------------------ 2. fechas del mes
def revisar_fechas(conteos, res):
    """conteos: {(tipo, am, archivo): Counter{'AAAA-MM': filas}}.
    Mayoría de filas de otro mes -> ERROR; algunas filas de otro mes -> AVISO (se descartan).
    Devuelve el conjunto de archivos con fechas de otro mes."""
    malos = set()
    for (tipo, am, archivo), c in sorted(conteos.items()):
        total = sum(c.values())
        if not total:
            continue
        del_mes = c.get(am, 0)
        if del_mes * 2 < total:
            otro, filas = max(((k, v) for k, v in c.items() if k != am), key=lambda x: x[1])
            res.error(archivo, "Parece ser de " + nombre_mes(otro) + ", no de " + nombre_mes(am) + ": el "
                      + str(round(100 * filas / total)) + " % de sus filas son de " + nombre_mes(otro) + ".",
                      "Descargue de nuevo " + TIPOS[tipo][0] + " de " + mes_mayus(am) + " y reemplace " + archivo + ".")
            malos.add(archivo)
        elif del_mes < total:
            otros = ", ".join(nombre_mes(k) for k in sorted(c) if k != am)
            res.aviso(TIPOS[tipo][0][0].upper() + TIPOS[tipo][0][1:] + " de " + nombre_mes(am) + " traen "
                      + miles(total - del_mes) + " filas de otro mes (" + otros + "): se descartan para no contarlas dos veces.")
    return malos


# ------------------------------------------------------- 3. archivos idénticos
def revisar_identicos(hashes, meses_de, res, sospechosos=()):
    """hashes: {archivo: md5}; meses_de: {archivo: (tipo, am)}. Dos archivos con el mismo contenido -> ERROR.
    Se culpa al que tiene fechas de otro mes; si no se sabe, a los de meses posteriores al primero."""
    grupos = defaultdict(list)
    for archivo, h in hashes.items():
        grupos[h].append(archivo)
    for archivos in grupos.values():
        if len(archivos) < 2:
            continue
        archivos.sort(key=lambda a: (meses_de[a][1], a))
        culpables = [a for a in archivos if a in sospechosos] or archivos[1:]
        for a in culpables:
            otros = [x for x in archivos if x != a]
            tipo, am = meses_de[a]
            res.error(a, "Es idéntico (mismo contenido) a " + " y ".join(
                os.path.basename(x) + " (" + nombre_mes(meses_de[x][1]) + ")" for x in otros) + ": es una copia, no el archivo de "
                + nombre_mes(am) + ".",
                "Descargue de nuevo " + TIPOS[tipo][0] + " de " + mes_mayus(am) + " y reemplace " + a + ".")


# ---------------------------------------------------------------- 4. nómina
def revisar_nomina(stats, res):
    """stats: {am: {pdv: {"archivo", "terceros": set, "devengo": float}}}."""
    for am in sorted(stats):
        por_pdv = stats[am]
        anormales = {}
        for p, s in sorted(por_pdv.items()):
            otros = [stats[x][p] for x in stats if x != am and p in stats[x]]
            if not otros:
                continue
            prom_n = sum(len(o["terceros"]) for o in otros) / len(otros)
            prom_d = sum(o["devengo"] for o in otros) / len(otros)
            partes = []
            if prom_n and len(s["terceros"]) > VECES_NOMINA * prom_n:
                partes.append(str(len(s["terceros"])) + " empleados (normalmente tiene ~" + miles(prom_n) + ")")
            if prom_d and s["devengo"] > VECES_NOMINA * prom_d:
                partes.append("un devengado de " + millones(s["devengo"]) + " (normalmente ~" + millones(prom_d) + ")")
            if partes:
                anormales[p] = (os.path.basename(s["archivo"]) + " tiene " + " y ".join(partes)
                                + ". ¿Trae empleados de otros puntos?")
        # empleados en dos PDV el mismo mes
        comunes = defaultdict(dict)  # pdv -> {otro_pdv: n}
        pdvs = sorted(por_pdv)
        for i, p in enumerate(pdvs):
            for q in pdvs[i + 1:]:
                n = len(por_pdv[p]["terceros"] & por_pdv[q]["terceros"])
                if n:
                    comunes[p][q] = n
                    comunes[q][p] = n
        for p, texto in anormales.items():
            extra = ""
            if comunes.get(p):
                todos = set().union(*(por_pdv[q]["terceros"] for q in comunes[p])) & por_pdv[p]["terceros"]
                extra = (" " + str(len(todos)) + " de sus empleados también están en las nóminas de "
                         + ", ".join(q + " " + L.PDVS.get(q, "") for q in sorted(comunes[p])) + ".")
            res.error(por_pdv[p]["archivo"], texto + extra,
                      "Descargue de nuevo la nómina del PDV " + p + " " + L.PDVS.get(p, "") + " de " + mes_mayus(am)
                      + " (solo los empleados de ese punto) y reemplace " + por_pdv[p]["archivo"] + ".")
        hechos = set()
        for p in pdvs:
            for q, n in sorted(comunes[p].items()):
                if p in anormales or q in anormales or (q, p) in hechos:
                    continue
                hechos.add((p, q))
                # AVISO, no error: puede ser un traslado real de un empleado a mitad de mes
                a, b = por_pdv[p]["archivo"], por_pdv[q]["archivo"]
                res.aviso(str(n) + (" empleado aparece" if n == 1 else " empleados aparecen") + " en la nómina de "
                          + nombre_mes(am) + " de dos PDV (" + os.path.basename(a) + " y " + os.path.basename(b)
                          + "): su costo se reparte entre " + p + " " + L.PDVS.get(p, "") + " y " + q + " "
                          + L.PDVS.get(q, "") + ".",
                          "Si fue un traslado del empleado a mitad de mes, está bien. Si no, descargue de nuevo el archivo "
                          "que trae empleados del otro punto y reemplácelo en " + os.path.dirname(a) + "\\.")


# --------------------------------------------------------------- 5. faltantes
def revisar_faltantes(validos, res, base=None):
    """Avisos (no errores) por archivos que faltan en los meses con datos."""
    meses = sorted({am for (_, am) in validos})
    falta = defaultdict(list)
    for am in meses:
        for tipo in ("Ventas", "Compras", "Inventario", "Traslado_Inventario", "Temporales"):
            if not validos.get((tipo, am)):
                falta[tipo].append(am)
        tiene = {re.match(TIPOS["Nomina"][1], f.name).group(1) for f in validos.get(("Nomina", am), [])}
        faltan_pdv = [p for p in L.PDVS if p not in tiene]
        if faltan_pdv and len(faltan_pdv) < len(L.PDVS):
            res.aviso("Nómina de " + nombre_mes(am) + " pendiente para " + ", ".join(p + " " + L.PDVS[p] for p in faltan_pdv)
                      + ": su costo de personal sale incompleto.",
                      "Copie Nomina_PPP_" + am[5:] + ".xlsx de esos PDV en Datos\\Nomina\\" + am[:4] + "\\" + am[5:] + "_"
                      + MESES[int(am[5:]) - 1].capitalize() + "\\.")
        elif faltan_pdv:
            falta["Nomina"].append(am)
    textos = {
        "Ventas": ("Hay archivos pero faltan las ventas de: {}. Esos meses NO aparecen en los informes.", "Ventas_MM.txt"),
        "Compras": ("Compras pendientes de: {}. Esos meses no muestran compras.", "Compras_MM.txt"),
        "Inventario": ("Inventario pendiente de: {}. La sección de inventario muestra un aviso.", "Inventario_MM.txt"),
        "Traslado_Inventario": ("Movimientos de inventario pendientes de: {}. Las compras salen sin ajustar por traslados.",
                                "Traslado_Inventario_MM.txt"),
        "Nomina": ("Nómina pendiente de: {}. Esos meses no muestran nómina.", "Nomina_PPP_MM.xlsx"),
        "Temporales": ("Temporales pendientes de: {}. El costo de personal sale como parcial (sin temporales).",
                       "Temporales_MM.xls"),
    }
    for tipo, lista in falta.items():
        texto, archivo = textos[tipo]
        res.aviso(texto.replace("{}", ", ".join(nombre_mes(x) for x in lista)),
                  "Cuando lo tenga, cópielo en Datos\\" + tipo + "\\<AAAA>\\<MM_Mes>\\ con el nombre " + archivo
                  + " y vuelva a correr.")
    return meses


# ------------------------------------------------------- 6. ventas incompletas
def revisar_signo_inventario(inv, archivo, am, res):
    """inv: inventario del mes (pdv, bodega, referencia, descripcion, existencia, valor).
    Producto con existencia negativa y valor positivo (o al revés) en un PDV -> AVISO: SIESA tiene mal costeado
    ese saldo. El informe lo muestra en "existencias negativas" y no en el ABC; el total de inventario es el
    de SIESA (la diferencia es pequeña), por eso no es error."""
    g = inv.groupby(["pdv", "referencia"]).agg(e=("existencia", "sum"), val=("valor", "sum"),
                                               d=("descripcion", "first")).reset_index()
    raros = g[(((g.e < 0) & (g.val > 0)) | ((g.e > 0) & (g.val < 0))) & (g.val.abs() >= SIGNO_INVENTARIO_MIN)]
    for p, x in raros.groupby("pdv"):
        detalle = []
        bodegas = set()
        for r in x.itertuples(index=False):
            filas = inv[(inv.pdv == p) & (inv.referencia == r.referencia)]
            malas = filas[((filas.existencia < 0) & (filas.valor > 0)) | ((filas.existencia > 0) & (filas.valor < 0))]
            bodegas |= set(malas.bodega)
            detalle.append(r.referencia + " " + str(r.d)[:40] + " (" + "; ".join(
                "bodega " + b.bodega + ": " + miles(b.existencia) + " " + "unidades, $ " + miles(b.valor)
                for b in (malas if len(malas) else filas).itertuples(index=False)) + ")")
        signo = "existencia negativa con valor positivo" if (x.e < 0).all() else "existencia y valor con signos opuestos"
        res.aviso("Inventario de " + nombre_mes(am) + ", PDV " + p + " " + L.PDVS.get(p, "") + ": " + str(len(x))
                  + (" producto tiene " if len(x) == 1 else " productos tienen ") + signo + ": " + "; ".join(detalle[:3])
                  + ". SIESA no está costeando bien ese saldo; el informe lo muestra en existencias negativas y no en el ABC.",
                  "Revise en SIESA el saldo y el costo de ese producto en la bodega " + ", ".join(sorted(bodegas))
                  + " (ajuste de inventario) y, cuando lo corrija, descargue de nuevo el inventario de " + mes_mayus(am)
                  + " y reemplace " + archivo + ".")


def revisar_ventas_incompletas(diarios, res):
    """diarios: {am: {pdv: [{"f", "v"}]}} -> AVISO por PDV con ventas incompletas."""
    import calculos as C
    for am in sorted(diarios):
        fest = [str(d) for d in C.festivos_colombia(int(am[:4])) if d.month == int(am[5:])]
        for p, diario in sorted(diarios[am].items()):
            inc = C.ventas_incompletas(diario, fest)
            if inc:
                res.aviso(nombre_mes(am).capitalize() + ", PDV " + p + " " + L.PDVS[p] + ": " + inc["texto"]
                          + ". Sus indicadores de venta salen como parciales.",
                          "Si el PDV sí vendió esos días, descargue de nuevo las ventas de ese mes.")


# ------------------------------------------------------------------ principal
def _diarios(v, am):
    import pandas as pd
    a, m = am.split("-")
    import calendar
    dias = [am + "-%02d" % d for d in range(1, calendar.monthrange(int(a), int(m))[1] + 1)]
    v = v.assign(valor=pd.to_numeric(v["valor"], errors="coerce").fillna(0))
    g = v.groupby(["pdv", "fecha"])["valor"].sum()
    salida = {}
    for p in L.PDVS:
        serie = g[p] if p in g.index.get_level_values(0) else {}
        salida[p] = [{"f": d, "v": float(serie.get(d, 0))} for d in dias]
    return salida


def revisar(datos=None, verbose=True):
    datos = datos or L.DATOS
    base = datos.parent
    res = Resultado()

    def log(t):
        if verbose:
            print(t, flush=True)

    validos = revisar_nombres(datos, res, base)
    meses = revisar_faltantes(validos, res, base)
    log("  Meses con archivos: " + ", ".join(nombre_mes(x) for x in meses))

    # fechas (se leen de la caché: si un archivo es nuevo, aquí se convierte y el cálculo ya lo encuentra listo)
    lectores = {"Ventas": L.leer_ventas, "Compras": L.leer_compras, "Traslado_Inventario": L.leer_movimientos,
                "Temporales": L.leer_temporales}
    conteos, diarios = {}, {}
    for (tipo, am), rutas in sorted(validos.items()):
        if tipo not in CON_FECHA:
            continue
        archivo = ruta_txt(rutas[0], base)
        log("  Revisando fechas: " + tipo + " " + am)
        a, m = am.split("-")
        try:
            cols = ["pdv", "fecha", "valor"] if tipo == "Ventas" else ["fecha"]
            df = lectores[tipo](a, m, rutas[0].parent, columnas=cols)
        except Exception as e:  # noqa: BLE001 - cualquier falla de lectura es un error del archivo
            res.error(archivo, "No se pudo leer: " + describir_excepcion(e) + ".",
                      "Descargue de nuevo " + TIPOS[tipo][0] + " de " + mes_mayus(am) + " y reemplace " + archivo + ".")
            continue
        if tipo in ("Ventas", "Compras") and df.empty:
            res.error(archivo, "El archivo no trae filas.", "Descargue de nuevo " + TIPOS[tipo][0] + " de "
                      + mes_mayus(am) + " y reemplace " + archivo + ".")
            continue
        conteos[(tipo, am, archivo)] = Counter(df["fecha"].str[:7])
        if tipo == "Ventas":
            diarios[am] = _diarios(df[df["fecha"].str.startswith(am)], am)
    sospechosos = revisar_fechas(conteos, res)

    # contenido idéntico entre archivos
    log("  Comparando el contenido de los archivos…")
    hashes, meses_de = {}, {}
    for (tipo, am), rutas in validos.items():
        for r in rutas:
            hashes[ruta_txt(r, base)] = md5(r)
            meses_de[ruta_txt(r, base)] = (tipo, am)
    revisar_identicos(hashes, meses_de, res, sospechosos)

    # nómina
    stats = defaultdict(dict)
    for (tipo, am), rutas in sorted(validos.items()):
        if tipo != "Nomina":
            continue
        log("  Revisando nómina " + am)
        a, m = am.split("-")
        try:
            n = L.leer_nomina(a, m, rutas[0].parent, columnas=["pdv", "empleado", "devengo"])
        except Exception as e:  # noqa: BLE001
            res.error(ruta_txt(rutas[0].parent, base) + "\\", "No se pudo leer la nómina: " + describir_excepcion(e) + ".",
                      "Revise los archivos Nomina_PPP_" + m + ".xlsx de esa carpeta y descárguelos de nuevo.")
            continue
        n = n.assign(tercero=n["empleado"].str.split("|").str[0])
        for f in rutas:
            p = re.match(TIPOS["Nomina"][1], f.name).group(1)
            d = n[n["pdv"] == p]
            stats[am][p] = {"archivo": ruta_txt(f, base), "terceros": set(d["tercero"]),
                            "devengo": float(d["devengo"].astype(float).sum())}
    revisar_nomina(stats, res)

    # inventario: existencia y valor con signos opuestos (dato de SIESA)
    for (tipo, am), rutas in sorted(validos.items()):
        if tipo != "Inventario":
            continue
        a, m = am.split("-")
        archivo = ruta_txt(rutas[0], base)
        try:
            inv = L.leer_inventario(a, m, rutas[0].parent)
        except Exception as e:  # noqa: BLE001
            res.error(archivo, "No se pudo leer: " + describir_excepcion(e) + ".",
                      "Descargue de nuevo el inventario de " + mes_mayus(am) + " y reemplace " + archivo + ".")
            continue
        revisar_signo_inventario(inv, archivo, am, res)

    revisar_ventas_incompletas(diarios, res)
    return res.como_dict(meses)


def main():
    from resumen import guardar_estado
    try:
        resultado = revisar()
    except BaseException as e:  # noqa: BLE001 - el resumen final debe explicar también una falla interna
        guardar_estado("revision", {"errores": [], "avisos": [], "fallo_interno": [type(e).__name__, str(e)[:300]]})
        raise
    guardar_estado("revision", resultado)
    for e in resultado["errores"]:
        print("  ERROR: " + e["archivo"] + ": " + e["problema"])
    for a in resultado["avisos"]:
        print("  AVISO: " + a["texto"])
    if resultado["errores"]:
        print("  Hay " + str(len(resultado["errores"])) + " error(es) en los archivos: no se generan los informes.")
        return 1
    print("  Archivos revisados: sin errores" + (" (" + str(len(resultado["avisos"])) + " avisos)" if resultado["avisos"] else "") + ".")
    return 0


if __name__ == "__main__":
    sys.exit(main())

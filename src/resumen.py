"""Resumen final de los .bat: recuadro de colores en la consola + ultimo_resultado.txt.

Uso (desde los .bat):
  python src/resumen.py --inicio                      borra el estado de la corrida anterior
  python src/resumen.py --modo publicar|local --resultado ok|error|sin_cambios|sin_remoto [--paso P]

  P = revision | generar | pruebas | commit | push : el paso que falló.

Cada paso deja su estado en cache/estado/ (revision.json, generar.json, pruebas.json); aquí se traduce
a español simple: qué archivo, qué está mal y qué hacer.
ROJO = no se publicó; AMARILLO = avisos (se publica igual); VERDE = todo bien.
"""
import argparse
import datetime as dt
import json
import os
import sys
import textwrap

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lectura as L  # noqa: E402

ESTADO = L.RAIZ / "cache" / "estado"
ARCHIVO = L.RAIZ / "ultimo_resultado.txt"
LINK = "https://pipe031128.github.io/informes-ibanez/"
ANCHO = 78
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
         "octubre", "noviembre", "diciembre"]
COLOR = {"rojo": "\x1b[97;41;1m", "amarillo": "\x1b[30;43;1m", "verde": "\x1b[97;42;1m",
         "t_rojo": "\x1b[91;1m", "t_amarillo": "\x1b[93m", "t_verde": "\x1b[92;1m", "fin": "\x1b[0m"}
AVISO_PROGRAMA = "Guarde el archivo ultimo_resultado.txt y envíelo a quien mantiene el programa."

# explicación de cada grupo de pruebas de tests/probar.py
SECCIONES = {
    "1-3": ("Totales y cuadres",
            "Lo que muestra el informe no coincide con lo recalculado directamente desde los archivos de Datos, "
            "o las partes no suman el total: el informe podría mostrar cifras equivocadas.",
            "Si acaba de agregar o reemplazar archivos, confirme que sean los correctos. Si los archivos están bien, "
            "es un problema del programa: " + AVISO_PROGRAMA[0].lower() + AVISO_PROGRAMA[1:]),
    "2": ("Totales verificados a mano",
          "Las cifras no coinciden con las que se revisaron a mano (tests/esperados_local.json).",
          "Si volvió a descargar un archivo de ese mes, corra python scripts/revision_mes.py AAAA MM, confirme las "
          "cifras nuevas y actualícelas en tests/esperados_local.json. Si no cambió nada, " + AVISO_PROGRAMA[0].lower()
          + AVISO_PROGRAMA[1:]),
    "4": ("Privacidad",
          "Apareció un nombre o una cédula (de nómina o temporales) dentro de los informes. No se publica para no "
          "exponer datos personales.", "Es un problema del programa. " + AVISO_PROGRAMA),
    "5": ("Cifrado",
          "Los informes de la carpeta docs no quedaron bien cifrados. No se publica porque cualquiera con el link "
          "podría ver las cifras.", "Vuelva a correr el .bat. Si se repite, " + AVISO_PROGRAMA[0].lower() + AVISO_PROGRAMA[1:]),
    "6": ("Reglas técnicas del programa",
          "El código no cumple una regla del proyecto (por ejemplo, archivos que no deben subirse a GitHub). "
          "No es un problema de los datos.", AVISO_PROGRAMA),
    "6b": ("Prueba interna: ventas incompletas",
           "La regla que detecta días sin venta no da el resultado esperado. No es un problema de los datos.", AVISO_PROGRAMA),
    "7": ("Prueba interna: festivos",
          "El cálculo de los festivos de Colombia no da el resultado esperado. No es un problema de los datos.", AVISO_PROGRAMA),
    "8": ("Render en el navegador",
          "Un informe no se dibuja bien en Chrome/Edge (error de JavaScript): el gerente vería la página en blanco "
          "o incompleta.", "Vuelva a correr el .bat (a veces es el navegador actualizándose). Si se repite, "
          + AVISO_PROGRAMA[0].lower() + AVISO_PROGRAMA[1:]),
    "9": ("Prueba interna: revisión de archivos",
          "La revisión automática de los archivos no detecta los casos de prueba. No es un problema de los datos.",
          AVISO_PROGRAMA),
}


def leer_estado(nombre):
    ruta = ESTADO / (nombre + ".json")
    if not ruta.exists():
        return None
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except ValueError:
        return None


def guardar_estado(nombre, datos):
    """Lo usan generar.py, revisar_datos.py y tests/probar.py para dejar su resultado."""
    ESTADO.mkdir(parents=True, exist_ok=True)
    (ESTADO / (nombre + ".json")).write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")


def nombre_mes(am):
    return MESES[int(am[5:7]) - 1] + " " + am[:4]


def explicar_excepcion(tipo, mensaje):
    if tipo == "KeyboardInterrupt":
        return "Se canceló (se cerró o se presionó Ctrl+C)."
    if tipo == "PermissionError":
        return "Un archivo está abierto en otro programa (por ejemplo Excel o el navegador) y no se pudo usar: " + mensaje
    if tipo == "KeyError":
        return "Falta un dato o una columna esperada (" + mensaje + "): puede que un archivo no sea el export de siempre."
    if tipo == "MemoryError":
        return "El equipo se quedó sin memoria. Cierre otros programas y vuelva a intentar."
    if tipo in ("FileNotFoundError",):
        return "No se encontró un archivo: " + mensaje
    return "Error interno de Python (" + tipo + ": " + mensaje + ")."


# ------------------------------------------------------------------ contenido
def armar(modo, resultado, paso):
    """Devuelve (color, titulo, [(estilo, texto)]) con estilo en titulo2|num|texto|sub|aviso|ok|sep."""
    rev = leer_estado("revision") or {}
    gen = leer_estado("generar") or {}
    pru = leer_estado("pruebas") or {}
    lineas = []
    problemas = []  # (titulo, problema, que hacer)

    if resultado == "error":
        if paso == "revision":
            for e in rev.get("errores", []):
                problemas.append((e["archivo"], e["problema"], e["accion"]))
            if rev.get("fallo_interno"):
                problemas.append(("Revisión de archivos", explicar_excepcion(*rev["fallo_interno"]), AVISO_PROGRAMA))
            if not problemas:
                problemas.append(("Revisión de archivos", "La revisión de los archivos se detuvo sin terminar.",
                                  "Revise los mensajes de arriba. " + AVISO_PROGRAMA))
        elif paso == "generar":
            if gen.get("error"):
                tipo, mensaje = gen["error"]
                etapa = gen.get("etapa", "")
                problemas.append(("Cálculo de los informes" + (" (" + etapa + ")" if etapa else ""),
                                  explicar_excepcion(tipo, mensaje),
                                  "Si se canceló, vuelva a correr el .bat." if tipo == "KeyboardInterrupt" else
                                  "Si acaba de agregar o reemplazar archivos de ese mes, confirme que sean los exports "
                                  "correctos. Si están bien, " + AVISO_PROGRAMA[0].lower() + AVISO_PROGRAMA[1:]))
            elif gen.get("mensaje"):
                problemas.append(("Cálculo de los informes", gen["mensaje"], gen.get("accion", AVISO_PROGRAMA)))
            else:
                problemas.append(("Cálculo de los informes", "El cálculo se detuvo con un error.",
                                  "Revise los mensajes de arriba. " + AVISO_PROGRAMA))
        elif paso == "pruebas":
            if pru.get("error"):
                problemas.append(("Pruebas de los informes", "Las pruebas se detuvieron por un error interno: "
                                  + explicar_excepcion(*pru["error"]), AVISO_PROGRAMA))
            grupos = {}
            for f in pru.get("fallas", []):
                grupos.setdefault(f["seccion"], []).append(f["nombre"])
            for sec, nombres in grupos.items():
                titulo, que, hacer = SECCIONES.get(sec, ("Pruebas", "Falló una prueba del programa.", AVISO_PROGRAMA))
                lista = "; ".join(nombres[:4]) + (" (y " + str(len(nombres) - 4) + " más)" if len(nombres) > 4 else "")
                problemas.append(("Prueba que falló: " + titulo, que + " Pruebas: " + lista + ".", hacer))
            if not problemas:
                problemas.append(("Pruebas de los informes", "Las pruebas no terminaron.",
                                  "Revise los mensajes de arriba. " + AVISO_PROGRAMA))
        elif paso == "commit":
            problemas.append(("Guardar en git", "Los informes se generaron y probaron, pero no se pudieron guardar en git (commit).",
                              "Cierre otros programas que usen la carpeta (por ejemplo GitHub Desktop) y vuelva a correr. "
                              "Si se repite, " + AVISO_PROGRAMA[0].lower() + AVISO_PROGRAMA[1:]))
        elif paso == "push":
            problemas.append(("Subir a GitHub", "Los informes quedaron listos y guardados en este equipo, pero no se pudieron "
                              "subir a GitHub.", "Revise la conexión a internet y que este equipo siga con acceso a la cuenta "
                              "de GitHub. Luego vuelva a correr el .bat: sube también lo pendiente."))
        else:
            problemas.append(("Error", "El proceso se detuvo.", "Revise los mensajes de arriba. " + AVISO_PROGRAMA))
    elif resultado == "sin_remoto":
        problemas.append(("Sin repositorio de GitHub", "No hay repositorio remoto configurado: los informes quedaron en la "
                          "carpeta docs pero no se subieron.", AVISO_PROGRAMA))

    if problemas:
        color = "rojo"
        titulo = "NO SE PUBLICÓ" if modo == "publicar" else "NO SE GENERARON LOS INFORMES"
        if paso == "push" or resultado == "sin_remoto":
            lineas.append(("texto", "Los informes están listos en este equipo, pero el gerente todavía NO los ve."))
        elif modo == "publicar":
            lineas.append(("texto", "No se cambió nada en la página publicada: el gerente sigue viendo la versión anterior."))
        lineas.append(("titulo2", "QUÉ ESTÁ MAL Y QUÉ HACER"))
        for i, (t, p, h) in enumerate(problemas, 1):
            lineas.append(("num", str(i) + ". " + t))
            lineas.append(("sub", "Problema: " + p))
            lineas.append(("sub", "Qué hacer: " + h))
        if paso == "revision":
            lineas.append(("nota", "Después de corregir, vuelva a hacer doble clic en el .bat."))
    else:
        meses = sorted(r.stem for r in (L.RAIZ / "historico").glob("????-??.json"))
        incluidos = ", ".join(nombre_mes(m) for m in meses)
        if resultado == "sin_cambios":
            color, titulo = "verde", "SIN CAMBIOS: YA ESTABA PUBLICADO"
            lineas.append(("ok", "Los informes publicados ya están al día. Meses incluidos: " + incluidos + "."))
        elif modo == "publicar":
            color, titulo = "verde", "PUBLICADO CORRECTAMENTE"
            lineas.append(("ok", "Meses incluidos: " + incluidos + "."))
            lineas.append(("ok", "Link: " + LINK))
            lineas.append(("texto", "GitHub Pages tarda 1 o 2 minutos en mostrar la versión nueva."))
        else:
            color, titulo = "verde", "INFORMES GENERADOS (SOLO EN ESTE EQUIPO)"
            lineas.append(("ok", "Meses incluidos: " + incluidos + "."))
            lineas.append(("texto", "Se abren en el navegador sin clave. No se publicó nada."))

    avisos = rev.get("avisos", [])
    if avisos:
        lineas.append(("titulo2a", "AVISOS" + (" (se publicó igual)" if modo == "publicar" and not problemas else
                                               " (no impiden publicar)")))
        for a in avisos:
            lineas.append(("aviso", "- " + a["texto"]))
            if a.get("accion"):
                lineas.append(("aviso_sub", "Qué hacer: " + a["accion"]))
    elif not rev and not problemas:
        lineas.append(("texto", "(No se corrió la revisión de archivos.)"))
    return color, titulo, lineas


# ------------------------------------------------------------------ dibujo
def _envolver(texto, sangria):
    return textwrap.wrap(texto, ANCHO - 2 - len(sangria), break_long_words=True, break_on_hyphens=False) or [""]


def dibujar(color, titulo, lineas, con_color):
    def c(nombre, t):
        return COLOR[nombre] + t + COLOR["fin"] if con_color else t

    marco = "=" * ANCHO
    salida = [c("t_" + color, marco)]
    grande = " ".join(titulo)  # letras espaciadas: título grande
    banda = [" " * ANCHO, grande.center(ANCHO) if len(grande) <= ANCHO else titulo.center(ANCHO), " " * ANCHO]
    for b in banda:
        salida.append(c(color, b) if con_color else ("#" + b[1:-1] + "#" if b.strip() else "#" * ANCHO))
    salida.append(c("t_" + color, marco))
    for estilo, texto in lineas:
        if estilo in ("titulo2", "titulo2a"):
            salida.append("")
            salida.append(c("t_amarillo" if estilo == "titulo2a" else "t_" + color, "  " + texto))
            continue
        sangria = "     " if estilo == "sub" else "  "
        if estilo in ("num", "nota"):
            salida.append("")
        partes = _envolver(texto, "    " if estilo in ("aviso", "aviso_sub") else sangria)
        for i, p in enumerate(partes):
            pre = "    " if estilo == "aviso_sub" or (estilo == "aviso" and i > 0) else sangria
            t = pre + p
            if estilo == "num":
                t = c("t_" + color, t)
            elif estilo in ("aviso", "aviso_sub"):
                t = c("t_amarillo", t)
            elif estilo == "ok":
                t = c("t_verde", t)
            salida.append(t)
    salida.append("")
    salida.append(c("t_" + color, marco))
    return "\n".join(salida)


def activar_ansi():
    """Activa los colores ANSI en la consola de Windows 10/11 (conhost y Windows Terminal)."""
    if not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return True
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-11)
        modo = ctypes.c_uint32()
        if not k.GetConsoleMode(h, ctypes.byref(modo)):
            return False
        return bool(k.SetConsoleMode(h, modo.value | 0x0004))
    except Exception:  # noqa: BLE001
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inicio", action="store_true")
    ap.add_argument("--modo", choices=["publicar", "local"], default="publicar")
    ap.add_argument("--resultado", choices=["ok", "error", "sin_cambios", "sin_remoto"], default="ok")
    ap.add_argument("--paso", default="")
    args = ap.parse_args()
    if args.inicio:
        for r in ESTADO.glob("*.json") if ESTADO.exists() else []:
            r.unlink()
        return 0
    color, titulo, lineas = armar(args.modo, args.resultado, args.paso)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    print("")
    print(dibujar(color, titulo, lineas, activar_ansi()))
    cab = ("Resultado de " + ("generar_y_publicar.bat" if args.modo == "publicar" else "revisar_local.bat") + " · "
           + dt.datetime.now().strftime("%d/%m/%Y %H:%M"))
    ARCHIVO.write_text(cab + "\n" + dibujar(color, titulo, lineas, False) + "\n", encoding="utf-8-sig")
    print("(Este resumen quedó guardado en ultimo_resultado.txt)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

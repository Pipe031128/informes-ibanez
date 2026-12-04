"""Cifrado de los informes con clave (mismo esquema que StatiCrypt, sin depender de Node).

- Llave = PBKDF2-SHA256(clave, sal, 600.000 iteraciones), 32 bytes.
- Cada HTML se cifra con AES-256-GCM (IV aleatorio de 12 bytes).
- La página publicada solo trae el texto cifrado y un formulario: el navegador
  deriva la llave con WebCrypto, descifra y muestra el informe.
- La llave derivada se guarda en sessionStorage (o localStorage si el usuario marca
  "Recordar") para no pedir la clave en cada informe. La clave nunca se guarda en disco
  ni en el repositorio.
"""
import base64
import hashlib
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ITERACIONES = 600000


def b64(b):
    return base64.b64encode(b).decode("ascii")


def derivar_llave(clave, sal):
    return hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, ITERACIONES, 32)


def cifrar(html, llave, sal):
    iv = os.urandom(12)
    ct = AESGCM(llave).encrypt(iv, html.encode("utf-8"), None)
    return {"sal": b64(sal), "iv": b64(iv), "ct": b64(ct), "it": ITERACIONES}


def descifrar(paquete, clave):
    """Solo para pruebas: devuelve el HTML original."""
    sal = base64.b64decode(paquete["sal"])
    llave = derivar_llave(clave, sal)
    return AESGCM(llave).decrypt(base64.b64decode(paquete["iv"]), base64.b64decode(paquete["ct"]), None).decode("utf-8")


PAGINA_JS = r"""
(function () {
  "use strict";
  var P = JSON.parse(document.getElementById("cifrado").textContent);
  var CLAVE_ALM = "ibanez_llave_" + P.sal;
  function bytes(b64) { var s = atob(b64), a = new Uint8Array(s.length); for (var i = 0; i < s.length; i++) { a[i] = s.charCodeAt(i); } return a; }
  function aB64(buf) { var a = new Uint8Array(buf), s = ""; for (var i = 0; i < a.length; i++) { s += String.fromCharCode(a[i]); } return btoa(s); }
  function leer(k) { try { return sessionStorage.getItem(k) || localStorage.getItem(k); } catch (e) { return null; } }
  function guardar(k, v, recordar) {
    try { sessionStorage.setItem(k, v); if (recordar) { localStorage.setItem(k, v); } } catch (e) { /* sin almacenamiento */ }
  }
  function borrar(k) { try { sessionStorage.removeItem(k); localStorage.removeItem(k); } catch (e) { /* nada */ } }
  function abrir(llaveCruda) {
    return crypto.subtle.importKey("raw", llaveCruda, "AES-GCM", false, ["decrypt"]).then(function (k) {
      return crypto.subtle.decrypt({ name: "AES-GCM", iv: bytes(P.iv) }, k, bytes(P.ct));
    }).then(function (plano) {
      var html = new TextDecoder().decode(plano);
      // Reemplazar la página solo cuando terminó de cargar: si document.open() corre mientras el
      // navegador aún procesa esta página (llave guardada), el informe queda dentro del <body> de la
      // página de clave, con su display:flex centrado, y se ve corrido a la derecha.
      return cuandoCargue().then(function () {
        document.open(); document.write(html); document.close();
      });
    });
  }
  function cuandoCargue() {
    return new Promise(function (ok) {
      if (document.readyState === "complete") { setTimeout(ok, 0); } else { window.addEventListener("load", function () { setTimeout(ok, 0); }); }
    });
  }
  function derivar(clave) {
    return crypto.subtle.importKey("raw", new TextEncoder().encode(clave), "PBKDF2", false, ["deriveBits"]).then(function (base) {
      return crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt: bytes(P.sal), iterations: P.it }, base, 256);
    });
  }
  var form = document.getElementById("form"), msg = document.getElementById("msg"), btn = document.getElementById("btn");
  if (!window.crypto || !crypto.subtle) {
    msg.textContent = "Este navegador no permite abrir el informe. Use Chrome, Edge o Firefox actualizados.";
    btn.disabled = true;
    return;
  }
  var guardada = leer(CLAVE_ALM);
  if (guardada) {
    abrir(bytes(guardada)).catch(function () { borrar(CLAVE_ALM); document.body.className = ""; });
  } else { document.body.className = ""; }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var clave = document.getElementById("clave").value, recordar = document.getElementById("recordar").checked;
    msg.textContent = "Abriendo…"; btn.disabled = true;
    derivar(clave).then(function (bits) {
      return abrir(bits).then(function () { guardar(CLAVE_ALM, aB64(bits), recordar); });
    }).catch(function () {
      msg.textContent = "Clave incorrecta."; btn.disabled = false;
    });
  });
})();
"""

PAGINA_CSS = """
:root { color-scheme: light dark; --bg: #f4f3ef; --card: #fcfcfb; --text: #0b0b0b; --muted: #52514e; --border: #dcdad3; --accent: #1c5cab; }
@media (prefers-color-scheme: dark) { :root { --bg: #121211; --card: #1a1a19; --text: #f0efec; --muted: #c3c2b7; --border: #363532; --accent: #6da7ec; } }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center; background: var(--bg); color: var(--text);
  font: 15px/1.45 "Segoe UI", system-ui, -apple-system, Roboto, Arial, sans-serif; padding: 16px; }
body.cargando form { visibility: hidden; }
form { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 24px; width: 100%; max-width: 360px; }
h1 { font-size: 18px; margin: 0 0 4px; } p { color: var(--muted); margin: 0 0 16px; font-size: 13.5px; }
input[type=password] { width: 100%; font: inherit; padding: 9px 10px; border: 1px solid var(--border); border-radius: 8px; background: var(--bg); color: var(--text); }
label.rec { display: flex; gap: 6px; align-items: center; font-size: 13px; color: var(--muted); margin: 10px 0 14px; }
button { width: 100%; font: inherit; font-weight: 600; padding: 9px; border: 0; border-radius: 8px; background: var(--accent); color: #fff; cursor: pointer; }
button:disabled { opacity: .6; cursor: default; }
#msg { min-height: 20px; margin-top: 10px; font-size: 13px; color: #c62828; }
"""


def pagina_cifrada(titulo, paquete):
    datos = json.dumps(paquete)
    return ("<!doctype html>\n<html lang=\"es\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<meta name=\"robots\" content=\"noindex, nofollow\">\n"
            "<title>" + titulo + "</title>\n<style>" + PAGINA_CSS + "</style>\n</head>\n"
            "<body class=\"cargando\">\n"
            "<form id=\"form\" autocomplete=\"off\">\n"
            "<h1>" + titulo + "</h1>\n<p>Informe protegido. Escriba la clave para abrirlo.</p>\n"
            "<input type=\"password\" id=\"clave\" placeholder=\"Clave\" aria-label=\"Clave\" required autofocus>\n"
            "<label class=\"rec\"><input type=\"checkbox\" id=\"recordar\"> Recordar en este navegador</label>\n"
            "<button id=\"btn\" type=\"submit\">Abrir informe</button>\n<div id=\"msg\" role=\"alert\"></div>\n"
            "</form>\n"
            "<script type=\"application/json\" id=\"cifrado\">" + datos + "</script>\n"
            "<script>" + PAGINA_JS + "</script>\n</body>\n</html>\n")

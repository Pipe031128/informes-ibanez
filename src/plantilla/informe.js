/* Informe mensual Los Ibáñez. Los datos vienen en <script type="application/json" id="datos">. */
(function () {
  "use strict";
  window.addEventListener("error", function (e) {
    var b = document.getElementById("errores");
    if (b) { b.style.display = "block"; b.textContent += "Error: " + e.message + " (línea " + e.lineno + ")\n"; }
  });

  var D = JSON.parse(document.getElementById("datos").textContent);
  var MESES = Object.keys(D.meses).sort();
  var NOMBRE_MES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
    "septiembre", "octubre", "noviembre", "diciembre"];
  var DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"];
  var DIAS2 = ["lu", "ma", "mi", "ju", "vi", "sá", "do"];
  var mesSel = MESES[MESES.length - 1];
  try {
    var guardado = sessionStorage.getItem("ibanez_mes");
    if (guardado && D.meses[guardado]) { mesSel = guardado; }
  } catch (e) { /* sin almacenamiento */ }

  // ------------------------------------------------------------ utilidades
  function el(tag, attrs, hijos) {
    var n = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] === null || attrs[k] === undefined) { return; }
        if (k === "text") { n.textContent = attrs[k]; } else if (k === "html") { n.innerHTML = attrs[k]; } else { n.setAttribute(k, attrs[k]); }
      });
    }
    (hijos || []).forEach(function (h) { if (h) { n.appendChild(typeof h === "string" ? document.createTextNode(h) : h); } });
    return n;
  }
  var nf0 = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 0 });
  var nf1 = new Intl.NumberFormat("es-CO", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  function esNum(v) { return typeof v === "number" && isFinite(v); }
  function pesos(v) { return esNum(v) ? "$ " + nf0.format(v) : "–"; }
  function millones(v) {
    if (!esNum(v)) { return "–"; }
    if (Math.abs(v) >= 1e9) { return "$ " + nf1.format(v / 1e9) + " mil M"; }
    if (Math.abs(v) >= 1e6) { return "$ " + nf1.format(v / 1e6) + " M"; }
    return "$ " + nf0.format(v);
  }
  function pct(v) { return esNum(v) ? nf1.format(v) + " %" : "–"; }
  function num(v) { return esNum(v) ? (Math.abs(v) < 100 && v % 1 !== 0 ? nf1.format(v) : nf0.format(v)) : "–"; }
  function nomMes(m) { var p = m.split("-"); return NOMBRE_MES[parseInt(p[1], 10) - 1] + " " + p[0]; }
  function mesAnterior(m) {
    var p = m.split("-"), a = parseInt(p[0], 10), mm = parseInt(p[1], 10) - 1;
    if (mm === 0) { a -= 1; mm = 12; }
    return a + "-" + (mm < 10 ? "0" : "") + mm;
  }
  function mesSiguiente(m) {
    var p = m.split("-"), a = parseInt(p[0], 10), mm = parseInt(p[1], 10) + 1;
    if (mm === 13) { a += 1; mm = 1; }
    return a + "-" + (mm < 10 ? "0" : "") + mm;
  }
  // eje continuo de meses (del primero al último cargado): los meses sin datos quedan como huecos en las tendencias
  var EJE = [];
  (function () { for (var x = MESES[0]; x <= MESES[MESES.length - 1]; x = mesSiguiente(x)) { EJE.push(x); } })();
  var FALTAN = EJE.filter(function (x) { return !D.meses[x]; });
  function rangoMeses(lista) {
    // ["2026-05", ..., "2026-10"] -> "mayo a octubre 2026" (agrupa meses seguidos)
    var grupos = [], ini = null, prev = null;
    lista.concat([null]).forEach(function (x) {
      if (ini && x === mesSiguiente(prev)) { prev = x; return; }
      if (ini) { grupos.push(ini === prev ? nomMes(ini) : (ini.slice(0, 4) === prev.slice(0, 4) ? nomMes(ini).split(" ")[0] : nomMes(ini)) + " a " + nomMes(prev)); }
      ini = prev = x;
    });
    return grupos.join(", ");
  }
  // "vs mes anterior" es siempre el mes calendario inmediatamente anterior; si no está cargado no se compara
  function M() { return D.meses[mesSel]; }
  function MA() { return D.meses[mesAnterior(mesSel)] || null; }
  function sinAnterior() {
    return mesSel === "2026-04" ? "Primer mes del sistema nuevo: sin mes anterior" : "Sin mes anterior cargado (" + nomMes(mesAnterior(mesSel)) + ")";
  }
  // temporales: sin archivo del mes quedan "pendiente" (no $0) y el costo de personal es parcial
  function temPend(x) {
    if (!x || x.venta_merc === undefined) { return false; }
    return x.tem_pendiente === true || (x.tem_pendiente === undefined && !esNum(x.tem_valor));
  }
  function cpParcial(x) {
    if (!x || x.venta_merc === undefined) { return false; }
    if (x.cp_parcial !== undefined) { return x.cp_parcial === true; }
    return esNum(x.cp_total) && (!esNum(x.tem_valor) || !esNum(x.nom_devengo));
  }
  function marcaCp(x) { return cpParcial(x) ? (temPend(x) ? "parcial (sin temporales)" : "parcial (sin nómina)") : null; }
  // ventas incompletas (un PDV sin registros al final del mes o con días seguidos sin venta):
  // la venta y lo que depende de ella es parcial y no se compara con el mes anterior
  function ventaParc(x) { return !!(x && x.venta_parcial === true); }
  function marcaV(x) { return ventaParc(x) ? "parcial (ventas incompletas)" : null; }
  function unirMarcas(a, b) { return a && b ? a + " · " + b : (a || b); }
  // tarjetas que dependen de la venta: {marca, parcial, antParcial}
  function pv(k, ka) { return { marca: marcaV(k), parcial: ventaParc(k), antParcial: ventaParc(ka) }; }
  // tarjetas de costo de personal que además dependen de la venta (% de la venta, venta por persona)
  function pcv(k, ka) {
    return { marca: unirMarcas(marcaCp(k), marcaV(k)), parcial: cpParcial(k) || ventaParc(k), antParcial: cpParcial(ka) || ventaParc(ka) };
  }
  function avisoVentas(texto, detalle) {
    return el("div", { "class": "aviso alerta", role: "alert" }, [el("b", { text: texto + ". " }),
      document.createTextNode(detalle || "La venta y los indicadores que dependen de ella (utilidad, días de inventario, compras ajustadas / costo de ventas, costo de personal / venta y venta por persona) son parciales y no se comparan con el mes anterior. Revise el export de ventas de SIESA de este mes y vuelva a generar los informes.")]);
  }
  function txtTem(x) { return temPend(x) ? "temporales pendiente" : "temporales " + millones(x.tem_valor); }
  function variacion(a, b) { return esNum(a) && esNum(b) && b !== 0 ? 100 * (a - b) / Math.abs(b) : null; }

  // ------------------------------------------------------------ tooltip
  var tip = el("div", { id: "tip" });
  document.addEventListener("mouseover", function (e) {
    var t = e.target.closest ? e.target.closest("[data-tip]") : null;
    if (t) { tip.textContent = t.getAttribute("data-tip"); tip.style.display = "block"; } else { tip.style.display = "none"; }
  });
  document.addEventListener("mousemove", function (e) {
    if (tip.style.display === "block") {
      var x = e.clientX + 14, y = e.clientY + 14;
      if (x + 290 > window.innerWidth) { x = e.clientX - 290; }
      tip.style.left = x + "px"; tip.style.top = y + "px";
    }
  });

  // ------------------------------------------------------------ KPIs
  // def: {t: título, v: valor, f: formato, ant: valor mes anterior, modo: "pct"|"pts", mejor: "alto"|"bajo", extra: texto,
  //       txt: texto en lugar del valor, marca: aviso bajo el valor, parcial / antParcial: este mes o el anterior incompleto (no se compara)}
  function kpis(defs) {
    var c = el("div", { "class": "kpis" });
    defs.forEach(function (k) {
      var fmt = k.f || millones;
      var d = el("div", { "class": "d" });
      var comparable = Object.prototype.hasOwnProperty.call(k, "ant");  // la tarjeta se compara con el mes anterior
      if (!MA() && comparable) {
        d.textContent = sinAnterior();
      } else if (MA() && comparable && (k.parcial || k.antParcial)) {
        d.textContent = k.parcial ? "Dato incompleto: no se compara con el mes anterior" : "El mes anterior está incompleto: no se compara";
      } else if (MA() && comparable) {
        var dif = null, txt = "";
        if (k.modo === "pts") {
          if (esNum(k.v) && esNum(k.ant)) { dif = k.v - k.ant; txt = (dif >= 0 ? "+" : "") + nf1.format(dif) + " pts"; }
        } else {
          dif = variacion(k.v, k.ant);
          if (dif !== null) { txt = (dif >= 0 ? "+" : "") + nf1.format(dif) + " %"; }
        }
        if (dif !== null) {
          var bueno = k.mejor === "bajo" ? dif < 0 : dif > 0;
          d.appendChild(el("span", { "class": dif === 0 ? "" : (bueno ? "up" : "down"), text: (dif >= 0 ? "▲ " : "▼ ") + txt }));
          d.appendChild(document.createTextNode(" vs " + nomMes(mesAnterior(mesSel)).split(" ")[0]));
        } else { d.textContent = "Sin dato del mes anterior"; }
      }
      if (k.extra) { d.appendChild(el("div", { text: k.extra })); }
      c.appendChild(el("div", { "class": "kpi" + (k.marca ? " parcial" : "") }, [el("div", { "class": "t", text: k.t }),
        el("div", { "class": "v", text: k.txt || fmt(k.v) }),
        k.marca ? el("div", { "class": "marca" }, [el("span", { "class": "chip warn", text: k.marca })]) : null, d]));
    });
    return c;
  }

  // ------------------------------------------------------------ tablas
  // cols: [{k, t, f: "$"|"%"|"n"|"t"|"var"|"pts", w: bool, r: fn(fila)->nodo|texto}]
  function celda(col, fila) {
    var v = fila[col.k];
    if (col.r) { var r = col.r(fila); return typeof r === "string" ? document.createTextNode(r) : r; }
    if (col.f === "$") { return document.createTextNode(pesos(v)); }
    if (col.f === "%") { return document.createTextNode(pct(v)); }
    if (col.f === "n") { return document.createTextNode(num(v)); }
    if (col.f === "var") {
      if (!esNum(v)) { return document.createTextNode("–"); }
      return el("span", { "class": v > 0 ? "up" : (v < 0 ? "down" : ""), text: (v > 0 ? "+" : "") + nf1.format(v) + " %" });
    }
    return document.createTextNode(v === null || v === undefined ? "" : String(v));
  }
  function tabla(cols, filas, opc) {
    opc = opc || {};
    var cont = el("div");
    var datos = filas.slice();
    var herr = el("div", { "class": "herr" });
    var buscar = null;
    if (opc.buscar !== false && filas.length > 12) {
      buscar = el("input", { type: "search", placeholder: "Buscar…", "aria-label": "Buscar en la tabla" });
      herr.appendChild(buscar);
    }
    var cnt = el("span", { "class": "cnt" });
    herr.appendChild(cnt);
    if (opc.extraHerr) { herr.insertBefore(opc.extraHerr, herr.firstChild); }
    cont.appendChild(herr);
    var wrap = el("div", { "class": "tabla-wrap" });
    var t = el("table");
    var trh = el("tr");
    cols.forEach(function (c, i) {
      var esN = c.f === "$" || c.f === "%" || c.f === "n" || c.f === "var";
      trh.appendChild(el("th", { "class": esN ? "n" : null, "data-col": String(i), text: c.t }));
    });
    t.appendChild(el("thead", null, [trh]));
    var tb = el("tbody");
    t.appendChild(tb);
    wrap.appendChild(t);
    cont.appendChild(wrap);
    var orden = { i: -1, dir: 1 };
    function pintar() {
      var q = buscar ? buscar.value.trim().toLowerCase() : "";
      var vis = datos.filter(function (f) {
        if (!q) { return true; }
        return cols.some(function (c) { var v = f[c.k]; return v !== null && v !== undefined && String(v).toLowerCase().indexOf(q) >= 0; });
      });
      if (opc.filtro) { vis = vis.filter(opc.filtro); }
      tb.innerHTML = "";
      // en tablas muy grandes solo se dibujan las primeras opc.max filas (el buscador recorre todas)
      var dibujar = opc.max && vis.length > opc.max ? vis.slice(0, opc.max) : vis;
      dibujar.forEach(function (f) {
        var tr = el("tr");
        cols.forEach(function (c) {
          var esN = c.f === "$" || c.f === "%" || c.f === "n" || c.f === "var";
          var td = el("td", { "class": esN ? "n" : (c.w ? "w" : null) });
          td.appendChild(celda(c, f));
          tr.appendChild(td);
        });
        tb.appendChild(tr);
      });
      if (opc.total) {
        var tt = el("tr", { "class": "total" });
        cols.forEach(function (c, i) {
          var esN = c.f === "$" || c.f === "%" || c.f === "n" || c.f === "var";
          var td = el("td", { "class": esN ? "n" : null });
          var v = opc.total[c.k];
          if (i === 0 && v === undefined) { td.textContent = "Total"; } else if (v !== undefined) { td.appendChild(celda(c, opc.total)); }
          tt.appendChild(td);
        });
        tb.appendChild(tt);
      }
      cnt.textContent = dibujar.length < vis.length
        ? "Se muestran " + nf0.format(dibujar.length) + " de " + nf0.format(vis.length) + " filas: use el buscador, el filtro o el orden de las columnas"
        : nf0.format(vis.length) + (vis.length === 1 ? " fila" : " filas");
    }
    trh.addEventListener("click", function (e) {
      var th = e.target.closest("th");
      if (!th) { return; }
      var i = parseInt(th.getAttribute("data-col"), 10), k = cols[i].k;
      orden.dir = orden.i === i ? -orden.dir : (cols[i].f === "t" || !cols[i].f ? 1 : -1);
      orden.i = i;
      Array.prototype.forEach.call(trh.children, function (h) { h.removeAttribute("data-orden"); });
      th.setAttribute("data-orden", orden.dir === 1 ? "asc" : "desc");
      datos.sort(function (a, b) {
        var x = a[k], y = b[k];
        if (x === null || x === undefined) { return 1; }
        if (y === null || y === undefined) { return -1; }
        if (typeof x === "number" && typeof y === "number") { return (x - y) * orden.dir; }
        return String(x).localeCompare(String(y), "es") * orden.dir;
      });
      pintar();
    });
    if (buscar) { buscar.addEventListener("input", pintar); }
    cont.repintar = pintar;
    pintar();
    return cont;
  }

  // ------------------------------------------------------------ gráficas SVG
  var NS = "http://www.w3.org/2000/svg";
  function s(tag, attrs) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function texto(x, y, t, attrs) { var n = s("text", Object.assign({ x: x, y: y }, attrs || {})); n.textContent = t; return n; }
  function escala(max) {
    if (max <= 0) { return 1; }
    var p = Math.pow(10, Math.floor(Math.log10(max))), m = max / p;
    return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
  }
  function etiquetaCorta(v) {
    if (Math.abs(v) >= 1e9) { return nf1.format(v / 1e9) + " mil M"; }
    if (Math.abs(v) >= 1e6) { return nf0.format(v / 1e6) + " M"; }
    if (Math.abs(v) >= 1e3) { return nf0.format(v / 1e3) + " mil"; }
    return nf0.format(v);
  }
  function leyenda(items) {
    return el("div", { "class": "leyenda" }, items.map(function (it) {
      return el("span", null, [el("i", { style: "background:" + it.c }), it.t]);
    }));
  }
  // barras verticales: puntos [{x: etiqueta, v, c: color, tip}]
  // barras verticales: se dibujan al ancho real del recuadro (y se redibujan si cambia); en pantallas
  // angostas las barras conservan un ancho mínimo y la gráfica se desplaza horizontalmente.
  function barrasV(puntos, opc) {
    opc = opc || {};
    var H = opc.h || 220, izq = 56, der = 10, abajo = 34, arriba = 10, pasoMin = opc.paso || 26;
    var max = escala(Math.max.apply(null, puntos.map(function (p) { return Math.max(0, p.v || 0); }).concat([1])));
    var g = el("div", { "class": "graf" }), dibujado = -1;
    function dibujar(disp) {
      var paso = Math.max(pasoMin, Math.min(80, ((disp || 0) - izq - der) / Math.max(puntos.length, 1)));
      var W = Math.max(Math.round(izq + puntos.length * paso + der), 300);
      var svg = s("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, "class": "ajusta", role: "img", "aria-label": opc.titulo || "gráfica" });
      var alto = H - abajo - arriba, ancho = Math.min(paso - 6, 48);
      for (var i = 0; i <= 4; i++) {
        var y = arriba + alto - alto * i / 4;
        svg.appendChild(s("line", { x1: izq, x2: W - 5, y1: y, y2: y, "class": "rej" }));
        svg.appendChild(texto(izq - 6, y + 4, etiquetaCorta(max * i / 4), { "text-anchor": "end" }));
      }
      puntos.forEach(function (p, i) {
        var h = Math.max(0, (p.v || 0) / max * alto), x = izq + i * paso + (paso - ancho) / 2;
        svg.appendChild(s("rect", { x: x, y: arriba + alto - h, width: ancho, height: h, rx: 3, fill: p.c || "var(--s1)", "data-tip": p.tip || "" }));
        svg.appendChild(texto(x + ancho / 2, H - abajo + 14, p.x, { "text-anchor": "middle" }));
        if (p.x2) { svg.appendChild(texto(x + ancho / 2, H - abajo + 27, p.x2, { "text-anchor": "middle" })); }
      });
      svg.appendChild(s("line", { x1: izq, x2: W - 5, y1: arriba + alto, y2: arriba + alto, "class": "eje" }));
      g.innerHTML = "";
      g.appendChild(svg);
      dibujado = disp;
    }
    dibujar(0);
    if (window.ResizeObserver) {
      new ResizeObserver(function () {
        var disp = Math.floor(g.clientWidth);
        if (disp > 0 && Math.abs(disp - dibujado) >= 2) { dibujar(disp); }
      }).observe(g);
    }
    return g;
  }
  // barras horizontales: filas [{t, v, c, tip, etq}]
  function barrasH(filas, opc) {
    opc = opc || {};
    var izq = opc.izq || 190, W = opc.W || 760, fila = 24, H = filas.length * fila + 10;
    var vals = filas.map(function (f) { return f.v || 0; });
    var max = Math.max.apply(null, vals.concat([0])), min = Math.min.apply(null, vals.concat([0]));
    // si hay negativos se reserva espacio a la izquierda de las barras para su etiqueta,
    // así no se monta sobre el nombre de la categoría
    var reservaNeg = min < 0 ? 64 : 0, x0 = izq + reservaNeg;
    var ancho = W - x0 - 90, rango = (max - min) || 1, cero = x0 + ancho * (-min / rango);
    var svg = s("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": opc.titulo || "gráfica" });
    filas.forEach(function (f, i) {
      var y = 5 + i * fila, w = Math.abs(f.v || 0) / rango * ancho, x = (f.v || 0) >= 0 ? cero : cero - w;
      var etq = f.t.length > 30 ? f.t.slice(0, 29) + "…" : f.t;
      svg.appendChild(texto(izq - 8, y + 15, etq, { "text-anchor": "end" }));
      svg.appendChild(s("rect", { x: x, y: y + 4, width: Math.max(w, 1), height: fila - 8, rx: 3, fill: f.c || "var(--s1)", "data-tip": f.tip || "" }));
      svg.appendChild(texto((f.v || 0) >= 0 ? x + w + 5 : x - 5, y + 15, f.etq || etiquetaCorta(f.v || 0), { "text-anchor": (f.v || 0) >= 0 ? "start" : "end" }));
    });
    svg.appendChild(s("line", { x1: cero, x2: cero, y1: 2, y2: H - 2, "class": "eje" }));
    svg.style.maxWidth = W + "px";
    var g = el("div", { "class": "graf" });
    g.appendChild(svg);
    return g;
  }
  // líneas: series [{n, c, v: [valores por mes]}], meses = eje continuo (EJE). Un mes sin datos (null) deja un
  // hueco: la línea se corta y no une, por ejemplo, abril con noviembre como si fueran seguidos.
  function lineas(series, meses, opc) {
    opc = opc || {};
    if (MESES.length < 2) {
      return el("div", { "class": "aviso", text: "La tendencia se mostrará cuando haya al menos dos meses de datos (hoy solo hay " + nomMes(MESES[0]) + ")." });
    }
    var W = opc.W || 760, H = opc.H || 240, izq = 64, der = 20, arriba = 10, abajo = 30;
    var todos = [];
    series.forEach(function (se) { se.v.forEach(function (v) { if (esNum(v)) { todos.push(v); } }); });
    var maxv = Math.max.apply(null, todos.concat([0])), minv = opc.cero === false ? Math.min.apply(null, todos) : 0;
    var max = opc.cero === false ? maxv + (maxv - minv) * 0.1 + 0.5 : escala(maxv);
    var min = opc.cero === false ? Math.max(0, minv - (maxv - minv) * 0.1 - 0.5) : 0;
    var alto = H - arriba - abajo, ancho = W - izq - der;
    function X(i) { return meses.length === 1 ? izq + ancho / 2 : izq + ancho * i / (meses.length - 1); }
    function Y(v) { return arriba + alto - (v - min) / ((max - min) || 1) * alto; }
    var svg = s("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": opc.titulo || "tendencia" });
    for (var i = 0; i <= 4; i++) {
      var v = min + (max - min) * i / 4, y = Y(v);
      svg.appendChild(s("line", { x1: izq, x2: W - der, y1: y, y2: y, "class": "rej" }));
      svg.appendChild(texto(izq - 6, y + 4, opc.fmtEje ? opc.fmtEje(v) : etiquetaCorta(v), { "text-anchor": "end" }));
    }
    // meses no cargados: franja tenue; etiquetas espaciadas si el eje es largo
    var paso = Math.max(1, Math.ceil(meses.length / Math.max(2, Math.floor(ancho / 52)))), medio = meses.length > 1 ? ancho / (meses.length - 1) / 2 : 0;
    meses.forEach(function (m, i) {
      var falta = !D.meses[m];
      if (falta) {
        svg.appendChild(s("rect", { x: Math.max(izq, X(i) - medio), y: arriba, width: Math.min(W - der, X(i) + medio) - Math.max(izq, X(i) - medio), height: alto,
          "class": "sin-dato", "data-tip": nomMes(m) + "\nSin datos cargados" }));
      }
      if (i % paso === 0 || i === meses.length - 1) {
        svg.appendChild(texto(X(i), H - 10, nomMes(m).slice(0, 3) + " " + m.slice(2, 4), falta ? { "text-anchor": "middle", "class": "sin-dato" } : { "text-anchor": "middle" }));
      }
    });
    series.forEach(function (se) {
      var d = "", previo = false;
      se.v.forEach(function (v, i) {
        if (esNum(v)) { d += (previo ? " L" : (d ? " M" : "M")) + X(i) + " " + Y(v); previo = true; } else { previo = false; }
      });
      if (d) { svg.appendChild(s("path", { d: d, fill: "none", stroke: se.c, "stroke-width": 2 })); }
      se.v.forEach(function (v, i) {
        if (esNum(v)) {
          svg.appendChild(s("circle", { cx: X(i), cy: Y(v), r: 4.5, fill: se.c, stroke: "var(--surface)", "stroke-width": 2,
            "data-tip": se.n + " · " + nomMes(meses[i]) + "\n" + (opc.fmt ? opc.fmt(v) : millones(v)) }));
        }
      });
    });
    svg.style.maxWidth = W + "px";
    var g = el("div", { "class": "graf" });
    g.appendChild(svg);
    if (FALTAN.length) { g.appendChild(el("p", { "class": "nota", text: "Meses sin datos cargados (quedan vacíos en la gráfica): " + rangoMeses(FALTAN) + "." })); }
    return g;
  }
  var COLORES = ["var(--s1)", "var(--s2)", "var(--s3)", "var(--s4)", "var(--s5)", "var(--s6)", "var(--s7)", "var(--s8)"];

  // ------------------------------------------------------------ bloques reutilizables
  function seccion(id, titulo, nota) {
    var sec = el("section", { "class": "bloque", id: id }, [el("h2", { text: titulo })]);
    if (nota) { sec.appendChild(el("p", { "class": "nota", text: nota })); }
    return sec;
  }
  function avisoMes() {
    if (mesSel === "2026-04") {
      return el("div", { "class": "aviso", text: "Abril 2026 es el primer mes completo en el sistema nuevo de SIESA: todavía no hay mes anterior para comparar. La comparación y las tendencias aparecen automáticamente a medida que se agregan meses." });
    }
    return el("div", { "class": "aviso", text: sinAnterior() + ": la comparación \u201cvs mes anterior\u201d solo se hace contra el mes calendario inmediatamente anterior, así que este mes no se compara. Aparecerá cuando se cargue " + nomMes(mesAnterior(mesSel)) + " y se vuelvan a generar los informes." });
  }
  function avisoTemporales(k) {
    return temPend(k) ? el("div", { "class": "aviso", text: "Temporales: pendiente. Falta el archivo de temporales de " + nomMes(mesSel) + ": el costo de personal total, su % de la venta y la venta por persona son parciales (sin temporales). Al agregar el archivo y volver a generar, el mes se recalcula completo." }) : null;
  }

  function graficaDiaria(diario, festivos) {
    var fest = {};
    (festivos || []).forEach(function (f) { fest[f] = true; });
    var pts = diario.map(function (d) {
      var tipo = fest[d.f] ? "Festivo" : (d.dow >= 5 ? (d.dow === 5 ? "Sábado" : "Domingo") : "Entre semana");
      var c = fest[d.f] ? "var(--s7)" : (d.dow >= 5 ? "var(--s2)" : "var(--s1)");
      return { x: String(parseInt(d.f.slice(8), 10)), x2: DIAS2[d.dow], v: d.v, c: c,
        tip: DIAS[d.dow] + " " + d.f.slice(8) + " · " + tipo + "\nVenta: " + pesos(d.v) + (esNum(d.m) ? "\nMargen: " + pct(d.m) : "") };
    });
    var cont = el("div");
    cont.appendChild(leyenda([{ c: "var(--s1)", t: "Entre semana" }, { c: "var(--s2)", t: "Sábado y domingo" }, { c: "var(--s7)", t: "Festivo" }]));
    cont.appendChild(barrasV(pts, { titulo: "Venta diaria" }));
    // promedio por día de la semana
    var acum = [0, 0, 0, 0, 0, 0, 0], n = [0, 0, 0, 0, 0, 0, 0], fv = 0, fn = 0;
    var sinReg = 0;
    diario.forEach(function (d) {
      if (!(d.v > 0)) { sinReg += 1; return; }  // días sin registros (cerrado o ventas incompletas): no bajan el promedio
      if (fest[d.f]) { fv += d.v; fn += 1; return; }
      acum[d.dow] += d.v; n[d.dow] += 1;
    });
    var filas = DIAS.map(function (dn, i) { return { dia: dn, dias: n[i], prom: n[i] ? acum[i] / n[i] : null }; });
    if (fn) { filas.push({ dia: "festivo", dias: fn, prom: fv / fn }); }
    cont.appendChild(el("h3", { text: "Venta promedio por día de la semana" }));
    cont.appendChild(el("p", { "class": "nota", text: "Los festivos se promedian aparte y no entran en su día de la semana." + (sinReg ? " Solo se promedian los días con venta (" + sinReg + (sinReg === 1 ? " día" : " días") + " sin registros)." : "") }));
    cont.appendChild(tabla([{ k: "dia", t: "Día", f: "t" }, { k: "dias", t: "Días con venta", f: "n" }, { k: "prom", t: "Venta promedio", f: "$" }], filas, { buscar: false }));
    return cont;
  }

  function tablaCategorias(cats, inv) {
    var invMap = {};
    if (inv) { inv.categorias.forEach(function (c) { invMap[c.cod] = c; }); }
    var filas = cats.map(function (c) {
      return { nom: c.nom, v: c.v, part: c.part, var_: variacion(c.v, c.v_ant), m: c.m, u: c.u,
        inv: invMap[c.cod] ? invMap[c.cod].inv : null, dias: invMap[c.cod] ? invMap[c.cod].dias : null };
    });
    var cols = [{ k: "nom", t: "Categoría", f: "t" }, { k: "v", t: "Venta", f: "$" }, { k: "part", t: "Part.", f: "%" }];
    if (MA()) { cols.push({ k: "var_", t: "Var. vs mes ant.", f: "var" }); }
    cols.push({ k: "m", t: "Margen", f: "%" }, { k: "u", t: "Utilidad bruta", f: "$" });
    if (inv) { cols.push({ k: "inv", t: "Inventario", f: "$" }, { k: "dias", t: "Días inv.", f: "n" }); }
    return tabla(cols, filas);
  }

  function tablaSubcategorias(subs) {
    var sel = el("select", { "aria-label": "Filtrar por categoría" });
    sel.appendChild(el("option", { value: "", text: "Todas las categorías" }));
    var vistas = {};
    subs.forEach(function (x) { if (!vistas[x.cat]) { vistas[x.cat] = true; sel.appendChild(el("option", { value: x.cat, text: x.cat })); } });
    var t = tabla([{ k: "nom", t: "Subcategoría", f: "t" }, { k: "v", t: "Venta", f: "$" }, { k: "part", t: "Part.", f: "%" },
      { k: "m", t: "Margen", f: "%" }, { k: "u", t: "Utilidad bruta", f: "$" }], subs,
    { extraHerr: sel, filtro: function (f) { return !sel.value || f.cat === sel.value; } });
    sel.addEventListener("change", function () { t.repintar(); });
    return t;
  }

  var COLS_PROD = [{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "v", t: "Venta", f: "$" },
    { k: "q", t: "Cantidad", f: "n" }, { k: "m", t: "Margen", f: "%" }, { k: "u", t: "Utilidad", f: "$" }];

  function tablaAlertas(alertas) {
    return tabla([{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "sub", t: "Subcategoría", f: "t" },
      { k: "v", t: "Venta", f: "$" }, { k: "m", t: "Margen", f: "%" }, { k: "m_sub", t: "Margen subcat.", f: "%" },
      { k: "motivo", t: "Motivo", f: "t", r: function (f) { return el("span", { "class": "chip " + (f.m < 0 ? "bad" : "warn"), text: f.motivo }); } }], alertas);
  }

  function tablaCorrecciones(lista, conPdv) {
    var cols = [];
    if (conPdv) { cols.push({ k: "pdv", t: "PDV", f: "t" }); }
    cols = cols.concat([{ k: "f", t: "Fecha", f: "t" }, { k: "d", t: "Producto", f: "t", w: true },
      { k: "doc_v", t: "Doc. venta", f: "t" }, { k: "q_v", t: "Cant. vendida", f: "n" }, { k: "v_v", t: "Valor venta", f: "$" },
      { k: "doc_a", t: "Doc. anulación", f: "t" }, { k: "q_a", t: "Cant. anulada", f: "n" }, { k: "v_a", t: "Valor anulado", f: "$" },
      { k: "neto_q", t: "Cant. neta", f: "n" }]);
    return tabla(cols, lista, { buscar: false });
  }

  var NOM_AJUSTE = { CAI: "Ajuste por costo (CAI)", ACF: "Ajuste físico (ACF)", CEI: "Entradas directas (CEI)" };
  function tablaAjustesTipos(aj) {
    var filas = ["CEI", "CAI", "ACF"].map(function (t) {
      var x = aj.tipos[t];
      return { tipo: NOM_AJUSTE[t], ent: x.ent, sal: x.sal, neto: x.neto, lineas: x.lineas };
    });
    var tot = { ent: 0, sal: 0, neto: aj.neto, lineas: 0 };
    filas.forEach(function (f) { tot.ent += f.ent || 0; tot.sal += f.sal || 0; tot.lineas += f.lineas || 0; });
    return tabla([{ k: "tipo", t: "Tipo", f: "t" }, { k: "ent", t: "Entradas", f: "$" }, { k: "sal", t: "Salidas", f: "$" },
      { k: "neto", t: "Neto (entradas − salidas)", f: "$" }, { k: "lineas", t: "Líneas", f: "n" }], filas, { buscar: false, total: tot });
  }
  function tablaAjustesProd(top, conPdv) {
    var sel = el("select", { "aria-label": "Filtrar por tipo de ajuste" });
    sel.appendChild(el("option", { value: "", text: "Todos los tipos" }));
    ["CEI", "CAI", "ACF"].forEach(function (t) { sel.appendChild(el("option", { value: t, text: NOM_AJUSTE[t] })); });
    var cols = conPdv ? [{ k: "pdv", t: "PDV", f: "t" }] : [];
    cols = cols.concat([{ k: "tipo", t: "Tipo", f: "t" }, { k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true },
      { k: "q", t: "Cantidad neta", f: "n" }, { k: "ent", t: "Entradas", f: "$" }, { k: "sal", t: "Salidas", f: "$" }, { k: "neto", t: "Neto", f: "$" }]);
    var t = tabla(cols, top, { extraHerr: sel, filtro: function (f) { return !sel.value || f.tipo === sel.value; } });
    sel.addEventListener("change", function () { t.repintar(); });
    return t;
  }

  function tablaAbc(iv) {
    var nomCat = {};
    iv.categorias.forEach(function (c) { nomCat[c.cod] = c.nom; });
    // filas compactas: [ref, producto, cat, existencia, valor, % acumulado, clase]
    var filas = iv.abc_productos.map(function (x) {
      return { ref: x[0], d: x[1], cat: nomCat[x[2]] || x[2], e: x[3], val: x[4], acum: x[5], clase: x[6] };
    });
    var sel = el("select", { "aria-label": "Filtrar por clase" });
    [["", "Todas las clases"], ["A", "Clase A (80 % del valor)"], ["B", "Clase B (siguiente 15 %)"], ["C", "Clase C (último 5 %)"]].forEach(function (o) {
      sel.appendChild(el("option", { value: o[0], text: o[1] }));
    });
    var t = tabla([{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "cat", t: "Categoría", f: "t" },
      { k: "e", t: "Existencia", f: "n" }, { k: "val", t: "Valor", f: "$" }, { k: "acum", t: "% acumulado", f: "%" },
      { k: "clase", t: "Clase", f: "t" }], filas,
    { extraHerr: sel, max: 400, filtro: function (f) { return !sel.value || f.clase === sel.value; } });
    sel.addEventListener("change", function () { t.repintar(); });
    return t;
  }

  function tablaCajas(cajas, ventaTotal) {
    var hayOtros = cajas.some(function (c) { return c.tpv.indexOf("TPV") === 0 && c.o; });
    var filas = cajas.map(function (c) {
      var esTpv = c.tpv.indexOf("TPV") === 0;
      return { tpv: c.tpv, m: esTpv ? c.m : null, f: esTpv ? c.f : null, n: esTpv ? c.n : null, o: esTpv ? c.o : null,
        v: c.v, part: ventaTotal ? 100 * c.v / ventaTotal : null, dias: c.dias };
    });
    var tot = { m: 0, f: 0, n: 0, o: 0, v: 0 };
    filas.forEach(function (f) { ["m", "f", "n", "o", "v"].forEach(function (x) { tot[x] += f[x] || 0; }); });
    tot.part = 100;
    var cols = [{ k: "tpv", t: "Terminal", f: "t" }, { k: "m", t: "Tiquetes POS (M)", f: "$" }, { k: "f", t: "Facturas (F)", f: "$" },
      { k: "n", t: "Notas crédito (N)", f: "$" }];
    if (hayOtros) { cols.push({ k: "o", t: "Otros documentos", f: "$" }); }
    cols.push({ k: "v", t: "Total", f: "$" }, { k: "part", t: "Part.", f: "%" }, { k: "dias", t: "Días con venta", f: "n" });
    var cont = el("div");
    cont.appendChild(el("p", { "class": "nota", text: "El prefijo del documento es letra + PDV + terminal: M13, F13 y N13 son la terminal 3 del PDV 1 (M = tiquetes POS, F = facturas, N = notas crédito). La facturación electrónica (CFE) se hace en la oficina y va aparte. Los documentos de SIESA son consolidados diarios, por eso no se puede calcular el número de clientes ni el ticket promedio." }));
    cont.appendChild(tabla(cols, filas, { buscar: false, total: tot }));
    return cont;
  }

  function trendKpi(campo, fmt, titulo, opc) {
    var serie = EJE.map(function (m) { var x = D.meses[m]; return x ? x.d.kpi[campo] : null; });
    return lineas([{ n: titulo, c: "var(--s1)", v: serie }], EJE, Object.assign({ titulo: titulo, fmt: fmt }, opc || {}));
  }

  // ------------------------------------------------------------ informe por PDV
  function informePdv(main) {
    var m = M(), a = MA(), d = m.d, k = d.kpi, ka = a ? a.d.kpi : {}, e = m.emp;

    // 1. Resumen
    var s1 = seccion("resumen", "Resumen del mes", "Valores sin IVA. El margen excluye carnicería (0046) y panadería (0045), que no tienen costo real en SIESA.");
    if (k.ventas_incompletas) { s1.appendChild(avisoVentas(k.ventas_incompletas)); }
    if (!a) { s1.appendChild(avisoMes()); }
    s1.appendChild(kpis([
      Object.assign({ t: "Venta de mercancía", v: k.venta_merc, ant: ka.venta_merc, extra: "Participación en la empresa: " + pct(100 * k.venta_merc / e.venta_merc) }, pv(k, ka)),
      { t: "Margen bruto", v: k.margen, f: pct, ant: ka.margen, modo: "pts", extra: "Empresa: " + pct(e.margen) },
      Object.assign({ t: "Utilidad bruta", v: k.utilidad, ant: ka.utilidad }, pv(k, ka)),
      Object.assign({ t: "Otros ingresos", v: k.otros_ingresos, ant: ka.otros_ingresos }, pv(k, ka)),
      esNum(k.compras_ajustadas)
        ? { t: "Compras ajustadas por traslados", v: k.compras_ajustadas, ant: ka.compras_ajustadas, extra: "Sin ajustar: " + millones(k.compras_netas) }
        : { t: "Compras netas (sin ajustar)", v: k.compras_netas, ant: ka.compras_netas },
      { t: "Inventario al cierre", v: k.inventario, ant: ka.inventario, mejor: "bajo" },
      Object.assign({ t: "Días de inventario", v: k.dias_inv, f: num, ant: ka.dias_inv, modo: "pts", mejor: "bajo", extra: "Empresa: " + num(e.dias_inv) }, pv(k, ka)),
      { t: "Costo de personal total", v: k.cp_total, ant: ka.cp_total, mejor: "bajo", marca: marcaCp(k), parcial: cpParcial(k), antParcial: cpParcial(ka), extra: "Nómina " + millones(k.nom_devengo) + " + " + txtTem(k) },
      Object.assign({ t: "Costo de personal / venta", v: k.cp_venta, f: pct, ant: ka.cp_venta, modo: "pts", mejor: "bajo", extra: "Solo nómina: " + pct(k.nom_nomina_venta) + " · Empresa: " + pct(e.cp_venta) + (cpParcial(e) || ventaParc(e) ? " (parcial)" : "") }, pcv(k, ka)),
      Object.assign({ t: "Venta por persona", v: k.cp_venta_persona, ant: ka.cp_venta_persona, extra: num(k.nom_empleados) + " empleados + " + (temPend(k) ? "temporales pendiente" : num(k.tem_personas) + " temporales") + " · por empleado: " + millones(k.nom_venta_empleado) }, pcv(k, ka)),
      { t: "Alertas de costo", v: k.alertas_costo, f: num, ant: ka.alertas_costo, mejor: "bajo" },
      { t: "Referencias vendidas", v: k.refs_vendidas, f: num, ant: ka.refs_vendidas }
    ]));
    s1.appendChild(el("h3", { text: "Tendencia mensual" }));
    var g2 = el("div", { "class": "grid2" });
    g2.appendChild(el("div", null, [el("div", { "class": "nota", text: "Venta de mercancía" }), trendKpi("venta_merc", pesos, "Venta de mercancía", { W: 520, H: 220 })]));
    g2.appendChild(el("div", null, [el("div", { "class": "nota", text: "Margen bruto (%)" }), trendKpi("margen", pct, "Margen bruto", { W: 520, H: 220, cero: false, fmtEje: function (v) { return nf1.format(v) + "%"; } })]));
    s1.appendChild(g2);
    main.appendChild(s1);

    // 2. Ventas
    var s2 = seccion("ventas", "Ventas");
    s2.appendChild(el("h3", { text: "Venta diaria" }));
    if (k.ventas_incompletas) { s2.appendChild(avisoVentas(k.ventas_incompletas, "Revise los días sin barra en la gráfica.")); }
    s2.appendChild(graficaDiaria(d.diario, m.festivos));
    s2.appendChild(el("h3", { text: "Venta por caja (terminal)" }));
    s2.appendChild(tablaCajas(d.cajas, k.venta_total));
    s2.appendChild(el("h3", { text: "Venta por categoría" }));
    s2.appendChild(tablaCategorias(d.categorias, d.inventario));
    s2.appendChild(el("h3", { text: "Venta por subcategoría" }));
    s2.appendChild(tablaSubcategorias(d.subcategorias));
    s2.appendChild(el("h3", { text: "Productos más vendidos" }));
    s2.appendChild(tabla(COLS_PROD, d.top_venta));
    if (d.variaciones) {
      var gv = el("div", { "class": "grid2" });
      var cv = [{ k: "d", t: "Producto", f: "t", w: true }, { k: "v_ant", t: "Mes anterior", f: "$" }, { k: "v", t: "Este mes", f: "$" }, { k: "dif", t: "Diferencia", f: "$" }];
      gv.appendChild(el("div", null, [el("h3", { text: "Productos que más subieron" }), tabla(cv, d.variaciones.suben, { buscar: false })]));
      gv.appendChild(el("div", null, [el("h3", { text: "Productos que más bajaron" }), tabla(cv, d.variaciones.bajan, { buscar: false })]));
      s2.appendChild(gv);
    }
    s2.appendChild(el("h3", { text: "Carnicería y panadería (venta sin margen)" }));
    s2.appendChild(el("p", { "class": "nota", text: "Venta de las categorías 0045 y 0046: " + pesos(k.venta_sin_costo) + ". Cuentan en la venta, pero no en el margen, porque no tienen costo real en SIESA." }));
    s2.appendChild(tabla([{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "v", t: "Venta", f: "$" }, { k: "q", t: "Cantidad", f: "n" }], d.carn_pan));
    s2.appendChild(el("h3", { text: "Otros ingresos" }));
    s2.appendChild(el("p", { "class": "nota", text: "Ítems que no son mercancía (no están en el maestro de productos). No suman a la venta de mercancía ni al margen." }));
    s2.appendChild(tabla([{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Concepto", f: "t" }, { k: "n", t: "Líneas", f: "n" }, { k: "v", t: "Valor", f: "$" }], d.otros_ingresos, { buscar: false, total: { v: k.otros_ingresos } }));
    s2.appendChild(el("h3", { text: "Devoluciones" }));
    var dv = d.devoluciones;
    s2.appendChild(kpis([
      { t: "Devoluciones totales", v: dv.total, extra: num(dv.lineas) + " líneas" },
      { t: "Anulaciones en caja (mismo día)", v: dv.anul_caja, extra: num(dv.anul_caja_lineas) + " líneas" },
      { t: "Otras devoluciones", v: dv.otras, extra: num(dv.otras_lineas) + " líneas" }
    ]));
    s2.appendChild(tabla([{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "q", t: "Cantidad", f: "n" }, { k: "v", t: "Valor", f: "$" }], dv.top, { buscar: false }));
    s2.appendChild(el("h3", { text: "Correcciones de digitación (excluidas de las devoluciones)" }));
    s2.appendChild(el("p", { "class": "nota", text: "Ventas con una cantidad anormal que se anularon el mismo día en la misma caja: la anulación es de $ 1 M o más, o de 20 veces o más la cantidad típica del producto. El neto del mes ya está bien; aquí se muestran para revisarlas." }));
    if (m.correcciones.length) { s2.appendChild(tablaCorrecciones(m.correcciones, false)); } else { s2.appendChild(el("p", { "class": "nota", text: "No se detectaron correcciones de digitación este mes." })); }
    main.appendChild(s2);

    // 3. Márgenes
    var s3 = seccion("margenes", "Márgenes", "Margen = (venta sin IVA − costo) / venta sin IVA. No se usa la columna Rentabilidad de SIESA.");
    var cm = d.categorias.filter(function (c) { return esNum(c.m); }).sort(function (x, y) { return y.m - x.m; });
    s3.appendChild(el("h3", { text: "Margen por categoría" }));
    s3.appendChild(barrasH(cm.map(function (c) {
      return { t: c.nom.replace(/^\d+ - /, ""), v: c.m, etq: pct(c.m), c: c.m < 0 ? "var(--s8)" : "var(--s1)", tip: c.nom + "\nMargen: " + pct(c.m) + "\nVenta: " + pesos(c.v) };
    }), { titulo: "Margen por categoría" }));
    s3.appendChild(el("h3", { text: "Productos que más utilidad aportan" }));
    s3.appendChild(tabla(COLS_PROD, d.top_utilidad));
    s3.appendChild(el("h3", { text: "Productos con menor utilidad (incluye pérdidas)" }));
    s3.appendChild(tabla(COLS_PROD, d.menor_utilidad, { buscar: false }));
    s3.appendChild(el("h3", { text: "Alertas: posible costo mal cargado (" + d.alertas_costo.length + ")" }));
    s3.appendChild(el("p", { "class": "nota", text: "Productos con venta mayor a $ 300.000 en el mes y margen negativo, mayor a 40 %, o 15 puntos o más por encima del margen de su subcategoría. Conviene revisar el costo cargado en SIESA." }));
    s3.appendChild(tablaAlertas(d.alertas_costo));
    main.appendChild(s3);

    // 4. Compras
    var s4 = seccion("compras", "Compras y traslados");
    if (!d.compras) { s4.appendChild(el("div", { "class": "aviso", text: "No hay archivo de compras para este mes." })); } else {
      var c = d.compras, tr = c.traslados;
      s4.appendChild(el("div", { "class": "aviso", text: tr
        ? "El 001 Ortiz compra para otros puntos y luego traslada la mercancía. Compras ajustadas = compras netas + traslados recibidos − traslados enviados (al costo promedio). El margen no se afecta, porque el costo queda en el PDV que vende."
        : "No hay archivo de traslados para este mes: las compras se muestran sin ajustar. El 001 Ortiz compra para otros puntos, así que sus compras se ven altas y las de los demás, bajas." }));
      s4.appendChild(kpis([
        { t: "Compras (CEA)", v: c.tipos.CEA, ant: a && a.d.compras ? a.d.compras.tipos.CEA : undefined },
        { t: "Devoluciones a proveedor (CDC)", v: c.tipos.CDC },
        { t: "Ajustes mayor/menor valor (CAV)", v: c.tipos.CAV },
        { t: "Compras netas (sin ajustar)", v: c.neto, ant: ka.compras_netas },
        { t: "Traslados recibidos", v: tr ? tr.recibidos : null, ant: ka.tras_rec },
        { t: "Traslados enviados", v: tr ? tr.enviados : null, ant: ka.tras_env },
        { t: "Compras ajustadas", v: tr ? tr.ajustadas : null, ant: ka.compras_ajustadas, extra: tr ? "" : "Falta el archivo de traslados" },
        Object.assign({ t: "Compras ajustadas / costo de ventas", v: tr ? tr.ajust_costo : null, f: pct, ant: ka.ajust_costo, modo: "pts",
          extra: tr ? "Dato informativo, sin ganado en pie, carnicería ni panadería. Empresa: " + pct(e.ajust_costo) : "" }, pv(k, ka)),
        { t: "Compras de ganado en pie (0043)", v: k.compras_ganado, ant: ka.compras_ganado, extra: "Insumo de la carnicería; incluido en las compras" },
        { t: "Proveedores / documentos", v: c.n_proveedores, f: num, extra: num(c.documentos) + " documentos" }
      ]));
      if (tr) {
        s4.appendChild(el("p", { "class": "nota", text: "Compras ajustadas / costo de ventas: por encima de 100 % el punto recibió más mercancía de la que vendió (el inventario sube); por debajo, vendió de su inventario. Para que sea comparable con el costo de ventas (que no incluye carnicería ni panadería), se calcula sin ganado en pie (0043), panadería (0045) ni carnicería (0046), ni sus traslados; no genera alertas. Las compras netas y ajustadas sí incluyen todas las categorías." }));
        s4.appendChild(el("h3", { text: "Traslados por punto de venta" }));
        var filasTr = tr.por_pdv.slice();
        if (tr.dif_transito && Math.abs(tr.dif_transito) >= 1) {
          filasTr.push({ pdv: "Diferencia: enviado en otro mes o aún en tránsito", rec: null, env: tr.dif_transito, transito: true });
        }
        filasTr.forEach(function (f) { f.neto = f.transito ? null : (f.rec || 0) - (f.env || 0); });
        s4.appendChild(el("p", { "class": "nota", text: "Recibidos: según el registro de entrada de este punto (CTE y CTD), por PDV de origen. Enviados: el documento de salida (CTS) no indica el destino, así que el destino se toma de las entradas registradas por los demás puntos; la diferencia queda en tránsito." }));
        s4.appendChild(tabla([{ k: "pdv", t: "PDV origen / destino", f: "t", w: true }, { k: "rec", t: "Recibido de", f: "$" }, { k: "env", t: "Enviado a", f: "$" }, { k: "neto", t: "Neto", f: "$" }],
          filasTr, { buscar: false, total: { rec: tr.recibidos, env: tr.enviados, neto: tr.neto } }));
        s4.appendChild(el("h3", { text: "Traslados por categoría" }));
        s4.appendChild(tabla([{ k: "nom", t: "Categoría", f: "t" }, { k: "rec", t: "Recibidos", f: "$" }, { k: "env", t: "Enviados", f: "$" }, { k: "neto", t: "Neto", f: "$" }],
          tr.categorias, { total: { rec: tr.recibidos, env: tr.enviados, neto: tr.neto } }));
      }
      s4.appendChild(el("h3", { text: "Compras por proveedor" }));
      s4.appendChild(tabla([{ k: "p", t: "Proveedor", f: "t", w: true }, { k: "cea", t: "Compras (CEA)", f: "$" }, { k: "cdc", t: "Devoluciones (CDC)", f: "$" },
        { k: "cav", t: "Ajustes (CAV)", f: "$" }, { k: "neto", t: "Neto", f: "$" }, { k: "docs", t: "Documentos", f: "n" }], c.proveedores,
      { total: { cea: c.tipos.CEA, cdc: c.tipos.CDC, cav: c.tipos.CAV, neto: c.neto } }));
      if (tr) {
        var trCat = {};
        tr.categorias.forEach(function (x) { trCat[x.nom] = x; });
        var vistas = {};
        var filasCat = c.categorias.map(function (x) {
          var t2 = trCat[x.nom] || { rec: 0, env: 0 };
          vistas[x.nom] = true;
          return { nom: x.nom, neto: x.neto, rec: t2.rec, env: t2.env, aj: x.neto + (t2.rec || 0) - (t2.env || 0) };
        });
        tr.categorias.forEach(function (x) {
          if (!vistas[x.nom]) { filasCat.push({ nom: x.nom, neto: 0, rec: x.rec, env: x.env, aj: (x.rec || 0) - (x.env || 0) }); }
        });
        s4.appendChild(el("h3", { text: "Compras por categoría (netas y ajustadas)" }));
        s4.appendChild(tabla([{ k: "nom", t: "Categoría", f: "t" }, { k: "neto", t: "Compras netas", f: "$" }, { k: "rec", t: "+ Recibidos", f: "$" },
          { k: "env", t: "− Enviados", f: "$" }, { k: "aj", t: "Compras ajustadas", f: "$" }], filasCat,
        { total: { neto: c.neto, rec: tr.recibidos, env: tr.enviados, aj: tr.ajustadas } }));
      } else {
        s4.appendChild(el("h3", { text: "Compras netas por categoría" }));
        s4.appendChild(tabla([{ k: "nom", t: "Categoría", f: "t" }, { k: "neto", t: "Compras netas", f: "$" }], c.categorias));
      }
    }
    main.appendChild(s4);

    // 5. Inventario
    var s5 = seccion("inventario", "Inventario al cierre del mes");
    var iv = d.inventario;
    if (!iv) { s5.appendChild(el("div", { "class": "aviso", text: "No hay archivo de inventario para este mes." })); } else {
      s5.appendChild(el("p", { "class": "nota", text: "Días de inventario = inventario al cierre / costo de ventas del mes × días del mes (sin carnicería ni panadería). La cobertura de un producto son los días que alcanza su existencia al ritmo de venta del mes." }));
      s5.appendChild(kpis([
        { t: "Valor del inventario", v: iv.valor, ant: ka.inventario, mejor: "bajo" },
        Object.assign({ t: "Días de inventario", v: iv.dias_inv, f: num, ant: ka.dias_inv, modo: "pts", mejor: "bajo", extra: "Empresa: " + num(e.dias_inv) }, pv(k, ka)),
        { t: "Referencias con existencia", v: iv.refs, f: num },
        { t: "Sobrestock (> 90 días)", v: iv.sobrestock.valor, extra: num(iv.sobrestock.refs) + " referencias" },
        { t: "Sin venta en el mes", v: iv.sin_venta.valor, extra: num(iv.sin_venta.refs) + " referencias" },
        { t: "Riesgo de quiebre", v: iv.quiebre.refs, f: num, extra: "referencias clave con < 5 días" },
        { t: "Existencias negativas", v: iv.negativas.refs, f: num, extra: pesos(iv.negativas.valor) }
      ]));
      if (D.pdv === "001") { s5.appendChild(el("div", { "class": "aviso", text: "El inventario del 001 incluye mercancía comprada para otros puntos que aún no se ha trasladado; por eso su sobrestock y sus días de inventario pueden verse altos." })); }
      s5.appendChild(el("h3", { text: "Clasificación ABC (Pareto sobre el valor del inventario)" }));
      var abcF = ["A", "B", "C"].map(function (x) { return { c: x, refs: iv.abc[x].refs, valor: iv.abc[x].valor, part: iv.valor ? 100 * iv.abc[x].valor / iv.valor : null }; });
      s5.appendChild(el("p", { "class": "nota", text: "A: referencias que suman el 80 % del valor; B: el siguiente 15 %; C: el 5 % restante." }));
      s5.appendChild(tabla([{ k: "c", t: "Clase", f: "t" }, { k: "refs", t: "Referencias", f: "n" }, { k: "valor", t: "Valor", f: "$" }, { k: "part", t: "Part.", f: "%" }], abcF, { buscar: false }));
      s5.appendChild(el("h3", { text: "Productos por clase ABC" }));
      if (iv.abc_productos) { s5.appendChild(tablaAbc(iv)); } else {
        s5.appendChild(el("p", { "class": "nota", text: "El detalle de productos por clase solo se incluye en los últimos meses, para que el informe no se vuelva pesado. El resumen de arriba sí está completo." }));
      }
      var COLS_INV = [{ k: "ref", t: "Referencia", f: "t" }, { k: "d", t: "Producto", f: "t", w: true }, { k: "e", t: "Existencia", f: "n" },
        { k: "val", t: "Valor", f: "$" }, { k: "q", t: "Vendido en el mes", f: "n" }, { k: "cob", t: "Cobertura (días)", f: "n" }];
      s5.appendChild(el("h3", { text: "Inventario y días por categoría" }));
      s5.appendChild(tabla([{ k: "nom", t: "Categoría", f: "t" }, { k: "inv", t: "Inventario", f: "$" }, { k: "dias", t: "Días inv.", f: "n" }], iv.categorias));
      s5.appendChild(el("h3", { text: "Sobrestock: mayor valor con más de 90 días de cobertura" }));
      s5.appendChild(tabla(COLS_INV, iv.sobrestock.top, { buscar: false }));
      s5.appendChild(el("h3", { text: "Riesgo de quiebre: productos del 80 % de la venta con menos de 5 días" }));
      s5.appendChild(tabla(COLS_INV.concat([{ k: "v", t: "Venta del mes", f: "$" }]), iv.quiebre.top, { buscar: false }));
      s5.appendChild(el("h3", { text: "Inventario sin venta en el mes (mayor valor)" }));
      s5.appendChild(tabla(COLS_INV, iv.sin_venta.top, { buscar: false }));
      s5.appendChild(el("h3", { text: "Existencias negativas" }));
      if (iv.negativas.top.length) { s5.appendChild(tabla(COLS_INV, iv.negativas.top, { buscar: false })); } else { s5.appendChild(el("p", { "class": "nota", text: "No hay existencias negativas." })); }
    }
    main.appendChild(s5);

    // 6. Ajustes de inventario
    var sA = seccion("ajustes", "Ajustes de inventario", "Movimientos que cambian el inventario sin ser compra, venta ni traslado: CAI (ajuste por costo), ACF (ajuste por conteo físico) y CEI (entradas directas). Valores al costo promedio.");
    if (!d.ajustes) { sA.appendChild(el("div", { "class": "aviso", text: "No hay archivo de movimientos de inventario para este mes." })); } else {
      sA.appendChild(tablaAjustesTipos(d.ajustes));
      sA.appendChild(el("h3", { text: "Productos con más movimiento de ajuste" }));
      sA.appendChild(el("p", { "class": "nota", text: "Una entrada directa (CEI) y un ajuste por costo (CAI) del mismo producto y casi el mismo valor suelen ser una corrección: conviene revisarlos juntos." }));
      sA.appendChild(tablaAjustesProd(d.ajustes.top, false));
    }
    main.appendChild(sA);

    // 7. Nómina y temporales
    var s6 = seccion("nomina", "Nómina y temporales", "Datos agregados por cargo y concepto, sin nombres ni cédulas. La nómina es solo lo que trae el archivo de nómina: no incluye aportes del empleador ni provisiones. Los temporales son los pagos de la cuenta 51351001 del mes (débitos − créditos).");
    var n = d.nomina, tm = d.temporales;
    s6.appendChild(kpis([
      { t: "Nómina devengada", v: k.nom_devengo, ant: ka.nom_devengo, mejor: "bajo", extra: num(k.nom_empleados) + " empleados" },
      temPend(k)
        ? { t: "Temporales", txt: "Pendiente", ant: ka.tem_valor, parcial: true, extra: "Falta el archivo de temporales del mes" }
        : { t: "Temporales", v: k.tem_valor, ant: ka.tem_valor, mejor: "bajo", antParcial: temPend(ka), extra: tm ? num(tm.personas) + " personas · " + num(tm.pagos) + " pagos" : "" },
      { t: "Costo de personal total", v: k.cp_total, ant: ka.cp_total, mejor: "bajo", marca: marcaCp(k), parcial: cpParcial(k), antParcial: cpParcial(ka), extra: num(k.cp_personas) + " personas" + (temPend(k) ? " (sin temporales)" : "") },
      Object.assign({ t: "Nómina / venta", v: k.nom_nomina_venta, f: pct, ant: ka.nom_nomina_venta, modo: "pts", mejor: "bajo", extra: "Empresa: " + pct(e.nom_nomina_venta) }, pv(k, ka)),
      Object.assign({ t: "Costo de personal / venta", v: k.cp_venta, f: pct, ant: ka.cp_venta, modo: "pts", mejor: "bajo", extra: "Empresa: " + pct(e.cp_venta) + (cpParcial(e) || ventaParc(e) ? " (parcial)" : "") }, pcv(k, ka)),
      Object.assign({ t: "Venta por empleado (nómina)", v: k.nom_venta_empleado, ant: ka.nom_venta_empleado }, pv(k, ka)),
      Object.assign({ t: "Venta por persona (nómina + temporales)", v: k.cp_venta_persona, ant: ka.cp_venta_persona }, pcv(k, ka))
    ]));
    if (temPend(k)) { s6.insertBefore(avisoTemporales(k), s6.querySelector(".kpis")); }
    if (k.ventas_incompletas) { s6.insertBefore(avisoVentas(k.ventas_incompletas, "El % de la venta y la venta por persona son parciales."), s6.querySelector(".kpis")); }
    if (!n) { s6.appendChild(el("div", { "class": "aviso", text: "No hay archivo de nómina para este mes." })); } else {
      if (D.pdv === "001") { s6.appendChild(el("div", { "class": "aviso", text: "La nómina del 001 incluye el personal administrativo de toda la empresa." })); }
      s6.appendChild(el("h3", { text: "Detalle de la nómina" }));
      s6.appendChild(kpis([
        { t: "Deducciones", v: n.deduccion },
        { t: "Neto pagado", v: n.neto },
        { t: "Horas extra, recargos y dominicales", v: n.extras.valor, extra: num(n.extras.horas) + " horas" }
      ]));
      s6.appendChild(el("h3", { text: "Por cargo" }));
      s6.appendChild(tabla([{ k: "cargo", t: "Cargo", f: "t" }, { k: "emp", t: "Empleados", f: "n" }, { k: "dev", t: "Devengos", f: "$" }, { k: "ded", t: "Deducciones", f: "$" }], n.cargos,
        { buscar: false, total: { emp: n.empleados, dev: n.devengo, ded: n.deduccion } }));
      s6.appendChild(el("h3", { text: "Por concepto" }));
      s6.appendChild(tabla([{ k: "cod", t: "Código", f: "t" }, { k: "desc", t: "Concepto", f: "t" }, { k: "tipo", t: "Tipo", f: "t" },
        { k: "emp", t: "Empleados", f: "n" }, { k: "horas", t: "Horas", f: "n" }, { k: "valor", t: "Valor", f: "$" }], n.conceptos));
    }
    main.appendChild(s6);
  }

  // ------------------------------------------------------------ informe general
  function informeGeneral(main) {
    var m = M(), a = MA(), d = m.d, k = d.kpi, ka = a ? a.d.kpi : {};
    var pdvs = Object.keys(D.pdvs);

    var s1 = seccion("resumen", "Resumen de la empresa", "Valores sin IVA. El margen excluye carnicería (0046) y panadería (0045), que no tienen costo real en SIESA.");
    var inc = m.ventas_incompletas || {};
    Object.keys(inc).forEach(function (p) {
      s1.appendChild(avisoVentas(inc[p] + " (PDV " + p + " " + D.pdvs[p] + ")", "Sus indicadores que dependen de la venta (venta, días de inventario, compras ajustadas / costo de ventas, costo de personal / venta) son parciales, y también los totales de la empresa: no se comparan con el mes anterior. Revise el export de ventas de SIESA y vuelva a generar."));
    });
    if (!a) { s1.appendChild(avisoMes()); }
    s1.appendChild(kpis([
      Object.assign({ t: "Venta de mercancía", v: k.venta_merc, ant: ka.venta_merc }, pv(k, ka)),
      { t: "Margen bruto", v: k.margen, f: pct, ant: ka.margen, modo: "pts" },
      Object.assign({ t: "Utilidad bruta", v: k.utilidad, ant: ka.utilidad }, pv(k, ka)),
      Object.assign({ t: "Otros ingresos", v: k.otros_ingresos, ant: ka.otros_ingresos }, pv(k, ka)),
      { t: "Compras netas", v: k.compras_netas, ant: ka.compras_netas },
      { t: "Inventario al cierre", v: k.inventario, ant: ka.inventario, mejor: "bajo" },
      Object.assign({ t: "Días de inventario", v: k.dias_inv, f: num, ant: ka.dias_inv, modo: "pts", mejor: "bajo" }, pv(k, ka)),
      { t: "Costo de personal total", v: k.cp_total, ant: ka.cp_total, mejor: "bajo", marca: marcaCp(k), parcial: cpParcial(k), antParcial: cpParcial(ka), extra: "Nómina " + millones(k.nom_devengo) + " + " + txtTem(k) },
      Object.assign({ t: "Costo de personal / venta", v: k.cp_venta, f: pct, ant: ka.cp_venta, modo: "pts", mejor: "bajo", extra: "Solo nómina: " + pct(k.nom_nomina_venta) }, pcv(k, ka)),
      Object.assign({ t: "Venta por persona", v: k.cp_venta_persona, ant: ka.cp_venta_persona, extra: num(k.nom_empleados) + " empleados + " + (temPend(k) ? "temporales pendiente" : num(k.tem_personas) + " temporales") }, pcv(k, ka))
    ]));
    if (temPend(k)) { s1.appendChild(avisoTemporales(k)); }
    main.appendChild(s1);

    // Comparativo de PDV (en tres tablas para que quepan todas las columnas)
    var s2 = seccion("puntos", "Comparativo de puntos de venta");
    var filas = pdvs.map(function (p) {
      var x = m.pdv_kpi[p], xa = a ? a.pdv_kpi[p] : null;
      return { pdv: p + " " + D.pdvs[p], v: x.venta_merc, part: 100 * x.venta_merc / k.venta_merc, var_: xa && !ventaParc(x) && !ventaParc(xa) ? variacion(x.venta_merc, xa.venta_merc) : null,
        m: x.margen, u: x.utilidad, oi: x.otros_ingresos, comp: x.compras_netas, rec: x.tras_rec, env: x.tras_env, aj: x.compras_ajustadas,
        ajc: x.ajust_costo, gan: x.compras_ganado, inv: x.inventario, dias: x.dias_inv,
        emp: x.nom_empleados, nom: x.nom_devengo, tp: x.tem_personas, tv: x.tem_valor, cp: x.cp_total, nv: x.nom_nomina_venta,
        cpv: x.cp_venta, ve: x.nom_venta_empleado, vp: x.cp_venta_persona, pend: temPend(x), inc: ventaParc(x) };
    });
    // columna PDV con la marca de ventas incompletas (en las tres tablas del comparativo)
    var colPdv = { k: "pdv", t: "PDV", f: "t", r: function (f) {
      return f.inc ? el("span", null, [f.pdv + " ", el("span", { "class": "chip bad", text: "ventas incompletas" })]) : f.pdv;
    } };
    var colsV = [colPdv, { k: "v", t: "Venta mercancía", f: "$" }, { k: "part", t: "Part.", f: "%" }];
    if (a) { colsV.push({ k: "var_", t: "Var. vs mes ant.", f: "var" }); }
    colsV = colsV.concat([{ k: "m", t: "Margen", f: "%" }, { k: "u", t: "Utilidad bruta", f: "$" }, { k: "oi", t: "Otros ingresos", f: "$" }]);
    s2.appendChild(el("h3", { text: "Ventas y margen" }));
    s2.appendChild(tabla(colsV, filas, { buscar: false, total: { v: k.venta_merc, part: 100, m: k.margen, u: k.utilidad, oi: k.otros_ingresos } }));
    s2.appendChild(el("h3", { text: "Compras, traslados e inventario" }));
    s2.appendChild(tabla([colPdv, { k: "comp", t: "Compras netas", f: "$" }, { k: "rec", t: "Traslados recibidos", f: "$" },
      { k: "env", t: "Traslados enviados", f: "$" }, { k: "aj", t: "Compras ajustadas", f: "$" }, { k: "ajc", t: "Ajustadas / costo ventas", f: "%" },
      { k: "gan", t: "Ganado en pie", f: "$" }, { k: "inv", t: "Inventario", f: "$" }, { k: "dias", t: "Días inv.", f: "n" }], filas,
    { buscar: false, total: { comp: k.compras_netas, rec: k.tras_rec, env: k.tras_env, aj: k.compras_ajustadas, ajc: k.ajust_costo, gan: k.compras_ganado, inv: k.inventario, dias: k.dias_inv } }));
    s2.appendChild(el("p", { "class": "nota", text: "Compras ajustadas = compras netas + traslados recibidos − traslados enviados: corrige que el 001 Ortiz compre para los demás puntos. La relación con el costo de ventas (sin ganado en pie, panadería ni carnicería, ni sus traslados) es solo informativa: por encima de 100 % el punto recibió más de lo que vendió. En la empresa, recibidos y enviados no se cancelan del todo por la mercancía en tránsito entre meses." }));
    s2.appendChild(el("h3", { text: "Personal" }));
    var parc = marcaCp(k) ? " · " + marcaCp(k) : "";
    if (temPend(k)) { s2.appendChild(avisoTemporales(k)); }
    s2.appendChild(tabla([colPdv, { k: "emp", t: "Empleados", f: "n" }, { k: "nom", t: "Nómina devengada", f: "$" },
      { k: "tp", t: "Temporales (personas)", f: "n", r: function (f) { return f.pend ? "pendiente" : num(f.tp); } },
      { k: "tv", t: "Temporales ($)", f: "$", r: function (f) { return f.pend ? "pendiente" : pesos(f.tv); } },
      { k: "cp", t: "Costo de personal" + parc, f: "$" },
      { k: "nv", t: "Nómina / venta", f: "%" }, { k: "cpv", t: "Costo personal / venta" + parc, f: "%" }, { k: "ve", t: "Venta / empleado", f: "$" },
      { k: "vp", t: "Venta / persona" + parc, f: "$" }], filas,
    { buscar: false, total: { emp: k.nom_empleados, nom: k.nom_devengo, tp: k.tem_personas, tv: k.tem_valor, cp: k.cp_total, nv: k.nom_nomina_venta,
      cpv: k.cp_venta, ve: k.nom_venta_empleado, vp: k.cp_venta_persona, pend: temPend(k) } }));
    s2.appendChild(el("p", { "class": "nota", text: "La nómina del 001 incluye el personal administrativo de toda la empresa. En el total de la empresa, una persona temporal que trabajó en varios puntos se cuenta una sola vez." }));
    var g = el("div", { "class": "grid2" });
    g.appendChild(el("div", null, [el("h3", { text: "Venta de mercancía por PDV" }), barrasH(filas.map(function (f) {
      return { t: f.pdv, v: f.v, etq: millones(f.v), tip: f.pdv + "\nVenta: " + pesos(f.v) + "\nParticipación: " + pct(f.part) };
    }), { izq: 120, W: 520 })]));
    g.appendChild(el("div", null, [el("h3", { text: "Margen bruto por PDV" }), barrasH(filas.map(function (f) {
      return { t: f.pdv, v: f.m, etq: pct(f.m), tip: f.pdv + "\nMargen: " + pct(f.m) + "\nUtilidad: " + pesos(f.u) };
    }), { izq: 120, W: 520 })]));
    s2.appendChild(g);
    s2.appendChild(el("h3", { text: "Tendencia de venta por PDV" }));
    if (MESES.length > 1) { s2.appendChild(leyenda(pdvs.map(function (p, i) { return { c: COLORES[i], t: p + " " + D.pdvs[p] }; }))); }
    s2.appendChild(lineas(pdvs.map(function (p, i) {
      return { n: p + " " + D.pdvs[p], c: COLORES[i], v: EJE.map(function (mm) { return D.meses[mm] ? D.meses[mm].pdv_kpi[p].venta_merc : null; }) };
    }), EJE, { titulo: "Venta por PDV", fmt: pesos }));
    s2.appendChild(el("h3", { text: "Tendencia del margen de la empresa" }));
    s2.appendChild(trendKpi("margen", pct, "Margen bruto", { cero: false, fmtEje: function (v) { return nf1.format(v) + "%"; } }));
    main.appendChild(s2);

    var s3 = seccion("ventas", "Ventas de la empresa");
    s3.appendChild(el("h3", { text: "Venta diaria" }));
    s3.appendChild(graficaDiaria(d.diario, m.festivos));
    s3.appendChild(el("h3", { text: "Principales categorías" }));
    s3.appendChild(tablaCategorias(d.categorias.slice(0, 15), null));
    main.appendChild(s3);

    var s4 = seccion("alertas", "Alertas por PDV", "El detalle de cada alerta está en el informe del punto.");
    s4.appendChild(tabla([{ k: "pdv", t: "PDV", f: "t" }, { k: "costo", t: "Posible costo mal cargado", f: "n" }, { k: "quiebre", t: "Riesgo de quiebre", f: "n" },
      { k: "sobre", t: "Sobrestock (refs > 90 días)", f: "n" }, { k: "neg", t: "Existencias negativas", f: "n" }, { k: "corr", t: "Correcciones de digitación", f: "n" }],
    pdvs.map(function (p) {
      var x = m.pdv_kpi[p];
      return { pdv: p + " " + D.pdvs[p], costo: x.alertas_costo, quiebre: x.quiebre, sobre: x.sobrestock, neg: x.negativas, corr: x.correcciones };
    }), { buscar: false }));
    s4.appendChild(el("h3", { text: "Correcciones de digitación detectadas (excluidas de las devoluciones)" }));
    if (m.correcciones.length) { s4.appendChild(tablaCorrecciones(m.correcciones, true)); } else { s4.appendChild(el("p", { "class": "nota", text: "No se detectaron este mes." })); }
    main.appendChild(s4);

    var s5 = seccion("compras", "Compras, ajustes y personal");
    if (d.compras) {
      s5.appendChild(kpis([
        { t: "Compras (CEA)", v: d.compras.tipos.CEA }, { t: "Devoluciones a proveedor (CDC)", v: d.compras.tipos.CDC },
        { t: "Ajustes mayor/menor valor (CAV)", v: d.compras.tipos.CAV }, { t: "Compras netas", v: d.compras.neto, ant: ka.compras_netas },
        { t: "Proveedores", v: d.compras.n_proveedores, f: num }
      ]));
      s5.appendChild(el("h3", { text: "Principales proveedores (empresa)" }));
      s5.appendChild(tabla([{ k: "p", t: "Proveedor", f: "t", w: true }, { k: "cea", t: "Compras (CEA)", f: "$" }, { k: "cdc", t: "Devoluciones (CDC)", f: "$" },
        { k: "cav", t: "Ajustes (CAV)", f: "$" }, { k: "neto", t: "Neto", f: "$" }], d.compras.proveedores.slice(0, 20), { buscar: false }));
      var tre = d.compras.traslados;
      if (tre) {
        s5.appendChild(el("h3", { text: "Traslados entre puntos por categoría (empresa)" }));
        s5.appendChild(tabla([{ k: "nom", t: "Categoría", f: "t" }, { k: "rec", t: "Recibidos", f: "$" }, { k: "env", t: "Enviados", f: "$" }, { k: "neto", t: "Neto (en tránsito)", f: "$" }],
          tre.categorias, { total: { rec: tre.recibidos, env: tre.enviados, neto: tre.neto } }));
      }
    }
    if (d.ajustes) {
      s5.appendChild(el("h3", { text: "Ajustes de inventario" }));
      s5.appendChild(el("p", { "class": "nota", text: "CAI (ajuste por costo), ACF (ajuste físico) y CEI (entradas directas), neto al costo promedio. El detalle por producto está en el informe de cada punto." }));
      s5.appendChild(tablaAjustesTipos(d.ajustes));
      s5.appendChild(tabla([{ k: "pdv", t: "PDV", f: "t" }, { k: "cei", t: "Entradas directas (CEI)", f: "$" }, { k: "cai", t: "Ajuste por costo (CAI)", f: "$" },
        { k: "acf", t: "Ajuste físico (ACF)", f: "$" }, { k: "neto", t: "Neto", f: "$" }], pdvs.map(function (p) {
        var x = m.pdv_kpi[p];
        return { pdv: p + " " + D.pdvs[p], cei: x.aj_CEI, cai: x.aj_CAI, acf: x.aj_ACF, neto: x.aj_neto };
      }), { buscar: false, total: { cei: k.aj_CEI, cai: k.aj_CAI, acf: k.aj_ACF, neto: k.aj_neto } }));
    }
    if (d.nomina) {
      s5.appendChild(el("h3", { text: "Nómina por cargo (empresa)" }));
      s5.appendChild(el("p", { "class": "nota", text: "Solo lo que trae el archivo de nómina: no incluye aportes del empleador ni provisiones." }));
      s5.appendChild(tabla([{ k: "cargo", t: "Cargo", f: "t" }, { k: "emp", t: "Empleados", f: "n" }, { k: "dev", t: "Devengos", f: "$" }, { k: "ded", t: "Deducciones", f: "$" }],
        d.nomina.cargos, { buscar: false, total: { emp: d.nomina.empleados, dev: d.nomina.devengo, ded: d.nomina.deduccion } }));
    }
    main.appendChild(s5);

    var s6 = seccion("informes", "Informes por punto de venta");
    s6.appendChild(el("div", { "class": "enlaces" }, pdvs.map(function (p) {
      return el("a", { href: "pdv-" + p + ".html", text: p + " · " + D.pdvs[p] });
    })));
    main.appendChild(s6);
  }

  // ------------------------------------------------------------ armado de la página
  function render() {
    var raiz = document.getElementById("app");
    raiz.innerHTML = "";
    var titulo = D.tipo === "general" ? "Informe general · Los Ibáñez" : "PDV " + D.pdv + " " + D.pdvs[D.pdv] + " · Los Ibáñez";
    document.title = titulo + " · " + nomMes(mesSel);
    var sel = el("select", { id: "selMes", "aria-label": "Mes" });
    MESES.slice().reverse().forEach(function (mm) {
      var o = el("option", { value: mm, text: nomMes(mm) });
      if (mm === mesSel) { o.selected = true; }
      sel.appendChild(o);
    });
    var nav = el("select", { id: "selInf", "aria-label": "Ir a otro informe" });
    nav.appendChild(el("option", { value: "general.html", text: "Informe general" }));
    Object.keys(D.pdvs).forEach(function (p) {
      var o = el("option", { value: "pdv-" + p + ".html", text: "PDV " + p + " " + D.pdvs[p] });
      if (D.pdv === p) { o.selected = true; }
      nav.appendChild(o);
    });
    var cab = el("header", { "class": "cab" }, [
      el("div", { "class": "cab-in" }, [
        el("div", null, [el("h1", { text: titulo }), el("div", { "class": "sub", text: "Informe de " + nomMes(mesSel) + " · datos generados el " + M().generado })]),
        el("div", { "class": "ctrl" }, [sel, nav])
      ])
    ]);
    var secciones = D.tipo === "general"
      ? [["resumen", "Resumen"], ["puntos", "Puntos de venta"], ["ventas", "Ventas"], ["alertas", "Alertas"], ["compras", "Compras y personal"], ["informes", "Informes PDV"]]
      : [["resumen", "Resumen"], ["ventas", "Ventas"], ["margenes", "Márgenes"], ["compras", "Compras y traslados"], ["inventario", "Inventario"], ["ajustes", "Ajustes"], ["nomina", "Personal"]];
    var nv = el("nav", { "class": "secc" }, secciones.map(function (x) { return el("a", { href: "#" + x[0], text: x[1] }); }));
    cab.appendChild(nv);
    raiz.appendChild(cab);
    var main = el("main");
    raiz.appendChild(main);
    if (D.tipo === "general") { informeGeneral(main); } else { informePdv(main); }
    raiz.appendChild(el("footer", { text: "Supermercados Los Ibáñez · Fuente: SIESA (ventas, compras, inventario, movimientos de inventario, auxiliar de temporales) y archivos de nómina. Valores en pesos colombianos sin IVA." }));
    sel.addEventListener("change", function () {
      mesSel = sel.value;
      try { sessionStorage.setItem("ibanez_mes", mesSel); } catch (e) { /* sin almacenamiento */ }
      render();
    });
    nav.addEventListener("change", function () { window.location.href = nav.value; });
  }

  document.body.appendChild(tip);
  render();
  document.documentElement.setAttribute("data-listo", "1");
})();

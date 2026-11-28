/* Paris, Taxes — script de las páginas de entrada
   1) Barra de progreso de lectura.
   2) Lateral con "Últimas entradas" y "Más sobre [tema]", que se construye solo
      leyendo las celdas de archivo/index.html (no hay que mantener ninguna lista aparte).

   En cada entrada hace falta:
     <article class="entrada" data-tema="cine"> ...        (tema principal, sin tildes)
     <aside class="lateral" data-archivo="RUTA/archivo/index.html" hidden></aside>
*/
(function () {
  var NOMBRES = {
    diario: "Diario", musica: "Música", cine: "Cine", arte: "Arte",
    social: "Social", politica: "Política", deporte: "Deporte"
  };
  var MAX = 4; // entradas por bloque

  var art = document.querySelector(".entrada");
  if (!art) return;

  function norm(s) {
    return (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  }

  /* ---------- 1) Barra de progreso ---------- */
  var barra = document.createElement("div");
  barra.className = "progreso";
  barra.setAttribute("aria-hidden", "true");
  document.body.appendChild(barra);

  var pendiente = false;
  function pintar() {
    pendiente = false;
    var r = art.getBoundingClientRect();
    // 100 % cuando el final del artículo llega al final de la pantalla
    var total = r.top + window.scrollY + r.height - window.innerHeight;
    var p = total > 0 ? window.scrollY / total : 0;
    barra.style.transform = "scaleX(" + Math.max(0, Math.min(1, p)) + ")";
  }
  function pedir() {
    if (!pendiente) { pendiente = true; requestAnimationFrame(pintar); }
  }
  window.addEventListener("scroll", pedir, { passive: true });
  window.addEventListener("resize", pedir);
  window.addEventListener("load", pedir);
  pintar();

  /* ---------- 2) Lateral ---------- */
  var lateral = document.querySelector(".lateral");
  if (!lateral || !lateral.dataset.archivo || !window.fetch) return;

  var urlArchivo = new URL(lateral.dataset.archivo, location.href);

  function limpia(ruta) {
    return ruta.replace(/index\.html$/, "").replace(/\/+$/, "");
  }

  // "01.10.26" -> número ordenable (aaaammdd)
  function clave(fecha) {
    var m = /(\d{1,2})\.(\d{1,2})\.(\d{2,4})/.exec(fecha || "");
    if (!m) return 0;
    var y = +m[3];
    if (y < 100) y += 2000;
    return y * 10000 + (+m[2]) * 100 + (+m[1]);
  }

  function bloque(titulo, lista, hrefTodo) {
    var s = document.createElement("section");
    s.className = "lateral-bloque";

    var h = document.createElement("h2");
    h.className = "lateral-titulo meta muted";
    h.textContent = titulo;
    s.appendChild(h);

    var ul = document.createElement("ul");
    ul.className = "lateral-lista";
    lista.forEach(function (it) {
      var li = document.createElement("li");
      var a = document.createElement("a");
      a.href = it.url;
      var f = document.createElement("span");
      f.className = "meta muted";
      f.textContent = it.fecha;
      var n = document.createElement("span");
      n.className = "lateral-nombre";
      n.textContent = it.titulo;
      a.appendChild(f);
      a.appendChild(n);
      li.appendChild(a);
      ul.appendChild(li);
    });
    s.appendChild(ul);

    var todo = document.createElement("a");
    todo.className = "lateral-todo meta muted";
    todo.href = hrefTodo;
    todo.textContent = "Ver todo →";
    s.appendChild(todo);
    return s;
  }

  fetch(urlArchivo.href)
    .then(function (r) { return r.ok ? r.text() : Promise.reject(); })
    .then(function (texto) {
      var doc = new DOMParser().parseFromString(texto, "text/html");
      var aqui = limpia(location.pathname);

      var items = Array.prototype.map.call(doc.querySelectorAll("a.cell"), function (a) {
        var url = new URL(a.getAttribute("href"), urlArchivo.href);
        var h2 = a.querySelector("h2");
        var f = a.querySelector(".muted");
        return {
          url: url.href,
          ruta: limpia(url.pathname),
          titulo: h2 ? h2.textContent.trim() : "",
          fecha: f ? f.textContent.trim() : "",
          temas: norm(a.getAttribute("data-temas")).split(/\s+/).filter(Boolean)
        };
      }).filter(function (it) {
        return it.titulo && it.ruta !== aqui; // fuera la entrada actual
      });

      items.sort(function (a, b) { return clave(b.fecha) - clave(a.fecha); });

      var tema = norm((art.dataset.tema || "").split(/\s+/)[0]);
      var ultimas = items.slice(0, MAX);
      var delTema = tema ? items.filter(function (it) { return it.temas.indexOf(tema) > -1; }).slice(0, MAX) : [];

      if (ultimas.length) {
        lateral.appendChild(bloque("Últimas entradas", ultimas, urlArchivo.href));
      }
      if (delTema.length) {
        var u = new URL(urlArchivo.href);
        u.search = "?tema=" + tema;
        lateral.appendChild(bloque("Más sobre " + (NOMBRES[tema] || tema), delTema, u.href));
      }
      if (lateral.children.length) lateral.hidden = false;
    })
    .catch(function () { /* sin archivo (p. ej. abriendo el HTML sin servidor): el lateral no se muestra */ });
})();

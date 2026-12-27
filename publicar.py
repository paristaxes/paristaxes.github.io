#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
publicar.py · Mini-aplicación local para publicar artículos en Paris, Taxes

Cómo se usa: doble clic en publicar.command (o `python3 publicar.py` en la
Terminal). Se abre un formulario en el navegador. Todo funciona en tu Mac,
no se instala nada y no sale a internet salvo el `git push` final.

Cada artículo tiene: TEMA (Cultura), SUBTEMA (Cine), GÉNERO (Crítica) y,
si quieres, pertenece a una SERIE.

Al publicar un artículo:
  1. Crea articulos/NNN/ con su index.html (foto a pantalla completa con el título
     encima, y debajo el texto) y post.jpg.
  2. Reconstruye la portada: 1 grande, 3 medianos y el resto sin foto (hasta
     PORTADA_MAX artículos), y actualiza el contador "(NN)".
  3. Añade el artículo arriba del todo en archivo/index.html y su contador.
  4. Si el tema es nuevo, lo activa en Temas (posición, foto y cables).
  5. Si lo metes en una serie nueva, crea la serie (con la foto del artículo).
  6. git add + commit + push, solo de los archivos que ha tocado.

La pestaña «Series» sirve para crear series y decidir qué artículos ya
publicados contienen.

El botón «Top» del formulario sirve para listas de canciones, álbumes y EPs:
una tarjeta por entrada (número, artista, título, foto y texto). Necesita que
estilo.css incluya el bloque de estilo_tops.css.

Solo usa la biblioteca estándar de Python. Para convertir/reducir la foto usa
`sips`, que ya viene con macOS.
"""

import base64
import datetime
import html
import http.server
import json
import mimetypes
import re
import shutil
import subprocess
import sys
import unicodedata
import webbrowser
from pathlib import Path
from urllib.parse import unquote, urlparse

# =============================================================================
#  CONFIGURACIÓN (lo único que quizá quieras tocar)
# =============================================================================

REPO = Path(__file__).resolve().parent          # carpeta raíz de la web
DOMINIO = "https://paristaxes.xyz"
LUGAR_POR_DEFECTO = "Pl. Jussieu 75005"
PUERTO = 8765
MAX_LADO_FOTO = 2200                            # px del lado largo de post.jpg
MAX_LADO_PORTADA = 900                          # px del lado largo de las portadas de un top
CALIDAD_JPG = 85
PORTADA_MAX = 10                                # artículos que caben en la portada (None = sin límite)

# Cómo se llama la sección de agrupaciones de artículos.
# Si prefieres «Colecciones», cámbialo AQUÍ ANTES de ejecutar migrar.py.
NOMBRE_SERIES = "Series"                        # plural: título de la página y del botón
NOMBRE_SERIE = "Serie"                          # singular: "Serie · Nombre"
CARPETA_SERIES = "series"                       # carpeta de la sección (series/index.html)

# Punto de partida de la clasificación. Aquí solo están las bases: lo que
# publiques con «＋ nuevo…» en el formulario se guarda en los propios archivos
# de la web y se recuerda solo.
#   slug: (Nombre, {slug_subtema: Nombre subtema})
TEMAS_BASE = {
    "cultura":  ("Cultura",  {"cine": "Cine", "musica": "Música"}),
    "sociedad": ("Sociedad", {"costumbres": "Costumbres", "consumo": "Consumo"}),
    "politica": ("Política", {"elecciones": "Elecciones"}),
}
GENEROS_BASE = {
    "ensayo": "Ensayo", "critica": "Crítica", "columna": "Columna",
    "cronica": "Crónica", "reportaje": "Reportaje", "analisis": "Análisis", "top": "Top",
}

FICHERO_LUGAR = Path.home() / ".paristaxes_ultimo_lugar"
NUEVO = "__nuevo__"


class ErrorSitio(Exception):
    """Algo no está como el script espera: se avisa y no se escribe nada."""


# =============================================================================
#  UTILIDADES DE TEXTO
# =============================================================================

def esc(t):
    return html.escape(t, quote=False)


def esc_attr(t):
    return html.escape(t, quote=True)


def inline(t):
    """Escapa y aplica el formato mínimo: **negrita**, *cursiva*, [texto](url)."""
    t = esc(t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<em>\1</em>", t)
    return t


def parrafos(texto):
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").strip()
    bloques = [b.strip() for b in re.split(r"\n\s*\n", texto) if b.strip()]
    salida = []
    for b in bloques:
        b = re.sub(r"\s*\n\s*", " ", b)
        salida.append('        <p style="margin-bottom: 30px;">' + inline(b) + "</p>")
    return "\n\n".join(salida)


def sin_acentos_minus(t):
    t = unicodedata.normalize("NFD", t)
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    return t.strip().lower()


def slugify(t):
    return re.sub(r"[^a-z0-9]+", "-", sin_acentos_minus(t)).strip("-")


def fecha_ddmmaa(iso):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m:
        raise ErrorSitio("La fecha no es válida.")
    return "{}.{}.{}".format(m.group(3), m.group(2), m.group(1)[2:])


# =============================================================================
#  PLANTILLA DEL ARTÍCULO (copiada del 004)
# =============================================================================

def cabecera_meta(it):
    """Fecha + «Subtema / Género», cada uno enlazado a su filtro."""
    return """<div class="entrada-meta meta">
        <span class="muted">{fecha}</span>
        <span><a href="../../archivo/index.html?tema={sub}">{sub_n}</a> <span class="muted">/</span> <a href="../../archivo/index.html?genero={gen}">{gen_n}</a></span>
      </div>""".format(fecha=it["fecha"], sub=it["subtema_slug"], sub_n=esc(it["subtema_nombre"]),
                       gen=it["genero"], gen_n=esc(it["genero_nombre"]))


def bloque_serie(slug, nombre):
    """Línea «Serie · Nombre» al final del artículo (vacía si no hay serie)."""
    if not slug:
        return "<!--serie--><!--/serie-->"
    return ('<!--serie--><p class="entrada-serie meta muted">{} · '
            '<a href="../../archivo/index.html?serie={}">{}</a></p><!--/serie-->').format(
                NOMBRE_SERIE, slug, esc(nombre))


def parrafos_planos(texto):
    """Párrafos sin estilo en línea: los de las entradas de un top los estiliza el CSS."""
    texto = (texto or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    bloques = [b.strip() for b in re.split(r"\n\s*\n", texto) if b.strip()]
    return "\n".join("          <p>{}</p>".format(inline(re.sub(r"\s*\n\s*", " ", b))) for b in bloques)


def normalizar_entradas(crudas):
    """Valida las entradas de un top y decide el nombre de la foto de cada una."""
    if not crudas:
        raise ErrorSitio("Añade al menos una entrada al top.")
    usados, salida = set(), []
    for i, e in enumerate(crudas, start=1):
        titulo = (e.get("titulo") or "").strip()
        if not titulo:
            raise ErrorSitio("La entrada {} no tiene título.".format(i))
        num = (e.get("num") or "").strip()
        foto, mime, archivo = None, None, None
        if e.get("foto"):
            foto = dataurl_a_bytes(e["foto"])
            mime = e["foto"].split(";", 1)[0].replace("data:", "") or "image/jpeg"
            candidato = "{}.jpg".format(num) if re.fullmatch(r"\d{1,3}", num) else ""
            archivo = candidato if candidato and candidato not in usados else "entrada-{:02d}.jpg".format(i)
            usados.add(archivo)
        salida.append({
            "num_txt": num + "." if re.fullmatch(r"\d+", num) else num,
            "artista": (e.get("artista") or "").strip(),
            "titulo": titulo,
            "cancion": bool(e.get("cancion")),
            "pie": (e.get("pie") or "").strip(),
            "texto": e.get("texto") or "",
            "archivo": archivo, "foto_bytes": foto, "foto_mime": mime,
            "foto_nombre": e.get("foto_nombre") or "",
        })
    return salida


def html_top_entrada(e):
    figura = ""
    if e["archivo"]:
        de = " de {}".format(e["artista"]) if e["artista"] else ""
        pie = ('\n            <figcaption class="meta muted">{}</figcaption>'.format(inline(e["pie"]))
               if e["pie"] else "")
        figura = ('          <figure class="top-foto">\n'
                  '            <img src="{}" alt="{}">{}\n'
                  '          </figure>\n').format(
                      e["archivo"], esc_attr("Portada de {}{}".format(e["titulo"], de)), pie)
    numero = '          <p class="top-num">{}</p>\n'.format(esc(e["num_txt"])) if e["num_txt"] else ""
    titulo = "“{}”".format(esc(e["titulo"])) if e["cancion"] else "<em>{}</em>".format(esc(e["titulo"]))
    artista = '<span class="top-artista">{}:</span> '.format(esc(e["artista"])) if e["artista"] else ""
    texto = parrafos_planos(e["texto"])
    return ('        <section class="top-item">\n{}{}          <h2 class="top-titulo">{}{}</h2>\n{}\n'
            '        </section>').format(figura, numero, artista, titulo, texto).replace("\n\n        </section>", "\n        </section>")


def html_top(entradas):
    return "\n\n".join(html_top_entrada(e) for e in entradas)


def cuerpo_articulo(d):
    if d.get("tipo") == "top":
        partes = []
        if (d.get("texto") or "").strip():
            partes.append(parrafos(d["texto"]))
        partes.append(html_top(d["entradas"]))
        return "\n\n".join(partes)
    return parrafos(d["texto"])


def css_tops_presente():
    try:
        return "top-item" in (REPO / "estilo.css").read_text(encoding="utf-8")
    except OSError:
        return False


MARCA_CSS_PORTADA = "/* ---------- Artículo con portada a pantalla completa ---------- */"

CSS_PORTADA_ARTICULO = MARCA_CSS_PORTADA + """
/* La foto del artículo ocupa toda la pantalla, como el vídeo de inicio (reutiliza .hero y .hero-cue) */
.hero img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: cover;
}

/* Velo oscuro muy suave: que el título se lea sobre cualquier foto */
.hero-articulo::after {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(to bottom, rgba(0, 0, 0, 0.34), rgba(0, 0, 0, 0.52));
  pointer-events: none;
}

/* Fecha, etiquetas y título, centrados sobre la foto */
.hero-titulo {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: calc(var(--pad) * 3) var(--pad);
  text-align: center;
  color: #fff;
  text-shadow: 0 1px 28px rgba(0, 0, 0, 0.28);
}

.hero-titulo .entrada-meta {
  margin: 0 0 clamp(14px, 2vw, 22px);
}

.hero-titulo .muted {
  color: rgba(255, 255, 255, 0.72);
}

.hero-titulo h1 {
  width: min(100%, 1040px);
  margin: 0;
  font-size: clamp(34px, 6.4vw, 92px);
  font-weight: 600;
  line-height: 1.04;
  letter-spacing: -0.03em;
  text-wrap: balance;
}

/* Flecha y cabecera: blancas mientras se ve la foto. El modo de mezcla del resto de la web
   solo se lee con fondos muy oscuros o muy claros, y una foto suele tener tonos medios. */
.hero-articulo .hero-cue {
  z-index: 2;
  mix-blend-mode: normal;
  text-shadow: 0 1px 16px rgba(0, 0, 0, 0.35);
}

.site-header.sobre-foto {
  mix-blend-mode: normal;
  text-shadow: 0 1px 16px rgba(0, 0, 0, 0.35);
}

/* El texto empieza justo debajo de la foto */
.entrada-main {
  padding-top: 0;
}

.entrada-main .entrada {
  padding-top: clamp(48px, 8vw, 96px);
}

.entrada-credito {
  margin: 0 0 clamp(24px, 4vw, 36px);
  font-size: 12px;
}
"""

SCRIPT_REVEAL_ARTICULO = """<script>
    // El texto aparece suavemente al llegar a él. Si algo falla, el texto se ve igual.
    (function () {
      var els = document.querySelectorAll(".reveal");
      var mostrar = function () { [].forEach.call(els, function (e) { e.classList.add("in"); }); };
      try {
        if (!("IntersectionObserver" in window)) { mostrar(); return; }
        var io = new IntersectionObserver(function (entradas) {
          entradas.forEach(function (e) {
            if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
          });
        }, { threshold: 0, rootMargin: "0px 0px -8% 0px" });
        [].forEach.call(els, function (e) { io.observe(e); });
      } catch (err) { mostrar(); }
    })();

    // Cabecera blanca mientras se ve la foto; después vuelve a invertirse sobre la página
    (function () {
      var cab = document.querySelector(".site-header"), hero = document.querySelector(".hero-articulo");
      if (!cab || !hero) return;
      var ajustar = function () { cab.classList.toggle("sobre-foto", hero.getBoundingClientRect().bottom > cab.offsetHeight); };
      addEventListener("scroll", ajustar, { passive: true });
      addEventListener("resize", ajustar);
      ajustar();
    })();
  </script>"""


def css_portada_presente():
    try:
        return "hero-articulo" in (REPO / "estilo.css").read_text(encoding="utf-8")
    except OSError:
        return False


def a_portada_grande(src):
    """Pasa un artículo con la foto bajo el título al diseño con portada a pantalla completa.
    Devuelve (nuevo_src, cambiado)."""
    if 'class="hero hero-articulo"' in src:
        return src, False
    m_meta = re.search(r'<div class="entrada-meta meta">.*?</div>', src, re.S)
    m_h1 = re.search(r"<h1>(.*?)</h1>", src, re.S)
    m_fig = re.search(r"<figure>\s*(<img[^>]*>)\s*(<!--.*?-->|<figcaption[^>]*>(.*?)</figcaption>)?\s*</figure>", src, re.S)
    if not (m_meta and m_h1 and m_fig and '<main class="page-top">' in src and '<div class="entrada-texto">' in src):
        raise ErrorSitio("no tiene la estructura esperada (cabecera, título, foto, <main> y texto)")
    img = m_fig.group(1)
    if "fetchpriority" not in img:
        img = img.replace("<img ", '<img fetchpriority="high" ', 1)
    pie = (m_fig.group(3) or "").strip()
    hero = """<section class="hero hero-articulo">
    {img}
    <div class="hero-titulo">
      {meta}
      <h1>{h1}</h1>
    </div>
    <div class="hero-cue meta"><span>↓</span> Desliza</div>
  </section>

  """.format(img=img, meta=m_meta.group(0), h1=m_h1.group(1))
    credito = '<p class="entrada-credito meta muted">{}</p>\n\n      '.format(pie) if pie else ""

    src = re.sub(r'\s*<div class="entrada-meta meta">.*?</div>', "", src, count=1, flags=re.S)
    src = re.sub(r"\s*<h1>.*?</h1>", "", src, count=1, flags=re.S)
    src = re.sub(r"\s*<figure>.*?</figure>", "", src, count=1, flags=re.S)
    src = src.replace('<div class="entrada-texto">', credito + '<div class="entrada-texto reveal">', 1)
    src = src.replace('<main class="page-top">', hero + '<main class="page-top entrada-main">', 1)
    if 'classList.add("js")' not in src:
        src = src.replace("</head>", '  <script>document.documentElement.classList.add("js");</script>\n</head>', 1)
    if "IntersectionObserver" not in src:
        src = src.replace("</body>", "  " + SCRIPT_REVEAL_ARTICULO + "\n\n</body>", 1)
    return src, True


def html_articulo(d):
    num = d["num"]
    titulo = esc(d["titulo"])
    titulo_attr = esc_attr(d["titulo"] + " — Paris, Taxes")
    url_base = "{}/articulos/{}".format(DOMINIO, num)

    if d["pie_foto"]:
        credito = '<p class="entrada-credito meta muted">{}</p>\n\n      '.format(inline(d["pie_foto"]))
    else:
        credito = ""

    return """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{titulo} — Paris, Taxes</title>

	<meta property="og:type" content="article">
	<meta property="og:site_name" content="Paris, Taxes">
	<meta property="og:locale" content="es_ES">
	<meta property="og:title" content="{titulo_attr}">
	<meta property="og:url" content="{url_base}/index.html">
	<meta property="og:image" content="{url_base}/post.jpg">
	<meta name="twitter:card" content="summary_large_image">

	<link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:ital,wght@0,400;0,600;0,700;1,400&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,700;1,6..72,400;1,6..72,700&display=swap">
    <link rel="stylesheet" href="../../estilo.css">
  <script>document.documentElement.classList.add("js");</script>
</head>
<body>

  <header class="site-header">
    <a class="site-title" href="../../index.html">Paris, Taxes</a>
    <nav class="site-nav">
      <a href="../../about/index.html">About</a>
      <a href="../../archivo/index.html">Archivo</a>
      <a href="../../temas/index.html">Temas</a>
    </nav>
  </header>

  <section class="hero hero-articulo">
    <img fetchpriority="high" src="post.jpg" alt="" style="view-transition-name: img-{num}">
    <div class="hero-titulo">
      {cabecera}
      <h1>{titulo}</h1>
    </div>
    <div class="hero-cue meta"><span>↓</span> Desliza</div>
  </section>

  <main class="page-top entrada-main">
	<div class="entrada-pagina">
    <article class="entrada">

      {credito}<div class="entrada-texto reveal">
{cuerpo}

      </div>

	  {serie}
	  <a class="entrada-volver meta" href="../../archivo/index.html">← Archivo</a>

	   </article>

	 <aside class="lateral" data-archivo="../../archivo/index.html" aria-label="Más entradas" hidden></aside>

	 </div>
  </main>

  <footer class="pie">

    <div class="pie-base meta">

      <span><span>{fecha},</span> <span class="muted">{lugar}</span></span>
	  <a href="mailto:contacto@paristaxes.xyz">Contacto</a>
	  <a data-share="x" href="https://x.com/intent/post">X ↗</a>
      <a class="muted" href="#">↑ Volver arriba</a>

    </div>

  </footer>

  <script src="../../entrada.js" defer></script>
  <script src="../../compartir.js"></script>

  {script_reveal}

</body>
</html>
""".format(
        titulo=titulo,
        titulo_attr=titulo_attr,
        url_base=url_base,
        cabecera=cabecera_meta({
            "fecha": d["fecha"], "subtema_slug": d["subtema_slug"], "subtema_nombre": d["subtema_nombre"],
            "genero": d["genero"], "genero_nombre": d["genero_nombre"]}),
        num=num,
        credito=credito,
        script_reveal=SCRIPT_REVEAL_ARTICULO,
        cuerpo=cuerpo_articulo(d),
        serie=bloque_serie(d.get("serie_slug"), d.get("serie_nombre")),
        fecha=d["fecha"],
        lugar=esc(d["lugar"]),
    )


def parchear_articulo(src, it):
    """Pone al día la cabecera (subtema/género) y la línea de serie de un artículo ya existente."""
    src, n = re.subn(r'<div class="entrada-meta meta">.*?</div>', lambda m: cabecera_meta(it), src, count=1, flags=re.S)
    if not n:
        raise ErrorSitio("No encuentro la cabecera (entrada-meta) del artículo {}.".format(it["num"]))
    return poner_serie_articulo(src, it["serie"], it["serie_nombre"], it["num"])


def poner_serie_articulo(src, slug, nombre, num="?"):
    bloque = bloque_serie(slug, nombre)
    if "<!--serie-->" in src:
        return re.sub(r"<!--serie-->.*?<!--/serie-->", lambda m: bloque, src, count=1, flags=re.S)
    nuevo, n = re.subn(r'<a class="entrada-volver', lambda m: bloque + '\n\t  <a class="entrada-volver', src, count=1)
    if not n:
        raise ErrorSitio("No encuentro el enlace «← Archivo» del artículo {}.".format(num))
    return nuevo


# =============================================================================
#  ARCHIVO: lista completa de artículos (cada celda lleva su clasificación)
# =============================================================================

RE_CELDA = re.compile(r'<a class="cell[^"]*"([^>]*?)href="\.\./articulos/(\d+)/index\.html">(.*?)</a>', re.S)


def item_de_celda(m):
    attrs = dict(re.findall(r'data-([\w-]+)="([^"]*)"', m.group(1)))
    num, cuerpo = m.group(2), m.group(3)
    img = re.search(r'src="\.\./articulos/\d+/([^"]+)"', cuerpo)
    vt = re.search(r"view-transition-name:\s*([\w-]+)", cuerpo)
    meta = re.search(r'class="cell-meta[^"]*"><span>\(\d+\)</span><span>(.*?)</span>', cuerpo, re.S)
    titulo = re.search(r"<h2><span>(.*?)</span></h2>", cuerpo, re.S)
    fecha = re.search(r'<div class="meta muted">(.*?)</div>', cuerpo, re.S)
    if not (meta and titulo and fecha):
        raise ErrorSitio("No he podido leer el artículo {} en archivo/index.html.".format(num))
    temas = attrs.get("temas", "").split()
    tema_n = html.unescape(attrs.get("tema-n", "")) or html.unescape(meta.group(1))
    return {
        "num": num,
        "img": img.group(1) if img else "post.jpg",
        "vt": vt.group(1) if vt else "img-" + num,
        "fecha": fecha.group(1),
        "titulo": titulo.group(1),                 # ya escapado, tal como está en el HTML
        "tema_slug": temas[0] if temas else "",
        "tema_nombre": tema_n,
        "subtema_slug": temas[1] if len(temas) > 1 else "",
        "subtema_nombre": html.unescape(attrs.get("subtema-n", "")),
        "genero": attrs.get("genero", ""),
        "genero_nombre": html.unescape(attrs.get("genero-n", "")),
        "serie": attrs.get("serie", ""),
        "serie_nombre": html.unescape(attrs.get("serie-n", "")),
        # para la portada
        "tema": esc(tema_n),
        "tiene_foto": True,
    }


def leer_archivo(src):
    return [item_de_celda(m) for m in RE_CELDA.finditer(src)]


def exigir_migrado(items):
    malos = [i["num"] for i in items if not (i["tema_slug"] and i["subtema_slug"] and i["genero"])]
    if malos:
        raise ErrorSitio("El archivo todavía no tiene tema, subtema y género en los artículos {}. "
                         "Ejecuta primero migrar.py.".format(", ".join(malos)))


def html_celda(it):
    serie = ""
    if it.get("serie"):
        serie = ' data-serie="{}" data-serie-n="{}"'.format(esc_attr(it["serie"]), esc_attr(it["serie_nombre"]))
    return """<a class="cell reveal" data-temas="{tema} {sub}" data-tema-n="{tema_n}" data-subtema-n="{sub_n}" data-genero="{gen}" data-genero-n="{gen_n}"{serie} href="../articulos/{num}/index.html">
        <div class="cell-meta meta"><span>({n:02d})</span><span>{tema_n_h}</span></div>
        <figure><img src="../articulos/{num}/{img}" alt="" loading="lazy" style="view-transition-name: {vt}"></figure>
        <h2><span>{titulo}</span></h2>
        <div class="meta muted">{fecha}</div>
      </a>""".format(
        tema=it["tema_slug"], sub=it["subtema_slug"],
        tema_n=esc_attr(it["tema_nombre"]), sub_n=esc_attr(it["subtema_nombre"]),
        gen=it["genero"], gen_n=esc_attr(it["genero_nombre"]), serie=serie,
        num=it["num"], n=int(it["num"]), tema_n_h=esc(it["tema_nombre"]),
        img=it["img"], vt=it["vt"], titulo=it["titulo"], fecha=it["fecha"])


def actualizar_cuenta_series(src, items):
    """Deja al día el «(NN)» de Series en la cabecera de archivo/index.html (si existe)."""
    n = len({i["serie"] for i in items if i["serie"]})
    return re.sub(r'(<span id="cuenta-series">)\(\d+\)(</span>)',
                  lambda m: "{}({:02d}){}".format(m.group(1), n, m.group(2)), src, count=1)


def reescribir_celdas(src, por_num):
    """Vuelve a escribir las celdas cuyo número está en `por_num`."""
    return RE_CELDA.sub(lambda m: html_celda(por_num[m.group(2)]) if m.group(2) in por_num else m.group(0), src)


def insertar_celda(src, it):
    m = re.search(r'<div class="grid">\s*', src)
    if not m:
        raise ErrorSitio('No encuentro <div class="grid"> en archivo/index.html.')
    src = src[:m.end()] + html_celda(it) + "\n\n      " + src[m.end():]
    total = len(RE_CELDA.findall(src))
    src, k = re.subn(r'(<span id="cuenta">)\(\d+\)(</span>)',
                     lambda mm: "{}({:02d}){}".format(mm.group(1), total, mm.group(2)), src, count=1)
    avisos = [] if k else ['No he encontrado el contador <span id="cuenta"> en archivo/index.html.']
    return src, total, avisos


# =============================================================================
#  TAXONOMÍA (temas, subtemas, géneros, series): bases + lo que ya hay publicado
# =============================================================================

def leer_series_json():
    p = REPO / CARPETA_SERIES / "series.json"
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            raise ErrorSitio("{}/series.json no es un JSON válido.".format(CARPETA_SERIES))
    return []


def taxonomia(items):
    temas = {s: {"nombre": n, "subtemas": dict(subs), "con_articulos": False} for s, (n, subs) in TEMAS_BASE.items()}
    generos = dict(GENEROS_BASE)
    series = {s["slug"]: {"nombre": s["nombre"], "n": 0} for s in leer_series_json()}
    for it in items:
        if it["tema_slug"]:
            t = temas.setdefault(it["tema_slug"], {"nombre": it["tema_nombre"], "subtemas": {}, "con_articulos": False})
            t["nombre"] = it["tema_nombre"] or t["nombre"]
            t["con_articulos"] = True
            if it["subtema_slug"]:
                t["subtemas"][it["subtema_slug"]] = it["subtema_nombre"]
        if it["genero"]:
            generos[it["genero"]] = it["genero_nombre"]
        if it["serie"]:
            s = series.setdefault(it["serie"], {"nombre": it["serie_nombre"], "n": 0})
            s["n"] += 1
    return {"temas": temas, "generos": generos, "series": series}


def _nombre_nuevo(valor, que):
    """`que` lleva su artículo: «del tema nuevo», «de la serie nueva»…"""
    nombre = (valor or "").strip()
    if not nombre:
        raise ErrorSitio("Escribe el nombre {}.".format(que))
    slug = slugify(nombre)
    if not slug:
        raise ErrorSitio("El nombre {} no es válido.".format(que))
    return slug, nombre


def resolver(d, items):
    """Convierte lo que llega del formulario en (slug, nombre) de tema, subtema, género y serie."""
    tax = taxonomia(items)
    ocupados = set(tax["temas"].keys())
    for t in tax["temas"].values():
        ocupados |= set(t["subtemas"].keys())

    if d.get("tema") == NUEVO:
        slug, nombre = _nombre_nuevo(d.get("tema_nuevo"), "del tema nuevo")
        if slug in ocupados:
            raise ErrorSitio("«{}» ya existe como tema o subtema.".format(nombre))
        tema = (slug, nombre, True)
        ocupados.add(slug)
    elif d.get("tema") in tax["temas"]:
        t = tax["temas"][d["tema"]]
        tema = (d["tema"], t["nombre"], not t["con_articulos"])
    else:
        raise ErrorSitio("Elige un tema.")

    subs = tax["temas"].get(tema[0], {}).get("subtemas", {})
    if d.get("subtema") == NUEVO:
        slug, nombre = _nombre_nuevo(d.get("subtema_nuevo"), "del subtema nuevo")
        if slug in ocupados:
            raise ErrorSitio("«{}» ya existe como tema o subtema.".format(nombre))
        subtema = (slug, nombre)
    elif d.get("subtema") in subs:
        subtema = (d["subtema"], subs[d["subtema"]])
    else:
        raise ErrorSitio("Elige un subtema.")

    if d.get("genero") == NUEVO:
        slug, nombre = _nombre_nuevo(d.get("genero_nuevo"), "del género nuevo")
        if slug in tax["generos"]:
            raise ErrorSitio("El género «{}» ya existe.".format(nombre))
        genero = (slug, nombre)
    elif d.get("genero") in tax["generos"]:
        genero = (d["genero"], tax["generos"][d["genero"]])
    else:
        raise ErrorSitio("Elige un género.")

    serie = None
    if d.get("serie") == NUEVO:
        slug, nombre = _nombre_nuevo(d.get("serie_nueva"), "de la {} nueva".format(NOMBRE_SERIE.lower()))
        if slug in tax["series"]:
            raise ErrorSitio("Ya existe una {} llamada «{}».".format(NOMBRE_SERIE.lower(), nombre))
        serie = (slug, nombre, True)
    elif d.get("serie"):
        if d["serie"] not in tax["series"]:
            raise ErrorSitio("La {} elegida no existe.".format(NOMBRE_SERIE.lower()))
        serie = (d["serie"], tax["series"][d["serie"]]["nombre"], False)

    return {"tema": tema, "subtema": subtema, "genero": genero, "serie": serie}


# =============================================================================
#  SERIES: página series/index.html + series/series.json
# =============================================================================

def pagina_series(series, items):
    cuentas = {}
    for it in items:
        if it["serie"]:
            cuentas[it["serie"]] = cuentas.get(it["serie"], 0) + 1
    celdas = []
    for i, s in reversed(list(enumerate(series, start=1))):      # la más reciente primero
        n = cuentas.get(s["slug"], 0)
        celdas.append("""      <a class="cell reveal" href="../archivo/index.html?serie={slug}">
        <div class="cell-meta meta"><span>({i:02d})</span><span>{n}</span></div>
        <figure><img src="{slug}.jpg" alt="" loading="lazy"></figure>
        <h2><span>{nombre}</span></h2>
        <div class="meta muted">{n} {arts}</div>
      </a>""".format(slug=s["slug"], i=i, n=n, nombre=esc(s["nombre"]), arts="artículo" if n == 1 else "artículos"))
    if celdas:
        cuerpo = '    <div class="grid">\n\n' + "\n\n".join(celdas) + "\n\n    </div>"
    else:
        cuerpo = ('    <p class="meta muted" style="padding: 24px var(--pad);">'
                  'Todavía no hay {}.</p>').format(NOMBRE_SERIES.lower())

    return """<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{titulo} — Paris, Taxes</title>

  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:ital,wght@0,400;0,600;0,700;1,400&display=swap">
  <link rel="stylesheet" href="../estilo.css">
  <script>document.documentElement.classList.add("js");</script>
</head>
<body>

  <header class="site-header">
    <a class="site-title" href="../index.html">Paris, Taxes</a>
    <nav class="site-nav">
      <a href="../about/index.html">About</a>
      <a href="../archivo/index.html" aria-current="page">Archivo</a>
      <a href="../temas/index.html">Temas</a>
    </nav>
  </header>

  <main class="page-top">
    <div class="section-head meta reveal">
      <span style="align-self: baseline;"><a href="../archivo/index.html">Archivo</a> <span>({total_art:02d})</span></span>
      <span style="align-self: baseline; text-align: right;"><a href="index.html">{titulo}</a> <span>({total:02d})</span></span>
    </div>

{cuerpo}
  </main>

  <script>
    // Aparición suave al hacer scroll
    var io = new IntersectionObserver(function (entries) {{
      entries.forEach(function (e) {{
        if (e.isIntersecting) {{ e.target.classList.add("in"); io.unobserve(e.target); }}
      }});
    }}, {{ threshold: 0.12 }});
    document.querySelectorAll(".reveal").forEach(function (el) {{ io.observe(el); }});
  </script>
</body>
</html>
""".format(titulo=NOMBRE_SERIES, total=len(series), total_art=len(items), cuerpo=cuerpo)


def series_json_texto(series):
    return json.dumps(series, ensure_ascii=False, indent=2) + "\n"


# =============================================================================
#  PORTADA
# =============================================================================

RE_PORTADA = re.compile(r'<div class="portada">.*?</div>\s*<!--\s*De portada\s*-->', re.S)
RE_NOTA = re.compile(r'<a class="nota (nota-grande|nota-media|nota-texto)[^"]*"\s+href="articulos/(\d+)/index\.html">(.*?)</a>', re.S)


def leer_portada(src):
    m = RE_PORTADA.search(src)
    if not m:
        raise ErrorSitio('No encuentro el bloque de la portada. Tiene que empezar en <div class="portada"> '
                         'y terminar en </div> <!-- De portada -->.')
    items = []
    for nota in RE_NOTA.finditer(m.group(0)):
        num, cuerpo = nota.group(2), nota.group(3)
        img = re.search(r'src="articulos/\d+/([^"]+)"', cuerpo)
        vt = re.search(r"view-transition-name:\s*([\w-]+)", cuerpo)
        meta = re.search(r'class="nota-meta[^"]*"><span>(.*?)</span><span>(.*?)</span>', cuerpo, re.S)
        titulo = re.search(r"<h2><span>(.*?)</span></h2>", cuerpo, re.S)
        if not (meta and titulo):
            raise ErrorSitio("No he podido leer un artículo de la portada (artículo {}).".format(num))
        items.append({
            "num": num,
            "img": img.group(1) if img else "post.jpg",
            "vt": vt.group(1) if vt else "img-" + num,
            "tema": meta.group(1),
            "fecha": meta.group(2),
            "titulo": titulo.group(1),
            "tiene_foto": bool(img and vt),
        })
    return items


def _meta(it):
    return '<div class="nota-meta meta muted"><span>{}</span><span>{}</span></div>'.format(it["tema"], it["fecha"])


def _nota_grande(it):
    return """        <a class="nota nota-grande reveal" href="articulos/{num}/index.html">
          <figure><img src="articulos/{num}/{img}" alt="" loading="lazy" style="view-transition-name: {vt}"></figure>
          {meta}
          <h2><span>{titulo}</span></h2>
        </a>""".format(num=it["num"], img=it["img"], vt=it["vt"], titulo=it["titulo"], meta=_meta(it))


def _nota_media(it):
    return """        <a class="nota nota-media reveal" href="articulos/{num}/index.html">
          <figure><img src="articulos/{num}/{img}" alt="" loading="lazy" style="view-transition-name: {vt}"></figure>
          <div>
            {meta}
            <h2><span>{titulo}</span></h2>
          </div>
        </a>""".format(num=it["num"], img=it["img"], vt=it["vt"], titulo=it["titulo"], meta=_meta(it))


def _nota_texto(it):
    return """        <a class="nota nota-texto reveal" href="articulos/{num}/index.html">
          {meta}
          <h2><span>{titulo}</span></h2>
        </a>""".format(num=it["num"], titulo=it["titulo"], meta=_meta(it))


def generar_portada(items):
    c1 = items[0:1]
    c2 = items[1:4]
    c3 = items[4:]
    return """<div class="portada">

      <!-- Columna 1: Foto grande -->
      <div class="col">

{c1}

      </div> <!-- De columna 1 -->

      <!-- Columna 2: Foto mediana -->
      <div class="col">

{c2}

      </div> <!-- De columna 2 -->

      <!-- Columna 3: Sin foto -->
      <div class="col">

{c3}

      </div> <!-- De columna 3 -->

    </div> <!-- De portada -->""".format(
        c1="\n\n".join(_nota_grande(i) for i in c1),
        c2="\n\n".join(_nota_media(i) for i in c2),
        c3="\n\n".join(_nota_texto(i) for i in c3),
    )


def actualizar_portada(src, archivo_items, total):
    """Reconstruye la portada a partir de la lista completa (archivo), respetando
    el título y los nombres de transición que ya tenía cada artículo en la portada."""
    de_portada = {i["num"]: i for i in leer_portada(src)}
    items = []
    for a in sorted(archivo_items, key=lambda i: int(i["num"]), reverse=True):
        it = dict(a)
        p = de_portada.get(a["num"])
        if p:
            it["titulo"] = p["titulo"]
            if p.get("tiene_foto"):
                it["img"], it["vt"] = p["img"], p["vt"]
        items.append(it)
    if PORTADA_MAX:
        items = items[:PORTADA_MAX]
    src = RE_PORTADA.sub(lambda m: generar_portada(items), src, count=1)
    src, n = re.subn(
        r'(<div class="section-head meta reveal">\s*<span>Últimos archivos</span>\s*<span>)\(\d+\)(</span>)',
        lambda m: "{}({:02d}){}".format(m.group(1), total, m.group(2)),
        src, count=1)
    avisos = [] if n else ['No he encontrado el contador "(NN)" de la cabecera de la portada.']
    return src, avisos


# =============================================================================
#  TEMAS (página con fotos y cables): solo para temas de primer nivel nuevos
# =============================================================================

RE_COMENTARIO = re.compile(r"<!--.*?-->", re.S)
RE_ETIQUETA_NODO = re.compile(r'<a class="nodo"[^>]*>')


def nodos_activos(temas_src):
    """Devuelve [(slug, x, y)] de los nodos que NO están comentados."""
    limpio = RE_COMENTARIO.sub("", temas_src)
    activos = []
    for etiqueta in RE_ETIQUETA_NODO.findall(limpio):
        slug = re.search(r'data-tema="([\w-]+)"', etiqueta)
        x = re.search(r'data-x="([\d.]+)"', etiqueta)
        y = re.search(r'data-y="([\d.]+)"', etiqueta)
        if slug and x and y:
            activos.append((slug.group(1), float(x.group(1)), float(y.group(1))))
    return activos


def _dist2(x1, y1, x2, y2):
    # la pantalla es más ancha que alta: un punto de x pesa menos que uno de y
    return ((x1 - x2) * 1.7) ** 2 + (y1 - y2) ** 2


def elegir_posicion(ocupados):
    mejor, mejor_d = (50, 50), -1
    for y in range(22, 75, 2):
        for x in range(14, 87, 2):
            d = min([_dist2(x, y, ox, oy) for _, ox, oy in ocupados] or [999999])
            if d > mejor_d:
                mejor, mejor_d = (x, y), d
    return mejor


def activar_tema(src, slug, nombre, con_foto, unir_con):
    """Activa un tema en temas/index.html. Devuelve (src, avisos, resumen)."""
    activos = nodos_activos(src)
    if slug in [a[0] for a in activos]:
        return src, [], None

    # Estilo (tamaño, proporción, tono) del nodo comentado, si existe
    w, ar, tono = "13vw", "4 / 3", "#d0d0d0"
    patron = re.compile(r'<a class="nodo"[^>]*data-tema="{}"[^>]*>.*?</a>[ \t]*\n?'.format(re.escape(slug)), re.S)
    for com in RE_COMENTARIO.finditer(src):
        bloque = patron.search(com.group(0))
        if bloque:
            est = bloque.group(0)
            mw = re.search(r"--w:\s*([^;\"]+)", est)
            mar = re.search(r"--ar:\s*([^;\"]+)", est)
            mt = re.search(r"--tono:\s*([^;\"]+)", est)
            w = mw.group(1).strip() if mw else w
            ar = mar.group(1).strip() if mar else ar
            tono = mt.group(1).strip() if mt else tono
            nuevo_com = com.group(0).replace(bloque.group(0), "", 1)
            src = src.replace(com.group(0), nuevo_com, 1)
            break

    x, y = elegir_posicion(activos)
    img = '<img src="{}.jpg" alt="">'.format(slug) if con_foto else ""
    nodo = """<a class="nodo" href="../archivo/index.html?tema={slug}" data-tema="{slug}" data-x="{x}" data-y="{y}" style="--w: {w}; --ar: {ar}; --tono: {tono}">
      <span class="nodo-img">{img}</span>
      <span class="nodo-label">{nombre}</span>
    </a>

    """.format(slug=slug, x=x, y=y, w=w, ar=ar, tono=tono, img=img, nombre=esc(nombre))

    marcador = '<div class="temas-pie'
    if marcador not in src:
        raise ErrorSitio('No encuentro <div class="temas-pie"> en temas/index.html.')
    src = src.replace(marcador, nodo + marcador, 1)

    src, k = re.subn(r"(<div class=\"temas-pie[^>]*>)Temas \(\d+\)",
                     lambda m: "{}Temas ({:02d})".format(m.group(1), len(activos) + 1), src, count=1)
    avisos = [] if k else ['No he encontrado el contador "Temas (NN)" en temas/index.html.']

    # Cables
    destinos = [t for t in (unir_con or []) if t in [a[0] for a in activos]]
    if not destinos and activos:
        destinos = [min(activos, key=lambda a: _dist2(x, y, a[1], a[2]))[0]]

    m = re.search(r"var CABLES = \[(.*?)\];", src, re.S)
    if not m:
        avisos.append("No he encontrado var CABLES en temas/index.html: el tema nuevo no tiene cables.")
    else:
        pares = []
        for a, b in re.findall(r'\[\s*"([^"]+)"\s*,\s*"([^"]+)"\s*\]', m.group(1)):
            pares.append([sin_acentos_minus(a), sin_acentos_minus(b)])
        for d in destinos:
            pares.append([slug, d])
        cuerpo = ",\n".join('      ["{}", "{}"]'.format(a, b) for a, b in pares)
        src = src[:m.start()] + "var CABLES = [\n{}\n    ];".format(cuerpo) + src[m.end():]

    resumen = "Tema «{}» activado en Temas (posición {}%, {}%), unido con: {}.".format(
        nombre, x, y, ", ".join(destinos) if destinos else "nadie")
    return src, avisos, resumen


# =============================================================================
#  FOTOS
# =============================================================================

def dataurl_a_bytes(du):
    if not du or "," not in du:
        raise ErrorSitio("Falta la foto.")
    return base64.b64decode(du.split(",", 1)[1])


def guardar_foto(contenido, nombre_original, destino, max_lado=None):
    """Guarda `destino` como JPG. Con sips (macOS) convierte y reduce; sin él, solo copia JPG."""
    sufijo = Path(nombre_original or "foto.jpg").suffix.lower() or ".jpg"
    tmp = destino.with_name(destino.stem + "_original" + sufijo)
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(contenido)
    try:
        if shutil.which("sips"):
            dims = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(tmp)],
                                  capture_output=True, text=True)
            w = re.search(r"pixelWidth:\s*(\d+)", dims.stdout)
            h = re.search(r"pixelHeight:\s*(\d+)", dims.stdout)
            lado = max(int(w.group(1)), int(h.group(1))) if (w and h) else 0
            cmd = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(CALIDAD_JPG)]
            if lado > (max_lado or MAX_LADO_FOTO):
                cmd += ["-Z", str(max_lado or MAX_LADO_FOTO)]
            cmd += [str(tmp), "--out", str(destino)]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode == 0 and destino.exists():
                return "convertida y optimizada"
        if contenido[:3] == b"\xff\xd8\xff":
            shutil.copyfile(str(tmp), str(destino))
            return "copiada tal cual"
        raise ErrorSitio("No he podido convertir la foto a JPG. Prueba con una foto JPG o PNG.")
    finally:
        if tmp.exists():
            tmp.unlink()


def guardar_portada_top(contenido, nombre_original, destino):
    """Las portadas llegan ya reducidas desde el navegador: si son JPG se guardan tal cual."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if contenido[:3] == b"\xff\xd8\xff":
        destino.write_bytes(contenido)
        return "guardada"
    return guardar_foto(contenido, nombre_original, destino, max_lado=MAX_LADO_PORTADA)


# =============================================================================
#  GIT
# =============================================================================

def git(*args):
    return subprocess.run(["git"] + list(args), cwd=str(REPO), capture_output=True, text=True)


def estado_git():
    r = git("rev-parse", "--is-inside-work-tree")
    if r.returncode != 0:
        return {"ok": False, "rama": "", "sucios": []}
    rama = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    sucios = [l[3:] for l in git("status", "--porcelain").stdout.splitlines()
              if l[3:] not in ("publicar.py", "publicar.command", "migrar.py")]
    return {"ok": True, "rama": rama, "sucios": sucios}


def subir_a_git(mensaje, tocados):
    """git add + commit + push. Devuelve (ok, etiqueta_fallida, log)."""
    log = []
    for etiqueta, args in (
        ("git add", ["add", "--"] + tocados),
        ("git commit", ["commit", "-m", mensaje, "--"] + tocados),
        ("git push", ["push"]),
    ):
        r = git(*args)
        log.append("$ {}\n{}".format(etiqueta, (r.stdout + r.stderr).strip()))
        if r.returncode != 0:
            return False, etiqueta, log
    return True, None, log


# =============================================================================
#  PREPARAR Y PUBLICAR UN ARTÍCULO
# =============================================================================

def leer(ruta):
    p = REPO / ruta
    if not p.is_file():
        raise ErrorSitio("No encuentro {}.".format(ruta))
    return p.read_text(encoding="utf-8")


def siguiente_numero():
    carpeta = REPO / "articulos"
    if not carpeta.is_dir():
        raise ErrorSitio("No encuentro la carpeta articulos/. ¿Está publicar.py en la raíz de la web?")
    nums = [int(p.name) for p in carpeta.iterdir() if p.is_dir() and p.name.isdigit()]
    return (max(nums) + 1) if nums else 1


def validar(d, exigir_foto):
    if not d.get("titulo", "").strip():
        raise ErrorSitio("Falta el título.")
    if d.get("tipo") != "top" and not d.get("texto", "").strip():
        raise ErrorSitio("Falta el texto del artículo.")
    if not d.get("lugar", "").strip():
        raise ErrorSitio("Falta el lugar de escritura.")
    if exigir_foto and not d.get("foto"):
        raise ErrorSitio("Falta la foto del artículo.")


def datos_comunes(d, items):
    r = resolver(d, items)
    n = siguiente_numero()
    return {
        "n": n,
        "num": "{:03d}".format(n),
        "titulo": d["titulo"].strip(),
        "fecha": fecha_ddmmaa(d.get("fecha")),
        "lugar": d["lugar"].strip(),
        "pie_foto": (d.get("pie_foto") or "").strip(),
        "texto": d.get("texto", ""),
        "tipo": "top" if d.get("tipo") == "top" else "articulo",
        "entradas": normalizar_entradas(d.get("entradas")) if d.get("tipo") == "top" else [],
        "tema_slug": r["tema"][0], "tema_nombre": r["tema"][1], "tema_nuevo": r["tema"][2],
        "subtema_slug": r["subtema"][0], "subtema_nombre": r["subtema"][1],
        "genero": r["genero"][0], "genero_nombre": r["genero"][1],
        "serie_slug": r["serie"][0] if r["serie"] else "",
        "serie_nombre": r["serie"][1] if r["serie"] else "",
        "serie_nueva": bool(r["serie"] and r["serie"][2]),
    }


def vista_previa(d):
    validar(d, exigir_foto=False)
    items = leer_archivo(leer("archivo/index.html"))
    exigir_migrado(items)
    c = datos_comunes(d, items)
    return c, html_articulo(c)


def publicar(d):
    validar(d, exigir_foto=True)
    archivo_src = leer("archivo/index.html")
    items = leer_archivo(archivo_src)
    exigir_migrado(items)
    c = datos_comunes(d, items)
    n, num = c["n"], c["num"]
    carpeta = REPO / "articulos" / num
    if carpeta.exists():
        raise ErrorSitio("Ya existe articulos/{}.".format(num))

    tema_foto = d.get("tema_foto")
    avisos = []

    # --- 1) Calcular TODO en memoria (si algo falla, no se escribe nada) ---
    nuevo_item = {
        "num": num, "img": "post.jpg", "vt": "img-" + num, "fecha": c["fecha"], "titulo": esc(c["titulo"]),
        "tema_slug": c["tema_slug"], "tema_nombre": c["tema_nombre"], "tema": esc(c["tema_nombre"]),
        "subtema_slug": c["subtema_slug"], "subtema_nombre": c["subtema_nombre"],
        "genero": c["genero"], "genero_nombre": c["genero_nombre"],
        "serie": c["serie_slug"], "serie_nombre": c["serie_nombre"], "tiene_foto": True,
    }
    archivo_nuevo, total, av = insertar_celda(archivo_src, nuevo_item)
    avisos += av
    items_nuevos = leer_archivo(archivo_nuevo)
    archivo_nuevo = actualizar_cuenta_series(archivo_nuevo, items_nuevos)

    portada_nueva, av = actualizar_portada(leer("index.html"), items_nuevos, total)
    avisos += av

    temas_nuevo, resumen_tema, foto_tema = None, None, None
    if c["tema_nuevo"]:
        temas_nuevo, av, resumen_tema = activar_tema(
            leer("temas/index.html"), c["tema_slug"], c["tema_nombre"], bool(tema_foto), d.get("unir_con"))
        avisos += av
        if tema_foto and resumen_tema:
            foto_tema = dataurl_a_bytes(tema_foto)

    series_nuevas = None
    if c["serie_slug"] or (REPO / CARPETA_SERIES / "index.html").exists():
        series = leer_series_json()
        if c["serie_slug"] and c["serie_nueva"]:
            series.append({"slug": c["serie_slug"], "nombre": c["serie_nombre"]})
        series_nuevas = series

    articulo_html = html_articulo(c)
    foto = dataurl_a_bytes(d["foto"])

    # --- 2) Escribir ---
    log = []
    carpeta.mkdir(parents=True)
    (carpeta / "index.html").write_text(articulo_html, encoding="utf-8")
    log.append("articulos/{}/index.html creado".format(num))
    estado_foto = guardar_foto(foto, d.get("foto_nombre"), carpeta / "post.jpg")
    log.append("articulos/{}/post.jpg ({})".format(num, estado_foto))

    if c["tipo"] == "top":
        guardadas = 0
        for e in c["entradas"]:
            if e["archivo"]:
                guardar_portada_top(e["foto_bytes"], e["foto_nombre"], carpeta / e["archivo"])
                guardadas += 1
        log.append("Top con {} entradas ({} portadas guardadas)".format(len(c["entradas"]), guardadas))
        if guardadas < len(c["entradas"]):
            avisos.append("{} entrada(s) sin foto: se publican solo con texto.".format(len(c["entradas"]) - guardadas))
        if not css_tops_presente():
            avisos.append("Falta pegar el bloque de estilo_tops.css al final de estilo.css: "
                          "sin él, las entradas del top se ven sin estilo.")
    if not css_portada_presente():
        avisos.append("Falta ejecutar migrar_portada.py: sin los estilos de la portada a pantalla completa, "
                      "la foto del artículo se vería sin formato.")

    (REPO / "index.html").write_text(portada_nueva, encoding="utf-8")
    log.append("index.html: portada actualizada, contador ({:02d})".format(total))
    (REPO / "archivo" / "index.html").write_text(archivo_nuevo, encoding="utf-8")
    log.append("archivo/index.html: artículo añadido, contador ({:02d})".format(total))

    tocados = ["articulos/" + num, "index.html", "archivo/index.html"]
    if resumen_tema:
        (REPO / "temas" / "index.html").write_text(temas_nuevo, encoding="utf-8")
        tocados.append("temas/index.html")
        log.append("temas/index.html: " + resumen_tema)
        if foto_tema:
            est = guardar_foto(foto_tema, d.get("tema_foto_nombre"), REPO / "temas" / (c["tema_slug"] + ".jpg"))
            tocados.append("temas/{}.jpg".format(c["tema_slug"]))
            log.append("temas/{}.jpg ({})".format(c["tema_slug"], est))
        else:
            avisos.append("El tema nuevo no tiene foto: se ve un recuadro gris. "
                          "Cuando la tengas, guárdala como temas/{}.jpg y añade "
                          '<img src="{}.jpg" alt=""> dentro de su <span class="nodo-img">.'.format(
                              c["tema_slug"], c["tema_slug"]))

    if series_nuevas is not None:
        (REPO / CARPETA_SERIES).mkdir(exist_ok=True)
        if c["serie_slug"] and c["serie_nueva"]:
            shutil.copyfile(str(carpeta / "post.jpg"), str(REPO / CARPETA_SERIES / (c["serie_slug"] + ".jpg")))
            log.append("{}/{}.jpg: portada de la {} nueva (la foto de este artículo)".format(
                CARPETA_SERIES, c["serie_slug"], NOMBRE_SERIE.lower()))
        (REPO / CARPETA_SERIES / "series.json").write_text(series_json_texto(series_nuevas), encoding="utf-8")
        (REPO / CARPETA_SERIES / "index.html").write_text(pagina_series(series_nuevas, items_nuevos), encoding="utf-8")
        tocados.append(CARPETA_SERIES)
        log.append("{}/index.html actualizado".format(CARPETA_SERIES))

    try:
        FICHERO_LUGAR.write_text(c["lugar"], encoding="utf-8")
    except OSError:
        pass

    # --- 3) Git ---
    subido, git_log = False, []
    if not d.get("solo_archivos"):
        ok, falla, git_log = subir_a_git("Nuevo artículo: " + c["titulo"], tocados)
        if not ok:
            return {"ok": False,
                    "error": "Los archivos están creados, pero falló «{}». Mira el detalle abajo.".format(falla),
                    "log": log, "avisos": avisos, "git": git_log, "num": num}
        subido = True

    return {"ok": True, "num": num, "log": log, "avisos": avisos, "git": git_log, "subido": subido}


# =============================================================================
#  GESTOR DE SERIES (agrupar artículos ya publicados)
# =============================================================================

def guardar_serie(d):
    archivo_src = leer("archivo/index.html")
    items = leer_archivo(archivo_src)
    exigir_migrado(items)
    por_num = {i["num"]: i for i in items}
    series = leer_series_json()
    existentes = {s["slug"]: s for s in series}

    marcados = [n for n in (d.get("articulos") or []) if n in por_num]
    if not marcados:
        raise ErrorSitio("Marca al menos un artículo para la {}.".format(NOMBRE_SERIE.lower()))

    if d.get("serie") == NUEVO:
        slug, nombre = _nombre_nuevo(d.get("nombre"), "de la {} nueva".format(NOMBRE_SERIE.lower()))
        if slug in existentes:
            raise ErrorSitio("Ya existe una {} llamada «{}».".format(NOMBRE_SERIE.lower(), nombre))
        series.append({"slug": slug, "nombre": nombre})
        es_nueva = True
    elif d.get("serie") in existentes:
        slug, nombre, es_nueva = d["serie"], existentes[d["serie"]]["nombre"], False
    else:
        raise ErrorSitio("Elige una {}.".format(NOMBRE_SERIE.lower()))

    # Qué artículos cambian de serie
    cambios, log, avisos = {}, [], []
    for it in items:
        antes = it["serie"]
        if it["num"] in marcados:
            if antes != slug:
                if antes:
                    avisos.append("El artículo {} pasa de «{}» a «{}».".format(it["num"], it["serie_nombre"], nombre))
                cambios[it["num"]] = dict(it, serie=slug, serie_nombre=nombre)
        elif antes == slug:
            cambios[it["num"]] = dict(it, serie="", serie_nombre="")

    if not cambios and not d.get("foto") and not es_nueva:
        raise ErrorSitio("No hay nada que cambiar.")

    # Aplicar en memoria
    archivo_nuevo = reescribir_celdas(archivo_src, cambios)
    items_nuevos = leer_archivo(archivo_nuevo)
    archivo_nuevo = actualizar_cuenta_series(archivo_nuevo, items_nuevos)
    articulos_nuevos = {}
    for num, it in cambios.items():
        ruta = "articulos/{}/index.html".format(num)
        articulos_nuevos[ruta] = poner_serie_articulo(leer(ruta), it["serie"], it["serie_nombre"], num)

    # Series que se quedan vacías desaparecen
    cuentas = {}
    for it in items_nuevos:
        if it["serie"]:
            cuentas[it["serie"]] = cuentas.get(it["serie"], 0) + 1
    vacias = [s for s in series if cuentas.get(s["slug"], 0) == 0]
    series = [s for s in series if cuentas.get(s["slug"], 0) > 0]
    for s in vacias:
        avisos.append("La {} «{}» se ha quedado sin artículos y se ha quitado (su foto sigue en {}/).".format(
            NOMBRE_SERIE.lower(), s["nombre"], CARPETA_SERIES))

    # Portada de la serie
    carpeta_s = REPO / CARPETA_SERIES
    foto = dataurl_a_bytes(d["foto"]) if d.get("foto") else None
    portada_origen = None
    if not foto and not (carpeta_s / (slug + ".jpg")).exists():
        primero = max(marcados, key=int)
        portada_origen = REPO / "articulos" / primero / por_num[primero]["img"]
        if not portada_origen.is_file():
            raise ErrorSitio("No encuentro la foto del artículo {} para usarla de portada.".format(primero))

    # Escribir
    carpeta_s.mkdir(exist_ok=True)
    (REPO / "archivo" / "index.html").write_text(archivo_nuevo, encoding="utf-8")
    log.append("archivo/index.html: {} artículo(s) actualizados".format(len(cambios)))
    for ruta, texto in articulos_nuevos.items():
        (REPO / ruta).write_text(texto, encoding="utf-8")
    if articulos_nuevos:
        log.append("Páginas de artículo actualizadas: " + ", ".join(sorted(r.split("/")[1] for r in articulos_nuevos)))
    if foto:
        est = guardar_foto(foto, d.get("foto_nombre"), carpeta_s / (slug + ".jpg"))
        log.append("{}/{}.jpg ({})".format(CARPETA_SERIES, slug, est))
    elif portada_origen:
        shutil.copyfile(str(portada_origen), str(carpeta_s / (slug + ".jpg")))
        log.append("{}/{}.jpg: foto del artículo {} (puedes cambiarla subiendo otra)".format(
            CARPETA_SERIES, slug, portada_origen.parent.name))
    (carpeta_s / "series.json").write_text(series_json_texto(series), encoding="utf-8")
    (carpeta_s / "index.html").write_text(pagina_series(series, items_nuevos), encoding="utf-8")
    log.append("{}/index.html actualizado ({} {})".format(CARPETA_SERIES, len(series), NOMBRE_SERIES.lower()))

    tocados = ["archivo/index.html", CARPETA_SERIES] + sorted(articulos_nuevos.keys())

    subido, git_log = False, []
    if not d.get("solo_archivos"):
        ok, falla, git_log = subir_a_git("{}: {}".format(NOMBRE_SERIE, nombre), tocados)
        if not ok:
            return {"ok": False,
                    "error": "Los archivos están actualizados, pero falló «{}». Mira el detalle abajo.".format(falla),
                    "log": log, "avisos": avisos, "git": git_log}
        subido = True
    return {"ok": True, "log": log, "avisos": avisos, "git": git_log, "subido": subido, "serie": nombre}


# =============================================================================
#  SERVIDOR LOCAL
# =============================================================================

PREVIEW = {}   # {"num": "007", "html": "...", "foto": bytes, "mime": "image/jpeg"}


def estado():
    try:
        n = siguiente_numero()
        items = leer_archivo(leer("archivo/index.html"))
        exigir_migrado(items)
        tax = taxonomia(items)
        error = None
    except ErrorSitio as e:
        n, items, tax, error = 0, [], {"temas": {}, "generos": {}, "series": {}}, str(e)
    lugar = LUGAR_POR_DEFECTO
    try:
        if FICHERO_LUGAR.is_file():
            lugar = FICHERO_LUGAR.read_text(encoding="utf-8").strip() or lugar
    except OSError:
        pass
    return {
        "error": error,
        "numero": "{:03d}".format(n),
        "hoy": datetime.date.today().isoformat(),
        "lugar": lugar,
        "nombre_serie": NOMBRE_SERIE,
        "nombre_series": NOMBRE_SERIES,
        "temas": [{"slug": s, "nombre": t["nombre"], "con_articulos": t["con_articulos"],
                   "subtemas": [{"slug": a, "nombre": b} for a, b in t["subtemas"].items()]}
                  for s, t in tax["temas"].items()],
        "generos": [{"slug": s, "nombre": nom} for s, nom in tax["generos"].items()],
        "series": [{"slug": s, "nombre": v["nombre"], "n": v["n"]} for s, v in tax["series"].items()],
        "articulos": [{"num": i["num"], "titulo": html.unescape(i["titulo"]), "fecha": i["fecha"],
                       "serie": i["serie"], "serie_nombre": i["serie_nombre"]}
                      for i in sorted(items, key=lambda x: int(x["num"]), reverse=True)],
        "css_tops": css_tops_presente(),
        "git": estado_git(),
    }


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "publicar/2.0"

    def log_message(self, *args):
        pass

    # ---- utilidades ----
    def _enviar(self, codigo, cuerpo, tipo):
        if isinstance(cuerpo, str):
            cuerpo = cuerpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def _json(self, datos, codigo=200):
        self._enviar(codigo, json.dumps(datos, ensure_ascii=False), "application/json; charset=utf-8")

    # ---- GET ----
    def do_GET(self):
        ruta = unquote(urlparse(self.path).path)

        if ruta in ("/__publicar", "/__publicar/"):
            return self._enviar(200, PAGINA, "text/html; charset=utf-8")
        if ruta == "/__publicar/api/estado":
            return self._json(estado())

        # Vista previa del artículo pendiente (se sirve desde memoria)
        m = re.fullmatch(r"/articulos/(\d+)/([\w.\-]+)", ruta)
        if m and PREVIEW.get("num") == m.group(1):
            if m.group(2) == "index.html":
                return self._enviar(200, PREVIEW["html"], "text/html; charset=utf-8")
            if m.group(2) == "post.jpg" and PREVIEW.get("foto"):
                return self._enviar(200, PREVIEW["foto"], PREVIEW.get("mime") or "image/jpeg")
            extra = PREVIEW.get("extras", {}).get(m.group(2))
            if extra:
                return self._enviar(200, extra[0], extra[1] or "image/jpeg")

        # Resto: la web tal cual está en disco
        destino = (REPO / ruta.lstrip("/")).resolve()
        try:
            partes = destino.relative_to(REPO).parts
        except ValueError:
            return self._enviar(403, "Prohibido", "text/plain; charset=utf-8")
        if any(p.startswith(".git") for p in partes):
            return self._enviar(403, "Prohibido", "text/plain; charset=utf-8")
        if destino.is_dir():
            destino = destino / "index.html"
        if not destino.is_file():
            return self._enviar(404, "No encontrado", "text/plain; charset=utf-8")
        tipo = mimetypes.guess_type(str(destino))[0] or "application/octet-stream"
        if tipo.startswith("text/") or tipo in ("application/javascript", "application/json"):
            tipo += "; charset=utf-8"
        return self._enviar(200, destino.read_bytes(), tipo)

    # ---- POST ----
    def do_POST(self):
        ruta = unquote(urlparse(self.path).path)
        largo = int(self.headers.get("Content-Length") or 0)
        try:
            datos = json.loads(self.rfile.read(largo).decode("utf-8")) if largo else {}
        except ValueError:
            return self._json({"ok": False, "error": "Petición no válida."}, 400)

        try:
            if ruta == "/__publicar/api/vista-previa":
                c, pagina = vista_previa(datos)
                foto, mime = None, None
                if datos.get("foto"):
                    foto = dataurl_a_bytes(datos["foto"])
                    mime = datos["foto"].split(";", 1)[0].replace("data:", "") or "image/jpeg"
                PREVIEW.clear()
                extras = {e["archivo"]: (e["foto_bytes"], e["foto_mime"]) for e in c["entradas"] if e["archivo"]}
                PREVIEW.update({"num": c["num"], "html": pagina, "foto": foto, "mime": mime, "extras": extras})
                return self._json({"ok": True, "url": "/articulos/{}/index.html".format(c["num"])})

            if ruta == "/__publicar/api/publicar":
                resultado = publicar(datos)
                PREVIEW.clear()
                return self._json(resultado)

            if ruta == "/__publicar/api/serie":
                return self._json(guardar_serie(datos))

            return self._json({"ok": False, "error": "Ruta desconocida."}, 404)
        except ErrorSitio as e:
            return self._json({"ok": False, "error": str(e)})
        except Exception as e:  # cualquier fallo inesperado, a la vista
            return self._json({"ok": False, "error": "Error inesperado: {}".format(e)})


# =============================================================================
#  INTERFAZ (se sirve en /__publicar/)
# =============================================================================

PAGINA = r"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Publicar · Paris, Taxes</title>
<style>
  :root { --ink:#111; --muted:#8a8a8a; --line:#dcdcdc; --bad:#b3261e; --ok:#1b6e3c; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.5 system-ui,-apple-system,"Segoe UI",Helvetica,Arial,sans-serif; color:var(--ink); background:#fff; }
  [hidden] { display:none !important; }
  .app { display:grid; grid-template-columns:minmax(380px,520px) 1fr; height:100vh; }
  .panel { padding:20px 28px 40px; border-right:1px solid var(--line); overflow:auto; }
  h1 { font-size:20px; margin:0 0 18px; letter-spacing:-0.01em; }
  .muted { color:var(--muted); font-weight:400; }
  .tabs { display:flex; gap:6px; margin-bottom:18px; border-bottom:1px solid var(--line); }
  .tab { border:0; border-bottom:2px solid transparent; border-radius:0; background:none; padding:8px 12px; color:var(--muted); }
  .tab:hover { background:none; color:var(--ink); }
  .tab.activa { color:var(--ink); border-bottom-color:var(--ink); }
  label { display:block; font-size:12px; color:var(--muted); margin:0 0 16px; }
  input[type=text], input[type=date], select, textarea {
    display:block; width:100%; margin-top:5px; padding:10px 11px; font:inherit; color:var(--ink);
    border:1px solid var(--line); border-radius:6px; background:#fff;
  }
  input.extra { margin-top:8px; }
  input:focus, select:focus, textarea:focus { outline:none; border-color:var(--ink); }
  textarea { min-height:260px; resize:vertical; line-height:1.55; }
  .fila { display:grid; grid-template-columns:1fr 1fr; gap:14px; }
  .ayuda { font-size:12px; color:var(--muted); margin:-8px 0 16px; }
  .drop { margin-top:5px; border:1px dashed #bbb; border-radius:6px; padding:16px; text-align:center;
          font-size:13px; color:var(--muted); cursor:pointer; }
  .drop.sobre { border-color:var(--ink); color:var(--ink); }
  .drop img { display:block; max-width:100%; max-height:170px; margin:0 auto 8px; border-radius:4px; }
  .caja { border:1px solid var(--line); border-radius:6px; padding:14px; margin-bottom:16px; background:#fafafa; }
  .caja p { margin:0 0 10px; font-size:13px; }
  .checks label { display:inline-flex; gap:6px; align-items:center; margin:0 14px 6px 0; color:var(--ink); font-size:13px; }
  .check { display:flex; gap:8px; align-items:center; color:var(--ink); font-size:13px; }
  .lista { border:1px solid var(--line); border-radius:6px; max-height:320px; overflow:auto; margin:5px 0 16px; }
  .lista label { display:flex; gap:10px; align-items:baseline; margin:0; padding:9px 12px; color:var(--ink); font-size:13px; border-bottom:1px solid var(--line); }
  .lista label:last-child { border-bottom:0; }
  .lista small { color:var(--muted); }
  .botones { display:flex; gap:10px; margin-top:6px; }
  button { font:inherit; padding:11px 18px; border:1px solid var(--ink); background:#fff; color:var(--ink);
           border-radius:6px; cursor:pointer; }
  button:hover { background:#f2f2f2; }
  button.primario { background:var(--ink); color:#fff; }
  button.primario:hover { background:#333; }
  button:disabled { opacity:.45; cursor:default; }
  #msg { margin-top:18px; font-size:14px; }
  #msg.err { color:var(--bad); } #msg.ok { color:var(--ok); }
  #msg ul { margin:8px 0 0; padding-left:18px; color:var(--ink); font-size:13px; }
  #msg li.aviso { color:#8a5a00; }
  pre { background:#f6f6f6; border-radius:6px; padding:12px; font-size:12px; white-space:pre-wrap; overflow:auto; }
  .git-info { font-size:12px; color:var(--muted); margin-top:20px; }
  .vista { background:#f1f1f1; display:flex; flex-direction:column; min-width:0; }
  .barra { display:flex; justify-content:space-between; align-items:center; padding:10px 16px; border-bottom:1px solid var(--line);
           background:#fff; font-size:13px; color:var(--muted); }
  .barra button { padding:5px 10px; font-size:12px; margin-left:6px; }
  .marco { flex:1; display:flex; justify-content:center; padding:16px; min-height:0; }
  iframe { width:100%; height:100%; border:1px solid var(--line); background:#fff; border-radius:4px; transition:width .2s; }
  iframe.movil { width:390px; }
  .tipo { display:inline-flex; border:1px solid var(--ink); border-radius:6px; overflow:hidden; margin:-8px 0 18px; }
  .tipo-b { border:0; border-radius:0; padding:7px 18px; background:#fff; }
  .tipo-b.activa, .tipo-b.activa:hover { background:var(--ink); color:#fff; }
  h2.sub { font-size:15px; margin:22px 0 10px; }
  #aviso-css { color:#8a5a00; margin:0 0 12px; }
  .e-card { border:1px solid var(--line); border-radius:6px; padding:12px; margin:0 0 12px; background:#fafafa; }
  .e-cab { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; font-size:13px; }
  .mini { padding:2px 9px; font-size:12px; margin-left:4px; }
  .e-fila { display:grid; grid-template-columns:64px 1fr 1.4fr; gap:8px; }
  .e-fila2 { display:grid; grid-template-columns:190px 1fr; gap:8px; margin-top:8px; }
  .e-card input[type=text], .e-card select { margin-top:0; padding:8px 9px; font-size:13px; }
  .e-card .drop { margin:8px 0; padding:10px; }
  .e-drop img { max-height:90px; margin:0 auto 6px; }
  .e-texto { min-height:110px; font-size:13px; margin-top:0; }
  #btn-entrada { margin:2px 0 18px; }
  @media (max-width:900px) { .app { grid-template-columns:1fr; height:auto; } .panel { border-right:0; } .vista { height:80vh; } }
</style>
</head>
<body>
<div class="app">

  <div class="panel">
    <div class="tabs">
      <button type="button" class="tab activa" id="tab-art">Nuevo artículo</button>
      <button type="button" class="tab" id="tab-ser">Series</button>
    </div>

    <!-- ============ NUEVO ARTÍCULO ============ -->
    <form id="f" autocomplete="off" onsubmit="return false">
      <h1>Nuevo artículo <span class="muted" id="num"></span></h1>

      <div class="tipo">
        <button type="button" class="tipo-b activa" id="tipo-art">Artículo</button>
        <button type="button" class="tipo-b" id="tipo-top">Top</button>
      </div>

      <label>Título
        <input type="text" id="titulo" placeholder="Título del artículo">
      </label>

      <div class="fila">
        <label>Tema
          <select id="tema"></select>
          <input type="text" class="extra" id="tema-nuevo" placeholder="Nombre del tema nuevo" hidden>
        </label>
        <label>Subtema
          <select id="subtema"></select>
          <input type="text" class="extra" id="subtema-nuevo" placeholder="Nombre del subtema nuevo" hidden>
        </label>
      </div>

      <div class="caja" id="nuevo-tema" hidden>
        <p><strong>Tema nuevo en Temas.</strong> Se activará solo, en un hueco libre de la pantalla.</p>
        <div class="drop" id="drop-tema">Foto del tema (opcional): arrastra o haz clic</div>
        <input type="file" id="file-tema" accept="image/*" hidden>
        <p style="margin-top:12px">Unir con (si no marcas ninguno, se une al más cercano):</p>
        <div class="checks" id="unir"></div>
      </div>

      <div class="fila">
        <label>Género
          <select id="genero"></select>
          <input type="text" class="extra" id="genero-nuevo" placeholder="Nombre del género nuevo" hidden>
        </label>
        <label><span id="rotulo-serie">Serie</span> (opcional)
          <select id="serie"></select>
          <input type="text" class="extra" id="serie-nueva" placeholder="Nombre nuevo" hidden>
        </label>
      </div>

      <div class="fila">
        <label>Fecha
          <input type="date" id="fecha">
        </label>
        <label>Lugar de escritura
          <input type="text" id="lugar">
        </label>
      </div>

      <label>Foto del artículo
        <div class="drop" id="drop">Arrastra la foto aquí o haz clic<br>(se guarda como post.jpg)</div>
        <input type="file" id="file" accept="image/*" hidden>
      </label>

      <label>Pie de foto (opcional)
        <input type="text" id="pie">
      </label>

      <label><span id="rotulo-texto">Texto</span>
        <textarea id="texto" placeholder="Pega aquí el texto. Una línea en blanco separa los párrafos."></textarea>
      </label>
      <p class="ayuda">*cursiva* · **negrita** · [texto](https://enlace)</p>

      <div id="top-bloque" hidden>
        <h2 class="sub">Entradas del top</h2>
        <p class="ayuda" id="aviso-css" hidden>⚠ Falta pegar el bloque de estilo_tops.css al final de estilo.css: sin él, las entradas se verán sin estilo.</p>
        <div class="drop" id="drop-masivo">Arrastra aquí varias portadas para crear una entrada por foto (se ordenan por nombre), o haz clic</div>
        <input type="file" id="file-masivo" accept="image/*" multiple hidden>
        <div id="entradas"></div>
        <button type="button" id="btn-entrada">＋ Añadir entrada</button>
      </div>

      <label class="check"><input type="checkbox" id="solo"> Solo crear los archivos, sin subir a git todavía</label>

      <div class="botones">
        <button type="button" id="btn-prev">Vista previa</button>
        <button type="button" id="btn-pub" class="primario">Publicar</button>
      </div>
    </form>

    <!-- ============ SERIES ============ -->
    <form id="g" autocomplete="off" onsubmit="return false" hidden>
      <h1 id="h-series">Series</h1>
      <p class="ayuda" style="margin-top:-8px">Agrupa artículos ya publicados. Un artículo solo puede estar en una a la vez.</p>

      <label><span class="r-serie">Serie</span>
        <select id="s-serie"></select>
        <input type="text" class="extra" id="s-nombre" placeholder="Nombre nuevo" hidden>
      </label>

      <label>Foto (opcional: si no, se usa la del artículo más reciente)
        <div class="drop" id="s-drop">Arrastra una foto aquí o haz clic</div>
        <input type="file" id="s-file" accept="image/*" hidden>
      </label>

      <label>Artículos que forman parte
        <div class="lista" id="s-lista"></div>
      </label>

      <label class="check"><input type="checkbox" id="s-solo"> Solo crear los archivos, sin subir a git todavía</label>

      <div class="botones">
        <button type="button" id="btn-serie" class="primario">Guardar</button>
      </div>
    </form>

    <div id="msg"></div>
    <pre id="git" hidden></pre>
    <div class="git-info" id="git-info"></div>
  </div>

  <section class="vista">
    <div class="barra">
      <span>Vista previa</span>
      <span><button type="button" id="v-esc">Escritorio</button><button type="button" id="v-mov">Móvil</button></span>
    </div>
    <div class="marco">
      <iframe id="marco" srcdoc="<body style='font:14px system-ui;color:#8a8a8a;padding:24px'>Aquí aparecerá la vista previa del artículo.</body>"></iframe>
    </div>
  </section>

</div>

<script>
  var $ = function (s) { return document.querySelector(s); };
  var NUEVO = "__nuevo__";
  var E = null;
  var foto = null, fotoNombre = "", temaFoto = null, temaFotoNombre = "", serieFoto = null, serieFotoNombre = "";

  function api(ruta, datos) {
    return fetch("/__publicar/api/" + ruta, {
      method: datos ? "POST" : "GET",
      headers: { "Content-Type": "application/json" },
      body: datos ? JSON.stringify(datos) : undefined
    }).then(function (r) { return r.json(); });
  }

  function leer(file) {
    return new Promise(function (ok, ko) {
      var r = new FileReader();
      r.onload = function () { ok(r.result); };
      r.onerror = ko;
      r.readAsDataURL(file);
    });
  }

  function opcion(valor, texto) {
    var o = document.createElement("option");
    o.value = valor; o.textContent = texto;
    return o;
  }
  function llenar(sel, opciones, vacio) {
    var antes = sel.value;
    sel.innerHTML = "";
    if (vacio) sel.appendChild(opcion("", vacio));
    opciones.forEach(function (o) { sel.appendChild(opcion(o[0], o[1])); });
    if ([].some.call(sel.options, function (o) { return o.value === antes; })) sel.value = antes;
  }

  // Zona de arrastrar y soltar
  function zona(drop, input, alElegir) {
    drop.addEventListener("click", function () { input.click(); });
    input.addEventListener("change", function () { if (input.files[0]) alElegir(input.files[0]); });
    ["dragenter", "dragover"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("sobre"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("sobre"); });
    });
    drop.addEventListener("drop", function (e) { if (e.dataTransfer.files[0]) alElegir(e.dataTransfer.files[0]); });
  }

  function miniatura(drop, dataurl, nombre) {
    drop.textContent = "";
    var im = document.createElement("img"); im.src = dataurl; im.alt = "";
    var sp = document.createElement("span"); sp.textContent = nombre + " · clic para cambiar";
    drop.appendChild(im); drop.appendChild(sp);
  }

  zona($("#drop"), $("#file"), function (f) {
    leer(f).then(function (d) { foto = d; fotoNombre = f.name; miniatura($("#drop"), d, f.name); });
  });
  zona($("#drop-tema"), $("#file-tema"), function (f) {
    leer(f).then(function (d) { temaFoto = d; temaFotoNombre = f.name; miniatura($("#drop-tema"), d, f.name); });
  });
  zona($("#s-drop"), $("#s-file"), function (f) {
    leer(f).then(function (d) { serieFoto = d; serieFotoNombre = f.name; miniatura($("#s-drop"), d, f.name); });
  });

  function datos() {
    var unir = [].slice.call(document.querySelectorAll("#unir input:checked")).map(function (c) { return c.value; });
    return {
      titulo: $("#titulo").value, fecha: $("#fecha").value, lugar: $("#lugar").value,
      tema: $("#tema").value, tema_nuevo: $("#tema-nuevo").value,
      subtema: $("#subtema").value, subtema_nuevo: $("#subtema-nuevo").value,
      genero: $("#genero").value, genero_nuevo: $("#genero-nuevo").value,
      serie: $("#serie").value, serie_nueva: $("#serie-nueva").value,
      pie_foto: $("#pie").value, texto: $("#texto").value,
      tipo: tipoActual, entradas: tipoActual === "top" ? entradasDatos() : [],
      foto: foto, foto_nombre: fotoNombre,
      tema_foto: temaFoto, tema_foto_nombre: temaFotoNombre, unir_con: unir,
      solo_archivos: $("#solo").checked
    };
  }

  function msg(clase, texto, items, avisos) {
    var m = $("#msg");
    m.className = clase;
    m.textContent = texto;
    [[items, ""], [avisos, "aviso"]].forEach(function (par) {
      if (!par[0] || !par[0].length) return;
      var ul = document.createElement("ul");
      par[0].forEach(function (t) {
        var li = document.createElement("li"); li.textContent = t;
        if (par[1]) li.className = par[1];
        ul.appendChild(li);
      });
      m.appendChild(ul);
    });
  }

  function temaActual() {
    return E && E.temas.filter(function (t) { return t.slug === $("#tema").value; })[0];
  }

  function refrescarSubtemas() {
    var t = temaActual(), esNuevo = $("#tema").value === NUEVO;
    var subs = t ? t.subtemas.map(function (s) { return [s.slug, s.nombre]; }) : [];
    llenar($("#subtema"), subs.concat([[NUEVO, "＋ Subtema nuevo…"]]), "Elige un subtema…");
    if (esNuevo) $("#subtema").value = NUEVO;
    $("#subtema").disabled = esNuevo;
    $("#tema-nuevo").hidden = !esNuevo;
    $("#nuevo-tema").hidden = !(esNuevo || (t && !t.con_articulos));
    refrescarExtras();
  }
  function refrescarExtras() {
    $("#subtema-nuevo").hidden = $("#subtema").value !== NUEVO;
    $("#genero-nuevo").hidden = $("#genero").value !== NUEVO;
    $("#serie-nueva").hidden = $("#serie").value !== NUEVO;
  }

  function cargarEstado() {
    return api("estado").then(function (e) {
      E = e;
      if (e.error) msg("err", e.error);
      $("#num").textContent = "· nº " + e.numero;
      if (!$("#fecha").value) $("#fecha").value = e.hoy;
      if (!$("#lugar").value) $("#lugar").value = e.lugar;
      $("#rotulo-serie").textContent = e.nombre_serie;
      document.querySelectorAll(".r-serie").forEach(function (n) { n.textContent = e.nombre_serie; });
      $("#h-series").textContent = e.nombre_series;
      $("#tab-ser").textContent = e.nombre_series;

      llenar($("#tema"), e.temas.map(function (t) { return [t.slug, t.nombre]; }).concat([[NUEVO, "＋ Tema nuevo…"]]), "Elige un tema…");
      refrescarSubtemas();
      llenar($("#genero"), e.generos.map(function (g) { return [g.slug, g.nombre]; }).concat([[NUEVO, "＋ Género nuevo…"]]), "Elige un género…");
      llenar($("#serie"), e.series.map(function (s) { return [s.slug, s.nombre + " (" + s.n + ")"]; })
        .concat([[NUEVO, "＋ " + e.nombre_serie + " nueva…"]]), "— Ninguna —");
      refrescarExtras();

      $("#unir").innerHTML = "";
      e.temas.filter(function (t) { return t.con_articulos; }).forEach(function (t) {
        var l = document.createElement("label");
        var c = document.createElement("input"); c.type = "checkbox"; c.value = t.slug;
        l.appendChild(c); l.appendChild(document.createTextNode(" " + t.nombre));
        $("#unir").appendChild(l);
      });

      // Pestaña de series
      llenar($("#s-serie"), e.series.map(function (s) { return [s.slug, s.nombre + " (" + s.n + ")"]; })
        .concat([[NUEVO, "＋ " + e.nombre_serie + " nueva…"]]), "Elige…");
      pintarLista();

      var g = e.git;
      $("#git-info").textContent = !g.ok ? "Esta carpeta no es un repositorio git: solo podrás crear los archivos."
        : "Rama: " + g.rama + (g.sucios.length ? " · otros cambios sin subir (no se tocan): " + g.sucios.join(", ") : "");
      if (!g.ok) { $("#solo").checked = true; $("#s-solo").checked = true; }
    });
  }

  function pintarLista() {
    var slug = $("#s-serie").value, cont = $("#s-lista");
    cont.innerHTML = "";
    (E ? E.articulos : []).forEach(function (a) {
      var l = document.createElement("label");
      var c = document.createElement("input"); c.type = "checkbox"; c.value = a.num;
      c.checked = !!slug && slug !== NUEVO && a.serie === slug;
      var t = document.createElement("span");
      t.textContent = a.num + " · " + a.titulo + " ";
      var s = document.createElement("small");
      s.textContent = a.fecha + (a.serie && a.serie !== slug ? " · ahora en «" + a.serie_nombre + "»" : "");
      t.appendChild(s);
      l.appendChild(c); l.appendChild(t);
      cont.appendChild(l);
    });
  }

  $("#tema").addEventListener("change", refrescarSubtemas);
  $("#subtema").addEventListener("change", refrescarExtras);
  $("#genero").addEventListener("change", refrescarExtras);
  $("#serie").addEventListener("change", refrescarExtras);
  $("#s-serie").addEventListener("change", function () {
    $("#s-nombre").hidden = $("#s-serie").value !== NUEVO;
    pintarLista();
  });

  // ---------- Modo Top ----------
  var tipoActual = "articulo";

  function ponerTipo(t) {
    tipoActual = t;
    var top = t === "top";
    $("#tipo-art").classList.toggle("activa", !top);
    $("#tipo-top").classList.toggle("activa", top);
    $("#top-bloque").hidden = !top;
    $("#rotulo-texto").textContent = top ? "Introducción (opcional)" : "Texto";
    $("#texto").style.minHeight = top ? "110px" : "";
    if (top) {
      if (!$("#entradas").children.length) nuevaEntrada(null, false);
      $("#aviso-css").hidden = !(E && E.css_tops === false);
      if (E && !$("#genero").value && E.generos.some(function (g) { return g.slug === "top"; })) $("#genero").value = "top";
    }
  }

  // Las portadas se reducen aquí, en el navegador, antes de enviarlas (pesan mucho menos)
  function reducir(file, max) {
    return new Promise(function (ok) {
      var url = URL.createObjectURL(file), img = new Image();
      img.onload = function () {
        var k = Math.min(1, max / Math.max(img.naturalWidth, img.naturalHeight));
        var c = document.createElement("canvas");
        c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
        var cx = c.getContext("2d");
        cx.fillStyle = "#fff"; cx.fillRect(0, 0, c.width, c.height);
        cx.drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        ok(c.toDataURL("image/jpeg", 0.85));
      };
      img.onerror = function () { URL.revokeObjectURL(url); leer(file).then(ok); };
      img.src = url;
    });
  }

  function rotularEntradas() {
    [].forEach.call($("#entradas").children, function (c, i) {
      c.querySelector(".e-rotulo").textContent = "Entrada " + (i + 1);
    });
  }

  function nuevaEntrada(file, enfocar) {
    var c = document.createElement("div");
    c.className = "e-card";
    c.innerHTML =
      '<div class="e-cab"><strong class="e-rotulo"></strong><span>' +
        '<button type="button" class="mini e-sube" title="Subir">↑</button>' +
        '<button type="button" class="mini e-baja" title="Bajar">↓</button>' +
        '<button type="button" class="mini e-borra" title="Quitar">✕</button></span></div>' +
      '<div class="e-fila"><input type="text" class="e-num" placeholder="Nº">' +
        '<input type="text" class="e-artista" placeholder="Artista"><input type="text" class="e-titulo" placeholder="Título"></div>' +
      '<div class="e-fila2"><select class="e-tipo"><option value="album">Álbum o EP (cursiva)</option>' +
        '<option value="cancion">Canción (comillas)</option></select>' +
        '<input type="text" class="e-pie" placeholder="Pie de foto: sello, año… (opcional)"></div>' +
      '<div class="drop e-drop">Portada: arrastra o haz clic</div><input type="file" class="e-file" accept="image/*" hidden>' +
      '<textarea class="e-texto" placeholder="Texto de la entrada. Una línea en blanco separa los párrafos."></textarea>';

    function ponerFoto(f) {
      reducir(f, 900).then(function (d) { c._foto = d; c._fotoNombre = f.name; miniatura(c.querySelector(".e-drop"), d, f.name); });
    }
    zona(c.querySelector(".e-drop"), c.querySelector(".e-file"), ponerFoto);
    c.querySelector(".e-sube").addEventListener("click", function () {
      if (c.previousElementSibling) c.parentNode.insertBefore(c, c.previousElementSibling);
      rotularEntradas();
    });
    c.querySelector(".e-baja").addEventListener("click", function () {
      if (c.nextElementSibling) c.parentNode.insertBefore(c.nextElementSibling, c);
      rotularEntradas();
    });
    c.querySelector(".e-borra").addEventListener("click", function () { c.remove(); rotularEntradas(); });

    $("#entradas").appendChild(c);
    rotularEntradas();
    if (file) ponerFoto(file);
    if (enfocar) c.querySelector(".e-num").focus();
    return c;
  }

  function entradasDatos() {
    return [].map.call($("#entradas").children, function (c) {
      return {
        num: c.querySelector(".e-num").value, artista: c.querySelector(".e-artista").value,
        titulo: c.querySelector(".e-titulo").value, cancion: c.querySelector(".e-tipo").value === "cancion",
        pie: c.querySelector(".e-pie").value, texto: c.querySelector(".e-texto").value,
        foto: c._foto || null, foto_nombre: c._fotoNombre || ""
      };
    });
  }

  // Varias portadas de golpe: una entrada por foto, ordenadas por nombre de archivo
  (function () {
    var drop = $("#drop-masivo"), input = $("#file-masivo");
    function crear(files) {
      files = files.filter(function (f) { return /^image\//.test(f.type); })
        .sort(function (a, b) { return a.name.localeCompare(b.name, undefined, { numeric: true }); });
      files.forEach(function (f) { nuevaEntrada(f, false); });
    }
    drop.addEventListener("click", function () { input.click(); });
    input.addEventListener("change", function () { crear([].slice.call(input.files)); input.value = ""; });
    ["dragenter", "dragover"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.add("sobre"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      drop.addEventListener(ev, function (e) { e.preventDefault(); drop.classList.remove("sobre"); });
    });
    drop.addEventListener("drop", function (e) { crear([].slice.call(e.dataTransfer.files)); });
  })();

  $("#tipo-art").addEventListener("click", function () { ponerTipo("articulo"); });
  $("#tipo-top").addEventListener("click", function () { ponerTipo("top"); });
  $("#btn-entrada").addEventListener("click", function () { nuevaEntrada(null, true); });

  function pestana(cual) {
    var art = cual === "art";
    $("#f").hidden = !art; $("#g").hidden = art;
    $("#tab-art").classList.toggle("activa", art);
    $("#tab-ser").classList.toggle("activa", !art);
    msg("", "");
  }
  $("#tab-art").addEventListener("click", function () { pestana("art"); });
  $("#tab-ser").addEventListener("click", function () { pestana("ser"); });

  $("#btn-prev").addEventListener("click", function () {
    msg("", "");
    api("vista-previa", datos()).then(function (r) {
      if (!r.ok) return msg("err", r.error);
      $("#marco").removeAttribute("srcdoc");
      $("#marco").src = r.url + "?t=" + Date.now();
    });
  });

  function terminar(r, textoOk, limpiar) {
    $("#btn-pub").disabled = false; $("#btn-prev").disabled = false; $("#btn-serie").disabled = false;
    if (r.git && r.git.length) { $("#git").textContent = r.git.join("\n\n"); $("#git").hidden = false; }
    if (!r.ok) return msg("err", r.error || "Algo ha fallado.", r.log, r.avisos);
    msg("ok", textoOk, r.log, r.avisos);
    limpiar();
    cargarEstado();
  }

  $("#btn-pub").addEventListener("click", function () {
    var d = datos();
    if (!d.solo_archivos && !confirm("¿Publicar «" + (d.titulo || "sin título") + "» y subirlo a la web?")) return;
    $("#btn-pub").disabled = true; $("#btn-prev").disabled = true;
    msg("", "Publicando…"); $("#git").hidden = true;
    api("publicar", d).then(function (r) {
      terminar(r, r.subido ? "✓ Publicado y subido (artículo " + r.num + ")." : "✓ Archivos creados (artículo " + r.num + "), sin subir a git.", function () {
        foto = null; temaFoto = null;
        ["titulo", "pie", "texto", "tema-nuevo", "subtema-nuevo", "genero-nuevo", "serie-nueva"].forEach(function (id) { $("#" + id).value = ""; });
        ["tema", "subtema", "genero", "serie"].forEach(function (id) { $("#" + id).value = ""; });
        $("#drop").innerHTML = "Arrastra la foto aquí o haz clic<br>(se guarda como post.jpg)";
        $("#drop-tema").textContent = "Foto del tema (opcional): arrastra o haz clic";
        $("#entradas").innerHTML = "";
        if (tipoActual === "top") nuevaEntrada(null, false);
      });
    });
  });

  $("#btn-serie").addEventListener("click", function () {
    var sel = $("#s-serie").value;
    var d = {
      serie: sel, nombre: $("#s-nombre").value, foto: serieFoto, foto_nombre: serieFotoNombre,
      articulos: [].slice.call(document.querySelectorAll("#s-lista input:checked")).map(function (c) { return c.value; }),
      solo_archivos: $("#s-solo").checked
    };
    if (!d.solo_archivos && !confirm("¿Guardar los cambios y subirlos a la web?")) return;
    $("#btn-serie").disabled = true;
    msg("", "Guardando…"); $("#git").hidden = true;
    api("serie", d).then(function (r) {
      terminar(r, r.subido ? "✓ «" + r.serie + "» guardada y subida." : "✓ «" + r.serie + "» guardada, sin subir a git.", function () {
        serieFoto = null; $("#s-nombre").value = ""; $("#s-nombre").hidden = true;
        $("#s-drop").textContent = "Arrastra una foto aquí o haz clic";
      });
    });
  });

  $("#v-esc").addEventListener("click", function () { $("#marco").classList.remove("movil"); });
  $("#v-mov").addEventListener("click", function () { $("#marco").classList.add("movil"); });

  cargarEstado();
</script>
</body>
</html>
"""


# =============================================================================
#  ARRANQUE
# =============================================================================

def sincronizar_pagina_series():
    """Regenera series/index.html (es un archivo generado) si su contenido ha cambiado."""
    destino = REPO / CARPETA_SERIES / "index.html"
    if not destino.is_file():
        return
    try:
        nuevo = pagina_series(leer_series_json(), leer_archivo(leer("archivo/index.html")))
        if destino.read_text(encoding="utf-8") != nuevo:
            destino.write_text(nuevo, encoding="utf-8")
            print("  {}/index.html puesto al día (se subirá con la próxima publicación)".format(CARPETA_SERIES))
    except ErrorSitio as e:
        print("  ⚠ No he podido poner al día {}/index.html: {}".format(CARPETA_SERIES, e))


def main():
    for ruta in ("index.html", "archivo/index.html", "temas/index.html"):
        if not (REPO / ruta).is_file():
            print("\n✗ No encuentro {} en {}".format(ruta, REPO))
            print("  Pon publicar.py en la carpeta raíz de tu web (donde está index.html).\n")
            sys.exit(1)

    puerto = PUERTO
    servidor = None
    while servidor is None and puerto < PUERTO + 20:
        try:
            servidor = http.server.ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
        except OSError:
            puerto += 1
    if servidor is None:
        print("✗ No he podido abrir ningún puerto libre.")
        sys.exit(1)

    url = "http://127.0.0.1:{}/__publicar/".format(puerto)
    print("\n  Paris, Taxes · publicar")
    sincronizar_pagina_series()
    if not css_portada_presente():
        print("  ⚠ Falta ejecutar migrar_portada.py (portada de los artículos a pantalla completa).")
    print("  Carpeta de la web: {}".format(REPO))
    print("  Abierto en: {}".format(url))
    print("  (Para cerrar: Ctrl+C o cierra esta ventana)\n")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\n  Cerrado.")
        servidor.server_close()


if __name__ == "__main__":
    main()
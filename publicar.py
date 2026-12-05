#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
publicar.py · Mini-aplicación local para publicar artículos en Paris, Taxes

Cómo se usa: doble clic en publicar.command (o `python3 publicar.py` en la
Terminal). Se abre un formulario en el navegador. Todo funciona en tu Mac,
no se instala nada y no sale a internet salvo el `git push` final.

Qué hace al publicar un artículo:
  1. Crea articulos/NNN/ con su index.html (plantilla del artículo 004) y post.jpg.
  2. Añade el artículo a la portada (reparto 1 grande / 3 medianos / 2 sin foto)
     y actualiza el contador "(NN)".
  3. Añade el artículo arriba del todo en archivo/index.html y su contador.
  4. Si el tema aún no está en Temas, lo activa (posición, foto y cables).
  5. git add + commit + push, solo de los archivos que ha tocado.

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
CALIDAD_JPG = 85
PORTADA_TOTAL = 6                               # artículos visibles en portada (1 + 3 + 2)

# slug (el de data-temas y ?tema=) -> nombre que se ve
TEMAS = {
    "vida": "Vida",
    "musica": "Música",
    "cine": "Cine",
    "arte": "Arte",
    "social": "Social",
    "politica": "Política",
    "deporte": "Deporte",
}

FICHERO_LUGAR = Path.home() / ".paristaxes_ultimo_lugar"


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


def fecha_ddmmaa(iso):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    if not m:
        raise ErrorSitio("La fecha no es válida.")
    return "{}.{}.{}".format(m.group(3), m.group(2), m.group(1)[2:])


# =============================================================================
#  PLANTILLA DEL ARTÍCULO (copiada del 004)
# =============================================================================

def html_articulo(d):
    num = d["num"]
    titulo = esc(d["titulo"])
    titulo_attr = esc_attr(d["titulo"] + " — Paris, Taxes")
    url_base = "{}/articulos/{}".format(DOMINIO, num)

    if d["pie_foto"]:
        figcaption = '<figcaption class="meta muted">{}</figcaption>'.format(inline(d["pie_foto"]))
    else:
        figcaption = '<!-- <figcaption class="meta muted">Pie de foto opcional</figcaption> -->'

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

  <main class="page-top">
	<div class="entrada-pagina">
    <article class="entrada">

      <div class="entrada-meta meta">
        <span class="muted">{fecha}</span>
        <a href="../../archivo/index.html?tema={tema_slug}">{tema_nombre}</a>
      </div>

      <h1>{titulo}</h1>

      <figure>
        <img src="post.jpg" alt="" style="view-transition-name: img-{num}">
        {figcaption}
      </figure>

      <div class="entrada-texto">
{cuerpo}

      </div>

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

</body>
</html>
""".format(
        titulo=titulo,
        titulo_attr=titulo_attr,
        url_base=url_base,
        fecha=d["fecha"],
        tema_slug=d["tema"],
        tema_nombre=esc(TEMAS[d["tema"]]),
        num=num,
        figcaption=figcaption,
        cuerpo=parrafos(d["texto"]),
        lugar=esc(d["lugar"]),
    )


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
        })
    return items


def _meta(it):
    return '<div class="nota-meta meta muted"><span>{}</span><span>{}</span></div>'.format(it["tema"], it["fecha"])


def _nota_grande(it):
    return """        <a class="nota nota-grande reveal" href="articulos/{num}/index.html">
          <figure><img src="articulos/{num}/{img}" alt="" loading="lazy" style="view-transition-name: {vt}"></figure>
          {meta}
          <h2><span>{titulo}</span></h2>
        </a>""".format(meta=_meta(it), **it)


def _nota_media(it):
    return """        <a class="nota nota-media reveal" href="articulos/{num}/index.html">
          <figure><img src="articulos/{num}/{img}" alt="" loading="lazy" style="view-transition-name: {vt}"></figure>
          <div>
            {meta}
            <h2><span>{titulo}</span></h2>
          </div>
        </a>""".format(meta=_meta(it), **it)


def _nota_texto(it):
    return """        <a class="nota nota-texto reveal" href="articulos/{num}/index.html">
          {meta}
          <h2><span>{titulo}</span></h2>
        </a>""".format(meta=_meta(it), **it)


def generar_portada(items):
    c1 = items[0:1]
    c2 = items[1:4]
    c3 = items[4:6]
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


def actualizar_portada(src, nuevo, total):
    items = leer_portada(src)
    items = ([nuevo] + items)[:PORTADA_TOTAL]
    src = RE_PORTADA.sub(lambda m: generar_portada(items), src, count=1)
    src, n = re.subn(
        r'(<div class="section-head meta reveal">\s*<span>Últimos archivos</span>\s*<span>)\(\d+\)(</span>)',
        lambda m: "{}({:02d}){}".format(m.group(1), total, m.group(2)),
        src, count=1)
    avisos = [] if n else ['No he encontrado el contador "(NN)" de la cabecera de la portada.']
    return src, avisos


# =============================================================================
#  ARCHIVO
# =============================================================================

def actualizar_archivo(src, n, num, d):
    celda = """<a class="cell reveal" data-temas="{slug}" href="../articulos/{num}/index.html">
        <div class="cell-meta meta"><span>({n:02d})</span><span>{nombre}</span></div>
        <figure><img src="../articulos/{num}/post.jpg" alt="" loading="lazy" style="view-transition-name: img-{num}"></figure>
        <h2><span>{titulo}</span></h2>
        <div class="meta muted">{fecha}</div>
      </a>""".format(slug=d["tema"], num=num, n=n, nombre=esc(TEMAS[d["tema"]]),
                     titulo=esc(d["titulo"]), fecha=d["fecha"])

    m = re.search(r'<div class="grid">\s*', src)
    if not m:
        raise ErrorSitio('No encuentro <div class="grid"> en archivo/index.html.')
    src = src[:m.end()] + celda + "\n\n      " + src[m.end():]

    total = len(re.findall(r'<a class="cell', src))
    src, k = re.subn(r'(<span id="cuenta">)\(\d+\)(</span>)',
                     lambda mm: "{}({:02d}){}".format(mm.group(1), total, mm.group(2)), src, count=1)
    avisos = [] if k else ['No he encontrado el contador <span id="cuenta"> en archivo/index.html.']
    return src, total, avisos


# =============================================================================
#  TEMAS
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


def activar_tema(src, slug, con_foto, unir_con):
    """Activa un tema nuevo en temas/index.html. Devuelve (src, avisos, resumen)."""
    activos = nodos_activos(src)
    if slug in [a[0] for a in activos]:
        return src, [], None

    nombre = TEMAS[slug]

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


def guardar_foto(contenido, nombre_original, destino):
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
            if lado > MAX_LADO_FOTO:
                cmd += ["-Z", str(MAX_LADO_FOTO)]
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
              if l[3:] not in ("publicar.py", "publicar.command")]
    return {"ok": True, "rama": rama, "sucios": sucios}


# =============================================================================
#  PREPARAR Y PUBLICAR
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
    if d.get("tema") not in TEMAS:
        raise ErrorSitio("Elige un tema.")
    if not d.get("texto", "").strip():
        raise ErrorSitio("Falta el texto del artículo.")
    if not d.get("lugar", "").strip():
        raise ErrorSitio("Falta el lugar de escritura.")
    if exigir_foto and not d.get("foto"):
        raise ErrorSitio("Falta la foto del artículo.")


def datos_comunes(d):
    n = siguiente_numero()
    return {
        "n": n,
        "num": "{:03d}".format(n),
        "titulo": d["titulo"].strip(),
        "tema": d["tema"],
        "fecha": fecha_ddmmaa(d.get("fecha")),
        "lugar": d["lugar"].strip(),
        "pie_foto": (d.get("pie_foto") or "").strip(),
        "texto": d["texto"],
    }


def vista_previa(d):
    validar(d, exigir_foto=False)
    c = datos_comunes(d)
    return c, html_articulo(c)


def publicar(d):
    validar(d, exigir_foto=True)
    c = datos_comunes(d)
    n, num = c["n"], c["num"]
    carpeta = REPO / "articulos" / num
    if carpeta.exists():
        raise ErrorSitio("Ya existe articulos/{}.".format(num))

    tema_foto = d.get("tema_foto")

    # --- 1) Calcular TODO en memoria (si algo falla, no se escribe nada) ---
    avisos = []
    portada_src = leer("index.html")
    archivo_src = leer("archivo/index.html")
    temas_src = leer("temas/index.html")

    archivo_nuevo, total, av = actualizar_archivo(archivo_src, n, num, c)
    avisos += av

    nuevo_item = {
        "num": num, "img": "post.jpg", "vt": "img-" + num,
        "tema": esc(TEMAS[c["tema"]]), "fecha": c["fecha"], "titulo": esc(c["titulo"]),
    }
    portada_nueva, av = actualizar_portada(portada_src, nuevo_item, total)
    avisos += av

    temas_nuevo, av, resumen_tema = activar_tema(temas_src, c["tema"], bool(tema_foto), d.get("unir_con"))
    avisos += av

    articulo_html = html_articulo(c)

    foto = dataurl_a_bytes(d["foto"])
    foto_tema = dataurl_a_bytes(tema_foto) if (tema_foto and resumen_tema) else None

    # --- 2) Escribir ---
    log = []
    carpeta.mkdir(parents=True)
    (carpeta / "index.html").write_text(articulo_html, encoding="utf-8")
    log.append("articulos/{}/index.html creado".format(num))
    estado_foto = guardar_foto(foto, d.get("foto_nombre"), carpeta / "post.jpg")
    log.append("articulos/{}/post.jpg ({})".format(num, estado_foto))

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
            est = guardar_foto(foto_tema, d.get("tema_foto_nombre"), REPO / "temas" / (c["tema"] + ".jpg"))
            tocados.append("temas/{}.jpg".format(c["tema"]))
            log.append("temas/{}.jpg ({})".format(c["tema"], est))
        else:
            avisos.append("El tema nuevo no tiene foto: se ve un recuadro gris. "
                          "Cuando la tengas, guárdala como temas/{}.jpg y añade "
                          '<img src="{}.jpg" alt=""> dentro de su <span class="nodo-img">.'.format(c["tema"], c["tema"]))

    try:
        FICHERO_LUGAR.write_text(c["lugar"], encoding="utf-8")
    except OSError:
        pass

    # --- 3) Git ---
    subido = False
    git_log = []
    if not d.get("solo_archivos"):
        msg = "Nuevo artículo: " + c["titulo"]
        for etiqueta, args in (
            ("git add", ["add", "--"] + tocados),
            ("git commit", ["commit", "-m", msg, "--"] + tocados),
            ("git push", ["push"]),
        ):
            r = git(*args)
            salida = (r.stdout + r.stderr).strip()
            git_log.append("$ {}\n{}".format(etiqueta, salida))
            if r.returncode != 0:
                return {
                    "ok": False,
                    "error": "Los archivos están creados, pero falló «{}». Mira el detalle abajo.".format(etiqueta),
                    "log": log, "avisos": avisos, "git": git_log, "num": num,
                }
        subido = True

    return {"ok": True, "num": num, "log": log, "avisos": avisos, "git": git_log, "subido": subido}


# =============================================================================
#  SERVIDOR LOCAL
# =============================================================================

PREVIEW = {}   # {"num": "007", "html": "...", "foto": bytes, "mime": "image/jpeg"}


def estado():
    try:
        n = siguiente_numero()
        activos = [a[0] for a in nodos_activos(leer("temas/index.html"))]
        error = None
    except ErrorSitio as e:
        n, activos, error = 0, [], str(e)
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
        "temas": [{"slug": s, "nombre": nom, "activo": s in activos} for s, nom in TEMAS.items()],
        "git": estado_git(),
    }


class Manejador(http.server.BaseHTTPRequestHandler):
    server_version = "publicar/1.0"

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
        m = re.fullmatch(r"/articulos/(\d+)/(index\.html|post\.jpg)", ruta)
        if m and PREVIEW.get("num") == m.group(1):
            if m.group(2) == "index.html":
                return self._enviar(200, PREVIEW["html"], "text/html; charset=utf-8")
            if PREVIEW.get("foto"):
                return self._enviar(200, PREVIEW["foto"], PREVIEW.get("mime") or "image/jpeg")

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
                PREVIEW.update({"num": c["num"], "html": pagina, "foto": foto, "mime": mime})
                return self._json({"ok": True, "url": "/articulos/{}/index.html".format(c["num"])})

            if ruta == "/__publicar/api/publicar":
                resultado = publicar(datos)
                PREVIEW.clear()
                return self._json(resultado)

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
  .app { display:grid; grid-template-columns:minmax(380px,520px) 1fr; height:100vh; }
  .panel { padding:24px 28px 40px; border-right:1px solid var(--line); overflow:auto; }
  h1 { font-size:20px; margin:0 0 20px; letter-spacing:-0.01em; }
  .muted { color:var(--muted); font-weight:400; }
  label { display:block; font-size:12px; color:var(--muted); margin:0 0 16px; }
  input[type=text], input[type=date], select, textarea {
    display:block; width:100%; margin-top:5px; padding:10px 11px; font:inherit; color:var(--ink);
    border:1px solid var(--line); border-radius:6px; background:#fff;
  }
  input:focus, select:focus, textarea:focus { outline:none; border-color:var(--ink); }
  textarea { min-height:280px; resize:vertical; line-height:1.55; }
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
  #msg .aviso { color:#8a5a00; }
  pre { background:#f6f6f6; border-radius:6px; padding:12px; font-size:12px; white-space:pre-wrap; overflow:auto; }
  .git-info { font-size:12px; color:var(--muted); margin-top:20px; }
  .vista { background:#f1f1f1; display:flex; flex-direction:column; min-width:0; }
  .barra { display:flex; justify-content:space-between; align-items:center; padding:10px 16px; border-bottom:1px solid var(--line);
           background:#fff; font-size:13px; color:var(--muted); }
  .barra button { padding:5px 10px; font-size:12px; margin-left:6px; }
  .marco { flex:1; display:flex; justify-content:center; padding:16px; min-height:0; }
  iframe { width:100%; height:100%; border:1px solid var(--line); background:#fff; border-radius:4px; transition:width .2s; }
  iframe.movil { width:390px; }
  @media (max-width:900px) { .app { grid-template-columns:1fr; height:auto; } .panel { border-right:0; } .vista { height:80vh; } }
</style>
</head>
<body>
<div class="app">

  <form class="panel" id="f" autocomplete="off" onsubmit="return false">
    <h1>Nuevo artículo <span class="muted" id="num"></span></h1>

    <label>Título
      <input type="text" id="titulo" placeholder="Título del artículo">
    </label>

    <div class="fila">
      <label>Tema
        <select id="tema"></select>
      </label>
      <label>Fecha
        <input type="date" id="fecha">
      </label>
    </div>

    <div class="caja" id="nuevo-tema" hidden>
      <p><strong>Tema nuevo en Temas.</strong> Se activará solo, en un hueco libre de la pantalla.</p>
      <div class="drop" id="drop-tema">Foto del tema (opcional): arrastra o haz clic</div>
      <input type="file" id="file-tema" accept="image/*" hidden>
      <p style="margin-top:12px">Unir con (si no marcas ninguno, se une al más cercano):</p>
      <div class="checks" id="unir"></div>
    </div>

    <label>Lugar de escritura
      <input type="text" id="lugar">
    </label>

    <label>Foto del artículo
      <div class="drop" id="drop">Arrastra la foto aquí o haz clic<br>(se guarda como post.jpg)</div>
      <input type="file" id="file" accept="image/*" hidden>
    </label>

    <label>Pie de foto (opcional)
      <input type="text" id="pie">
    </label>

    <label>Texto
      <textarea id="texto" placeholder="Pega aquí el texto. Una línea en blanco separa los párrafos."></textarea>
    </label>
    <p class="ayuda">*cursiva* · **negrita** · [texto](https://enlace)</p>

    <label class="check"><input type="checkbox" id="solo"> Solo crear los archivos, sin subir a git todavía</label>

    <div class="botones">
      <button type="button" id="btn-prev">Vista previa</button>
      <button type="button" id="btn-pub" class="primario">Publicar</button>
    </div>

    <div id="msg"></div>
    <pre id="git" hidden></pre>
    <div class="git-info" id="git-info"></div>
  </form>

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
  var E = null;
  var foto = null, fotoNombre = "", temaFoto = null, temaFotoNombre = "";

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

  function mostrarMiniatura(drop, dataurl, nombre) {
    drop.innerHTML = '<img src="' + dataurl + '" alt=""><span>' + nombre.replace(/</g, "&lt;") + " · clic para cambiar</span>";
  }

  zona($("#drop"), $("#file"), function (f) {
    leer(f).then(function (d) { foto = d; fotoNombre = f.name; mostrarMiniatura($("#drop"), d, f.name); });
  });
  zona($("#drop-tema"), $("#file-tema"), function (f) {
    leer(f).then(function (d) { temaFoto = d; temaFotoNombre = f.name; mostrarMiniatura($("#drop-tema"), d, f.name); });
  });

  function datos() {
    var unir = [].slice.call(document.querySelectorAll("#unir input:checked")).map(function (c) { return c.value; });
    return {
      titulo: $("#titulo").value, tema: $("#tema").value, fecha: $("#fecha").value, lugar: $("#lugar").value,
      pie_foto: $("#pie").value, texto: $("#texto").value,
      foto: foto, foto_nombre: fotoNombre,
      tema_foto: temaFoto, tema_foto_nombre: temaFotoNombre, unir_con: unir,
      solo_archivos: $("#solo").checked
    };
  }

  function msg(clase, html) { var m = $("#msg"); m.className = clase; m.innerHTML = html; }
  function lista(items, clase) {
    if (!items || !items.length) return "";
    return "<ul" + (clase ? ' class="' + clase + '"' : "") + ">" + items.map(function (i) {
      return "<li" + (clase ? ' class="' + clase + '"' : "") + ">" + i.replace(/</g, "&lt;") + "</li>";
    }).join("") + "</ul>";
  }

  function cargarEstado() {
    return api("estado").then(function (e) {
      E = e;
      if (e.error) { msg("err", e.error); }
      $("#num").textContent = "· nº " + e.numero;
      if (!$("#fecha").value) $("#fecha").value = e.hoy;
      if (!$("#lugar").value) $("#lugar").value = e.lugar;

      var sel = $("#tema"), actual = sel.value;
      sel.innerHTML = '<option value="">Elige un tema…</option>' + e.temas.map(function (t) {
        return '<option value="' + t.slug + '">' + t.nombre + (t.activo ? "" : " · nuevo en Temas") + "</option>";
      }).join("");
      sel.value = actual;

      $("#unir").innerHTML = e.temas.filter(function (t) { return t.activo; }).map(function (t) {
        return '<label><input type="checkbox" value="' + t.slug + '"> ' + t.nombre + "</label>";
      }).join("");

      var g = e.git;
      $("#git-info").textContent = !g.ok ? "Esta carpeta no es un repositorio git: solo podrás crear los archivos."
        : "Rama: " + g.rama + (g.sucios.length ? " · otros cambios sin subir (no se tocan): " + g.sucios.join(", ") : "");
      if (!g.ok) $("#solo").checked = true;
    });
  }

  $("#tema").addEventListener("change", function () {
    var t = E && E.temas.filter(function (x) { return x.slug === $("#tema").value; })[0];
    $("#nuevo-tema").hidden = !(t && !t.activo);
  });

  $("#btn-prev").addEventListener("click", function () {
    msg("", "");
    api("vista-previa", datos()).then(function (r) {
      if (!r.ok) return msg("err", r.error);
      $("#marco").removeAttribute("srcdoc");
      $("#marco").src = r.url + "?t=" + Date.now();
    });
  });

  $("#btn-pub").addEventListener("click", function () {
    var d = datos();
    if (!d.solo_archivos && !confirm("¿Publicar «" + (d.titulo || "sin título") + "» y subirlo a la web?")) return;
    $("#btn-pub").disabled = true; $("#btn-prev").disabled = true;
    msg("", "Publicando…"); $("#git").hidden = true;
    api("publicar", d).then(function (r) {
      $("#btn-pub").disabled = false; $("#btn-prev").disabled = false;
      var cuerpo = lista(r.log) + lista(r.avisos, "aviso");
      if (r.git && r.git.length) { $("#git").textContent = r.git.join("\n\n"); $("#git").hidden = false; }
      if (!r.ok) return msg("err", (r.error || "Algo ha fallado.") + cuerpo);
      msg("ok", (r.subido ? "✓ Publicado y subido (artículo " + r.num + ")." : "✓ Archivos creados (artículo " + r.num + "), sin subir a git.") + cuerpo);
      // Dejar el formulario listo para el siguiente
      foto = null; temaFoto = null;
      ["titulo", "pie", "texto"].forEach(function (id) { $("#" + id).value = ""; });
      $("#tema").value = ""; $("#nuevo-tema").hidden = true;
      $("#drop").innerHTML = "Arrastra la foto aquí o haz clic<br>(se guarda como post.jpg)";
      $("#drop-tema").innerHTML = "Foto del tema (opcional): arrastra o haz clic";
      cargarEstado();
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

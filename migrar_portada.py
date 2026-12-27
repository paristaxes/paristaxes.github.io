#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
migrar_portada.py · Se ejecuta UNA sola vez.

Pasa todos los artículos que ya tienes al diseño con la foto a pantalla completa
(como el vídeo de inicio): título, fecha y etiquetas encima, flecha «Desliza»,
y el texto empezando justo debajo.

  · articulos/NNN/index.html  → nueva estructura (la foto, la cabecera y el título suben a la portada)
  · estilo.css                → unas reglas nuevas al final (con marca, para no duplicarlas)

No toca nada más ni hace git. Si algo no te gusta, `git checkout .` lo deja como estaba.
Es seguro ejecutarlo varias veces: lo que ya está convertido se salta.

Uso:  python3 migrar_portada.py
"""

import sys

import publicar as P


def main():
    carpeta = P.REPO / "articulos"
    paginas = sorted(p for p in carpeta.glob("*/index.html") if p.parent.name.isdigit())
    if not paginas:
        sys.exit("✗ No encuentro artículos en articulos/.")

    problemas, cambios, saltados = [], {}, []
    for ruta in paginas:
        rel = str(ruta.relative_to(P.REPO))
        try:
            nuevo, cambiado = P.a_portada_grande(ruta.read_text(encoding="utf-8"))
        except P.ErrorSitio as e:
            problemas.append("{}: {}".format(rel, e))
            continue
        if cambiado:
            cambios[rel] = nuevo
        else:
            saltados.append(rel)

    ruta_css = P.REPO / "estilo.css"
    if not ruta_css.is_file():
        problemas.append("No encuentro estilo.css en la raíz.")
    else:
        css = ruta_css.read_text(encoding="utf-8")
        if P.MARCA_CSS_PORTADA not in css:
            cambios["estilo.css"] = css.rstrip() + "\n\n" + P.CSS_PORTADA_ARTICULO

    if problemas:
        print("\n✗ No he escrito nada. Hay que arreglar esto antes:\n")
        for t in problemas:
            print("   · " + t)
        sys.exit(1)

    if not cambios:
        sys.exit("✓ Todo está ya convertido. No hay nada que hacer.")

    print("\nSe van a modificar {} archivo(s):".format(len(cambios)))
    for rel in sorted(cambios):
        print("   · " + rel)
    if saltados:
        print("\nYa convertidos (se saltan): " + ", ".join(s.split("/")[1] for s in saltados))

    if input("\n¿Aplicar? (s/n) ").strip().lower() not in ("s", "si", "sí", "y"):
        sys.exit("Nada cambiado.")

    for rel, texto in cambios.items():
        (P.REPO / rel).write_text(texto, encoding="utf-8")

    print("\n✓ Hecho. Abre un artículo en local para verlo y, si te gusta, súbelo todo (artículos y estilo.css).")
    print("  Los artículos nuevos que publiques con la aplicación ya saldrán con este diseño.\n")


if __name__ == "__main__":
    main()

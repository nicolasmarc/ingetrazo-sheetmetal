# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Nicolas Marc and IngeTrazo contributors.
"""The panel's words in English, French or Spanish.

Texts are written in English in the code; ``T`` gives them in French or
Spanish when IngeTrazo is set to that language (``es-MX`` → ``es``), or when
the ``SHEETMETAL_LANG`` environment variable says ``fr``, ``es`` or ``en``.
Any other language, or a text missing from a table, stays in English.
"""
from __future__ import annotations

import os

LANGUAGES = ("en", "fr", "es")
_forced = None


def set_language(code):
    global _forced
    _forced = code


def language() -> str:
    if _forced:
        return _forced
    env = os.environ.get("SHEETMETAL_LANG", "").strip().lower()
    if env in LANGUAGES:
        return env
    try:
        from core.i18n import current_language
        code = str(current_language() or "en")
    except Exception:                                        # noqa: BLE001
        return "en"
    code = code.lower().replace("_", "-")
    for lg in ("fr", "es"):
        if code == lg or code.startswith(lg + "-"):
            return lg
    return "en"


def T(text: str, **kw) -> str:
    out = TABLES.get(language(), {}).get(text, text)
    return out.format(**kw) if kw else out


FR = {
    "Shortest flange: {v}": "Bord mini : {v}",
    "Edge too short: at least {v}": "Côté trop court : au moins {v}",
    "Smallest bend: {v}": "Pli mini : {v}",
    "Largest bend: {v} (beyond: hem)": "Pli maxi : {v} (au-delà : ourlet)",
    "Smallest inner radius: {v}": "Rayon intérieur mini : {v}",
    "New sheet": "Nouvelle tôle",
    "Base plate": "Tôle de base",
    "Sheet loft": "Lissage tôle",
    "Width": "Largeur",
    "Depth": "Profondeur",
    "A flat face selected in the model is used as the plate's outline. Two outlines selected (a rectangle and a circle, at two heights) make the sheet loft between them; two open curves too.":
        "Une face plane sélectionnée dans le modèle sert de contour à la tôle. Deux contours sélectionnés (un rectangle et un cercle, à deux hauteurs) donnent le lissage tôle entre eux ; deux courbes ouvertes aussi.",
    "One outline is closed and the other open: select two closed outlines or two open curves.":
        "Un contour est fermé et l'autre ouvert : sélectionne deux contours fermés ou deux courbes ouvertes.",
    "Select exactly two closed outlines (for example a rectangle and a circle), or nothing to use the values of the Sheet loft section.":
        "Sélectionne exactement deux contours fermés (par exemple un rectangle et un cercle), ou rien pour prendre les valeurs de la section Lissage tôle.",
    "Material": "Matière",
    "Thickness": "Épaisseur",
    "Inner radius": "Rayon intérieur",
    "K-factor": "Facteur K",
    "Apply to the selected part": "Appliquer à la pièce sélectionnée",
    "Bottom": "Bas",
    "Size": "Taille",
    "Sides": "Côtés",
    "Rectangle and ellipse: width / depth. Circle and polygon: Ø (first box).":
        "Rectangle et ellipse : largeur / profondeur. Cercle et polygone : Ø (première case).",
    "Top": "Haut",
    "Offset X / Y": "Décalage X / Y",
    "Height": "Hauteur",
    "Segments of a curve": "Segments d'une courbe",
    "Seam (bottom edge)": "Soudure (côté bas n°)",
    "Update the selected loft": "Mettre à jour le lissage sélectionné",
    "Selected part": "Pièce sélectionnée",
    "Select a sheet part to see its flat pattern and handles.":
        "Sélectionne une pièce de tôle pour voir son développé et ses poignées.",
    "Unfold": "Déplier",
    "Refold": "Replier",
    "Show the handles": "Afficher les poignées",
    "Rules": "Règles",
    "Shortest flange": "Bord mini",
    "Starting values: set them to your press brake and tools.":
        "Valeurs de départ : règle-les selon ta presse plieuse et tes outils.",
    "Yellow arrow: pull or push an edge (on a flange's side: narrower or longer). Blue arrows: fold "
    "a flange. Orange arc: bend angle. Green square: scale. Purple square at a corner: click to close "
    "it (one way, the other, open). After a drag, type a value. Delete over an arc: remove that flange.":
        "Flèche jaune : tirer ou pousser un côté (sur le côté d'un bord : plus étroit ou plus long). "
        "Flèches bleues : plier un bord. Arc orange : angle de pliage. Carré vert : échelle. Carré "
        "violet dans un angle : clic pour le fermer (dans un sens, dans l'autre, ouvert). Après un "
        "glisser, tape une valeur. Suppr sur un arc : enlever ce bord.",
    "Sheet {t}": "Tôle {t}",
    "Both sections must be convex.": "Les deux sections doivent être convexes.",
    "Sheet loft {t}": "Lissage tôle {t}",
    "Flat pattern {a} × {b}": "Développé {a} × {b}",
    "Area {a} · mass {m} kg": "Surface {a} · masse {m} kg",
    "Largest stretch {s} %": "Étirement maxi {s} %",
    "Seam length {l}": "Longueur de soudure {l}",
    "Folded sheet · {n} bends": "Tôle pliée · {n} plis",
    "Thickness {t} · inner radius {r} · K {k}": "Épaisseur {t} · rayon intérieur {r} · K {k}",
    "Within the sheet-metal rules": "Dans les règles de tôlerie",
    "Shown flat": "Affichée dépliée",
    "Sheet Metal": "Tôlerie",
    "Sheet Metal: base plate": "Tôlerie : tôle de base",
    "Sheet Metal: sheet loft": "Tôlerie : lissage tôle",
    "Steel": "Acier",
    "Stainless steel": "Inox",
    "Aluminium": "Aluminium",
    "Galvanised steel": "Acier galvanisé",
    "Copper": "Cuivre",
    "Rectangle": "Rectangle",
    "Circle": "Cercle",
    "Ellipse": "Ellipse",
    "Polygon": "Polygone",
    "Bend reliefs where a flange stops short": "Dégagements de pli quand un bord s'arrête avant le coin",
    "Collision between panels {a} and {b}": "Collision entre les panneaux {a} et {b}",
    "Corner gap": "Jeu d'angle",
    "Corner joint: a flange on each edge first": "Jonction d'angle : d'abord un bord sur chaque côté",
    "Corner joint: square corners only": "Jonction d'angle : seulement aux angles droits",
    "Corner joint: two 90° flanges folded the same way": "Jonction d'angle : deux bords à 90° pliés du même côté",
    "DOWN": "BAS",
    "Export the flat pattern (DXF)…": "Exporter le développé (DXF)…",
    "Narrowest flange: {v}": "Bord le plus étroit : {v}",
    "No developable sheet between these sections (top tilted too far?).":
        "Pas de tôle développable entre ces sections (haut trop incliné ?).",
    "Top tilt X / Y": "Inclinaison du haut X / Y",
    "UP": "HAUT",
    "One DXF file per part": "Un fichier DXF par pièce",
    "With several parts selected: a file for each, in the folder you choose, named after the part.":
        "Avec plusieurs pièces sélectionnées : un fichier pour chacune, dans le dossier choisi, au nom de la pièce.",
    "Folder for the DXF files": "Dossier des fichiers DXF",
    "Saved {n} DXF files in {f}": "{n} fichiers DXF enregistrés dans {f}",
    "Select one or more sheet parts first.": "Sélectionne d'abord une ou plusieurs pièces de tôle.",
    "flat patterns": "developpes",
    "Sheet": "Tôle",
    "Saved: {p} ({n} flat patterns)": "Enregistré : {p} ({n} développés)",
    "{n} sheet parts selected: Unfold, Refold and the DXF act on all of them.":
        "{n} pièces de tôle sélectionnées : Déplier, Replier et le DXF agissent sur toutes.",
    "{name}: {a} × {b}": "{name} : {a} × {b}",
    "Automatic: DIN 6935": "Automatique : DIN 6935",
    "Automatic: Machinery's Handbook": "Automatique : Machinery's Handbook",
    "My table (r/t : K)": "Ma table (r/e : K)",
    "Fixed value": "Valeur fixe",
    "Pairs r/t : K separated by ;  (read in a straight line between the rows). Your own bending tests.":
        "Couples r/e : K séparés par ;  (lus en ligne droite entre les lignes). Tes propres essais de pliage.",
    "Value": "Valeur",
    "Table": "Table",
    "K used: {k} (r/t = {q})": "K utilisé : {k} (r/e = {q})",
    "table unreadable: default table used": "table illisible : table par défaut utilisée",
    "my table": "ma table",
    "fixed": "fixe",
    "Help": "Aide",
    "Make the selected faces a sheet": "Faire une tôle des faces sélectionnées",
    "Faces drawn by hand or imported (a funnel, a hopper...): they become a sheet part you can unfold and export.":
        "Faces dessinées à la main ou importées (entonnoir, trémie…) : elles deviennent une pièce de tôle à déplier et exporter.",
    "Select the faces of the sheet first.": "Sélectionne d'abord les faces de la tôle.",
    "Sheet from faces · {n} bend lines": "Tôle faite de faces · {n} lignes de pli",
    "Largest gap when unfolded {g}": "Plus grand écart au dépliage {g}",
    "Bend {a} {d}": "Pli {a} {d}",
    "The flat pattern overlaps itself ({n} places): cut it in two.": "Le développé se chevauche ({n} endroits) : coupe-le en deux.",
    "Not developable: the surface must stretch to lie flat.": "Pas développable : la surface doit s'étirer pour se mettre à plat.",
}

ES = {
    "Shortest flange: {v}": "Pestaña mínima: {v}",
    "Edge too short: at least {v}": "Lado demasiado corto: al menos {v}",
    "Smallest bend: {v}": "Doblez mínimo: {v}",
    "Largest bend: {v} (beyond: hem)": "Doblez máximo: {v} (más allá: dobladillo)",
    "Smallest inner radius: {v}": "Radio interior mínimo: {v}",
    "New sheet": "Nueva chapa",
    "Base plate": "Chapa base",
    "Sheet loft": "Transición de chapa",
    "Width": "Ancho",
    "Depth": "Fondo",
    "A flat face selected in the model is used as the plate's outline. Two outlines selected (a rectangle and a circle, at two heights) make the sheet loft between them; two open curves too.":
        "Una cara plana seleccionada en el modelo sirve de contorno de la chapa. Dos contornos seleccionados (un rectángulo y un círculo, a dos alturas) dan la transición de chapa entre ellos; dos curvas abiertas también.",
    "One outline is closed and the other open: select two closed outlines or two open curves.":
        "Un contorno es cerrado y el otro abierto: selecciona dos contornos cerrados o dos curvas abiertas.",
    "Select exactly two closed outlines (for example a rectangle and a circle), or nothing to use the values of the Sheet loft section.":
        "Selecciona exactamente dos contornos cerrados (por ejemplo un rectángulo y un círculo), o nada para usar los valores de la sección Transición de chapa.",
    "Material": "Material",
    "Thickness": "Espesor",
    "Inner radius": "Radio interior",
    "K-factor": "Factor K",
    "Apply to the selected part": "Aplicar a la pieza seleccionada",
    "Bottom": "Abajo",
    "Size": "Tamaño",
    "Sides": "Lados",
    "Rectangle and ellipse: width / depth. Circle and polygon: Ø (first box).":
        "Rectángulo y elipse: ancho / fondo. Círculo y polígono: Ø (primera casilla).",
    "Top": "Arriba",
    "Offset X / Y": "Desfase X / Y",
    "Height": "Altura",
    "Segments of a curve": "Segmentos de una curva",
    "Seam (bottom edge)": "Costura (lado inferior n.º)",
    "Update the selected loft": "Actualizar la transición seleccionada",
    "Selected part": "Pieza seleccionada",
    "Select a sheet part to see its flat pattern and handles.":
        "Selecciona una pieza de chapa para ver su desarrollo y sus tiradores.",
    "Unfold": "Desplegar",
    "Refold": "Replegar",
    "Show the handles": "Mostrar los tiradores",
    "Rules": "Reglas",
    "Shortest flange": "Pestaña mínima",
    "Starting values: set them to your press brake and tools.":
        "Valores iniciales: ajústalos a tu plegadora y tus herramientas.",
    "Yellow arrow: pull or push an edge (on a flange's side: narrower or longer). Blue arrows: fold "
    "a flange. Orange arc: bend angle. Green square: scale. Purple square at a corner: click to close "
    "it (one way, the other, open). After a drag, type a value. Delete over an arc: remove that flange.":
        "Flecha amarilla: tirar o empujar un lado (en el lado de una pestaña: más estrecha o más "
        "larga). Flechas azules: doblar una pestaña. Arco naranja: ángulo de doblez. Cuadrado verde: "
        "escala. Cuadrado violeta en una esquina: clic para cerrarla (en un sentido, en el otro, "
        "abierta). Tras arrastrar, escribe un valor. Supr sobre un arco: quitar esa pestaña.",
    "Sheet {t}": "Chapa {t}",
    "Both sections must be convex.": "Las dos secciones deben ser convexas.",
    "Sheet loft {t}": "Transición de chapa {t}",
    "Flat pattern {a} × {b}": "Desarrollo {a} × {b}",
    "Area {a} · mass {m} kg": "Superficie {a} · masa {m} kg",
    "Largest stretch {s} %": "Estiramiento máximo {s} %",
    "Seam length {l}": "Longitud de costura {l}",
    "Folded sheet · {n} bends": "Chapa plegada · {n} dobleces",
    "Thickness {t} · inner radius {r} · K {k}": "Espesor {t} · radio interior {r} · K {k}",
    "Within the sheet-metal rules": "Dentro de las reglas de calderería",
    "Shown flat": "Mostrada desplegada",
    "Sheet Metal": "Chapa",
    "Sheet Metal: base plate": "Chapa: chapa base",
    "Sheet Metal: sheet loft": "Chapa: transición de chapa",
    "Steel": "Acero",
    "Stainless steel": "Acero inoxidable",
    "Aluminium": "Aluminio",
    "Galvanised steel": "Acero galvanizado",
    "Copper": "Cobre",
    "Rectangle": "Rectángulo",
    "Circle": "Círculo",
    "Ellipse": "Elipse",
    "Polygon": "Polígono",
    "Bend reliefs where a flange stops short": "Alivios de doblez cuando una pestaña termina antes de la esquina",
    "Collision between panels {a} and {b}": "Colisión entre los paneles {a} y {b}",
    "Corner gap": "Holgura de esquina",
    "Corner joint: a flange on each edge first": "Unión de esquina: primero una pestaña en cada lado",
    "Corner joint: square corners only": "Unión de esquina: solo en esquinas rectas",
    "Corner joint: two 90° flanges folded the same way": "Unión de esquina: dos pestañas a 90° dobladas hacia el mismo lado",
    "DOWN": "ABAJO",
    "Export the flat pattern (DXF)…": "Exportar el desarrollo (DXF)…",
    "Narrowest flange: {v}": "Pestaña más estrecha: {v}",
    "No developable sheet between these sections (top tilted too far?).":
        "No hay chapa desarrollable entre estas secciones (¿arriba demasiado inclinada?).",
    "Top tilt X / Y": "Inclinación de arriba X / Y",
    "UP": "ARRIBA",
    "One DXF file per part": "Un archivo DXF por pieza",
    "With several parts selected: a file for each, in the folder you choose, named after the part.":
        "Con varias piezas seleccionadas: un archivo para cada una, en la carpeta elegida, con el nombre de la pieza.",
    "Folder for the DXF files": "Carpeta de los archivos DXF",
    "Saved {n} DXF files in {f}": "{n} archivos DXF guardados en {f}",
    "Select one or more sheet parts first.": "Selecciona primero una o varias piezas de chapa.",
    "flat patterns": "desarrollos",
    "Sheet": "Chapa",
    "Saved: {p} ({n} flat patterns)": "Guardado: {p} ({n} desarrollos)",
    "{n} sheet parts selected: Unfold, Refold and the DXF act on all of them.":
        "{n} piezas de chapa seleccionadas: Desplegar, Replegar y el DXF actúan sobre todas.",
    "{name}: {a} × {b}": "{name}: {a} × {b}",
    "Automatic: DIN 6935": "Automático: DIN 6935",
    "Automatic: Machinery's Handbook": "Automático: Machinery's Handbook",
    "My table (r/t : K)": "Mi tabla (r/e : K)",
    "Fixed value": "Valor fijo",
    "Pairs r/t : K separated by ;  (read in a straight line between the rows). Your own bending tests.":
        "Pares r/e : K separados por ;  (leídos en línea recta entre filas). Tus propias pruebas de plegado.",
    "Value": "Valor",
    "Table": "Tabla",
    "K used: {k} (r/t = {q})": "K usado: {k} (r/e = {q})",
    "table unreadable: default table used": "tabla ilegible: se usa la tabla por defecto",
    "my table": "mi tabla",
    "fixed": "fijo",
    "Help": "Ayuda",
    "Make the selected faces a sheet": "Hacer una chapa con las caras seleccionadas",
    "Faces drawn by hand or imported (a funnel, a hopper...): they become a sheet part you can unfold and export.":
        "Caras dibujadas a mano o importadas (embudo, tolva…): se vuelven una pieza de chapa para desplegar y exportar.",
    "Select the faces of the sheet first.": "Selecciona primero las caras de la chapa.",
    "Sheet from faces · {n} bend lines": "Chapa de caras · {n} líneas de doblez",
    "Largest gap when unfolded {g}": "Mayor separación al desplegar {g}",
    "Bend {a} {d}": "Doblez {a} {d}",
    "The flat pattern overlaps itself ({n} places): cut it in two.": "El desarrollo se solapa ({n} lugares): córtalo en dos.",
    "Not developable: the surface must stretch to lie flat.": "No desarrollable: la superficie debe estirarse para quedar plana.",
}

TABLES = {"fr": FR, "es": ES}

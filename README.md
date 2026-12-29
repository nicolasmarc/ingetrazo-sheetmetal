# Tôlerie / Sheet Metal — extension IngeTrazo

![Tôlerie / Sheet Metal](screenshots/sheetmetal.png)

*Français ci-dessous — English further down.*

## Français

Pièces de tôle pliée et lissages de tôle développables, avec leur développé exact.

**Tôle de base** : une face plane sélectionnée sert de contour, sinon un rectangle (largeur × profondeur).

**Manipulation directe** (pièce sélectionnée, poignées affichées) :
- flèche jaune sur un côté libre : tirer / pousser le côté (tôle de base) ou la longueur du bord (bord plié) ;
- flèches bleues : plier un nouveau bord à 90° vers le côté tiré, sa longueur suit la souris ;
- arc orange sur un pli : angle de pliage (crans tous les 15°) ;
- après un glisser, taper un nombre : le geste est refait avec exactement cette valeur (une seule annulation) ;
- flèche jaune sur le côté d'un bord : le rétrécir (dégagements de pli automatiques) ou le prolonger au-delà de son pli ;
- carré violet dans un angle entre deux bords à 90° : clic pour fermer l'angle (un bord recouvre l'autre, avec le jeu d'angle), clic encore pour l'autre sens, puis ouvert ;
- carré vert : échelle de la pièce (épaisseur, rayon et angles gardés ; tape ×1,5 ou une longueur) ;
- Suppr sur un arc : enlever ce bord et ce qui y est accroché.

Collisions : deux panneaux dont la matière se chevauche sont signalés pendant le geste et dans le panneau.

Chaque geste est bridé par les règles de tôlerie (bord mini = 4 × épaisseur par défaut, angle 1°–179°, rayon intérieur mini selon la matière) ; la poignée passe en orange et dit pourquoi. Ce sont des valeurs de départ à régler selon ta presse et tes outils.

**Lissage tôle** : entre deux sections convexes (rectangle, cercle, ellipse, polygone, décalage X / Y), le haut éventuellement incliné. Chaque génératrice relie deux points où les sections ont des tangentes parallèles : la tôle est développable (faces planes et cônes), le développé est exact (étirement 0 %).

**Faire une tôle des faces sélectionnées** : des faces dessinées ou importées (entonnoir, trémie…) deviennent une pièce de tôle : dépliage exact face par face, écart mesuré si la surface n'est pas développable, chevauchements signalés, lignes de pli (pli > 20°) et leurs angles. Épaisseur : au milieu des faces, du côté de la flèche ou à l'opposé (chaque arête vive devient un vrai pli du rayon intérieur : longueur de pli moins les retraits), ou fibre neutre sans correction. **Symétrie en direct** (une moitié modélisée, l'autre en miroir, soudées le long du plan), **coupe par un plan**, **soudage** de tôles de faces, **ouverture** d'une arête au développé (trémie, tube).

**Déplier / Replier** : la pièce s'affiche à plat dans le plan de sa base, lignes de pli en orange. Développé sur la fibre neutre (facteur K), cotes hors tout, surface, masse.

**Perçages et lumières** : trous ronds ou lumières rectangulaires, seuls ou en ligne (nombre, entraxe), placés d'un clic sur une face plane (tôle pliée ou tôle faite de faces) ou sur un lissage (ancrés sur la tôle, ils suivent ses déplacements). Refusés s'ils débordent de la face ou se chevauchent ; signalés s'ils sont trop près d'un pli (r + 2 t).

**Bords** : ourlets plat, ouvert ou goutte d'eau ; décrochements ; bord sur arête de pli. **Formage** : ouïes et emboutis (calque FORM au développé). **Découpes** : coins chanfreinés ou arrondis, encoches carrées ou en U dans un côté libre, languettes découpées-pliées (découpe en U dans une face, languette relevée suivant sa ligne de pli, perçage au bout).

**Renforts** : goussets soudés (plaques triangulaires dans l'angle d'un pli, coin chanfreiné pour dégager le rayon ; chacun est une pièce avec son développé) et nervures embouties en travers d'un pli (montrées sur le modèle, repérées au développé, calque RIB ; la nervure étire un peu le métal, le développé garde le pli simple).

**Assemblage** : tenons et mortaises entre deux pièces sélectionnées (les arêtes d'une pièce posées sur une face de l'autre reçoivent les tenons, la face les mortaises, avec un jeu) ; si une pièce bouge ensuite, le panneau le signale. Charnière entre deux plaques bord à bord (charnons roulés autour d'une broche, alternés, déroulés au développé). Tenons à fleur du bord de l'autre pièce : encoches ouvertes. Aperçu avant d'appliquer. Nomenclature des tôles en CSV (matière, épaisseur, développé, surface, masse ; pièces identiques comptées ensemble).

**Export DXF du développé** (R12) : calques OUTLINE (contour), HOLE (perçages, lumières, mortaises), BEND (axes de pli), BRAKE (plis intérieurs : génératrices d'un lissage regroupées en plis de presse, facettes d'un cône), BEND_LIMIT (début / fin de pli), RULING (génératrices d'un lissage), RIB (nervures), TEXT (angle de chaque pli, signé — 90°, -125° : moins = vers le bas vu du dessin — ou avec HAUT / BAS ; angle de pliage ou angle intérieur au choix ; rayon), dans l'unité du document (`$INSUNITS`).

Unités : celles du document (mm, cm, m, in, ft). Langues : français, anglais, espagnol.

Limites de la 0.3 : tenons seulement sur les arêtes de la tôle de base ; jonctions d'angle seulement entre deux bords à 90° pliés du même côté sur un angle droit ; collisions vérifiées entre panneaux, pas dans les plis ; en STEP, avec l'extension STEP / IGES 0.6.3 ou plus, les plis sortent en vrais cylindres et les faces planes exactes (la conversion en tôle d'un logiciel de CAO a été vérifiée).

Demande IngeTrazo 0.6.6 ou plus récent.

## English

Folded sheet-metal parts and developable sheet lofts, with their exact flat pattern.

**Base plate**: a selected flat face gives the outline, otherwise a rectangle (width × depth).

**Direct manipulation** (part selected, handles shown):
- yellow arrow on a free edge: pull / push the edge (base plate) or the flange length;
- blue arrows: fold a new 90° flange towards the side dragged, its length following the mouse;
- orange arc on a bend: the bend angle (snaps every 15°);
- after a drag, type a number: the gesture is redone with exactly that value (one undo step);
- yellow arrow on a flange's side: narrow it (bend reliefs are cut) or extend it past its bend;
- purple square in a corner between two 90° flanges: click to close the corner (one flange covers the other, with the corner gap), click again for the other way, then open;
- green square: scale the part (thickness, radius and angles kept; type ×1.5 or a length);
- Delete over an arc: remove that flange and what hangs on it.

Collisions: two panels whose material overlaps are flagged during the gesture and in the panel.

Every gesture is clamped to the sheet-metal rules (shortest flange 4 × thickness by default, angle 1°–179°, minimum inner radius per material); the handle turns orange and says why. These are starting values to set to your press brake and tools.

**Sheet loft**: between two convex sections (rectangle, circle, ellipse, polygon, X / Y offset), the top one optionally tilted. Each ruling joins two points where the sections have parallel tangents, so the sheet is developable (flat faces and cones) and its flat pattern exact (0 % stretch).

**Make the selected faces a sheet**: faces drawn or imported (funnel, hopper...) become a sheet part: exact face-by-face unfolding, gap measured when the surface is not developable, overlaps flagged, bend lines (folds > 20°) and their angles. Thickness: on the middle of the faces, on the arrow's side or away from it (every sharp edge becomes a real bend of the inner radius: bend allowance less the setbacks), or the neutral fibre with no correction. **Live symmetry** (one half modelled, the other mirrored, welded along the plane), **cut by a plane**, **weld** sheets from faces, **open** an edge in the flat pattern (hopper, tube).

**Unfold / Refold**: the part is shown flat in its base plane, bend lines in orange. Flat pattern on the neutral fibre (K-factor), overall size, area, mass.

**Holes and slots**: round holes or rectangular slots, alone or in a row (count, pitch), placed with a click on a flat face (folded parts and parts made from faces) or on a loft (anchored on the sheet, they follow it when it moves). Refused when they cross the face's border or overlap; flagged when too near a bend (r + 2 t).

**Edges**: flat, open or teardrop hems; jogs; flange on the edge of a bend. **Forming**: louvres and embosses (FORM layer in the flat pattern). **Cuts**: chamfered or rounded corners, square or U notches in a free edge, lanced tabs (a U cut in a face, the tongue folded out along its bend line, a hole at its end).

**Reinforcement**: welded gussets (triangular plates in a bend's corner, corner cut to clear the radius; each is a part with its own flat pattern) and pressed ribs across a bend (shown on the model, marked on the flat pattern, RIB layer; the rib stretches the metal a little, the flat pattern keeps the plain bend).

**Assembly**: tabs and slots between two selected parts (the edges of one part resting on a face of the other get the tabs, the face the slots, with a clearance); if a part moves afterwards, the panel says so. Hinge between two plates edge to edge (knuckles rolled round a pin, taking turns, unrolled in the flat pattern). Tabs flush with the other part's edge: open notches. Preview before applying. Bill of sheets as CSV (material, thickness, flat size, area, mass; same parts counted together).

**Flat pattern DXF export** (R12): layers OUTLINE, HOLE (holes, slots), BEND (bend centre lines), BRAKE (inner bends: a loft's rulings gathered into press-brake lines, a cone's facets), BEND_LIMIT, RULING (a loft's rulings), RIB (pressed ribs), TEXT (each bend's angle, signed — 90°, -125°: minus = down as drawn — or with UP / DOWN; bend angle or included angle, as chosen; radius), in the document's unit (`$INSUNITS`).

Units: the document's (mm, cm, m, in, ft). Languages: English, French, Spanish.

Limits of 0.3: tabs only on the base plate's edges; corner joints only between two 90° flanges folded the same way on a square corner; collisions checked between panels, not inside bends; in STEP, with the STEP / IGES extension 0.6.3 or later, bends come out as true cylinders and flat faces exact (a CAD program's sheet-metal conversion was checked).

Needs IngeTrazo 0.6.6 or newer.

GPL-3.0-or-later · © 2026 Nicolas Marc

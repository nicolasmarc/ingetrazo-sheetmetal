# Tôlerie / Sheet Metal — extension IngeTrazo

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

**Faire une tôle des faces sélectionnées** : des faces dessinées ou importées (entonnoir, trémie…) deviennent une pièce de tôle : dépliage exact face par face, écart mesuré si la surface n'est pas développable, chevauchements signalés, lignes de pli (pli > 20°) et leurs angles. La surface dessinée est prise comme fibre neutre ; ses arêtes vives n'ont pas de rayon, donc pas de correction de pli (facteur K).

**Déplier / Replier** : la pièce s'affiche à plat dans le plan de sa base, lignes de pli en orange. Développé sur la fibre neutre (facteur K), cotes hors tout, surface, masse.

**Export DXF du développé** (R12) : calques OUTLINE (contour), BEND (axes de pli), BEND_LIMIT (début / fin de pli), RULING (génératrices d'un lissage), TEXT (angle, sens, rayon de chaque pli), dans l'unité du document (`$INSUNITS`).

Unités : celles du document (mm, cm, m, in, ft). Langues : français, anglais, espagnol.

Limites de la 0.2 : jonctions d'angle seulement entre deux bords à 90° pliés du même côté sur un angle droit ; collisions vérifiées entre panneaux, pas dans les plis ; la tôle s'exporte en STEP comme un maillage (faces exactes : prochaine étape, dans l'extension STEP).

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

**Make the selected faces a sheet**: faces drawn or imported (funnel, hopper...) become a sheet part: exact face-by-face unfolding, gap measured when the surface is not developable, overlaps flagged, bend lines (folds > 20°) and their angles. The drawn surface is taken as the neutral fibre; its sharp edges have no radius, so no bend correction (K-factor).

**Unfold / Refold**: the part is shown flat in its base plane, bend lines in orange. Flat pattern on the neutral fibre (K-factor), overall size, area, mass.

**Flat pattern DXF export** (R12): layers OUTLINE, BEND (bend centre lines), BEND_LIMIT, RULING (a loft's rulings), TEXT (angle, direction, radius of each bend), in the document's unit (`$INSUNITS`).

Units: the document's (mm, cm, m, in, ft). Languages: English, French, Spanish.

Limits of 0.2: corner joints only between two 90° flanges folded the same way on a square corner; collisions checked between panels, not inside bends; the sheet exports to STEP as a mesh (exact faces: next step, in the STEP extension).

Needs IngeTrazo 0.6.6 or newer.

GPL-3.0-or-later · © 2026 Nicolas Marc

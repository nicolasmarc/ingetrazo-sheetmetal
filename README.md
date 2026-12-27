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
- Suppr sur un arc : enlever ce bord et ce qui y est accroché.

Chaque geste est bridé par les règles de tôlerie (bord mini = 4 × épaisseur par défaut, angle 1°–179°, rayon intérieur mini selon la matière) ; la poignée passe en orange et dit pourquoi. Ce sont des valeurs de départ à régler selon ta presse et tes outils.

**Lissage tôle** : entre deux sections convexes sur des plans parallèles (rectangle, cercle, ellipse, polygone, décalage X / Y). Chaque génératrice relie deux points où les sections ont des tangentes parallèles : la tôle est développable (faces planes et cônes), le développé est exact (étirement 0 %).

**Déplier / Replier** : la pièce s'affiche à plat dans le plan de sa base, lignes de pli en orange. Développé sur la fibre neutre (facteur K), cotes hors tout, surface, masse.

Unités : celles du document (mm, cm, m, in, ft). Langues : français, anglais, espagnol.

Limites de la 0.1 : les bords occupent toute la longueur de leur côté (angle ouvert de (r + t) × (r + t) entre deux bords voisins, pas encore de jonction d'angle ni de dégagement) ; pas de contrôle de collision entre bords ; lissage seulement entre plans parallèles ; pas d'export du développé ; la tôle s'exporte en STEP comme un maillage (les faces exactes arrivent avec l'extension STEP).

Demande IngeTrazo 0.6.6 ou plus récent.

## English

Folded sheet-metal parts and developable sheet lofts, with their exact flat pattern.

**Base plate**: a selected flat face gives the outline, otherwise a rectangle (width × depth).

**Direct manipulation** (part selected, handles shown):
- yellow arrow on a free edge: pull / push the edge (base plate) or the flange length;
- blue arrows: fold a new 90° flange towards the side dragged, its length following the mouse;
- orange arc on a bend: the bend angle (snaps every 15°);
- after a drag, type a number: the gesture is redone with exactly that value (one undo step);
- Delete over an arc: remove that flange and what hangs on it.

Every gesture is clamped to the sheet-metal rules (shortest flange 4 × thickness by default, angle 1°–179°, minimum inner radius per material); the handle turns orange and says why. These are starting values to set to your press brake and tools.

**Sheet loft**: between two convex sections on parallel planes (rectangle, circle, ellipse, polygon, X / Y offset). Each ruling joins two points where the sections have parallel tangents, so the sheet is developable (flat faces and cones) and its flat pattern exact (0 % stretch).

**Unfold / Refold**: the part is shown flat in its base plane, bend lines in orange. Flat pattern on the neutral fibre (K-factor), overall size, area, mass.

Units: the document's (mm, cm, m, in, ft). Languages: English, French, Spanish.

Limits of 0.1: flanges run the whole length of their edge (an open (r + t) × (r + t) corner between neighbours, no corner joint or relief yet); no collision check between flanges; lofts between parallel planes only; no flat-pattern export; the sheet exports to STEP as a mesh (exact faces will come with the STEP extension).

Needs IngeTrazo 0.6.6 or newer.

GPL-3.0-or-later · © 2026 Nicolas Marc

# Changelog

## 0.3.29

- FR : DXF : les trous ronds sont écrits en vrais cercles (CIRCLE), même quand le modèle les dessine en polygones (au moins 8 côtés réguliers) : le logiciel de découpe les suit à vitesse régulière et les reconnaît comme perçages. Le fichier reste en R12. Option « Trous en polylignes » pour les logiciels qui demandent des polylignes ; les oblongs et autres formes restent en polylignes.
- EN: DXF: round holes are written as true circles (CIRCLE), even when the model draws them as polygons (at least 8 even sides): the cutting program follows them at an even speed and knows them for holes. The file stays R12. A "Holes as polylines" option for programs that ask for polylines; slots and other shapes stay polylines.

## 0.3.28

- FR : développé d'une tôle de faces où deux plis se rejoignent à un coin (trémie, caisson, rebords en onglet sans dégagement) : chaque face déplaçait son coin selon ses seuls plis, le coin se dédoublait, le développé se chevauchait et le contour du DXF sortait en morceaux, inutilisable en découpe. Le coin reste maintenant un seul point.
- FR : une face percée de nombreux trous (triangles longs et fins) dérivait d'une fraction de micron au dépliage, assez pour relier ses trous entre eux dans le DXF. Les copies d'un même coin à moins d'un micron sont fusionnées.
- EN: flat pattern of a sheet from faces where two bends meet at a corner (hopper, box, mitred flanges without relief): each face moved its corner by its own bends only, the corner split, the pattern overlapped itself and the DXF outline came out in pieces, useless for cutting. The corner now stays one point.
- EN: a face with many holes (long thin triangles) drifted by a fraction of a micron when unfolded, enough to chain its holes together in the DXF. Copies of one corner less than a micron apart are merged.

## 0.3.27

- FR : symétrie en un bouton. Tôle sélectionnée : « Symétrie » pose aussitôt le plan en son milieu (axe choisi, ou face / 3 points). Le même bouton devient « Terminer la symétrie » : les deux moitiés sont gardées, la tôle pliée reste modifiable avec ses poignées. Rien de sélectionné : on clique la tôle là où va le plan. Même logique pour « Couper par un plan ».
- FR : les boutons « … au milieu de la sélection » disparaissent ; « Terminer : garder les deux moitiés / une moitié », « Revenir à la tôle pliée », « Souder » et « Ouvrir ou fermer une arête » ne s'affichent que s'ils servent sur la sélection.
- EN: symmetry in one button. Sheet selected: "Symmetry" puts the plane through its middle at once (chosen axis, or face / 3 points). The same button becomes "End the symmetry": both halves are kept, the folded sheet stays editable with its handles. Nothing selected: click the sheet where the plane goes. Same for "Cut by a plane".
- EN: the "… at the selection's middle" buttons are gone; "End: keep both halves / one half", "Back to the folded sheet", "Weld" and "Open or close an edge" show only when they apply to the selection.

## 0.3.26

- FR : case « Montrer les plans dans la vue » (Symétrie, coupe, soudure) : décochée, le plan pointillé de la sélection et les plans des symétries en direct sont masqués ; ils reviennent quand l'outil symétrie ou coupe est armé.
- FR : Ctrl + clic sur les flèches bleues retient le côté choisi : chaque bord se plie du côté de sa flèche quand on tire. Ctrl + clic sur l'autre flèche d'un bord déjà choisi change son côté ; sur la même flèche, l'enlève. Seule la flèche choisie est entourée.
- EN: "Show the planes in the view" box (Symmetry, cut, weld): unticked, the dashed plane of the selection and the live symmetry planes are hidden; they come back while the symmetry or cut tool is armed.
- EN: Ctrl + click on blue arrows keeps the side picked: each edge folds to its own arrow's side when dragged. Ctrl + click the other arrow of a picked edge switches its side; the same arrow drops it. Only the picked arrow is circled.

## 0.3.25

- FR : « Figer la symétrie » sur une tôle pliée donne une tôle pliée : les deux moitiés deviennent un seul arbre de bords (la plaque complétée par son miroir, les bords coupés par le plan prolongés sur toute la longueur, les autres et leur sous-arbre recopiés en miroir), avec perçages, ouïes, emboutis, coins, encoches, nervures et languettes ; elle se retravaille avec ses poignées. Les goussets liés deviennent deux goussets réels. Si le plan n'est pas perpendiculaire à la plaque, ou coupe un bord en biais, ou s'il y a une charnière, elle est figée en tôle de faces et le message dit pourquoi.
- FR : correction d'un défaut ancien du découpage des faces percées : avec plusieurs trous, un pont pouvait s'accrocher au mauvais exemplaire d'un point déjà relié et remplir un trou (surface et développé faux).
- EN: "Make the symmetry final" on a folded sheet gives a folded sheet: both halves become one flange tree (the plate completed by its mirror image, the flanges the plane cuts running the whole edge, the others and their sub-trees copied mirrored), with holes, louvres, embosses, corners, notches, ribs and lanced tabs; it is edited again with its handles. Linked gussets become two real gussets. If the plane is not square to the plate, cuts a flange slantwise, or there is a hinge, it is made final as a sheet from faces and the message says why.
- EN: fix of an old fault in triangulating holed faces: with several holes, a bridge could join the wrong copy of an already joined point and fill a hole (wrong surface and flat pattern).

## 0.3.24

- FR : le choix d'épaisseur des tôles de faces (au milieu, côté flèche, à l'opposé, fibre neutre) et « Inverser la flèche » sont dans la section Nouvelle tôle, juste sous « Faire une tôle des faces sélectionnées » : on règle avant de convertir, et le même réglage change la tôle de faces sélectionnée.
- EN: the thickness choice for sheets from faces (middle, arrow's side, away from it, neutral fibre) and "Flip the arrow" are in the New sheet section, right under "Make the selected faces a sheet": set it before converting; the same setting changes the selected sheet from faces.

## 0.3.23

- FR : symétrie en direct plus complète sur une tôle pliée :
  - les goussets posés sur la moitié prennent le plan de leur tôle : chacun est montré avec son image miroir (et le suit quand le plan est retiré ou figé) ;
  - nervures, ouïes, emboutis et charnons de la moitié sont montrés avec leurs images, et les ouïes / emboutis / nervures sont aussi au DXF des deux côtés ;
  - les aperçus des outils (perçages, goussets, nervures, formage, coins, encoches, languettes, bords, charnière) montrent aussi l'image miroir avant le clic.
- EN: fuller live symmetry on a folded sheet:
  - gussets placed on the half take their sheet's plane: each is shown with its mirror image (and follows when the plane is removed or made final);
  - the half's ribs, louvres, embosses and knuckles are shown with their images, and louvres / embosses / ribs are in the DXF on both sides;
  - the tools' previews (holes, gussets, ribs, forming, corners, notches, lanced tabs, edges, hinge) also show the mirror image before the click.

## 0.3.22

- FR : symétrie en direct sur une tôle pliée — elle reste une tôle pliée : ses poignées (tirer, plier, angle, côtés…) modifient la moitié gardée et l'autre moitié suit, comme dans SubD. L'affichage, le développé, le DXF et le rapport sont ceux de la tôle entière (la moitié coupée au plan, soudée à son image). Pendant un glisser, l'aperçu montre la moitié et son image sans les souder (rapide) ; au relâcher, la tôle exacte. Les poignées au-delà du plan sont cachées. « Figer la symétrie » en fait une tôle de faces (« Revenir à la tôle pliée » la rend), « Retirer la symétrie » rend la moitié seule.
- EN: live symmetry on a folded sheet — it stays a folded sheet: its handles (pull, fold, angle, sides…) edit the kept half and the other half follows, as in SubD. The view, flat pattern, DXF and report are the whole sheet's (the half cut at the plane, welded to its image). While dragging, the preview shows the half and its image unwelded (fast); on release, the exact sheet. Handles beyond the plane are hidden. "Make the symmetry final" makes it a sheet from faces ("Back to the folded sheet" returns it), "Remove the symmetry" leaves the half alone.

## 0.3.21

- FR : symétrie en direct, coupe et soudage marchent aussi sur une tôle pliée : elle devient une tôle de faces dont les plis restent arrondis et exacts (chaque pli garde sa longueur de pli : le développé est celui de la tôle pliée, au micron près), avec ses lignes de pli, limites, angle et rayon au DXF. « Revenir à la tôle pliée » la rend telle qu'elle était. Les nervures, ouïes, emboutis et charnons, qui ne font pas partie de la surface, sont signalés comme abandonnés.
- EN: live symmetry, cut and weld also work on a folded sheet: it becomes a sheet from faces whose bends stay round and exact (each bend keeps its bend allowance: the flat pattern is the folded sheet's, to the micron), with its bend lines, limits, angle and radius in the DXF. "Back to the folded sheet" turns it back. Ribs, louvres, embosses and hinge knuckles, not part of the surface, are reported as dropped.

## 0.3.20

- FR : déplacer une tôle avec l'outil Déplacer (ou Rotation, ou un outil de dessin) ne tire plus un bord : les poignées de la tôle ne s'affichent et ne prennent le clic qu'avec l'outil Sélection.
- FR : les plans se voient : chaque plan de symétrie en direct est dessiné sur sa pièce (violet), et, section Symétrie ouverte, le plan de la sélection (en travers de l'axe choisi, au milieu de la sélection, ou la face / les 3 points) est tracé en pointillé orange. Boutons « Symétrie au milieu de la sélection » et « Couper au milieu de la sélection », comme dans SubD. Sur une tôle pliée, un message dit que ces outils sont pour les tôles de faces pour l'instant.
- FR : les faces planes de la tôle (peaux percées comprises) sont des faces entières avec leurs trous, plus des éventails de triangles : un STEP exporté n'a plus d'arêtes surnuméraires (caisson : 144 faces → 90).
- EN: moving a sheet with the Move tool (or Rotate, or a drawing tool) no longer pulls an edge: the sheet's handles only show and take clicks with the Select tool.
- EN: the planes show: every live symmetry plane is drawn on its part (violet), and with the Symmetry section open the selection's plane (across the chosen axis through the selection's middle, or the face / 3 points) is drawn dashed orange. "Symmetry at the selection's middle" and "Cut at the selection's middle" buttons, as in SubD. On a folded sheet, a message says these tools are for sheets made from faces for now.
- EN: the sheet's flat faces (holed skins included) are whole faces with their holes, no more fans of triangles: an exported STEP has no stray edges (box: 144 faces → 90).

## 0.3.19

- FR : plan par 3 points — chaque point s'accroche aussi aux sommets et aux arêtes seules (sans face), en plus des faces : bout d'une ligne de construction, coin, point sur une arête ; l'aperçu dit où le point est pris. Un sommet caché derrière une face n'est pas pris.
- EN: plane by 3 points — each point also snaps to vertices and to loose edges (no face), besides faces: the end of a construction line, a corner, a point on an edge; the preview says where the point is taken. A vertex hidden behind a face is not taken.

## 0.3.18

- FR : plan de symétrie ou de coupe par une face (un clic sur n'importe quelle face plane du modèle) ou par 3 points (trois clics sur le modèle, retenus sur les coins des faces proches) ; puis clic sur la tôle. Une cote tapée déplace ce plan parallèlement. Trois points alignés sont refusés.
- EN: a symmetry or cut plane by a face (one click on any flat face of the model) or by 3 points (three clicks on the model, held on nearby face corners); then a click on the sheet. A typed dimension moves that plane, parallel. Three points in a line are refused.

## 0.3.17

- FR : tôle faite de faces — l'épaisseur se place au milieu des faces, du côté de la flèche ou à l'opposé (flèches sur la pièce, bouton Inverser la flèche) ; chaque arête vive devient un vrai pli du rayon intérieur : le développé reçoit la longueur de pli moins les retraits de la peau du milieu, et le DXF note le rayon. « Fibre neutre, sans correction » reste le comportement des pièces existantes. Les faces qui ne s'orientent pas (ruban de Möbius) sont refusées.
- FR : nouvelle section Symétrie, coupe, soudage : plan de symétrie en direct (une moitié gardée, l'autre en miroir, soudées le long du plan ; les perçages posés sur une moitié se voient sur les deux ; Figer / Retirer la symétrie), couper une tôle par un plan (deux pièces), souder les tôles sélectionnées, ouvrir ou refermer une arête au développé. Une tôle fermée sur elle-même (trémie) s'ouvre d'elle-même le long du plan ou de la soudure. Plans en travers des axes, avec aperçu et cotes saisissables.
- EN: sheet from faces — the thickness goes on the middle of the faces, on the arrow's side or away from it (arrows on the part, Flip the arrow button); every sharp edge becomes a real bend of the inner radius: the flat pattern gets the bend allowance less the middle skin's setbacks, and the DXF notes the radius. "Neutral fibre, no bend correction" stays the behaviour of existing parts. Faces that cannot be turned one way (Möbius strip) are refused.
- EN: a new Symmetry, cut, weld section: live symmetry plane (one half kept, the other mirrored, welded along the plane; holes placed on one half show on both; Make final / Remove), cut a sheet by a plane (two parts), weld the selected sheets, open or close an edge in the flat pattern. A sheet closed round on itself (hopper) opens by itself along the plane or the weld. Planes across the axes, with preview and typed dimensions.

## 0.3.16

- FR : nouvelle section Découpes et trois outils dans la barre, avec aperçu et cotes saisissables :
  - coin chanfreiné (A, B) ou arrondi (R), sur la base ou au bout libre d'un bord ; recliquer un coin le change, 0 le remet à angle vif ;
  - encoche carrée ou en U dans un côté libre (← → le long du côté) ;
  - languette découpée-pliée : découpe en U dans une face, languette relevée suivant sa ligne de pli (largeur, longueur, rayon de bout, largeur de coupe, angle, sens), perçage au bout en option ; au développé, la découpe et la ligne de pli.
  - Contrôles : coin trop grand ou sur un pli, encoche trop près d'un bout ou sur un côté plié, languette qui sort de sa face.
  - Cas de test : un caisson complet (parois à pan coupé, pattes à 2 perçages et coins R20, languettes percées, lumières, encoches).
- EN: a new Cuts section and three toolbar tools, with preview and typed dimensions:
  - chamfered (A, B) or rounded (R) corner, on the base or at a flange's free end; clicking a corner again changes it, 0 makes it square again;
  - square or U notch in a free edge (← → along the edge);
  - lanced tab: a U cut in a face, the tongue folded out along its bend line (width, length, end radius, cut width, angle, direction), an optional hole at its end; the flat pattern shows the cut and the bend line.
  - Checks: corner too big or at a bend, notch too near an end or on a bent edge, lanced tab leaving its face.
  - Test case: a whole box (walls with a corner cut, ears with 2 holes and R20 corners, lanced tabs with a hole, slots, notches).

## 0.3.15

- FR : la saisie des cotes ne marchait qu'après avoir tapé dans un champ du panneau : quand le clavier restait sur la barre d'outils flottante (fenêtre à part) ou ailleurs, les chiffres n'arrivaient pas. Maintenant, pointeur sur la vue et outil armé, ce qui est tapé va aux cotes où que soit le clavier ; la fenêtre principale est réactivée au survol.
- EN: typing dimensions only worked after typing in a field of the panel: when the keyboard stayed on the floating toolbar (its own window) or elsewhere, the digits never arrived. Now, with the pointer over the view and a tool armed, what is typed goes to the dimensions wherever the keyboard is; the main window is activated again on hover.

## 0.3.14

- FR : la saisie des cotes ne marchait pas : le clavier restait sur le panneau (bouton ou champ) après avoir armé l'outil. Le clavier passe maintenant à la vue dès qu'un outil à cotes est armé et que le pointeur la survole. Les projets ouverts plus tard dans un onglet sont aussi suivis (glisser-tirer, aperçus, cotes).
- EN: typing dimensions did not work: the keyboard stayed on the panel (button or field) after arming the tool. The keyboard now goes to the view as soon as a tool with dimensions is armed and the pointer is over it. Projects opened later in a tab are followed too (push-pull, previews, dimensions).

## 0.3.13

- FR : cotes saisissables aussi pour les perçages sur un lissage (← → mesurées le long du développé depuis le joint, ↓ ↑ le long de la génératrice depuis le bas et le haut) et pour les goussets et nervures (← → le long du pli, depuis ses extrémités jusqu'au premier et au dernier). Les goussets et nervures suivent maintenant le curseur le long du pli au lieu d'être toujours centrés.
- EN: typed dimensions also for holes on a loft (← → along the flat pattern from the seam, ↓ ↑ up the ruling from the bottom and the top) and for gussets and ribs (← → along the bend, from its ends to the first and last one). Gussets and ribs now follow the cursor along the bend instead of always being centred.

## 0.3.12

- FR : cotes de placement saisissables pour les perçages, lumières, ouïes et emboutis (tôle pliée et tôle faite de faces) : pendant l'aperçu, taper une valeur (unité du document), Tab pour passer d'une cote à l'autre (← → ↓ ↑), Entrée pour la fixer, Entrée encore pour poser ; on peut aussi cliquer une cote dans l'étiquette. L'aperçu se fige dès la saisie ; Échap annule la saisie. Les cotes d'une rangée vont au centre de l'élément le plus proche du bord.
- EN: typed placement dimensions for holes, slots, louvres and embosses (folded sheets and sheets made from faces): while previewing, type a value (document unit), Tab to the next dimension (← → ↓ ↑), Enter to fix it, Enter again to place; a dimension in the label can also be clicked. The preview freezes while typing; Esc drops what was typed. A row's dimensions go to the centre of its feature nearest each side.

## 0.3.11 — not released

FR : intitulés des angles de pli du DXF sans valeurs d'exemple : « Angle signé (moins = vers le bas) », « Angle + HAUT / BAS ».

EN: DXF bend angle choices without example values: "Signed angle (minus = down)", "Angle + UP / DOWN".

## 0.3.10 — not released

FR : ouïes (et emboutis rectangulaires) en ligne côte à côte, leur longueur en travers de la ligne (avant : bout à bout, toujours en chevauchement avec l'entraxe par défaut) ; message « deux outils se chevauchent ». Plus d'encoches de dégagement sur les murs dont les retours sont coupés d'onglet (les « petites faces » dans les angles). Charnière sur une seule pièce : clic près d'un bord libre (tôle de base ou bord plié), la charnière s'y fait et une nouvelle aile est créée en face (largeur réglable) ; une seule annulation défait les deux.

EN: louvres (and rectangular embosses) in a row stand side by side, their length across the row (before: end to end, always overlapping at the default pitch); "two tools overlap" message. No more relief notches on walls whose lips are mitred (the "little faces" in the corners). Hinge on one part: click near a free edge (base or flange), the hinge goes there and a new leaf is made beyond it (width set in the panel); one undo takes both off.

## 0.3.9 — not released

FR : case « Afficher la barre d'outils Tôlerie » en haut du panneau ; elle suit aussi la barre fermée ou rouverte depuis la fenêtre.

EN: "Show the Sheet Metal toolbar" check box at the top of the panel; it also follows the toolbar closed or reopened from the window.

## 0.3.8 — not released

FR : barre d'outils Tôlerie (déplaçable comme les barres d'IngeTrazo) : tôle de base, lissage, faces → tôle, déplier, replier, DXF, perçages, ouïes et emboutis, ourlet, décrochement, goussets, nervures, tenons et mortaises, charnière, nomenclature, matière. Un outil qui pose quelque chose reste enfoncé tant qu'il attend le clic (re-cliquer : il s'arrête) ; le panneau n'ouvre que la section de ses réglages et replie les autres. Menu Extensions → « Tôlerie : afficher la barre d'outils ».

EN: Sheet Metal toolbar (movable like IngeTrazo's own): base plate, loft, faces to sheet, unfold, refold, DXF, holes, louvres and embosses, hem, jog, gussets, ribs, tabs and slots, hinge, bill of sheets, material. A tool that places something stays down while it waits for the click (click again: it stops); the panel opens just its settings and folds the others. Extensions menu → "Sheet Metal: show the toolbar".

## 0.3.7 — not released

FR : Ctrl + clic sur des flèches bleues ou jaunes pour choisir les bords à plier ou tirer ensemble (un, deux, trois…), entourés en orange ; on en tire un, tous suivent ; Échap ou clic dans le vide vide le choix. La coupe des retours intérieurs dans les angles se fait toute seule après chaque modification (ajout un par un, allongement, suppression), plus seulement avec Maj ; changer onglet / joint plat s'applique tout de suite à la pièce sélectionnée.

EN: Ctrl + click on blue or yellow arrows picks the edges to fold or pull together (one, two, three…), ringed in orange; drag one, they all follow; Esc or a click in empty space drops the picks. Inward lips meeting in a corner are cut by themselves after every change (added one at a time, lengthened, removed), not only with Shift; switching mitre / butt applies at once to the selected part.

## 0.3.6 — not released

FR : retours pliés vers l'intérieur (Maj + flèche bleue en haut d'un mur) coupés d'onglet dans les angles, selon la bissectrice de l'angle de la base (45° dans un angle droit), avec un jeu d'une demi-épaisseur ; « joint plat » reste au choix (Bords → Retours intérieurs dans un angle). Un bord peut avoir des bouts biais (`taper`).

EN: lips folded inward (Shift + blue arrow at a wall's top) mitred in the corners, along the base corner's bisector (45° in a square corner), with half a thickness of clearance; "butt joint" still on offer (Edges → Inward lips in a corner). A flange may have slanted ends (`taper`).

## 0.3.5 — not released

FR : Maj sur les flèches jaunes aussi (tous les côtés de la base poussés ou tirés ensemble, ou tous les murs à la même hauteur). Maj sur la flèche bleue du haut d'un mur plie le haut de tous les murs (et non plus les côtés de ce mur, qui rentraient dans les murs voisins) ; vers l'intérieur, un retour sur deux est raccourci pour qu'ils se croisent à joint plat dans les angles au lieu de se chevaucher.

EN: Shift on the yellow arrows too (every side of the base pushed or pulled together, or every wall to the same height). Shift on the blue arrow at a wall's top folds the top of every wall (no longer that wall's sides, which ran into the walls beside it); inward, every other lip is shortened so they butt in the corners instead of crossing.

## 0.3.4 — not released

FR : ourlets (plat, ouvert, goutte d'eau) et décrochements (hauteur, longueur après, angle) d'un clic près d'un bord libre, avec aperçu ; bord sur arête de pli (flèches bleues près du bout du côté d'un bord, il démarre après le pli) ; ouïes et emboutis ronds ou rectangulaires en ligne, en relief sur le modèle, empreinte et taille au développé (calque FORM), avec aperçu et cotes aux bords. Chaque bord peut avoir son propre rayon (les ourlets), écrit au DXF.

EN: hems (flat, open, teardrop) and jogs (offset, length after, angle) with a click near a free edge, with a preview; flange on the edge of a bend (blue arrows near the far end of a flange's side, it starts past the bend); louvres and round or rectangular embosses in a row, raised on the model, footprint and size in the flat pattern (FORM layer), with a preview and distances to the sides. A flange may have its own radius (hems), written in the DXF.

## 0.3.3 — not released

FR : Maj enfoncée sur une flèche bleue : tous les côtés libres de la face se plient d'un coup. Tenons et mortaises : aperçu avant d'appliquer (il suit les réglages), et quand la mortaise tomberait sur le bord de l'autre pièce (plaque posée à fleur au pied d'une autre), elle devient une encoche ouverte dans ce bord au lieu de disparaître. Charnière entre deux plaques bord à bord : charnons roulés autour d'une broche (Ø, longueur, jeu entre charnons, jeu autour, côté), alternés, dégagements chez l'autre plaque, charnons déroulés au développé ; aperçu puis clic.

EN: Shift on a blue arrow folds every free edge of the face at once. Tabs and slots: preview before applying (it follows the settings), and a slot that would land on the other part's edge (a plate set flush at another's foot) becomes a notch open on that edge instead of vanishing. Hinge between two plates edge to edge: knuckles rolled round a pin (Ø, length, gap between knuckles, clearance, side), taking turns, reliefs in the other plate, knuckles unrolled in the flat pattern; preview, then click.

## 0.3.2 — not released

FR : aperçu sous le curseur avant le clic pour les perçages (cotes aux bords de la face en direct, calage au milieu de la face et sur des distances rondes de 5 mm, rouge quand ça ne rentre pas, avec la raison), les goussets et les nervures ; Échap annule. Une face IngeTrazo percée convertie en tôle garde ses perçages (et une face concave est triangulée correctement). Fini le lag avec des perçages : triangulation vectorisée (60× plus rapide) et dessin du développé à l'écran mis en cache.

EN: preview under the cursor before the click for holes (live distances to the face's sides, snapping to the face's middle and to round 5 mm distances, red when they do not fit, with the reason), gussets and ribs; Esc cancels. An IngeTrazo face with holes turned into a sheet keeps its holes (and a concave face is triangulated right). No more lag with holes: vectorised triangulation (60× faster) and the on-screen flat pattern lines cached.

## 0.3.1 — not released

FR : perçages et lumières sur les lissages (clic sur la tôle ; la ligne fait le tour du lissage ; ancrés en 3D, ils suivent la pièce déplacée ou tournée ; découpe exacte dans le développé, solide fermé épaissi le long des génératrices). Angles de pli des DXF signés par défaut (90°, -125° : moins = vers le bas vu du dessin), ou avec HAUT / BAS ; angle de pliage ou angle intérieur (180° − pliage), choix mémorisés.

EN: holes and slots on lofts (click on the sheet; the row runs round the loft; anchored in 3D, they follow the part when moved or turned; cut exactly in the flat pattern, closed solid thickened along the rulings). DXF bend angles signed by default (90°, -125°: minus = down as drawn), or with UP / DOWN; bend angle or included angle (180° − bend), choices remembered.

## 0.3.0 — not released

FR : perçages et lumières (ronds, rectangulaires, en ligne avec entraxe) placés d'un clic sur une face plane, contrôlés (débord, chevauchement, distance au pli) ; goussets soudés (pièces à part, coin dégagé du rayon) ; nervures embouties sur un pli (repère RIB au développé) ; tenons et mortaises entre deux pièces, avec alerte si une pièce bouge ensuite ; nomenclature des tôles en CSV. DXF : calques HOLE, BRAKE, RIB ; chaque pli intérieur (génératrices d'un lissage, facettes d'un cône de tôle faite de faces) porte son angle et son sens UP / DOWN ; option « plis de presse tous les … ° » pour regrouper les génératrices d'un lissage.

EN: holes and slots (round, rectangular, in a row with a pitch) placed with a click on a flat face, checked (border, overlap, distance to a bend); welded gussets (parts of their own, corner clear of the radius); pressed ribs on a bend (RIB mark in the flat pattern); tabs and slots between two parts, flagged if a part moves afterwards; bill of sheets as CSV. DXF: layers HOLE, BRAKE, RIB; every inner bend (a loft's rulings, the facets of a cone made from faces) carries its angle and UP / DOWN direction; "press-brake lines every … °" option to gather a loft's rulings.

## 0.2.9 — not released

FR : une pièce de tôle déplacée ou tournée avec les outils d'IngeTrazo garde sa place quand on la déplie, la replie ou la modifie (avant, elle revenait là où elle avait été créée, et plusieurs développés se superposaient). Chaque pièce garde 4 points témoins ; un déplacement rigide est reporté sur ses paramètres.

EN: a sheet part moved or turned with IngeTrazo's own tools keeps its place when unfolded, refolded or edited (before, it jumped back to where it was made, and several flat patterns piled up). Each part keeps 4 witness points; a rigid motion is carried into its parameters.

## 0.2.8 — not released

FR : Lissage tôle entre deux courbes OUVERTES sélectionnées (polyligne, arc, lignes) : chaque courbe est fermée par sa corde, la tôle est construite par plans d'appui puis les pas sur les cordes sont retirés (exact : une demi-trémie = la moitié de la trémie entière) ; sinon génératrices choisies pas à pas (tangentes coplanaires). Une courbe tracée à l'envers est retournée. Un contour fermé avec une courbe ouverte est refusé avec un message.

EN: sheet loft between two OPEN curves selected (polyline, arc, lines): each curve is closed by its chord, the sheet is built with supporting planes and the steps along the chords are left out (exact: half a hopper = half the whole hopper); otherwise rulings are picked step by step (coplanar tangents). A curve drawn backwards is turned round. A closed outline with an open curve is refused with a message.

## 0.2.7 — not released

FR : case « Un fichier DXF par pièce » (mémorisée) : avec plusieurs pièces sélectionnées, un DXF pour chacune dans le dossier choisi, au nom de la pièce (numéroté si le nom existe déjà).

EN: "One DXF file per part" box (remembered): with several parts selected, a DXF for each in the folder chosen, named after the part (numbered when the name is taken).

## 0.2.6 — not released

FR : plusieurs pièces de tôle sélectionnées : Déplier / Replier les traitent toutes (une seule annulation) et « Exporter le développé (DXF)… » les met toutes dans un seul DXF, côte à côte, chaque développé nommé dessous ; le panneau liste leurs tailles. DXF écrit en ANSI 1252 (accents des noms conservés).

EN: several sheet parts selected: Unfold / Refold act on all of them (one undo step) and "Export the flat pattern (DXF)…" puts them all in one DXF, side by side, each named under it; the panel lists their sizes. DXF written in ANSI 1252 (accents in names kept).

## 0.2.5 — not released

FR : facteur K automatique selon la norme choisie : DIN 6935 (k = 0,65 + 0,5 lg(r/e), K = k/2, 0,5 dès r/e ≥ 5) ou Machinery's Handbook (K ≈ 0,447) ; ou ta propre table r/e : K (lue en ligne droite entre les lignes) ; ou une valeur fixe. Recalculé à chaque changement de rayon ou d'épaisseur, affiché dans le panneau et le rapport. DIN 6935 par défaut ; les pièces faites avant gardent leur K fixe.

EN: automatic K-factor from the chosen standard: DIN 6935 (k = 0.65 + 0.5 lg(r/t), K = k/2, 0.5 from r/t ≥ 5) or Machinery's Handbook (K ≈ 0.447); or your own r/t : K table (read in a straight line between rows); or a fixed value. Worked out again whenever the radius or thickness changes, shown in the panel and the report. DIN 6935 by default; parts made before keep their fixed K.

## 0.2.4 — not released

FR : « Lissage tôle » entre deux contours dessinés et sélectionnés dans le modèle (faces, ou lignes fermées comme un cercle sans face), à n'importe quelle hauteur et décalés : le plus bas est le bas ; les contours sont consommés (une annulation les rend). Sans sélection : les valeurs de la section Lissage tôle, comme avant.

EN: "Sheet loft" between two outlines drawn and selected in the model (faces, or closed lines such as a circle without its face), at any height and offset: the lower one is the bottom; the outlines are used up (one undo brings them back). With nothing selected: the values of the Sheet loft section, as before.

## 0.2.3 — not released

FR : le bouton « Exporter le développé (DXF)… » ouvre bien la boîte d'enregistrement (le clic passait un faux chemin et rien n'était écrit) ; dossier du document ou dernier dossier utilisé.

EN: the "Export the flat pattern (DXF)…" button opens the save box again (the click passed a wrong path and nothing was written); the document's folder or the last one used.

## 0.2.2 — not released

FR : sections du panneau repliables (titre avec flèche), état mémorisé d'une session à l'autre ; Lissage tôle, Règles et Aide repliées au départ.

EN: foldable panel sections (title with an arrow), remembered between sessions; Sheet loft, Rules and Help folded at first.

## 0.2.1 — not released

FR : « Faire une tôle des faces sélectionnées » : des faces dessinées ou importées (entonnoir, trémie…) deviennent une pièce de tôle ; dépliage exact face par face, écart mesuré si la surface n'est pas développable, chevauchements signalés, lignes de pli et leurs angles, déplier / replier, DXF.

EN: "Make the selected faces a sheet": faces drawn or imported (funnel, hopper...) become a sheet part; exact face-by-face unfolding, gap measured when the surface is not developable, overlaps flagged, bend lines and their angles, unfold / refold, DXF.

## 0.2.0 — not released

FR : côtés des bords (rétrécir avec dégagements de pli, prolonger), jonctions d'angle (un bord recouvre l'autre, jeu d'angle), contrôle de collision entre panneaux, échelle de la pièce, lissage avec le haut incliné, export DXF du développé (calques, angles et sens de pli, unités du document).

EN: flange sides (narrow with bend reliefs, extend), corner joints (one flange covers the other, corner gap), collision check between panels, part scaling, sheet loft with a tilted top, flat pattern DXF export (layers, bend angles and directions, document units).

## 0.1.0 — not released

FR : première version d'essai. Tôle de base, bords pliés par poignées (tirer, plier, angle, valeur tapée), règles de tôlerie, lissage tôle développable entre deux sections convexes, déplier / replier, développé (facteur K, cotes, surface, masse), unités du document, fr / en / es.

EN: first trial version. Base plate, flanges by handles (pull, fold, angle, typed value), sheet-metal rules, developable sheet loft between two convex sections, unfold / refold, flat pattern (K-factor, size, area, mass), document units, en / fr / es.

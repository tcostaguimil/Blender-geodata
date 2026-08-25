# GeoData to Geometry Nodes — Contexte projet

Addon Blender (format Extension, `blender_manifest.toml`) qui importe des
polygones GeoJSON (communes suisses à l'origine, mais généralisé pour
fonctionner avec n'importe quelle donnée géographique polygonale) avec leurs
attributs, pour piloter des Geometry Nodes (extrusion, couleur) et un shader.

Objectif final : publication sur Superhive (ex-Blender Market).

## Contexte de l'utilisateur

- Travaille en broadcast/motion design, spécialisé dataviz géospatiale
  (données communes suisses swisstopo/OFS).
- **Pas de droits admin sur la machine de travail** → exclut QGIS, pip
  install de dépendances (pyproj, etc.). Toute dépendance externe doit
  être soit dans le navigateur (mapshaper.org), soit embarquée sans
  installation (wheels bundlés dans l'extension si un jour nécessaire).
- Utilise déjà mapshaper.org pour convertir Shapefile/KML → GeoJSON et
  pour la simplification topologique (préserve les frontières partagées
  entre polygones adjacents, contrairement au simplify natif de QGIS).
- À l'aise avec Geometry Nodes, apprend au fur et à mesure les nœuds plus
  avancés (Split to Instances, Is Edge Boundary, Combine/Separate Color).
- Workflow parallèle existant (hors scope de ce repo) : automatisation
  After Effects/ExtendScript pour l'extrusion de calques 3D depuis GEOlayers 3.

## Décisions d'architecture verrouillées

1. **La projection cartographique se fait en amont, dans mapshaper**, pas
   dans l'addon ni via une lib type pyproj. L'addon accepte du GeoJSON en
   WGS84 (degrés) ou déjà projeté en mètres (LV95 ou autre), avec une
   détection automatique par magnitude des coordonnées (voir
   `operators.py::_detect_projection_mode`). Un mode explicite "Suisse
   LV95" existe en plus de l'auto-détection.

2. **`bmesh.ops.remove_doubles` est appliqué après construction de toutes
   les faces**, avant `bm.to_mesh()`. Sans ça, les communes voisines ont
   des sommets superposés mais non connectés topologiquement, ce qui
   empêcherait la détection de contours plus tard (`Is Edge Boundary` ne
   pourrait pas distinguer frontière nationale vs frontière communale).

3. **Un seul mesh fusionné**, pas un objet par commune. Blender gère mal
   des milliers d'objets séparés (contrairement à After Effects où c'était
   l'inverse : GEOlayers avait besoin d'un calque par commune pour
   l'extrusion individuelle, obtenu via "Draw Features with Offset").
   Le contrôle individuel par commune se fait plus tard, procéduralement,
   via le nœud **Split to Instances** dans les Geometry Nodes — chaque
   commune devient une instance individuelle sans jamais devenir un objet
   Blender séparé.

4. **Les node trees et shaders sont construits à la main dans l'éditeur**,
   pas générés procéduralement via `bpy.data.node_groups.new()` nœud par
   nœud. Raison : le code de génération procédurale est fragile (aucun
   retour visuel pendant l'écriture, identifiants de nœuds qui changent
   parfois entre versions de Blender) et casse le plaisir de designer
   dans l'éditeur. **Pattern retenu** : un fichier `template.blend` séparé
   contient les node groups/matériaux prêts à l'emploi, l'addon les
   `append`/`link` via `bpy.data.libraries.load()` et les branche sur
   l'objet importé.
   → **Ce template.blend n'existe pas encore, c'est la prochaine étape
   majeure du projet.**

5. **Packaging : système d'Extensions Blender 4.2+** (`blender_manifest.toml`),
   pas l'ancien `bl_info`. Licence GPL-2.0-or-later obligatoire pour
   Superhive. Aucune installation de dépendance à l'exécution (pas de pip
   dynamique) — cohérent avec la contrainte "pas de droits admin" de
   l'utilisateur, qui doit aussi valoir pour les futurs utilisateurs de
   l'addon.

## État actuel du code (v0.2.1)

Fichiers dans `geodata_to_gn/` (= le dossier à zipper tel quel pour
installer dans Blender) :

- `blender_manifest.toml` — manifest de l'extension
- `properties.py` — PropertyGroup `GEODATA_PG_settings` (chemin fichier,
  mode projection, centrage origine, facteur d'échelle, mapping de champs)
  attaché à `scene.geodata_to_gn_settings`
- `operators.py` — `GEODATA_OT_scan_fields` (scan léger : champs +
  estimation de taille réelle en un seul passage) et `GEODATA_OT_import`
  (construction complète du mesh + attributs typés INT/FLOAT/STRING)
- `panel.py` — N-panel de la vue 3D, onglet "GeoData"

Fonctionnel et testé par l'utilisateur : import GeoJSON → mesh unique avec
attributs par face, facteur d'échelle avec estimation en direct, renommage
de champs, gestion des géométries nulles/invalides (features ignorées
proprement plutôt que crash).

**Limitation connue et assumée pour l'instant** : les trous/enclaves des
polygones (anneaux intérieurs du GeoJSON, `poly[1:]`) sont ignorés — seul
l'anneau extérieur est importé. Concerne un petit nombre de communes
suisses avec enclaves. À traiter si besoin, pas urgent.

## Ce qui a déjà été validé conceptuellement (pas encore codé)

Discuté en détail en amont de la migration vers Claude Code, à reprendre
tel quel plutôt qu'à redécouvrir :

- **Extrusion individuelle par face** : nœud `Extrude Mesh`, mode Faces,
  **option `Individual` activée** — sinon les communes adjacentes
  fusionnent en un seul volume au lieu de créer des murs séparés à leur
  frontière commune.
- **Mise à l'échelle de la hauteur** : la population brute en linéaire
  écrase tout (Zurich vs communes rurales). Deux courbes de compression
  discutées : logarithme (`log10(x+1)`) ou **fonction puissance**
  (`x^exposant`, exposant réglable ~0.3-0.6, préférée par l'utilisateur
  car un seul paramètre continu plutôt qu'une courbe fixe — équivalent
  d'un gamma). Avec la puissance, adapter `Map Range From Max` en
  conséquence (`max_pop^exposant`, pas `max_pop` brut).
- **Contours (à construire)** : nœud `Is Edge Boundary`.
  - Contour national/externe : appliqué sur le mesh fusionné **avant**
    Split to Instances → sélectionne les arêtes bordées d'une seule face.
  - Contour par commune : appliqué **après** Split to Instances, sur la
    géométrie isolée de chaque instance (toutes les arêtes redeviennent
    "de bordure" une fois la commune isolée de ses voisines).
  - Dans les deux cas : `Mesh to Curve` (sélection = résultat de Is Edge
    Boundary) → `Curve to Mesh` avec un profil (cercle/rectangle) pour
    donner une épaisseur → matériau contour dédié, séparé du matériau des
    faces.
  - **Piège connu** : `Split to Instances` positionne par défaut toutes
    les instances à l'origine de l'objet — il faut recalculer le
    centroïde/bounding box de chaque groupe et le réinjecter (`Set
    Position` / `Translate Instances`) avant de considérer cette partie
    comme terminée.
- **Shader couleur** : deux modes envisagés, à piloter via un
  `Menu Switch` côté Geometry Nodes (pas dans le Shader Editor — pas de
  switch générique là-bas) :
  1. **Aléatoire stable** : `Random Value`, socket **ID** alimenté par
     l'attribut identifiant unique de la commune (ex. BFS_NUMMER) — pas
     un index séquentiel, pour que la couleur reste stable entre les
     réévaluations du graph.
  2. **Par attribut** : `Named Attribute` → `Map Range` (0-1) →
     `Color Ramp`, résultat stocké dans un attribut `colorFac`.
  - Le résultat final (quel que soit le mode) est écrit via
    `Store Named Attribute` (ex. nom `display_color`), et le matériau le
    lit avec un simple nœud `Attribute` → Base Color. Le shader n'a pas à
    connaître la logique de calcul.
  - **Mix RGB vs HSV testé et tranché** : pour un dégradé entre deux
    couleurs très différentes (ex. rouge/bleu), le **Mix en RGB direct**
    donne un résultat propre. Le **Mix HSV** (via `Separate Color` /
    `Combine Color`, mode HSV, disponibles aussi bien en Geometry Nodes
    qu'en Shader Editor — ce sont des "Common Nodes" partagés) peut
    traverser des teintes indésirables (ex. jaune/vert entre rouge et
    bleu) à cause du chemin pris sur la roue chromatique — utile plutôt
    pour des paires de couleurs proches/pastel où le RGB direct donne un
    creux terne. **Décision utilisateur en cours** : exposer les deux
    méthodes via un switch dans le node group plutôt que choisir une
    seule approche définitive.

## Prochaines étapes (par ordre de priorité probable)

1. Construire `template.blend` : node group Geometry Nodes (extrude
   individuel + hauteur par puissance + couleur aléatoire/attribut avec
   switch RGB/HSV + contours double niveau) et le matériau associé.
2. Code d'append : charger ce template depuis l'addon
   (`bpy.data.libraries.load`, chemin relatif à `__file__`/`__package__`,
   pas de chemin absolu codé en dur — obligatoire pour la publication
   Superhive) et brancher automatiquement les noms d'attributs choisis
   dans l'UI sur les sockets d'entrée du node group.
3. Généraliser la nomenclature interne (actuellement déjà assez neutre :
   "GeoData to Geometry Nodes", pas "Swiss Communes" — à vérifier qu'aucun
   résidu Suisse-centré ne traîne dans les noms de variables/objets).
4. Support des trous/enclaves (optionnel, si besoin réel se présente).
5. Préparation de la soumission Superhive (description, tags, captures
   d'écran, vérification finale de conformité au guide extensions).

## Conventions de code à respecter

- **Commentaires en français, systématiques** — l'utilisateur tient à un
  code très documenté, qui explique le "pourquoi" pas juste le "quoi"
  (voir le style déjà en place dans `operators.py`/`properties.py` comme
  référence de niveau de détail attendu).
- Imports relatifs uniquement (`from . import xxx`), pas de référence en
  dur au nom du package — exigé par le système d'Extensions.
- Toute nouvelle dépendance externe doit être justifiée : privilégier
  stdlib Python pur ou fonctionnalité déjà présente dans l'API Blender.

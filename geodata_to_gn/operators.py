"""
operators.py
============
Contient les deux actions principales de l'addon :

1. GEODATA_OT_scan_fields : lit juste les 'properties' de la première
   feature du GeoJSON pour peupler la liste de champs éditable dans l'UI
   (renommage, inclusion/exclusion). Rapide, ne construit aucun mesh.

2. GEODATA_OT_import : fait le travail complet -> lit tout le fichier,
   construit le mesh (bmesh), fusionne les sommets partagés (nécessaire
   pour la détection de contours plus tard avec Is Edge Boundary),
   centre éventuellement sur l'origine, et injecte les attributs choisis.
"""

import json
import math

import bpy
import bmesh


# ---------------------------------------------------------------------------
# Fonctions utilitaires (pas des opérateurs Blender, juste de la logique pure)
# ---------------------------------------------------------------------------

def _load_geojson(filepath):
    """Charge le fichier et renvoie la liste de features.

    Gère aussi bien une vraie FeatureCollection GeoJSON qu'un simple tableau
    de features (rare, mais on préfère être tolérant plutôt que de planter).
    """
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict) and "features" in data:
        return data["features"]
    if isinstance(data, list):
        return data

    raise ValueError(
        "Le fichier ne ressemble pas à un GeoJSON valide "
        "(ni 'features', ni tableau de features)."
    )


def _detect_projection_mode(features, forced_mode):
    """
    Détermine comment traiter les coordonnées :
    - 'RAW'  : les coordonnées sont déjà en mètres, on les utilise telles quelles
    - 'PROJECT' : les coordonnées sont en degrés (WGS84), il faut les projeter

    Si l'utilisateur a forcé un mode dans l'UI (SWISS_LV95 ou ALREADY_PROJECTED),
    on respecte son choix sans même regarder les données. Sinon (AUTO), on
    inspecte la magnitude de la première coordonnée valide trouvée.
    """
    if forced_mode in ('SWISS_LV95', 'ALREADY_PROJECTED'):
        return 'RAW'

    # Mode AUTO : on cherche la première coordonnée exploitable dans les features
    for feature in features:
        geom = feature.get("geometry")
        if not geom or "coordinates" not in geom:
            continue

        coords = geom["coordinates"]
        # On descend récursivement jusqu'à trouver un vrai point [x, y]
        while isinstance(coords, list) and coords and isinstance(coords[0], list):
            coords = coords[0]

        if isinstance(coords, list) and len(coords) >= 2:
            x, y = coords[0], coords[1]
            # Une coordonnée WGS84 est toujours dans ces bornes (longitude/latitude).
            # Un système métrique projeté (LV95, UTM, etc.) a des valeurs bien plus grandes.
            if -180 <= x <= 180 and -90 <= y <= 90:
                return 'PROJECT'
            else:
                return 'RAW'

    # Aucune coordonnée trouvée -> on ne peut rien déduire, on suppose RAW
    # par prudence (évite d'appliquer une projection à des données qui n'en ont pas besoin).
    return 'RAW'


def _compute_centroid(features):
    """
    Calcule la latitude/longitude moyenne de toutes les coordonnées du fichier.
    Sert de centre de référence pour la projection plane locale (remplace le
    LAT0 = 46.8 codé en dur pour la Suisse -> fonctionne pour n'importe quel pays).
    """
    sum_x, sum_y, count = 0.0, 0.0, 0

    def walk(coords):
        nonlocal sum_x, sum_y, count
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            sum_x += coords[0]
            sum_y += coords[1]
            count += 1
        else:
            for c in coords:
                walk(c)

    for feature in features:
        geom = feature.get("geometry")
        if geom and "coordinates" in geom:
            walk(geom["coordinates"])

    if count == 0:
        return 0.0, 0.0
    return sum_x / count, sum_y / count


def _estimate_extent_meters(features, forced_mode):
    """
    Calcule une estimation rapide (pas précise au mètre près, juste indicative)
    de la largeur/hauteur de la donnée source EN MÈTRES, sans construire de mesh.

    Sert uniquement à afficher "ta donnée fait environ X km sur Y km" dans le
    panneau, pour aider à choisir un facteur d'échelle sensé.
    """
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")

    def walk(coords):
        nonlocal min_x, min_y, max_x, max_y
        if not coords:
            return
        if isinstance(coords[0], (int, float)):
            x, y = coords[0], coords[1]
            min_x, max_x = min(min_x, x), max(max_x, x)
            min_y, max_y = min(min_y, y), max(max_y, y)
        else:
            for c in coords:
                walk(c)

    for feature in features:
        geom = feature.get("geometry")
        if geom and "coordinates" in geom:
            walk(geom["coordinates"])

    if min_x == float("inf"):
        return 0.0, 0.0

    proj_result = _detect_projection_mode(features, forced_mode)

    if proj_result == 'RAW':
        # Déjà en mètres -> l'étendue brute EST la largeur/hauteur en mètres
        return (max_x - min_x), (max_y - min_y)

    # WGS84 (degrés) -> conversion approximative en mètres.
    # 1° de latitude ~= 110 540 m (quasi constant)
    # 1° de longitude ~= 111 320 m * cos(latitude) (varie avec la latitude)
    mean_lat = (min_y + max_y) / 2.0
    width_m = (max_x - min_x) * 111320 * math.cos(math.radians(mean_lat))
    height_m = (max_y - min_y) * 110540
    return width_m, height_m


def _make_projector(lon0, lat0):
    """
    Renvoie une fonction project(lon, lat) -> (x, y) en mètres, via une
    projection équirectangulaire simple centrée sur (lon0, lat0).

    Approximation suffisante pour du motion design à l'échelle d'un pays/
    d'une région (pas pour de la précision géodésique/cadastrale).
    """
    R = 6371000  # rayon moyen de la Terre en mètres
    cos_lat0 = math.cos(math.radians(lat0))

    def project(lon, lat):
        x = math.radians(lon - lon0) * R * cos_lat0
        y = math.radians(lat - lat0) * R
        return x, y

    return project


# ---------------------------------------------------------------------------
# Opérateur 1 : scanner les champs (rapide, ne construit rien)
# ---------------------------------------------------------------------------

class GEODATA_OT_scan_fields(bpy.types.Operator):
    """Lit les noms de champs disponibles dans le GeoJSON pour les afficher
    dans la liste éditable (renommage / inclusion) du panneau."""

    bl_idname = "geodata.scan_fields"
    bl_label = "Scanner le fichier"
    bl_description = (
        "Analyse le fichier GeoJSON en un seul passage : détecte les champs "
        "disponibles (pour le renommage/l'inclusion) ET estime la taille "
        "réelle de la donnée (pour choisir un facteur d'échelle)."
    )

    def execute(self, context):
        settings = context.scene.geodata_to_gn_settings
        filepath = bpy.path.abspath(settings.geojson_path)

        if not filepath:
            self.report({'ERROR'}, "Choisis d'abord un fichier GeoJSON.")
            return {'CANCELLED'}

        try:
            features = _load_geojson(filepath)
        except (OSError, ValueError, json.JSONDecodeError) as e:
            self.report({'ERROR'}, f"Impossible de lire le fichier : {e}")
            return {'CANCELLED'}

        if not features:
            self.report({'ERROR'}, "Le fichier ne contient aucune feature.")
            return {'CANCELLED'}

        # On cherche la première feature qui a réellement des 'properties'
        # (certains jeux de données ont des features vides/nulles en tête de fichier).
        sample_props = {}
        for feature in features:
            props = feature.get("properties")
            if props:
                sample_props = props
                break

        # On réinitialise la liste avant de la repeupler, pour éviter les doublons
        # si l'utilisateur clique deux fois sur "Scanner".
        settings.field_mappings.clear()

        for key in sample_props.keys():
            item = settings.field_mappings.add()
            item.source_name = key
            item.blender_name = key  # pas de renommage par défaut
            item.include = True

        # Estimation de la taille réelle de la donnée -> affichée dans le
        # panneau pour aider à choisir un facteur d'échelle sensé.
        width_m, height_m = _estimate_extent_meters(features, settings.projection_mode)
        settings.estimated_width_m = width_m
        settings.estimated_height_m = height_m

        self.report({'INFO'}, f"{len(sample_props)} champs détectés sur {len(features)} features.")
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Opérateur 2 : import complet
# ---------------------------------------------------------------------------

class GEODATA_OT_import(bpy.types.Operator):
    """Importe le GeoJSON complet : construit le mesh, fusionne les
    sommets partagés, centre si demandé, et injecte les attributs."""

    bl_idname = "geodata.import"
    bl_label = "Importer"
    bl_description = "Importe le fichier GeoJSON comme un mesh unique avec attributs par face"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        settings = context.scene.geodata_to_gn_settings
        filepath = bpy.path.abspath(settings.geojson_path)

        if not filepath:
            self.report({'ERROR'}, "Choisis d'abord un fichier GeoJSON.")
            return {'CANCELLED'}

        try:
            features = _load_geojson(filepath)
        except (OSError, ValueError, json.JSONDecodeError) as e:
            self.report({'ERROR'}, f"Impossible de lire le fichier : {e}")
            return {'CANCELLED'}

        if not features:
            self.report({'ERROR'}, "Le fichier ne contient aucune feature.")
            return {'CANCELLED'}

        # --- Étape 1 : déterminer comment traiter les coordonnées -----------
        proj_result = _detect_projection_mode(features, settings.projection_mode)

        if proj_result == 'PROJECT':
            lon0, lat0 = _compute_centroid(features)
            project = _make_projector(lon0, lat0)
        else:
            # Coordonnées déjà en mètres (LV95 ou autre) -> pas de transformation
            project = lambda x, y: (x, y)

        # --- Étape 2 : construire le mesh via bmesh --------------------------
        bm = bmesh.new()

        # face_props[i] = dict des propriétés associées à la face i
        # (même ordre que les faces créées dans bm, pour pouvoir ensuite
        # écrire les attributs correctement une fois le mesh finalisé)
        face_props = []
        skipped = []

        total = len(features)
        wm = context.window_manager
        wm.progress_begin(0, total)

        for i, feature in enumerate(features):
            wm.progress_update(i)

            props = feature.get("properties") or {}
            geom = feature.get("geometry")

            # Certains jeux de données contiennent des features "fantômes"
            # sans géométrie -> on les ignore plutôt que de planter.
            if geom is None or "type" not in geom or "coordinates" not in geom:
                skipped.append((i, "géométrie manquante"))
                continue

            geom_type = geom["type"]
            coords = geom["coordinates"]

            if geom_type == "Polygon":
                polys = [coords]
            elif geom_type == "MultiPolygon":
                polys = coords
            else:
                # Points, LineString, etc. : hors scope de cet addon (pensé pour des polygones)
                skipped.append((i, f"type non géré : {geom_type}"))
                continue

            for poly in polys:
                if not poly or not poly[0]:
                    skipped.append((i, "anneau extérieur vide"))
                    continue

                # NOTE : on ne traite ici que l'anneau extérieur (poly[0]).
                # Les trous/enclaves (poly[1:]) sont ignorés pour l'instant
                # -> limitation connue, à traiter séparément si besoin
                # (concerne un petit nombre de communes suisses avec enclaves).
                ring = poly[0]

                verts = []
                for coord in ring:
                    if coord is None or len(coord) < 2:
                        continue
                    x, y = project(coord[0], coord[1])
                    # Facteur d'échelle appliqué ici, sur X et Y -> une valeur
                    # de 1.0 ne change rien, 0.001 réduit par 1000, etc.
                    # (Z reste à 0 à ce stade de toute façon, rien à réduire.)
                    x *= settings.scale_factor
                    y *= settings.scale_factor
                    verts.append(bm.verts.new((x, y, 0.0)))

                if len(verts) < 3:
                    skipped.append((i, "pas assez de sommets valides"))
                    continue

                # Le dernier point d'un anneau GeoJSON répète le premier
                # (anneau "fermé") -> on l'enlève pour éviter un sommet dupliqué.
                if verts[0].co == verts[-1].co:
                    verts.pop()

                try:
                    bm.faces.new(verts)
                    face_props.append(props)
                except ValueError as e:
                    skipped.append((i, f"face invalide : {e}"))

        wm.progress_end()

        if not face_props:
            bm.free()
            self.report({'ERROR'}, "Aucune face valide n'a pu être créée. Vérifie le fichier source.")
            return {'CANCELLED'}

        # --- Étape 3 : fusionner les sommets coïncidents ----------------------
        # ESSENTIEL : sans ça, deux communes voisines qui partagent une frontière
        # ont chacune leurs propres sommets superposés mais non connectés.
        # Ça empêcherait, plus tard dans les Geometry Nodes, de distinguer
        # une frontière nationale (Is Edge Boundary) d'une frontière communale.
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.001)

        # --- Étape 4 : centrer sur l'origine si demandé ------------------------
        offset = (0.0, 0.0, 0.0)
        if settings.center_on_origin:
            bm.faces.ensure_lookup_table()
            bm.verts.ensure_lookup_table()
            min_co = [min(v.co[axis] for v in bm.verts) for axis in range(3)]
            max_co = [max(v.co[axis] for v in bm.verts) for axis in range(3)]
            center = [(min_co[axis] + max_co[axis]) / 2.0 for axis in range(3)]

            for v in bm.verts:
                v.co.x -= center[0]
                v.co.y -= center[1]
                v.co.z -= center[2]

            offset = tuple(center)

        # --- Étape 5 : finaliser le mesh Blender -------------------------------
        mesh = bpy.data.meshes.new(settings.object_name)
        bm.to_mesh(mesh)
        bm.free()

        obj = bpy.data.objects.new(settings.object_name, mesh)
        context.collection.objects.link(obj)

        # On garde le décalage appliqué comme propriété personnalisée,
        # pour pouvoir reconvertir vers les coordonnées réelles plus tard si besoin
        # (ex: recroiser avec une autre source de données géoréférencée).
        obj["geodata_origin_offset"] = offset

        # --- Étape 6 : injecter les attributs choisis par l'utilisateur --------
        # On ne se base plus sur "tous les champs détectés" mais sur la liste
        # field_mappings, qui reflète les choix de renommage/inclusion faits
        # dans l'UI via GEODATA_OT_scan_fields.
        active_mappings = [m for m in settings.field_mappings if m.include]

        for mapping in active_mappings:
            source_key = mapping.source_name
            target_name = mapping.blender_name or source_key

            values = [fp.get(source_key) for fp in face_props]

            is_numeric = all(isinstance(v, (int, float)) or v is None for v in values)

            if is_numeric:
                # On distingue entier vs décimal pour éviter l'affichage
                # parasite "261.000" pour un identifiant comme BFS_NUMMER.
                is_integer = all(v is None or float(v).is_integer() for v in values)

                if is_integer:
                    attr = mesh.attributes.new(name=target_name, type='INT', domain='FACE')
                    for j, v in enumerate(values):
                        attr.data[j].value = int(v) if v is not None else 0
                else:
                    attr = mesh.attributes.new(name=target_name, type='FLOAT', domain='FACE')
                    for j, v in enumerate(values):
                        attr.data[j].value = float(v) if v is not None else 0.0
            else:
                # Les attributs STRING de Blender attendent des bytes, pas du str.
                attr = mesh.attributes.new(name=target_name, type='STRING', domain='FACE')
                for j, v in enumerate(values):
                    attr.data[j].value = str(v).encode('utf-8') if v is not None else b""

        # --- Rapport final -------------------------------------------------------
        msg = f"{len(face_props)} polygones importés, {len(active_mappings)} attributs créés."
        if skipped:
            msg += f" {len(skipped)} features ignorées (voir console)."
            print(f"[GeoData to GN] {len(skipped)} features ignorées :")
            for s in skipped[:20]:
                print("  -", s)

        self.report({'INFO'}, msg)
        return {'FINISHED'}


classes = (
    GEODATA_OT_scan_fields,
    GEODATA_OT_import,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

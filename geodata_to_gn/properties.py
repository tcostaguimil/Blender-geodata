"""
properties.py
=============
Définit les structures de données (PropertyGroup) qui stockent les réglages
choisis par l'utilisateur dans le panneau. Ces données sont attachées à la
Scene, donc elles persistent tant que le fichier .blend reste ouvert.

On sépare volontairement ce fichier du reste : les opérateurs (operators.py)
et le panneau (panel.py) lisent/écrivent ces propriétés, mais la définition
des données elle-même vit ici. Ça évite les dépendances circulaires.
"""

import bpy


class GEODATA_PG_field_mapping(bpy.types.PropertyGroup):
    """
    Représente UN champ d'attribut détecté dans le GeoJSON source.

    Exemple concret : si ton .dbf a une colonne "EINWOHNERZ" (population
    en allemand dans les données OFS), cette entrée permet à l'utilisateur
    de choisir de la renommer en "population" pour que ce soit plus lisible
    une fois dans Blender (Named Attribute, Spreadsheet, etc.)
    """

    # Nom du champ tel qu'il apparaît dans le fichier source (GeoJSON / .dbf)
    # -> en lecture seule côté UI, on ne le laisse pas éditer pour éviter
    #    toute confusion avec le nom réellement utilisé pour parser le fichier.
    source_name: bpy.props.StringProperty(
        name="Champ source",
        description="Nom du champ tel qu'il apparaît dans le fichier importé",
    )

    # Nom que l'utilisateur veut donner à l'attribut une fois dans Blender.
    # Par défaut, identique au nom source (pas de renommage).
    blender_name: bpy.props.StringProperty(
        name="Nom dans Blender",
        description="Nom de l'attribut Blender (utilisé dans Named Attribute)",
    )

    # Coché par défaut : permet à l'utilisateur de décocher les champs
    # qu'il ne veut pas importer (inutile d'alourdir le mesh avec des
    # colonnes qu'on n'utilisera jamais).
    include: bpy.props.BoolProperty(
        name="Importer",
        description="Importer ce champ comme attribut Blender",
        default=True,
    )


class GEODATA_PG_settings(bpy.types.PropertyGroup):
    """
    Réglages globaux de l'import, stockés sur la Scene courante
    (scene.geodata_to_gn_settings).
    """

    # Chemin vers le fichier GeoJSON à importer.
    # subtype='FILE_PATH' donne automatiquement un petit bouton dossier
    # dans l'UI pour ouvrir le sélecteur de fichier système.
    geojson_path: bpy.props.StringProperty(
        name="Fichier GeoJSON",
        description="Fichier GeoJSON à importer (déjà converti/reprojeté via mapshaper si besoin)",
        subtype='FILE_PATH',
    )

    # Mode de gestion de la projection des coordonnées.
    # Voir operators.py -> detect_and_project() pour la logique complète.
    projection_mode: bpy.props.EnumProperty(
        name="Système de coordonnées",
        description="Comment interpréter les coordonnées du fichier source",
        items=[
            (
                'AUTO',
                "Détection automatique",
                "Détecte si les coordonnées sont en degrés (WGS84) ou déjà en mètres, "
                "et projette localement autour du centroïde des données si besoin.",
            ),
            (
                'SWISS_LV95',
                "Suisse - LV95 (EPSG:2056)",
                "Les coordonnées sont déjà en LV95 (mètres, ~2'600'000 / 1'200'000). "
                "Aucune projection n'est appliquée, les valeurs sont utilisées telles quelles.",
            ),
            (
                'ALREADY_PROJECTED',
                "Déjà en mètres (générique)",
                "Force le mode 'déjà projeté' sans vérification de magnitude, "
                "pour tout système métrique autre que LV95.",
            ),
        ],
        default='AUTO',
    )

    # Centrer le mesh importé sur l'origine du monde (0,0,0).
    # Voir la discussion : évite les soucis de précision flottante et de
    # navigation viewport quand on travaille en LV95 (coordonnées ~2.6M/1.2M).
    center_on_origin: bpy.props.BoolProperty(
        name="Centrer sur l'origine",
        description=(
            "Translate le mesh importé pour que le centre de sa bounding box "
            "soit à l'origine (0,0,0). Le décalage appliqué est conservé comme "
            "propriété personnalisée sur l'objet (reconvertible si besoin)."
        ),
        default=True,
    )

    # Nom donné à l'objet et au mesh créés. Générique par défaut (pas "Communes Suisse")
    # pour que l'addon reste utilisable avec n'importe quelle donnée géographique.
    object_name: bpy.props.StringProperty(
        name="Nom de l'objet",
        description="Nom donné à l'objet Blender créé",
        default="GeoData",
    )

    # Facteur multiplicatif appliqué aux coordonnées X/Y (et Z, par cohérence)
    # au moment de la construction du mesh. Ex: 0.001 -> une donnée à taille
    # réelle en mètres devient 1/1000e dans Blender.
    # Valeur par défaut prudente : la plupart des jeux de données à l'échelle
    # d'un pays bénéficient d'une réduction, donc 1.0 (pas de changement)
    # n'est volontairement PAS le défaut le plus courant en pratique -> voir
    # l'estimation affichée dans le panneau pour choisir une valeur sensée.
    scale_factor: bpy.props.FloatProperty(
        name="Facteur d'échelle",
        description=(
            "Multiplie les coordonnées importées. Ex: 0.001 réduit une donnée "
            "à taille réelle (mètres) par 1000. Ne modifie pas les proportions, "
            "seulement la taille globale de l'objet dans Blender."
        ),
        default=1.0,
        min=0.000001,
        soft_min=0.0001,
        soft_max=1.0,
    )

    # Dimensions estimées de la donnée SOURCE (en mètres, avant application
    # du facteur d'échelle), calculées par GEODATA_OT_scan_fields.
    # Champs en lecture seule côté UI (affichés via label, pas via prop
    # éditable) -> ils servent uniquement d'indication à l'utilisateur.
    estimated_width_m: bpy.props.FloatProperty(default=0.0)
    estimated_height_m: bpy.props.FloatProperty(default=0.0)

    # Liste dynamique des champs détectés dans le fichier, peuplée par
    # l'opérateur "Scanner les champs" (GEODATA_OT_scan_fields).
    # Une CollectionProperty se comporte comme une liste de PropertyGroup,
    # affichable directement dans l'UI via un UIList.
    field_mappings: bpy.props.CollectionProperty(type=GEODATA_PG_field_mapping)

    # Index de l'élément actif dans la liste UIList (requis par l'API UIList,
    # même si on ne s'en sert pas activement pour l'instant).
    field_mappings_index: bpy.props.IntProperty(default=0)


# Liste des classes à enregistrer/désenregistrer -> utilisée par __init__.py
classes = (
    GEODATA_PG_field_mapping,
    GEODATA_PG_settings,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    # Attache le PropertyGroup principal à la Scene, accessible partout
    # via bpy.context.scene.geodata_to_gn_settings
    bpy.types.Scene.geodata_to_gn_settings = bpy.props.PointerProperty(type=GEODATA_PG_settings)


def unregister():
    del bpy.types.Scene.geodata_to_gn_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

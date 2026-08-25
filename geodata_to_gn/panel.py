"""
panel.py
========
Interface utilisateur : un panneau dans le N-panel de la vue 3D (barre
latérale, touche N), sous un onglet dédié "GeoData".
"""

import bpy


class GEODATA_UL_field_mappings(bpy.types.UIList):
    """
    Liste éditable affichant chaque champ détecté dans le GeoJSON, avec :
    - une checkbox pour l'inclure ou non dans l'import
    - le nom source (lecture seule)
    - un champ texte éditable pour le renommer côté Blender
    """

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname):
        row = layout.row(align=True)
        row.prop(item, "include", text="")
        row.label(text=item.source_name)
        row.label(text="->")
        row.prop(item, "blender_name", text="")


class GEODATA_PT_main_panel(bpy.types.Panel):
    """Panneau principal, dans la barre latérale (N) de la vue 3D."""

    bl_label = "GeoData to Geometry Nodes"
    bl_idname = "GEODATA_PT_main_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "GeoData"  # nom de l'onglet dans le N-panel

    def draw(self, context):
        layout = self.layout
        settings = context.scene.geodata_to_gn_settings

        # --- Section fichier source ------------------------------------
        box = layout.box()
        box.label(text="Fichier source", icon='FILE')
        box.prop(settings, "geojson_path", text="")
        box.label(text="Astuce : convertis d'abord ton .shp/.kml en GeoJSON via mapshaper.org", icon='INFO')

        # Le scan est volontairement placé ICI, entre "Fichier source" et le
        # reste du panneau -> un seul passage sur le fichier alimente à la
        # fois l'estimation de taille (section Coordonnées ci-dessous) et
        # la liste des champs (section Attributs plus bas). Le mettre dans
        # une seule des deux boîtes suggérait à tort qu'il n'agissait que
        # sur celle-là.
        layout.operator("geodata.scan_fields", icon='VIEWZOOM', text="Scanner le fichier")
        layout.label(text="Analyse les champs disponibles et estime la taille de la donnée.", icon='INFO')

        # --- Section projection ------------------------------------------
        box = layout.box()
        box.label(text="Coordonnées", icon='WORLD')
        box.prop(settings, "projection_mode", text="")
        box.prop(settings, "center_on_origin")

        # --- Section échelle -------------------------------------------------
        box.separator()
        box.prop(settings, "scale_factor")

        if settings.estimated_width_m > 0:
            # Taille réelle (avant échelle), affichée en km pour rester lisible
            # même sur de grands territoires.
            box.label(
                text=(
                    f"Taille réelle estimée : "
                    f"{settings.estimated_width_m / 1000:.1f} x "
                    f"{settings.estimated_height_m / 1000:.1f} km"
                ),
                icon='INFO',
            )
            # Taille résultante dans Blender, recalculée à chaque redraw du
            # panneau -> se met à jour instantanément quand on change le facteur.
            scaled_w = settings.estimated_width_m * settings.scale_factor
            scaled_h = settings.estimated_height_m * settings.scale_factor
            box.label(
                text=f"Taille dans Blender : {scaled_w:.1f} x {scaled_h:.1f} unités",
            )
        else:
            box.label(text="Utilise 'Scanner le fichier' ci-dessus pour voir une estimation de taille.", icon='INFO')

        # --- Section champs / attributs -----------------------------------
        box = layout.box()
        box.label(text="Attributs", icon='PROPERTIES')

        if len(settings.field_mappings) > 0:
            box.template_list(
                "GEODATA_UL_field_mappings", "",
                settings, "field_mappings",
                settings, "field_mappings_index",
                rows=min(len(settings.field_mappings), 8),
            )
        else:
            box.label(text="Aucun champ scanné pour l'instant.")

        # --- Section import final -------------------------------------------
        layout.separator()
        layout.prop(settings, "object_name")
        layout.operator("geodata.import", icon='IMPORT')


classes = (
    GEODATA_UL_field_mappings,
    GEODATA_PT_main_panel,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

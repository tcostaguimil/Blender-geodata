"""
__init__.py
===========
Point d'entrée de l'extension. Se contente d'appeler register()/unregister()
de chaque sous-module, dans l'ordre : properties (données) -> operators
(logique) -> panel (UI, qui dépend des deux précédents pour s'afficher).

On utilise des imports relatifs (". import xxx") comme exigé par le système
d'Extensions de Blender -> aucune référence codée en dur au nom du package,
ce qui permet à l'addon de fonctionner quel que soit le nom du dossier
d'installation.
"""

from . import properties
from . import operators
from . import panel

# Modules dans l'ordre de dépendance : properties doit être enregistré
# avant operators/panel puisque ces derniers lisent scene.geodata_to_gn_settings.
_modules = (properties, operators, panel)


def register():
    for module in _modules:
        module.register()


def unregister():
    # Désenregistrement dans l'ordre inverse, par précaution
    # (évite de retirer une dépendance encore utilisée par un autre module).
    for module in reversed(_modules):
        module.unregister()

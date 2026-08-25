# GeoData to Geometry Nodes

Addon Blender qui importe des polygones GeoJSON (communes, régions, etc.)
avec leurs attributs, pour piloter des Geometry Nodes (extrusion, couleur)
et un shader — une sorte de "carte choroplèthe 3D" data-driven.

## Installation (usage normal, pas développement)

1. Zippe le contenu du dossier `geodata_to_gn/` (les fichiers doivent être
   à la racine du zip, pas dans un sous-dossier).
2. Blender → Edit > Preferences > Get Extensions (ou Add-ons) → menu ⌄ en
   haut à droite → "Install from Disk" → sélectionne le zip.
3. Panneau disponible dans le N-panel de la vue 3D, onglet "GeoData".

## Pipeline recommandé pour préparer les données

1. Shapefile/KML source → [mapshaper.org](https://mapshaper.org) : import,
   simplification topologique (`-simplify`, préserve les frontières
   partagées entre polygones adjacents), reprojection si besoin
   (`-proj EPSG:2056` pour la Suisse par ex.), export GeoJSON.
2. Import du GeoJSON via l'addon.

## Contexte / historique des décisions

Voir `CLAUDE.md` à la racine du dépôt — contient l'historique complet des
décisions d'architecture, ce qui est déjà implémenté, et les prochaines
étapes prévues. À lire avant de reprendre le développement, que ce soit
en session Claude Code ou manuellement.

## Licence

GPL-2.0-or-later.

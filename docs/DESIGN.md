# Pitare — Design System

## Principes
1. **Contraste d'abord** (WCAG AA) : texte principal ≥ 4.5:1 sur fond, muted ≥ 3:1
2. **Grille 8px** : tous les espacements sont des multiples de 8
3. **Hiérarchie stricte** : 1 titre de page / labels de section en capitales 11px / corps 13px
4. **Surfaces en couches** : fond < sidebar < surface < surface surélevée, séparées par la lumière (pas seulement des bordures)
5. **Un accent, utilisé avec parcimonie** : CTA primaire, sélection, focus — jamais ailleurs
6. **États explicites** : chaque vue a un état vide, chargement et erreur conçus, pas un écran blanc

## Palette (dark, défaut)
| Token | Valeur | Usage |
|---|---|---|
| bg | #0f1115 | fond fenêtre |
| bg_rail | #0b0c10 | sidebar / mini-lecteur |
| surface | #171a21 | panneaux, tableaux |
| surface_2 | #1e222c | survol, cartes au repos |
| input | #20242e | champs |
| border | rgba(255,255,255,0.08) | séparateurs |
| text | #f2f4f8 | texte principal (15.9:1) |
| muted | #9aa3b2 | texte secondaire (7:1) |
| faint | #6b7280 | placeholders (4.6:1) |
| accent | #6c8cff (configurable) | CTA, sélection, focus |
| danger | #e5484d | stop, supprimer |
| ok | #30a46c | daemon en ligne |

## Typographie
- Famille : police système (Segoe UI / DejaVu Sans)
- Échelle : 11 (caption/capital), 13 (corps), 15 (sous-titre), 18 (section), 24 (titre page)
- Poids : 400 corps, 600 navigation/boutons, 700 titres

## Rayons
- sm 6 (inputs, chips), md 10 (listes, panneaux), lg 14 (cartes), xl 18 (dialogues)
- Règle d'imbrication : rayon externe = rayon interne + padding + bordure

## Composants
- **Sidebar** (200px) : logo en haut, sections « Navigation » / « Bibliothèque », item actif = pilule accent soft + barre gauche accent, pied = pilule daemon + roue paramètres
- **Top bar** : logo + nom à gauche, recherche centrée (max 480px), état daemon à droite
- **Carte média** (catalogue) : poster 2:3, overlay dégradé en bas avec titre + méta peints SUR l'image, chip qualité en haut à droite, rayon 14, hover = bordure accent
- **Ligne de résultat** : vignette 56x32 + titre + source, colonnes qualité/taille/seeders alignées droite, hauteur 44
- **Panneau détails** (360px) : poster 2:3, titre, chips méta, synopsis, actions empilées (Lecture pleine largeur, secondaires en ligne)
- **Mini-lecteur** : 3 zones — média (vignette+titre), contrôles+progression avec temps, volume
- **États** : vide = icône 48px + titre + indice + CTA ; chargement = skeletons gris pulsés ; erreur = bandeau + bouton Réessayer

## Vues couvertes
Recherche, résultats, catalogue, détails, téléchargements, historique, mini-lecteur, paramètres, providers, sélecteur d'épisodes, thème clair, mode TV.

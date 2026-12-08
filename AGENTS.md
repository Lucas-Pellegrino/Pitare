# AGENTS.md — Règles de travail de cette session (à respecter impérativement)

Ces règles ont été écrites après un retour utilisateur sévère. Elles priment sur
toute habitude par défaut.

## Processus
1. **Plan avant code, toujours.** Annoncer scope + étapes + critère de vérification
   avant la première édition de fichier. Aucun traitement « à l'arrache ».
2. **Jamais « réglé » après quelques actions rapides.** Une tâche est terminée
   quand la vérification le prouve (tests + captures revues), pas à la fin de l'écriture.
3. **Ne pas deviner le problème de l'utilisateur.** Sa formulation est le spec.
   Creuser d'abord ce qu'il dit ; en cas d'incompréhension, poser UNE question courte.
4. **Boucles capture → critique → correction → re-vérification.** Commit par passe
   significative. Dire honnêtement ce qui n'a pas été vérifié.
5. **Communiquer sans enfouir** : si blocage, dire exactement quoi et pourquoi.

## Design / UI (Qt/PySide6)
6. **Skills de référence lus en entier et appliqués**, pas juste cités :
   - `jakubkrehel/skills` : better-interface (revue evidence-based, états
     vide/chargement/erreur, sévérité) + better-ui (rayons imbriqués, ombres vs
     bordures, alignement optique)
   - `raphaelsalaja/userinterface-wiki` : 152 règles UI (skills.sh)
   - `pyqt-expert` (LobeHub) : PySide6 desktop, QSS premium, séparation UI/logique
   - `TheQtCompanyRnD/agent-skills` (officiel Qt) : revue Qt, style Fusion cross-platform
   - Références archivées dans `docs/DESIGN_SKILLS.md` ; design system dans `docs/DESIGN.md`
7. **Barre de qualité mesurable** : `tests/test_design_tokens.py` calcule les
   contrastes WCAG et vérifie la présence des états dans le QSS. Toute évolution
   UI doit garder ces tests au vert.
8. **Captures d'écran** : `scripts/capture_screenshots.py` (Qt offscreen, stub API)
   régénère `docs/screenshots/*.png` ; la CI les régénère automatiquement à chaque
   modif de `pitare/ui/**` (`.github/workflows/screenshots.yml`).

## Mémoire projet (leçons actées)
- **Aucune hypothèse sans fait concret** : ne pas supposer une cause sans preuve
  (log, repro, mesure). Toujours étayer par un fait observé.
- **On reproduit avant de corriger** : un bug se reproduit d'abord (API, log,
  test), la correction vient ensuite et la re-vérification prouve le fix.
- **On recherche plutôt que deviner** : docs officielles, code source, web quand
  nécessaire — pas de supposition sur le comportement d'une API externe.

## Contraintes projet
9. Communication app ↔ daemon Elementum : **127.0.0.1 uniquement**.
10. Providers préconfigurés = **uniquement contenu libre de droits** ; ajout de
    providers tiers avec avertissement de responsabilité.
11. Licence GPL v3 (cohérence avec Elementum).

## Piège CI identifié (2026-12-08)
12. **Course CI captures** : un run `screenshots` lancé sur un ancien commit peut
    auto-committer par-dessus une capture plus récente. Après chaque push touchant
    `pitare/ui/**`, vérifier que le dernier commit sur `docs/screenshots/` provient
    d'un run au SHA courant (`gh run list --workflow screenshots.yml`), sinon
    re-déclencher (push d'un touch sur `pitare/ui/**`).

# Skills de design d'interface références (trouvés sur le web, 2026-12)

Aucun skill interne au workspace ; sources publiques retenues pour Pitare (Qt/PySide6) :

| Skill | Source | Pourquoi pour Pitare |
|---|---|---|
| **pyqt-expert** | LobeHub `diferansiyel1-qorsense_desktop-pyqt-expert` | PySide6 desktop : QSS pour esthétique premium, séparation UI/logique, QThread |
| **pyside6-ui-engineer** | LobeHub `comeonoliver-skillshub-pyside6-ui-engineer` | Rubrique qualité UI PySide6 (ui_ux_review) |
| **Qt agent-skills (officiel)** | github.com/TheQtCompanyRnD/agent-skills (`npx skills add TheQtCompanyRnD/agent-skills`) | Revue Qt officielle ; note: ne pas compter sur les styles natifs (on utilise Fusion) |
| **oss-ai-skills pyqt** | github.com/CodeAtCode/oss-ai-skills `frameworks/pyqt/SKILL.md` | Référence syntaxe QSS, pseudo-états, theming |
| **better-ui / better-interface** | github.com/jakubkrehel/skills (`npx skills add jakubkrehel/skills`) | Règles de polish appliquées ici : rayon externe = interne + padding, ombres pour l'élévation / bordures pour la structure, alignement optique |
| **frontend-design** | github.com/anthropics/skills | Design distinct et intentionnel (principes généraux) |
| **ui-ux-pro-max-skill** | github.com/nextlevelbuilder/ui-ux-pro-max-skill | Intelligence design multi-plateformes |
| **UI Skills catalog** | ui-skills.com (MCP list_skills/get_skill) | 5933+ skills frontend/design indexés |

Règles appliquées dans `pitare/ui/theme.py` : rayons imbriqués cohérents (cartes 16px), style Fusion cross-platform, bordures réservées aux séparateurs/inputs/sélections, focus visible avec la couleur d'accent.

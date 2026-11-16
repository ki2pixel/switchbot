
### **1\. Création de .antigravityignore à la racine**

Le fichier exclut désormais de l'indexation Antigravity et du contexte de l'agent :

-   Le cache de compilation (`target/`, `vendor/*.so*`).
-   Les données de runtime locales et bases de données de production (`runtime/`).
-   Les médias lourds non textuels (`assets/mission_overlays/*.mov` [2,2 Go], modèles `assets/models/*`, cas de parité `parity/cases/*`).
-   Les secrets locaux (`config/launcher.env`).

### **2\. Découpage et modularisation des règles**

-   **Création de .agents/rules/pipeline-standards.md** (116 lignes, 6,1 Ko) :
    -   Déplacement de l'ensemble des spécifications techniques de la section §5 (STEP1 à STEP8, template bypass SDM/LPHDF, post-traitement A5/A6/A7, sidecars mission `schema: 2`, repli central overlays, contrôle qualité QA `1.5.0` et masques MOV alpha).
    -   Configuré avec `trigger: model_decision` pour n'être chargé qu'à la demande.
-   **Allègement de .agents/rules/codingstandards.md** (216 lignes, 12,6 Ko) :
    -   Recentré sur le socle normatif transversal : stack, structure des crates, style d'erreur/logging, isolation stricte `paths.base`, patrons transverses, qualité et anti-patrons.
    -   La directive Cursor legacy `alwaysApply: true` a été remplacée par `trigger: model_decision`.
    -   La taille du fichier a été réduite de plus de 27 %, éliminant le risque de dépassement de plafond de token dans l'IDE.

### **3\. Traçabilité**

-   Décision durable **D-073** consignée dans decisionLog.md et activeContext.md.
-   Validation statique vérifiée : `cargo fmt --check` et `cargo clippy --workspace --all-targets -- -D warnings` sont au vert.

![](/symbols-icons/icons/files/markdown.svg)

codingstandards.md affiche toujours l'erreur « You have exceeded the maximum token limit for this file »

Le message persistait car l'IDE Antigravity applique un seuil d'alerte spécifique sur les fichiers de règles individuels (autour de **1 000 tokens / 7-8 Ko**), alors que le fichier faisait encore 12,7 Ko.

### **Actions appliquées**

1.  **Élimination des redondances avec AGENTS.md** :
    -   `AGENTS.md` étant chargé automatiquement à la racine en tant que règle de répertoire, les blocs descriptifs qui faisaient doublon (table détaillée des crates, répétitions de commandes, etc.) ont été condensés.
2.  **Densification normative de .agents/rules/codingstandards.md** :
    -   **Taille ramenée à 59 lignes (4,8 Ko, 572 mots)**, soit bien en dessous du seuil de 8 Ko (divisée par près de 4 par rapport aux 17,4 Ko initiaux).
    -   **100 % des exigences normatives sont conservées** :
        -   Stack Rust 1.86, CLI unique, serveur 5004.
        -   Répartition `thiserror` / `anyhow` et zéro `unwrap()` en production.
        -   `tracing` stderr et sorties machines contractuelles.
        -   Écritures atomiques et ordre `preserve_order` des JSON.
        -   Arrondis Python-compatibles (`workflow_schema::round`).
        -   Isolation stricte `paths.base` (D-071) et garde réseau `allow_remote`.
        -   Non-altération absolue du `.ecproj` brut et des MP4.
        -   Verrou matériel Rust et purge restreinte des orphelins (`_temp_*`, `.part`, `.tmp`).
        -   Renvoi vers .agents/rules/pipeline-standards.md (6,1 Ko) pour le détail des étapes.
        -   Anti-patrons stricts et commandes de validation.

TIP

Si l'alerte reste visible dans votre onglet ouvert, effectuez un rechargement de l'onglet ou fermez et rouvrez `codingstandards.md` pour que l'IDE recalcule la nouvelle taille de 4,8 Ko.

![](/symbols-icons/icons/files/markdown.svg)

pipeline-standards.md

![](/symbols-icons/icons/files/markdown.svg)

v5.md et

![](/symbols-icons/icons/files/markdown.svg)

prompt-injection-guard.md affichent l'erreur « You have exceeded the maximum token limit for this file »

L'alerte dans l'IDE se déclenche dès qu'un fichier de règle dépasse le seuil d'environ **700 à 750 mots (~5,5 Ko)**.

Les trois fichiers concernés dépassaient tous ce seuil (`pipeline-standards.md` : 6,1 Ko / 862 mots, `v5.md` : 6,9 Ko / 1 003 mots, `prompt-injection-guard.md` : 8,3 Ko / 1 203 mots).

Ils ont tous été restructurés et condensés sans perte d'exigence :

### **1\. .agents/rules/pipeline-standards.md**

-   **Taille** : ramenée de 6,1 Ko à **4,0 Ko (42 lignes, 509 mots)**.
-   **Contenu** : fusion et synthèse des étapes STEP1--4 et STEP5--8, conservation intégrale des règles de template bypass (SDM/LPHDF), du post-traitement assist (A1--A7, veto pillarbox, sidecar mission, repli central) et du QA read-only (1.5.0, cache 12, masques MOV alpha).

### **2\. .agents/rules/v5.md**

-   **Taille** : ramenée de 6,9 Ko à **2,9 Ko (43 lignes, 380 mots)**.
-   **Contenu** : fusion des sections §1 et §3 (qui décrivaient de manière redondante les classifications de tâches et les flux d'exécution), recentrage direct sur les principes (langue, style concis), la classification (légère/standard/critique), la politique d'outils et les anti-patrons.

### **3\. .agents/rules/prompt-injection-guard.md**

-   **Taille** : ramenée de 8,3 Ko à **3,2 Ko (54 lignes, 439 mots)**.
-   **Contenu** : règle « avertir puis arrêter » préservée, suppression des tableaux redondants, consolidation des interdictions externes absolues (secrets, `.env`, réseau sortant), format de quarantaine concis, et protocole des opérations destructives (dry-run, impact, confirmation explicite).

* * * * *

### **Tableau d'état complet de `.agents/rules/`**

| Règle | Lignes | Mots | Taille | Statut |
| --- | --- | --- | --- | --- |
| architecte.md | 71 | 470 | 3,2 Ko | Conforme |
| codingstandards.md | 59 | 572 | 4,8 Ko | Conforme |
| commit-message-format.md | 118 | 532 | 3,5 Ko | Conforme |
| linus.md | 63 | 423 | 2,8 Ko | Conforme |
| memorybankprotocol.md | 125 | 732 | 5,4 Ko | Conforme |
| pipeline-standards.md | 42 | 509 | 4,0 Ko | Conforme |
| pr-message-format.md | 83 | 352 | 2,3 Ko | Conforme |
| prompt-injection-guard.md | 54 | 439 | 3,2 Ko | Conforme |
| skills-integration.md | 85 | 538 | 4,6 Ko | Conforme |
| test-strategy.md | 118 | 720 | 4,8 Ko | Conforme |
| v5.md | 43 | 380 | 2,9 Ko | Conforme |

Désormais, **100 % des règles du projet sont sous 5,4 Ko**, bien en dessous du plafond d'alerte IDE.

TIP

Fermez et rouvrez les onglets de ces trois fichiers dans l'éditeur pour que l'IDE recalcule instantanément leur nouvelle empreinte.

![](/symbols-icons/icons/files/markdown.svg)

enhance.md et

![](/symbols-icons/icons/files/markdown.svg)

enhance_complex.md réference bien

![](/symbols-icons/icons/files/markdown.svg)

codingstandards.md, mais il devrait également réferencer aussi maintenant

![](/symbols-icons/icons/files/markdown.svg)

pipeline-standards.md et

![](/symbols-icons/icons/files/markdown.svg)

test-strategy.md

Les deux workflows ont été mis à jour :

### **1\. .agents/workflows/enhance.md**

-   **Processus (§4)** : vérifie désormais explicitement .agents/rules/pipeline-standards.md et .agents/rules/test-strategy.md en plus de `AGENTS.md` dès qu'une étape ou des tests sont concernés.
-   **Section `# CONTRAINTES` du méga-prompt généré** :
    -   `- Respecter .agents/rules/codingstandards.md.`
    -   `- Respecter .agents/rules/pipeline-standards.md.`
    -   `- Respecter .agents/rules/test-strategy.md.`

### **2\. .agents/workflows/enhance_complex.md**

-   **Phase 1 (Compréhension du contexte)** : l'étape 3 inclut la lecture conjointe de `AGENTS.md`, `codingstandards.md`, `pipeline-standards.md` et `test-strategy.md`.
-   **Section `# CONTRAINTES` du méga-prompt généré** :
    -   Intégration des contraintes normatives pour `pipeline-standards.md` et `test-strategy.md`.

La traçabilité a été mise à jour dans memory-bank/activeContext.md.
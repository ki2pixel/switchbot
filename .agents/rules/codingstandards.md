---
trigger: always_on
description: Core AI rule for SwitchBot Dashboard v2 (Flask + offline-first frontend)
globs: 
---

# SwitchBot Dashboard v2 – AI Coding Standards

Ce document complète `AGENTS.md` (règle racine) avec les standards d'implémentation stricts du projet.

## 1. Code Style & Architecture
- **Python** : `from __future__ import annotations` obligatoire, typage strict et retours explicites. Ordre PEP 8 (stdlib → tierces → local).
- **Fonctions** : Responsabilité unique. Validation systématique des entrées via `_safe_bool/_safe_int/_safe_float` (`utils.py`, alias `_as_*` dans `routes.py`) plutôt que `request.form` brut.
- **Hygiène** : Nommage explicite (`meter_device_id`, `assumed_aircon_power`). Commentaires expliquant le *pourquoi* ; suppression immédiate du code mort.
- **Skills** : Toujours prioriser les skills locaux (`.agents/skills/`) selon la matrice de `skills-integration.md`. Règle documentation : appliquer `.agents/skills/documentation/SKILL.md`.

## 2. Sécurité & Défense
- **XSS** : Interdiction d'`innerHTML` pour données dynamiques ; utiliser `textContent`, `createElement()` ou templates Jinja sécurisés.
- **Timing Attacks** : Comparaisons à temps constant via `hmac.compare_digest` (mot de passe d'accès, token `STATE_DEBUG_TOKEN`).
- **SSRF** : Validation stricte de `SwitchBotClient.base_url` (HTTPS seul, pas de credentials, blocage IP privées/locales/loopback/multicast).
- **CSRF** : Protection systématique via `Flask-WTF` et injection automatique sur fetch/XHR.

## 3. Backend & Base de Données
- **Stores & Failover** : `PostgresStore` enveloppé par `ResilientStore`. Failover vers `JsonStore` autorisé uniquement hors production ou si `STORE_RUNTIME_FALLBACK=true`. Redis est définitivement retiré.
- **Pool PostgreSQL** : Gestion explicite des transactions via `with self.pool.connection() as conn:` pour garantir la libération immédiate.
- **Commandes Aircon** : Pilotage direct via `_send_aircon_setall` (ON/ventilation) et `_send_aircon_off` (OFF), sans `aircon_scenes`. Idempotence sur l'état supposé (`assumed_aircon_power`, `assumed_aircon_mode`, `assumed_aircon_parameter`), contournée par `force=True` lors d'`off_repeat`. Les primitives génériques `SwitchBotClient.get_scenes()` / `run_scene()` restent disponibles.
- **Scheduler** : Polling adaptatif (`in_window`, `warmup`, `idle`, `pending_off_repeat`, `fixed`). Reschedule obligatoire après chaque mutation de settings.
- **History & Quotas** : `HistoryService` actif si Postgres primaire (rétention `HISTORY_RETENTION_HOURS`, nettoyage horaire). `ApiQuotaTracker` surveille chaque appel SwitchBot.

## 4. Frontend & UX Standards
- **Offline-First** : 100% des assets (Bootstrap, FontAwesome, Chart.js, Space Grotesk) dans `static/vendor`. Zéro CDN.
- **Loaders** : Attribut `data-loader` obligatoire sur tout bouton/lien réseau ou formulaire (`static/js/loaders.js`, failsafe 15s, `aria-busy`).
- **SPA Router** : Interception par `spa-router.js` sans rechargement complet (`window.location.reload()` proscrit). Ré-exécution des scripts de page et re-liaison explicite des listeners DOM. Scripts inline : `data-spa-inline` + nonce CSP.
- **Graphiques** : Chart.js responsive avec décimation LTTB obligatoire.

## 5. Anti-Patrons & Gestion d'Erreurs
- ❌ **Anti-patrons** : I/O direct (`open()` sur settings/state), actions POST sans `data-loader`, balises `<a href>` cassant la SPA, secrets en dur, exceptions silencieuses (`except Exception: pass`).
- ✅ **Logging** : Préfixer obligatoirement par domaine : `[scheduler]`, `[store]`, `[api]`, `[automation]`, `[history]`. Jamais de secrets en clair.
- ✅ **Résilience UI** : En cas d'erreur API, retourner un conteneur vide plutôt que de faire crasher l'interface.
- ✅ **Tests** : Commande canonique : `source /mnt/venv_ext4/venv_switchbot/bin/activate && python -m pytest` (objectif ≥85%).

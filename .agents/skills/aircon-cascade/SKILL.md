---
name: aircon-cascade
description: Runbook pour orchestrer les commandes directes SwitchBot de climatisation (setAll / turnOff, idempotence, off-repeat, tests).
---

# Commandes directes de climatisation

Déclencher ce skill pour configurer, diagnostiquer ou étendre les actions de climatisation.

## 1. Contexte
- Modules : `switchbot_dashboard/automation.py` (`_send_aircon_setall`, `_send_direct_fan_mode`, `_send_aircon_off`) et `switchbot_dashboard/aircon.py` (`AIRCON_MODE_BY_ACTION`, `build_aircon_parameter`, `normalize_aircon_temperature`, `parse_aircon_parameter`).
- Actions manuelles : `switchbot_dashboard/routes.py` (`run_once`, `quick_off` → `_execute_manual_off`). Les scènes configurables (`aircon_scenes`) et les 5 routes `/actions/aircon_on*` / `/actions/aircon_off` ont été retirées.
- Config : `settings["aircon_device_id"]` et profils `winter` / `summer`.
- UI : page `/reglages` (`templates/settings.html`) pour les profils/appareils, page `/actions` (`templates/actions.html`) pour **Exécuter une fois** et **Arrêt rapide**.
- API générique : `SwitchBotClient.get_scenes()` et `run_scene()` restent conservés dans `switchbot_api.py`.

## 2. Workflow
1. **Validation entrées** :
   - `aircon_device_id` : requis pour toute commande directe `setAll` / `turnOff`.
   - Validation des formulaires via `_safe_*` / alias `_as_*`.
2. **Implémentation** :
   - ON / Ventilation : `_send_aircon_setall(..., force=...)` avec température entière arrondie (`normalize_aircon_temperature`).
   - OFF : `_send_aircon_off(..., force=...)`.
   - Idempotence : ne pas renvoyer d'ordre si l'état supposé correspond déjà, sauf `force=True` (`off_repeat`).
3. **Observation** :
   - Logs `[automation]` indiquent le chemin emprunté (`setAll`, `turnOff`, skip idempotence, cooldown).
   - `state_store` : `last_action`, `last_error`, `assumed_aircon_power`, `assumed_aircon_mode`, `assumed_aircon_parameter`, `pending_off_repeat`.

## 3. Tests
- Unitaires : `tests/test_automation_service.py`, `tests/test_aircon_presets.py`, `tests/test_adaptive_cooldown.py`.
- Routes/UI : `tests/test_dashboard_routes.py`, `tests/test_backend_v2_remediation.py`, `tests/test_frontend_performance.py`, `tests/test_frontend_accessibility.py`.
- Edge cases : `aircon_device_id` vide, cooldown actif, capteur indisponible, `off_repeat` en mode ventilation (`force=True`).

## 4. Bonnes pratiques
- Respecter l'idempotence (`assumed_aircon_power`, `assumed_aircon_mode`, `assumed_aircon_parameter`) et les cooldowns (`command_cooldown_seconds`, `action_on/off_cooldown_seconds`).
- Documenter tout ajout dans `docs/architecture/automation-engine.md` + Memory Bank.
- Ne jamais exposer les identifiants de devices dans les logs publics.

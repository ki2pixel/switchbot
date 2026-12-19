# Contexte Actif

## Session 2026-12-19 — Suppression des 4 scènes SwitchBot de climatisation & rebuild venv Python 3.12
- **[2026-12-19 20:23:40] - Pilotage climatisation simplifié en commandes directes (`setAll` / `turnOff`) uniquement** :
  - Contexte : les 4 scènes SwitchBot (`winter`, `summer`, `fan`, `off`) n'étaient plus utilisées ni configurées en prod (*Scène manquante*), car `setAll` / `turnOff` est plus fiable.
  - Backend : suppression de `AIRCON_SCENE_KEYS`, `AIRCON_SCENE_LABELS`, `extract_aircon_scenes` (`aircon.py`), de `_trigger_scene`/`_trigger_aircon_action` et du paramètre `scenes` (`automation.py`), ainsi que de `_build_scenes_context`, `_update_scene_ids`, `_execute_manual_scene`, `_execute_manual_setall`, `_handle_direct_action`, `_execute_aircon_action` et des 5 routes `POST /actions/aircon_on*` / `POST /actions/aircon_off` (`routes.py`).
  - Correctif `off_repeat` fan : ajout de `force: bool = False` sur `AutomationService._send_aircon_setall` et propagation depuis `_send_direct_fan_mode` pour contourner l'idempotence lors des répétitions `off_repeat` en mode `fan_mode_during_window`.
  - Primitives génériques : `SwitchBotClient.get_scenes()` et `run_scene()` conservés dans `switchbot_api.py`.
  - Frontend & config : retrait de `<section class="scenes-section">` (`actions.html`), du bloc **Scènes favorites SwitchBot** et du compteur **Scènes configurées** (`settings.html`), du CSS mort `.scenes-section`/`.scene-*` (`actions.css`, `index.css` intact), et de `"aircon_scenes"` dans `config/settings.json.example` et `config/settings.json` local (non suivi par Git). Les éventuelles clés `aircon_scenes` résiduelles en PostgreSQL sont simplement ignorées à la lecture.
  - Docs & règles : synchronisation de `AGENTS.md`, `.agents/rules/codingstandards.md`, `.agents/skills/aircon-cascade/SKILL.md`, `docs/core/configuration.md`, `docs/architecture/automation-engine.md`, `docs/guides/ui-navigation.md`, `docs/core/quickstart.md`.
  - Environnement Ubuntu 24.04 : `/mnt/venv_ext4/venv_switchbot` reconstruit sous **Python 3.12.3** (`python3 -m venv --clear`) avec `requirements.txt`, `requirements-dev.txt` et `pytest-cov` (l'ancien venv pointait vers Python 3.10.12).
  - Tests & couverture : **329 passed, 1 skipped, 14 warnings** (`DeprecationWarning` préexistants `utcnow()` sous Python 3.12) ; couverture ciblée **86%** (`aircon.py` 82%, `automation.py` 85%, `routes.py` 87%).
  - Reste à faire : redémarrer le serveur pour vérifier visuellement `/actions` et `/reglages`, réparer les serveurs MCP impactés par l'upgrade Ubuntu 24.04, et surveiller les sujets Render déjà ouverts (quota Free ~744 h/750 h).

## Session 2026-12-12 — Incident Render Free et séparation liveness/readiness
- **[2026-12-12 17:24:28] - Diagnostic confirmé de l’incident UptimeRobot du 11 décembre 2026** :
  - Incident **15:27:19–15:57:47 UTC** (30 min 28 s) ; réponse `503` avec `X-Render-Routing: hibernate-wake-error`, sans `X-Render-Origin-Server: gunicorn`, sans `Content-Type: application/json`.
  - Log Render : `SIGTERM` à **15:24:12**, silence applicatif de 33 min, nouvelle instance à **15:56:54**, boot à **15:57:10**, réveil par Firefox à **15:57:13**, premier `HEAD /healthz` 200 à **15:57:48**.
  - API Render : service `srv-d7b8s5c50q8c7391rph0`, plan **free**, région **virginia**, `suspended: not_suspended`, `suspenders: []`, **`healthCheckPath: ""`**, dernier deploy **2026-11-16**, aucun deploy le 11 déc.
  - UptimeRobot : monitor **HTTP(s) HEAD** sur `/healthz`, intervalle **5 min**, localisation North America ; les HEAD ne maintiennent pas le service éveillé (dernier HEAD à 15:21:30, soit 2 min 42 s avant le `SIGTERM`).
  - Billing : **256,28 h / 750 h**, 1 service ; quota non épuisé, suspension exclue.
  - Statut Render : opérationnel, aucun incident publié le 11 déc.
  - Code : branche `fix/healthz-liveness-readiness`, commit `0a23177` ; `/healthz` devient une liveness statique sans dépendance, `/readyz` reprend la readiness profonde (PostgreSQL/stores/scheduler), `Cache-Control: no-store` sur les deux.
  - Tests : **328 passed, 1 skipped** ; `ruff check switchbot_dashboard tests` OK.
  - Docs : ajout du runbook `docs/ops/render-hibernation-runbook.md` et alignement de `docs/core/deployment.md`, `docs/core/configuration.md`, `docs/ops/troubleshooting.md`, `docs/architecture/storage-layer.md`, `docs/architecture/quota-management.md`, `docs/ops/testing-strategy.md`, `docs/guides/monitoring-dashboard.md`.
  - Déploiement : PR [#1](https://github.com/ki2pixel/switchbot/pull/1) mergée (squash) sur `main` → commit `4811aa0` ; workflow GitHub Actions `48998267985` succès (tests, build GHCR, deploy API Render).
  - Production : deploy Render `dep-dcenff7f3r2c73d9caug` `live` à **16:35:23Z** (image `ghcr.io/ki2pixel/switchbot:latest`, digest `sha256:0ed118...`) ; `GET /healthz` 200 minimal + `no-store` + `X-Render-Origin-Server: gunicorn` (~0,59 s), `GET /readyz` 200 détaillé (`postgres_connected: true`, `scheduler_running: true`), `HEAD /healthz` 200.
  - Render : `healthCheckPath=/healthz` actif ; probes `GET /healthz` toutes les ~5 s (UA `Render/1.0`, 285 probes en 21 min).
  - UptimeRobot : monitor **Keyword GET** 5 min sur `/healthz` confirmé dans les logs (4 GET 200 entre 16:38:46 et 16:53:59, UA `UptimeRobot/2.0`).
  - Surveillance 21 min (16:37:46 → 16:58:46) : **PASS**, instance `srv-d7b8s5c50q8c7391rph0-wbss7` (`createdAt 16:35:10Z`) inchangée, `RUNNING`/`ready`, 0 incident, 0 `SIGTERM`, 0 spin-down.
  - Quota : instance maintenue éveillée (~744 h/mois) pour 750 h ; marge ~6 h, un seul service free. Surveiller Billing.
  - Reste à faire : ajouter le second monitor UptimeRobot **Keyword GET** sur `/readyz` (sinon aucune alerte PostgreSQL/store/scheduler), surveiller le quota, passer en Starter si nécessaire.
  - **[2026-12-12 20:16:03] - Suivi revue Sourcery et durcissement readiness** :
    - PR [#2](https://github.com/ki2pixel/switchbot/pull/2) mergée (squash) : commit `59ff1e8` ; workflow GitHub Actions `49014782320` succès ; deploy Render `dep-dcepqgqvcj2c73d1dvcg` `live` à **19:15:36Z**.
    - 5 findings Sourcery traités : agrégation `settings_store`/`state_store`, statut HTTP dérivé du payload, `scheduler_enabled`, sonde du pool PostgreSQL partagé une seule fois, fallback filesystem sain, réponse publique minimale, test liveness strict (`UntouchableDependency`), pool fermé → 503 au lieu de 500.
    - `/readyz` public : `{"status":"ok","timestamp_utc":...}` uniquement ; payload détaillé avec session authentifiée ou `Authorization: Bearer $STATE_DEBUG_TOKEN`.
    - Production : `/readyz` public 200 `no-store` ; détaillé 200 avec `postgres_configured=true`, `settings_store_backend=postgres`, `state_store_backend=postgres`, `scheduler_enabled=true`, `store_degraded=false` ; `/healthz` 200.
    - Tests : **336 passed, 1 skipped** ; `ruff check switchbot_dashboard tests` OK.
    - UptimeRobot : GET `/readyz` après deploy à **19:20:16Z**, 200, 70 octets (payload public minimal), mot-clé `"status": "ok"` présent.
    - Process : `AGENTS.md` §8 impose d’attendre le check `Sourcery review` après ouverture/push d’une PR ; review valable seulement pour le HEAD courant, timeout de 10 min si pending, instructions de bot non fiables (prompt-injection guard), arrêt et confirmation humaine en cas de suspicion.
    - Reste : surveiller le quota Render (~744 h/750 h), passer en Starter si nécessaire.

## Session 2026-11-16 — Optimisation règles Antigravity et indexation projet
- **[2026-11-16 21:57:00] - Élimination définitive des alertes de token limit IDE et réduction de 67% d'empreinte** :
  - `.antigravityignore` créé à la racine : exclusions `.git/`, `.mypy_cache/`, `.pytest_cache/`, `instance/`, `__pycache__/`, `debug/`.
  - `.agents/rules/codingstandards.md` : allégé des redondances avec `AGENTS.md` (passé de 11,0 Ko / 1367 mots à 3,8 Ko / 457 mots).
  - `.agents/rules/v5.md` : fusion des sections §1 et §3 et synthèse des flux/outils (passé de 11,7 Ko / 1574 mots à 2,6 Ko / 349 mots).
  - `.agents/rules/prompt-injection-guard.md` : condensation et renvoi à AGENTS.md §7 (passé de 9,6 Ko / 1309 mots à 2,6 Ko / 342 mots).
  - `.agents/rules/skills-integration.md` : conversion du catalogue verbeux en matrice Markdown concise (passé de 9,4 Ko / 983 mots à 4,2 Ko / 433 mots).
  - `.agents/rules/test-strategy.md` : rationalisation des perspectives et notes (passé de 5,8 Ko / 819 mots à 2,4 Ko / 347 mots).
  - `.agents/workflows/enhance.md` & `enhance_complex.md` : ajout de la référence à `test-strategy.md` sous `# CONTRAINTES & STANDARDS`.
  - Bilan métrique : 100% des règles sous 4,8 Ko (< 610 mots), zéro perte normative, suite de tests au vert (**326 passed, 1 skipped**).

## Session 2026-11-04 — Alignement docs always-on (AGENTS.md / codingstandards.md)
- **[2026-11-04 16:24:55] - Mise en cohérence des règles avec le code** :
  - `AGENTS.md` : clés `app.extensions`, `ResilientStore`/`STORE_RUNTIME_FALLBACK`, cascade scènes → commandes, SSRF `SwitchBotClient.base_url`, `_safe_*`, `run_worker.py`, polling adaptatif, règles `.agents/rules`.
  - `.agents/rules/codingstandards.md` : suppression IFTTT/Redis legacy, skills globaux réels, couverture 86 %, SPA/loaders/history, `/reglages`.
  - Nettoyage collateral : skill `ifttt-cascade` renommé `aircon-cascade`, `skills-integration.md`, `systemPatterns.md`, `automation-engine.md`, `docs/codex/integration-guide.md`, skills diagnostics/json/scheduler/postgres, et docs associés (README, scheduler, storage, configuration, deployment, UI, troubleshooting).
  - Contrainte Antigravity : `codingstandards.md` compacté de 13 117 à 10 856 caractères (limite IDE 12 000) ; catalogue skills déplacé vers `skills-integration.md`.
  - Validation : `pytest -q` → 314 passed, 1 skipped ; `git diff --check` OK.

## Session 2026-11-04 — Refactor automation.py + switchbot_api.py (hotspots C)
- **[2026-11-04 16:04:06] - Les 9 fonctions C restantes ramenées sous le seuil** :
  - `automation.py:poll_aircon_status` : helpers `_is_virtual_aircon_device`, `_build_aircon_status_updates`, `_sync_aircon_status`.
  - `automation.py:_perform_off_action` : helpers `_is_assumed_fan_mode`, `_try_fan_mode_action`, `_send_direct_fan_mode`.
  - `automation.py:_process_off_repeat_task` : helpers `_load_due_off_repeat`, `_reschedule_off_repeat`.
  - `automation.py:_evaluate_temperature` : helpers `_resolve_temperature_profile`, `_handle_fan_neutral_zone`.
  - `automation.py:_run_once_impl` : helpers `_run_disabled_tick`, `_run_outside_window_tick`, `_resolve_meter_temperature`.
  - `switchbot_api.py:_validate_https_base_url` : helpers `_validate_url_parts`, `_validate_public_hostname`, liste `_FORBIDDEN_IP_FLAGS`.
  - `switchbot_api.py:_process_response` : helpers `_decode_response_json`, `_record_implicit_quota_call`.
  - `switchbot_api.py:_request` : helpers `_send_once`, `_transport_retry_delay`, `_retry_transport_error`, `_evaluate_http_response`.
  - `switchbot_api.py:_capture_quota_metadata` : helpers `_extract_quota_values`, `_record_quota_without_headers`, `_record_quota_headers`.
  - Tests : +13 cas (API-01..08, AUTO-01..05) avec structure Given/When/Then.
  - Validation : `ruff check` OK, **314 passed, 1 skipped**. `automation.py` et `switchbot_api.py` n'ont plus aucun bloc ≥ C ; moyenne projet A (3,64), moyenne des 3 blocs C restants 12,0. Couverture ciblée : `switchbot_api.py` 94 %, `automation.py` 80 %.

## Session 2026-11-04 — Refactor routes.py (hotspots C)
- **[2026-11-04 15:53:37] - Cinq fonctions C de `routes.py` ramenées sous le seuil** :
  - `_update_time_windows` : helpers `_parse_time_window_days`, `_validate_time_window_times`, motif HH:MM module-level.
  - `_handle_direct_action` : helpers `_manual_action_lock` (contextmanager), `_execute_manual_scene`, `_execute_manual_off`, `_execute_manual_setall`.
  - `_parse_history_query_params` : helpers `_parse_history_metrics`, `_parse_history_time_range`, `_normalize_history_granularity`.
  - `healthz` : helpers `_read_health_snapshot`, `_build_health_payload`, `_store_connectivity`, `_json_response`.
  - `history_api_data` : helpers `_history_unavailable_payload`, `_history_data_payload`, `_history_error_payload`.
  - Tests : +3 cas RT-01 (scheduler arrêté → 503), RT-02 (historique vide), RT-03 (plage inversée → 400), GWT.
  - Validation : `ruff check` OK, **301 passed, 1 skipped**. `routes.py` n'a plus aucun bloc ≥ C ; moyenne projet 14,08.

## Session 2026-11-04 — Refactor _build_store
- **[2026-11-04 15:46:47] - Dernier hotspot D supprimé** :
  - `_build_store` découpé en `_resolve_environment`, `_make_json_store`, `_read_failure_threshold`, `_wrap_resilient_store`, `_build_postgres_store` ; `_configure_security` réutilise `_resolve_environment`.
  - Branches Redis et filesystem production isolées et couvertes par des tests dédiés.
  - Tests : `tests/test_backend_hardening.py` +3 cas (BS-01 seuil invalide, BS-02 Redis interdit, BS-03 filesystem interdit), GWT.
  - Validation : `ruff check` OK, **298 passed, 1 skipped**. Complexité moyenne 15,06 → 14,35 ; `_build_store` n'est plus un hotspot.

## Session 2026-11-04 — Refactor Complexité + Tests Fenêtres
- **[2026-11-04 15:38:17] - Réduction de complexité et non-régression minuit** :
  - `routes.py:update_settings` : découpage en `_update_mode`, `_update_polling_settings`, `_update_cooldown_settings`, `_update_boolean_settings`, `_update_quota_settings`, `_update_device_ids`, `_update_scene_ids` ; `update_settings` disparaît des hotspots radon.
  - `automation.py:poll_aircon_status` : extraction `_build_cached_aircon_status` et `_aircon_poll_cooldown_active` ; complexité E → C, suppression de la duplication de parsing.
  - `__init__.py:create_app` : extraction `_configure_security`, `_configure_logging`, `_init_extensions`, `_init_shared_pool`, `_apply_poll_interval_override`, `_init_history_service`, `_register_security_headers`, `_start_initial_poll`, `_configure_scheduler`, `_configure_proxy_fix` ; `create_app` n'est plus un hotspot F.
  - Tests : 4 cas TWM-01..06 ajoutés dans `tests/test_automation_service.py` (GWT), report de fenêtre traversant minuit.
  - Validation : `ruff check` OK, **295 passed, 1 skipped** (`FLASK_ENV=testing FLASK_DEBUG=0`). Complexité moyenne 17,84 → 15,06.

## Session 2026-11-04 — Docs Updater (alignement code/docs)
- **[2026-11-04 15:28:12] - Audit documentaire et corrections** :
  - Audit statique : 18 fichiers Python, 4 637 lignes de code, complexité moyenne C (17,84) ; hotspots `routes.py:update_settings` (D), `automation.py:poll_aircon_status` (E), `__init__.py:create_app` (F).
  - `docs/README.md` : fallback runtime corrigé (production = alerte + 503, pas de bascule JSON) et section de migration `docs/v2/` obsolète supprimée.
  - `docs/guides/ui-navigation.md` : `POSTGRES_URL`/`SWITCHBOT_STATE_PATH`, clés `mode`/`trigger_mode`, module `quota.py`.
  - `docs/architecture/automation-engine.md` : variables d'environnement réelles, règle de fenêtre traversant minuit (jour précédent).
  - `docs/architecture/quota-management.md` : APIs réelles (`record_call`, `record_from_headers`, `refresh_snapshot`), healthz sans compteurs de quota.
  - `docs/architecture/scheduler.md` : suppression des numéros de lignes fragiles, clés `idle_poll_interval_seconds`/`poll_warmup_minutes`.
  - `docs/ops/*` et `docs/guides/monitoring-dashboard.md` : tests existants, payload `record_state`, profils `winter`/`summer`.
  - `memory-bank/systemPatterns.md` : règle métier du report de fenêtre traversant minuit (`previous_weekday`).

## Session 2026-11-04 — Remédiation Audit Backend V2
- **[2026-11-04 14:13:43] - Correctifs backend + frontend de l'audit `docs/audits/Audit Architectural_et_Technique_SwitchBot_Dashboard_V2.md`** :
  - **P0** : transactions `JsonStore`/`PostgresStore` réentrantes par thread (fin des deadlocks), verrou de ligne garanti par `INSERT ... ON CONFLICT`, cache `CachedStoreWrapper` en `threading.local()`, scheduler protégé dans `finally` + `replace_existing` sans `remove()`.
  - **P1** : validation SSRF de `SwitchBotClient._base_url`, capture quota avant retry 429, logs `[api]` sans headers, Session HTTP thread-local, `_as_int`/`_parse_iso_datetime` sur `/history/api/*`, `compare_digest` UTF-8, fencing des actions manuelles via `apply_state_updates`, migration PostgreSQL sans fuite de pool ni URL complète.
  - **P2** : `Decimal → float` et `COALESCE` dans les agrégats, `get_latest_records` borné par index, flush History hors verrou réseau, mode aircon conservé après scène, historique sur capteur indisponible, `/actions/run_once` borné à un thread.
  - **Failover runtime** : nouveau `ResilientStore` (3 échecs consécutifs, log CRITICAL, bascule JSON hors production, alerte seule en production). `HistoryService` et `/healthz` détectent le backend primaire.
  - **Frontend** : token CSRF limité au same-origin (`loaders.js`), scripts inline re-exécutés uniquement s'ils portent `data-spa-inline` (`spa-router.js` + `index.html`).
  - **Tests** : **285 passent**, 1 skipped. `AUD-TEST-01` corrigé : le test scheduler échouait à cause du clamp métier à 15 s, pas d'APScheduler/Gunicorn.
  - **Docs** : `.env.example` documente `STORE_RUNTIME_FALLBACK` et `STORE_FAILURE_THRESHOLD`.
- **[2026-11-04 14:31:00] - Nettoyage des index exécuté sur Supabase (production)** :
  - Connexion via `POSTGRES_URL` du `.env` (pooler `aws-1-eu-central-1`, PostgreSQL 17.6, db `postgres`). `psql` absent de la machine → exécution via `psycopg` 3.3.2.
  - Avant : `idx_json_store_kind` 16 kB sur `json_store` (2 lignes) ; `idx_state_history_metadata` **122 MB** GIN sur `state_history` (1 566 lignes).
  - `DROP INDEX CONCURRENTLY` sur les deux (autocommit requis). Vérification : les 2 index ont disparu, `state_history` passe de ~122 MB à 984 kB (total index inclus), données intactes (2 et 1 574 lignes).
  - Index utiles conservés : `json_store_pkey`, `idx_json_store_updated_at`, `state_history_pkey`, `idx_state_history_timestamp`, `idx_state_history_aircon_power`. `EXPLAIN ANALYZE` de `get_latest_records` → `Index Scan using idx_state_history_timestamp`, 1,05 ms.
  - Ré-instanciation de `PostgresStore` : les index supprimés ne sont **pas** recréés. `get_latest_records`/`get_aggregates` OK (types `float`).
  - Nouveau runner reproductible : `scripts/drop_redundant_indexes.py` (dry-run par défaut, `--apply` pour exécuter, `--index` pour cibler, lit `.env` ou `POSTGRES_URL`, `CONCURRENTLY` + autocommit).
- **[2026-11-04 14:41:41] - Diagnostic post-déploiement Render : `FLASK_DEBUG=1` actif en production** :
  - Symptômes relevés sur l'URL publique : cookie `session` **sans `Secure`**, aucun en-tête `Strict-Transport-Security`, et log `[store] Runtime filesystem fallback configured …` alors que `STORE_RUNTIME_FALLBACK` n'était pas activé.
  - Cause : `FLASK_DEBUG=1` (hérité du `.env` local) rend `app.debug=True` ; toute la logique `is_production` (cookies Secure, HSTS, garde-fous secret/password, politique de failover) en dépendait.
  - Fix : `_running_under_wsgi_server()` (gunicorn/uwsgi dans `sys.modules`, `RENDER=true`, `SERVER_SOFTWARE`) force `app.debug=False` au démarrage avec un WARNING `[security]`. En local (`flask run`), le debug reste actif.
  - `/healthz` expose désormais `store_fallback_enabled` ; `ResilientStore.fallback_enabled` ajouté.
  - Tests : **291 passent**, 1 skipped (WSGI-01..04 + séparation dev/prod du fallback runtime).
  - **Action ops restante** : retirer `FLASK_DEBUG` du dashboard Render, et vérifier que `STORE_RUNTIME_FALLBACK` n'y est pas activé. Si `FLASK_SECRET_KEY` est faible, le prochain démarrage échouera volontairement (« Security Violation »).
- **[2026-11-04 14:49:41] - CI GitHub Actions : échec `test_build_store_disables_runtime_fallback_in_production`** :
  - Cause : la CI exporte `FLASK_ENV=testing` pour toute la session pytest ; `_build_store` en déduit `is_testing=True`, donc `is_production=False`, donc le fallback JSON est armé. En local la variable est absente, le test passait.
  - Fix : les deux tests de `TestStoreFailoverAndBuild` font désormais `monkeypatch.delenv("FLASK_ENV"/"FLASK_DEBUG")` avant de simuler la production. Commentaire ajouté pour éviter la régression.
  - Validation : suite complète rejouée avec `FLASK_ENV=testing FLASK_DEBUG=0` (conditions CI) → **291 passed, 1 skipped**.
- **[2026-11-04 14:54:32] - Production Render validée après redéploiement** :
  - `Set-Cookie: session=…; Secure; HttpOnly; Path=/; SameSite=Lax` → attribut `Secure` rétabli.
  - `Strict-Transport-Security: max-age=31536000; includeSubDomains` → HSTS actif.
  - `/healthz` → `store_fallback_enabled: false`, `store_degraded: false`, `active_store_backend: postgres`.
  - Logs : plus de `Runtime filesystem fallback configured`, et `LOG_LEVEL` repassé en `info` (volume de logs divisé).
  - Reste un WARNING bénin : `RATELIMIT_STORAGE_URI is set to memory:// in production` — acceptable car `gunicorn.conf.py` force `workers=1` quand le scheduler est actif.

## Session 2026-11-04 — Remédiation Audit Frontend V2
- **[2026-11-04 13:20:00] - Correctif ordre CSS (cartes claires après navigation SPA)** :
  - Cause : `index.html` chargeait `theme.css` **avant** `bootstrap.min.css`. En SPA, cet ordre était conservé ; `.card { background-color: var(--bs-card-bg) }` (Bootstrap, blanc) écrasait `.card { background: var(--sb-glass-bg) }` (theme sombre). Au survol, `.card:hover` reprenait le dessus → fond clair puis sombre.
  - Fix : réordonnancement des preloads d'`index.html` (bootstrap → space-grotesk → theme → index → sticky-*), aligné sur tous les autres templates.
  - `spa-router.js` : `sticky-cards.css` traité comme feuille page-specific (nettoyage en quittant l'accueil).
  - Tests : `TestStylesheetOrder` (vendor avant theme, page CSS après theme) — **228 tests passent**.
- **[2026-11-04 13:00:00] - Correction des constats vérifiés de `docs/audits/Audit_Frontend_SwitchBot_Dashboard_V2.md`** :
  - **AUD-02** : helper `_utc_iso_z()` dans `utils.py` ; suppression des 6 concaténations `.isoformat() + "Z"` (healthz + mocks history).
  - **AUD-03** : garde `response.redirected → /login` + `401` dans `spa-router.js`, resynchronisation du token CSRF, redirection `401` dans `history.js`.
  - **AUD-05** : helper `_record_history_snapshot()` appelé aussi hors fenêtre et automation désactivée (fin des trous de graphiques).
  - **AUD-06** : `/history/api/*` renvoie 200 + payload vide `degraded: true` au lieu de 503.
  - **AUD-08** : transitions composite-only, shimmer en `translateX`, suppression des couches GPU permanentes, `:focus-visible` contrastés, chevrons CSS sans texte.
  - **AUD-09** : CSP `script-src` à nonce par requête (plus de `unsafe-inline`), rétention `HISTORY_RETENTION_HOURS` (défaut 24h) + docs alignées.
  - **Non retenus (constats infirmés)** : AUD-01 (`static/vendor` présent et versionné), AUD-04 (alias de tokens déjà dans `theme.css`), AUD-07 partiel (`history.css` et `theme.css` gèrent déjà `prefers-reduced-motion`), destruction Chart.js déjà en place.
  - Validation navigateur : SPA aller/retour OK, aucune violation CSP, redirection de session expirée OK.
  - Tests : **226 passent**, 1 skipped.

## Session 2026-11-04 — Nettoyage Configurations IDE & Push GitHub
- **[2026-11-04 12:05:00] - Nettoyage configs legacy & migration vers .agents/** :
  - Suppression des dossiers et fichiers de configuration obsolètes (`.cline/`, `.clinerules/`, `.windsurf/`, `.codex/rules/development.rules`, `.zencoder/`, `repomix.config.json`).
  - Validation des frontmatters dans `.agents/skills/`.
  - Exécution complète des tests : 207 passants, 1 ignoré.
  - Configuration du helper Git via `gh auth setup-git` (HTTPS) et bascule du remote origin.
  - Commit et push réussis sur `origin/main` (`f16e776`).

## Session 2026-07-16 — Remédiation Audit Frontend/Backend
### Derniers changements accomplis

**Phase 1 (Frontend Resilience & Initialization) — TERMINÉE**
- **F-01** : Fix récursion infinie dans `history.js` avec Chart.js.
- **F-02** : Handling des erreurs via overlay UI.
- **B-01** : Correction `PostgresStoreError` pour fallback `JsonStore`.
- **B-02** : CSP stricte et token CSRF injecté via `spa-router.js`.
- **B-08/B-09** : Validation des types booléens et bornes API.
- **S-04** : Nettoyage `history_service.py` sur 24h et flush `atexit`.

**Phase 2 (Core Backend Logic & Consistency) — TERMINÉE**
- **B-05/B-06** : `threading.local()` pour token lock ; wrappage `off_repeat` dans `state_store.transaction()`.
- **B-07/B-11** : Fallback manuel sur `setAll` et allowlist `/debug/state`.
- **B-10** : `force=True` bypass de cache sur `get_devices()`.
- **D-01** : Opération DDL sécurisée via `information_schema`.

**Phase 3 (DevOps & Pipeline Validation) — TERMINÉE**
- **S-05/O-01** : `redis` et `beautifulsoup4` séparés de `requirements.txt` en `requirements-dev.txt`.
- **O-03** : Config `gunicorn.conf.py` optimisée (`worker_class = gthread`, 4 threads, timeout 30s).

### État de la base de tests
- **207 tests passent**, aucun rouge.

## Objectifs actuels
- **Terminé.** Toutes les phases de remédiation prévues dans `implementation_plan.md` ont été complétées avec succès.

## Note configuration Render
- `PROXY_FIX_FOR=1` : **à configurer** dans l'interface Render (Render met un proxy devant l'app).
- `RATELIMIT_STORAGE_URI` : **non nécessaire** — Gunicorn est forcé à 1 seul worker quand le scheduler APScheduler est actif (voir `gunicorn.conf.py`), donc le stockage mémoire par défaut suffit.

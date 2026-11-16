---
trigger: model_decision
description: Skills integration system based on model decision patterns
globs: 
---

# Skills Integration System

Ce système route automatiquement les requêtes vers les compétences spécialisées de `.agents/skills/`.

## 1. Matrice de Détection des Skills

| Skill | Déclencheurs / Contexte | Fichier & Action Requise |
| :--- | :--- | :--- |
| **shrimp-task-manager** | `tâche`, `task`, `backlog`, `planification`, `roadmap` | `.agents/skills/shrimp-task-manager/SKILL.md` : `plan_task`, `split_tasks`, `verify_task` |
| **sequentialthinking-logic** | `réflexion`, `think`, `logique`, `architecture`, `analyser` | `.agents/skills/sequentialthinking-logic/SKILL.md` : `sequentialthinking_tools` |
| **fast-filesystem-ops** | `gros fichier`, `massive file`, `chirurgical`, `edit block` | `.agents/skills/fast-filesystem-ops/SKILL.md` : `edit_file`, recherche globale |
| **json-query-expert** | `json`, `path`, `structure`, `inspect`, `valeur`, `clé` | `.agents/skills/json-query-expert/SKILL.md` : `json_query_query_json` (pattern sniper) |
| **debugging-strategies** | `bug`, `crash`, `erreur`, `error`, `performance`, `lent`, `debug` | `.agents/skills/debugging-strategies/SKILL.md` : Reproduce → Gather → Hypothesize → Test |
| **add-feature** | `feature`, `add`, `implement`, `create`, `nouvelle fonctionnalité` | `.agents/skills/add-feature/SKILL.md` : Workflow complet Backend + Frontend |
| **performance-audit-runbook** | `performance`, `optimization`, `profiling`, `bottleneck`, `lenteur` | `.agents/skills/performance-audit-runbook/SKILL.md` : Core Web Vitals, critical CSS, LCP |
| **automation-diagnostics** | `automation`, `scheduler`, `fenêtres`, `hysteresis`, `cooldown`, `tick` | `.agents/skills/automation-diagnostics/SKILL.md` : Fenêtres horaires, hystérésis, logs `[automation]` |
| **switchbot-api-dev** | `api`, `switchbot api`, `HMAC`, `quota`, `rate limiting`, `endpoint` | `.agents/skills/switchbot-api-dev/SKILL.md` : v1.1, signature HMAC, gestion 429 |
| **postgres-store-maintenance** | `postgres`, `database`, `migration`, `store`, `schema`, `pool` | `.agents/skills/postgres-store-maintenance/SKILL.md` : Pool psycopg, failover JsonStore |
| **history-dashboard-updater** | `history`, `chart`, `dashboard`, `graph`, `Chart.js`, `LTTB` | `.agents/skills/history-dashboard-updater/SKILL.md` : Service History, décimation LTTB |
| **quota-alerting** | `quota`, `tracking`, `alerting`, `bandeau`, `API limit` | `.agents/skills/quota-alerting/SKILL.md` : ApiQuotaTracker, bandeau UI, tests BS4 |
| **loader-patterns** | `loader`, `data-loader`, `overlay`, `aria`, `UX`, `spinner` | `.agents/skills/loader-patterns/SKILL.md` : `data-loader`, `loaders.js`, failsafe 15s |
| **aircon-cascade** | `cascade`, `scene`, `aircon`, `trigger`, `setAll`, `turnOff` | `.agents/skills/aircon-cascade/SKILL.md` : Scènes → Commandes directes, idempotence OFF |
| **scheduler-ops** | `scheduler`, `start`, `stop`, `reschedule`, `healthcheck`, `APScheduler` | `.agents/skills/scheduler-ops/SKILL.md` : APScheduler, polling adaptatif, reschedule |
| **documentation** | `documentation`, `docs`, `README`, `guide`, `markdown`, `writing` | `.agents/skills/documentation/SKILL.md` : TL;DR, ❌/✅, Golden Rule |
| **render-service-manager** | `render`, `deploy`, `cron`, `web service`, `static site` | `.agents/skills/render-service-manager/SKILL.md` : Déploiement Render, cron jobs, secrets |
| **postgres-ops-manager** | `postgres ops`, `analyze health`, `indexes`, `sql queries` | `.agents/skills/postgres-ops-manager/SKILL.md` : Santé BD, optimisation index/requêtes |
| **render-postgres-integration** | `render postgres`, `migration environment`, `backup coordination` | `.agents/skills/render-postgres-integration/SKILL.md` : Orchestration cross-environnements |

## 2. Protocole de Chargement
1. **Détection** : Identifier les mots-clés ou l'intention dominante dans la requête.
2. **Chargement Sélectif** : Charger le skill via `fast_read_file(path="/home/kidpixel/SwitchBot/.agents/skills/<skill>/SKILL.md")`.
3. **Application** : Appliquer strictement la méthodologie prescrite par le skill.
4. **Priorité** : Skills locaux (`.agents/skills/`) > Skills globaux Antigravity.

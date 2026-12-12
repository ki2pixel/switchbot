# Déploiement SwitchBot Dashboard v2

**TL;DR** : Build Docker sur GitHub Actions → push GHCR → webhook Render → déploiement automatique avec monitoring santé intégré.

## Pourquoi ce déploiement ?

Vous avez un dashboard qui doit tourner 24/7 sans intervention manuelle. Chaque push sur main doit déclencher un déploiement immédiat, et vous voulez surveiller la santé de l'application sans vous connecter à Render.

Le problème classique ? Les déploiements manuels oublient des variables d'environnement. Le réseau ou l'API échoue en silence. Le quota API s'épuise sans alerte. Vous perdez des heures à diagnostiquer pourquoi l'automatisation ne fonctionne plus.

## L'architecture : Docker + GHCR + Render

La solution repose sur trois piliers :

1. **Dockerfile** : Image Python 3.11-slim avec Gunicorn, worker unique obligatoire pour éviter les ticks APScheduler dupliqués
2. **GitHub Actions** : Build + push sur GHCR, puis webhook Render avec fallback API
3. **Render** : Service Web avec liveness `/healthz` et readiness `/readyz`, logs structurés et variables d'environnement sécurisées

Le flux est simple : push → build → deploy → monitor. Aucune intervention manuelle après la configuration initiale.

## Le code et la configuration

### Dockerfile à la racine

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
RUN adduser --disabled-password --gecos '' appuser
USER appuser

EXPOSE 8000

CMD ["gunicorn", "switchbot_dashboard:create_app()", \
     "--bind", "0.0.0.0:${PORT:-8000}", \
     "--workers", "1", \
     "--threads", "4", \
     "--timeout", "120", \
     "--log-level", "${LOG_LEVEL:-info}", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]
```

**Variables critiques** :
- `PORT` : Render fournit automatiquement la valeur
- `WEB_CONCURRENCY=1` : Obligatoire, toute autre valeur est ignorée
- `LOG_LEVEL` : `warning` en production, `debug` temporairement pour diagnostics

### Workflow GitHub Actions

```yaml
name: Build and Deploy

on:
  push:
    branches: [main]
  workflow_dispatch:

jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      
      - name: Set up Docker Buildx
        uses: docker/setup-buildx-action@v3
        
      - name: Login to GHCR
        uses: docker/login-action@v3
        with:
          registry: ghcr.io
          username: ${{ github.actor }}
          password: ${{ secrets.GITHUB_TOKEN }}
          
      - name: Build and push
        uses: docker/build-push-action@v5
        with:
          push: true
          tags: |
            ghcr.io/ki2pixel/switchbot:latest
            ghcr.io/ki2pixel/switchbot:${{ github.sha }}
            
      - name: Trigger Render
        run: |
          curl -X POST ${{ secrets.RENDER_DEPLOY_WEBHOOK_URL }} \
            -H "Content-Type: application/json" \
            -d '{"sha":"${{ github.sha }}","image":"ghcr.io/ki2pixel/switchbot:${{ github.sha }}"}' || \
          curl -X POST https://api.render.com/v1/services/${{ secrets.RENDER_SERVICE_ID }}/deploys \
            -H "Authorization: Bearer ${{ secrets.RENDER_API_KEY }}" \
            -H "Content-Type: application/json" \
            -d '{"imageUrl":"ghcr.io/ki2pixel/switchbot:${{ github.sha }}"}'
```

**Secrets GitHub requis** :
- `RENDER_DEPLOY_WEBHOOK_URL` : URL webhook Render (obligatoire)
- `RENDER_API_KEY` : Clé API pour fallback
- `RENDER_SERVICE_ID` : ID du service Render

### Configuration Render

L'application prend en charge deux topologies de déploiement en production :

#### Option A : Le Monolithe Compact (Idéal pour Render Free Tier)
Un unique service Web Gunicorn fait tout (sert l'IHM et exécute les ticks du planificateur).
* **Variables d'environnement** :
  ```bash
  SCHEDULER_ENABLED=true
  WEB_CONCURRENCY=1          # Obligatoire pour éviter les ticks dupliqués
  LOG_LEVEL=warning
  FLASK_DEBUG=0              # Jamais 1 : le debug désactive cookies Secure/HSTS
  STORE_RUNTIME_FALLBACK=false  # Production : alerte seule, pas de JSON éphémère
  ```
* **Commande de démarrage Render** (Service Web) :
  ```bash
  gunicorn 'switchbot_dashboard:create_app()' --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 120
  ```

#### Option B : Le Découplage Web & Worker (Recommandé pour la Scalabilité Enterprise)
Nous séparons la réception du trafic HTTP de l'exécution du planificateur à l'aide de deux services Render distincts :
1. **Service Web** (Génère autant d'instances ou workers que souhaité pour absorber la charge) :
   * **Variables d'environnement** :
     ```bash
     SCHEDULER_ENABLED=false
     WEB_CONCURRENCY=4       # Configurez librement selon vos besoins
     LOG_LEVEL=warning
     FLASK_DEBUG=0
     STORE_RUNTIME_FALLBACK=false
     ```
   * **Commande de démarrage** (Service Web) :
     ```bash
     gunicorn 'switchbot_dashboard:create_app()' --bind 0.0.0.0:${PORT} --workers 4 --threads 4 --timeout 120
     ```
2. **Service Background Worker** (Singleton unique pour exécuter l'automatisation de manière isolée) :
   * **Type de service Render** : *Background Worker*
   * **Variables d'environnement** :
     ```bash
     SCHEDULER_ENABLED=true
     LOG_LEVEL=info
     ```
   * **Commande de démarrage** (Background Worker) :
     ```bash
     python run_worker.py
     ```
   * **Mise à l'échelle** : Toujours laisser à **1 instance** (Singleton).

> **Sécurité** : dans les deux topologies, `FLASK_DEBUG` doit être absent ou `0`. Depuis la remédiation V2, `create_app()` force `app.debug=False` dès qu'un serveur WSGI est détecté (Gunicorn, `RENDER=true`, `SERVER_SOFTWARE`), mais un `FLASK_DEBUG=1` résiduel fausse les garde-fous de production avant ce point. Vérifiez aussi que `STORE_RUNTIME_FALLBACK` reste `false` en production.


## Monitoring santé intégré

### Endpoints `/healthz` et `/readyz`

L'application expose deux endpoints distincts :

- `GET /healthz` : **liveness** statique, sans PostgreSQL, sans store, sans scheduler. Réponse `200 {"status":"ok"}` avec `Cache-Control: no-store`. C'est l'endpoint à utiliser pour Render et UptimeRobot.
- `GET /readyz` : **readiness** profonde. Vérifie PostgreSQL, les stores et le scheduler ; retourne `503` si une dépendance critique est indisponible. La réponse publique est minimale ; le payload détaillé exige une session authentifiée ou `Authorization: Bearer $STATE_DEBUG_TOKEN`.

```bash
curl https://votre-app.onrender.com/healthz
curl https://votre-app.onrender.com/readyz
```

**Réponse `/healthz`** :
```json
{"status": "ok", "timestamp_utc": "2026-11-04T14:30:05+00:00"}
```

**Réponse publique `/readyz`** (monitoring) :
```json
{"status": "ok", "timestamp_utc": "2026-11-04T14:30:05+00:00"}
```

**Réponse détaillée `/readyz`** (session authentifiée ou Bearer token) :
```json
{
  "status": "ok",
  "scheduler_enabled": true,
  "scheduler_running": true,
  "automation_enabled": true,
  "last_tick": "2026-11-04T14:30:00Z",
  "last_scheduler_tick": "2026-11-04T14:30:00Z",
  "average_tick_duration_seconds": 0.0231,
  "postgres_configured": true,
  "postgres_connected": true,
  "settings_store_backend": "postgres",
  "state_store_backend": "postgres",
  "active_store_backend": "postgres",
  "settings_store_degraded": false,
  "state_store_degraded": false,
  "store_degraded": false,
  "settings_store_fallback_enabled": false,
  "state_store_fallback_enabled": false,
  "store_fallback_enabled": false,
  "timestamp_utc": "2026-11-04T14:30:05+00:00"
}
```

**Alertes recommandées** (sur `/readyz`) :
- `status != "ok"` → Critique
- `scheduler_enabled == true` et `scheduler_running == false` → Critique
- `last_tick` > 10 minutes → Critique
- `postgres_configured == true` et `postgres_connected == false` → Critique
- `store_degraded == true` → Critique (fallback actif sur au moins un store)
- `store_fallback_enabled == true` en production → À vérifier (fallback configuré, pas forcément actif)
- `active_store_backend == "mixed"` → À vérifier (settings et state sur des backends différents)

**Configuration Render** : renseigner `Settings → Health Check Path` avec `/healthz`. Le service `switchbot:latest` avait `healthCheckPath: ""` au 11 décembre 2026 ; la valeur est `/healthz` depuis le 12 décembre 2026. Render envoie alors un `GET /healthz` toutes les ~5 s.

**Configuration UptimeRobot** : utiliser un monitor **Keyword GET** sur `/healthz` (mot-clé `"status": "ok"`), pas un HTTP(s) HEAD. Sur Render Free, les HEAD ne maintiennent pas le service éveillé de façon fiable. Ajouter un **second monitor Keyword GET** sur `/readyz` (même mot-clé) : `/healthz` ne couvre que la liveness, `/readyz` alerte sur PostgreSQL, les stores et le scheduler. Voir le runbook [`ops/render-hibernation-runbook.md`](../ops/render-hibernation-runbook.md).

### Logs structurés

Les logs utilisent des préfixes pour faciliter le diagnostic :

```bash
[automation] Automation tick started | trigger=scheduler, interval=60s
[health] Health check completed | status=ok, scheduler_running=true
[store] PostgreSQL connection established | pool_size=5
```

**Commandes de diagnostic Render** :
```bash
# Rechercher les fallbacks
grep "fallback" logs

# Surveiller les erreurs
grep -i "error\|failed" logs
```

## Tableau Comparatif des Approches de Déploiement

| Approche | Complexité | Coût | Résilience | Cas d'usage idéal |
|----------|------------|------|------------|-------------------|
| **Render + GHCR** | Moyenne | Payant (~$7/mois) | Élevée (auto-restart) | Production, petit projet |
| **Docker local** | Faible | Gratuit | Moyenne (manuel) | Développement, testing |
| **VPS dédié** | Élevée | Payant (~$5/mois) | Élevée (contrôle total) | Gros projet, custom |

## Pièges courants et solutions

### ❌ Le piège du worker multiple

Avec `WEB_CONCURRENCY > 1`, APScheduler lance plusieurs ticks simultanés :

```bash
# Configuration incorrecte
WEB_CONCURRENCY=4  # 4 workers = 4 ticks dupliqués
```

**Logs observés** :
```
[automation] Multiple scheduler instances detected | workers=4
[automation] Duplicate tick prevention activated
```

### ✅ La solution worker unique

```bash
# Configuration correcte
WEB_CONCURRENCY=1  # Un seul worker, 4 threads pour les requêtes
```

**Résultat** : Un tick par minute, état cohérent, quota prévisible.



### ❌ Le piège Redis legacy

Configuration Redis obsolète depuis janvier 2026 :

```bash
# Ne plus utiliser
STORE_BACKEND=redis
REDIS_URL_PRIMARY=rediss://...
```

**Logs observés** :
```
[store] Redis backend is deprecated. Consider migrating to PostgreSQL. Using filesystem fallback for state store.
```

### ✅ La solution PostgreSQL moderne

```bash
# Configuration recommandée
STORE_BACKEND=postgres
POSTGRES_URL=postgresql://user:pass@host/db?sslmode=require
```

**Résultat** : Persistance fiable, migrations gérées, monitoring intégré.

## Processus de déploiement complet

1. **Configuration initiale** (une seule fois) :
   - Créer service Render avec image GHCR
   - Configurer secrets GitHub et variables Render
   - Tester endpoint `/healthz`

2. **Déploiement automatique** (chaque push) :
   ```bash
   git add .
   git commit -m "feat: nouvelle fonctionnalité"
   git push origin main
   ```

3. **Vérification post-déploiement** :
   ```bash
   # Santé de l'application
   curl https://votre-app.onrender.com/healthz
   
   # Logs de déploiement
   # Dashboard Render > Logs
   ```

## Tests et validation

### Local avec Docker

```bash
# Build local
docker build -t switchbot:local .

# Test avec variables
docker run -it --rm -p 8000:8000 \
  -e SWITCHBOT_TOKEN=test \
  -e SWITCHBOT_SECRET=test \
  -e STORE_BACKEND=filesystem \
  switchbot:local

# Vérifier santé
curl http://localhost:8000/healthz
```

### GitHub Actions

```bash
# Lancer manuellement
# GitHub > Actions > Build and Deploy > Run workflow

# Vérifier image GHCR
# https://github.com/ki2pixel/switchbot/pkgs/container/switchbot
```

### Render

```bash
# Tests post-déploiement
curl -s https://votre-app.onrender.com/healthz | jq '.status'


```

## La Règle d'Or : Un Worker, Une Source de Vérité

**Worker unique** : `WEB_CONCURRENCY=1` évite les ticks dupliqués et garantit l'état cohérent. Cette règle résume tous les trade-offs du tableau ci-dessus - la simplicité prime sur la complexité pour la fiabilité en production.

**Source de vérité** : PostgreSQL avec migrations gérées, fallback JsonStore en secours.

**Monitoring proactif** : `/healthz` avant que les utilisateurs ne remarquent le problème.

---

*Ce guide complète `quickstart.md` (installation locale) et s'intègre aux standards de `.agents/rules/codingstandards.md`.*

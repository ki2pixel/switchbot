# Runbook — Incident Render Free `hibernate-wake-error`

**TL;DR** : un `503` avec `X-Render-Routing: hibernate-wake-error` vient de l’edge Render, pas de Flask. Le service free a été hiberné et les `HEAD` UptimeRobot n’ont pas suffi à le réveiller. Un `GET` navigateur réveille l’instance ; le correctif durable est le passage en Starter, ou un monitor **Keyword GET** si le free est conservé.

---

## 1. Signatures à connaître

| En-têtes observés | Interprétation | Confiance |
|---|---|---|
| `X-Render-Routing: hibernate-wake-error` ou `dynamic-hibernate-error-503`, sans `X-Render-Origin-Server: gunicorn`, sans `Content-Type: application/json` | Requête arrêtée par l’hibernation Render, avant l’application | Haute |
| `X-Render-Routing: hibernate-pending-wake` | Réveil en cours ; normal si < 2 min | Moyenne |
| `X-Render-Origin-Server: gunicorn` + `Content-Type: application/json` | `503` applicatif (`/readyz`, store, scheduler) | Haute |
| `X-Render-Routing: suspend-by-user` | Suspension du service/workspace (billing, quota) | Haute |
| `502`/`503` + `SIGTERM`, `Worker exiting`, OOM, boot loop | Crash ou ressources | Haute |

**Règle** : un `503` edge Render n’est pas une erreur Flask. Ne pas chercher un bug applicatif sans `X-Render-Origin-Server: gunicorn` et sans log applicatif.

---

## 2. Incident de référence — 11 décembre 2026

| Heure UTC | Événement |
|---|---|
| 15:21:30 | Dernier `HEAD /healthz` UptimeRobot 200 avant l’arrêt |
| 15:24:12 | `SIGTERM` Render, `Worker exiting`, `Shutting down: Master` |
| 15:26:34 → 15:27:19 | UptimeRobot détecte `503` depuis Ashburn, Ohio, Dallas, N. Virginia |
| 15:27:19 | Début d’incident UptimeRobot |
| 15:27–15:57 | `HEAD /healthz` toutes les 5 min → `503 hibernate-wake-error` ; aucun log applicatif |
| 15:56:54 | Nouvelle instance Render (`createdAt`) |
| 15:57:10 | Boot applicatif |
| 15:57:13 | Premières requêtes Firefox |
| 15:57:47 | Incident résolu |
| 15:57:48 | Premier `HEAD /healthz` UptimeRobot 200 |

**Preuves** :
- `X-Render-Routing: hibernate-wake-error`
- `Rndr-Id: 5cc6668a-2bb0-4071`
- `Cf-Ray: a6858343cc351585-IAD`
- Aucun `X-Render-Origin-Server`, aucun `Content-Type: application/json`
- Aucun deploy Render le 11 déc. (dernier deploy : 16 nov. 2026)
- `suspended: not_suspended`, `suspenders: []`, quota 256,28 h / 750 h

**Enseignement clé** : le dernier `HEAD` avant l’arrêt date de 15:21:30, soit 2 min 42 s avant le `SIGTERM`. Les `HEAD` ne maintiennent donc pas le service éveillé. Le timer d’inactivité de 15 min a été réarmé par un dernier trafic non-HEAD, ou Render a hiberné pour une autre raison ; dans tous les cas, le monitor HEAD n’a pas protégé le service.

---

## 3. Réaction immédiate

1. **Capturer les en-têtes** avant de réveiller le service :

   ```bash
   curl -sS -I https://switchbot-latest.onrender.com/healthz
   ```

   Conserver `X-Render-Routing`, `Rndr-Id`, `Cf-Ray`, `Date`, `Retry-After`.

2. **Réveiller avec un GET navigateur** :

   ```bash
   curl -sS -D - -o /dev/null \
     https://switchbot-latest.onrender.com/healthz
   ```

   Un GET est plus fiable qu’un HEAD pour déclencher le réveil. Ouvrir aussi l’URL dans un navigateur si possible.

3. **Vérifier Render** :
   - Events : deploy, suspend, crash, restart.
   - Instance courante : `createdAt`, `status`, `ready`.
   - `suspended`, `suspenders`, `serviceDetails.plan`, `healthCheckPath`.
   - Dernier deploy : aucun deploy le jour de l’incident ?

4. **Vérifier status.render.com** : un incident public peut expliquer un 503, mais pas un incident isolé sans status page.

5. **Vérifier les logs applicatifs** : absence de requête = requête arrêtée avant Gunicorn. Un `SIGTERM` isolé suivi d’un long silence = spin-down/hibernation, pas un crash.

6. **Escalader à Render** si `hibernate-wake-error` revient : fournir le service ID, `Rndr-Id`, `Cf-Ray`, la fenêtre UTC et les events. Le free n’est pas supporté pour la production.

---

## 4. Correctifs

### Option recommandée — Render Starter

Passer le service en **Starter** (~7 $/mois) supprime l’hibernation. C’est la seule solution garantie. Aucun changement de code.

### Option free — monitor Keyword GET

1. UptimeRobot → Edit monitor → **Monitor Type: Keyword**.
2. URL : `https://switchbot-latest.onrender.com/healthz`.
3. Keyword : `"status": "ok"`.
4. Intervalle : 5 min.
5. Vérifier dans les logs Render que le check est bien un `GET /healthz`, pas un `HEAD`.

**Limites** : un service maintenu éveillé 24/7 consomme ~744 h en décembre, quota 750 h. Un seul service free tient avec ~6 h de marge ; plusieurs services free peuvent suspendre tout le workspace.

### Santé applicative

- `GET /healthz` : liveness statique, sans PostgreSQL/scheduler, `Cache-Control: no-store`.
- `GET /readyz` : readiness profonde (PostgreSQL, stores, scheduler), `503` si une dépendance critique est indisponible.
- Configurer le `healthCheckPath` Render sur `/healthz` (fait le 12 décembre 2026). Render envoie alors un `GET /healthz` toutes les ~5 s ; ces requêtes sont visibles dans les logs avec l’UA `Render/1.0`.
- Ajouter un **second monitor UptimeRobot Keyword GET** sur `/readyz` (mot-clé `"status": "ok"`, intervalle 5 min). Le monitor `/healthz` ne couvre que la liveness : sans ce second monitor, une panne PostgreSQL, store ou scheduler ne déclenche aucune alerte. La réponse publique de `/readyz` reste minimale ; le détail exige une session authentifiée ou un Bearer token.
- Ajouter éventuellement un monitor de contrôle sur `/login` ou une page réelle.

**Quota Render Free** : le health check Render toutes les ~5 s et le monitor UptimeRobot toutes les 5 min maintiennent l’instance éveillée en continu, soit ~744 h en décembre pour un quota de 750 h. La marge est d’environ 6 h : un seul service free, et chaque deploy ajoute quelques minutes de chevauchement. Surveiller Billing ; si la marge devient insuffisante, passer en Starter.

---

## 5. Vérification post-correctif

- [ ] `GET /healthz` → 200, `{"status":"ok"}`, `Cache-Control: no-store`, `X-Render-Origin-Server: gunicorn`.
- [ ] `GET /readyz` → 200 avec le payload public minimal ; payload détaillé avec session authentifiée ou Bearer token.
- [ ] UptimeRobot → prochain check en **GET** `/healthz`, statut 200.
- [ ] UptimeRobot → second monitor **GET** `/readyz`, statut 200.
- [ ] Attendre > 15 min sans intervention : aucune nouvelle instance, aucun `SIGTERM`, aucun 503. Vérifier les GET UptimeRobot dans les logs Render.
- [ ] Render Events : aucun deploy/suspend/crash inattendu.
- [ ] Billing : consommation des 750 h surveillée si free.
- [ ] Logs : aucun `WORKER TIMEOUT`, `SIGTERM` ou OOM.

---

## 6. Règle d’Or

Un `503` avec `X-Render-Routing: hibernate-wake-error` est un problème d’infrastructure Render, pas un bug Flask. Le HEAD UptimeRobot est un détecteur, pas un keepalive fiable. Pour une disponibilité garantie, passer en paid ; pour le free, utiliser un Keyword GET et accepter la limite des 750 h.

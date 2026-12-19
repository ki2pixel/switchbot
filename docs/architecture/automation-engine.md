# Moteur d'Automatisation SwitchBot

**TL;DR**: Le moteur d'automatisation pilote la climatisation via des commandes directes SwitchBot (`setAll` / `turnOff`) avec idempotence, répétitions paramétrables (`off_repeat`, y compris en mode ventilation via `force=True`) et fenêtres horaires timezone-aware.

## Le Problème : Pourquoi cette Architecture ?

Vous construisez un système de contrôle climatique intelligent. Vous voulez que votre climatisation s'adapte automatiquement à la température, mais vous découvrez rapidement plusieurs problèmes :

1. **L'API SwitchBot native est instable** - Les commandes directes échouent aléatoirement
2. **Le quota API est limité** - Chaque appel consomme vos précieuses requêtes
3. **Les actions OFF répétées** - Votre système envoie des dizaines de commandes OFF identiques
4. **La gestion des fuseaux horaires** - Vos fenêtres horaires ne fonctionnent pas correctement lors des changements d'heure

Ces problèmes vous font perdre le contrôle de votre système et génèrent des requêtes API inutiles.

## La Solution : Commandes Directes avec Idempotence

### Exécution Directe `setAll` / `turnOff`

Le moteur envoie directement les commandes IR SwitchBot vers `aircon_device_id` (les scènes de climatisation configurables ont été retirées au profit de `setAll`, plus fiable) :

```python
# switchbot_dashboard/automation.py
# Dans _handle_winter_mode / _handle_summer_mode :
self._send_aircon_setall(
    aircon_id,
    temperature=target_temp,
    mode=ac_mode,
    fan_speed=fan_speed,
    power_state="on",
    trigger=trigger,
    reason="automation_winter_on",
)

# Dans _perform_off_action :
return self._send_aircon_off(
    aircon_device_id,
    trigger=trigger,
    reason=state_reason,
    force=force_direct,
)
```

Cette approche résout plusieurs problèmes :
- **Fiabilité** : Un seul chemin d'exécution déterministe (`setAll` pour ON/ventilation, `turnOff` pour OFF), sans dépendance aux scènes cloud.
- **Économie de quota** : Les gardes d'idempotence (`assumed_aircon_power`, `assumed_aircon_mode`, `assumed_aircon_parameter`) évitent les appels superflus.
- **Répétitions garanties** : Le paramètre `force=True` sur `_send_aircon_setall` et `_send_aircon_off` contourne l'idempotence lors des répétitions `off_repeat` (y compris en mode ventilation).

### Idempotence des Actions OFF

Pour éviter les déclenchements excessifs, le système combine deux gardes : état supposé et file d'attente.

```python
# switchbot_dashboard/automation.py
state = self._state_store.read()
if state.get("assumed_aircon_power") == "off":
    self._debug("Skipping winter_off: already assumed off", trigger=trigger)
    outcome = "already_off"
elif self._has_pending_off_repeat():
    self._debug("Skipping winter_off: off repeat already pending", trigger=trigger)
    outcome = "off_repeat_pending"
else:
    turned_off = self._perform_off_action(...)
    if turned_off:
        self._schedule_off_repeat_task(now, state_reason="automation_winter_off")
```

Le cycle de vie garantit qu'une seule commande OFF est envoyée par cycle :
1. **Premier OFF** → `assumed_aircon_power = "off"` + file d'attente créée
2. **Température stable** → `assumed_aircon_power == "off"` bloque les nouveaux déclenchements
3. **File active** → `_has_pending_off_repeat()` bloque les déclenchements concurrents
4. **Action ON** → `_clear_off_repeat_task()` + `assumed_aircon_power = "on"`
5. **Redémarrage** → État réinitialisé, file vide

## L'Implémentation : Configuration et Code

### Variables d'Environnement Essentielles

```bash
# .env
SCHEDULER_ENABLED=true
SWITCHBOT_POLL_INTERVAL_SECONDS=120
```

Le fuseau horaire n'est pas lu depuis `.env` : il vit dans `settings.json` sous `timezone` (défaut `Europe/Paris`).

### Configuration JSON Complète

```json
{
  "aircon_device_id": "02-202008110034-13",
  "off_repeat_count": 3,
  "off_repeat_interval_seconds": 10,
  "turn_off_outside_windows": true,
  "timezone": "Europe/Paris"
}
```

### Répétitions OFF Paramétrables

Pour garantir l'arrêt effectif, le système planifie des commandes OFF répétées avec file d'attente persistante :

```python
# switchbot_dashboard/automation.py
def _schedule_off_repeat_task(self, now: dt.datetime, *, state_reason: str) -> None:
    """Planifie des commandes OFF répétées avec intervalle configurable."""
    settings = self._settings_store.read()
    repeat_count = int(settings.get("off_repeat_count", 1) or 1)
    if repeat_count <= 1:
        self._clear_off_repeat_task()
        return

    interval_seconds = int(settings.get("off_repeat_interval_seconds", 10) or 10)
    if interval_seconds < 1:
        interval_seconds = 1

    remaining = repeat_count - 1
    next_run_at = (_ensure_utc(now) + dt.timedelta(seconds=interval_seconds)).isoformat()

    state = self._state_store.read()
    state["pending_off_repeat"] = {
        "remaining": remaining,
        "interval_seconds": interval_seconds,
        "next_run_at": next_run_at,
        "state_reason": state_reason,
    }
    self._state_store.write(state)
```

L'état de la file d'attente est persisté via `state_store` :

```json
{
  "pending_off_repeat": {
    "remaining": 2,
    "interval_seconds": 10,
    "next_run_at": "2026-01-26T14:30:10Z",
    "state_reason": "automation_winter_off"
  }
}
```

### Boucle OFF Repeat

Chaque tick d'automatisation commence par drainer la file d'attente des répétitions OFF :

```python
# switchbot_dashboard/automation.py
def _process_off_repeat_task(self, now: dt.datetime, *, trigger: str, aircon_device_id: str) -> None:
    """Exécute les répétitions OFF planifiées si l'heure est venue."""
    state = self._state_store.read()
    task = state.get("pending_off_repeat")
    if not isinstance(task, dict):
        return

    remaining = int(task.get("remaining", 0) or 0)
    if remaining <= 0:
        self._clear_off_repeat_task()
        return

    next_run_raw = task.get("next_run_at")
    try:
        next_run_at = dt.datetime.fromisoformat(next_run_raw.replace("Z", "+00:00"))
    except ValueError:
        self._clear_off_repeat_task()
        return

    now_utc = _ensure_utc(now)
    if now_utc < _ensure_utc(next_run_at):
        return  # Pas encore l'heure

    # Exécution de l'action OFF
    success = self._perform_off_action(
        trigger=trigger,
        aircon_device_id=aircon_device_id,
        state_reason=task.get("state_reason", "automation_off_repeat"),
        force_direct=True,
    )

    if not success:
        self._clear_off_repeat_task()
        return

    # Reschedule du prochain OFF si remaining > 0
    remaining -= 1
    if remaining <= 0:
        self._clear_off_repeat_task()
        return

    next_run_at = (now_utc + dt.timedelta(seconds=interval_seconds)).isoformat()
    # Mise à jour de la file...
```

### Gestion Timezone-Aware des Fenêtres

Le système gère correctement les fuseaux horaires et les traversées de minuit :

```python
# switchbot_dashboard/automation.py
def _is_time_in_window(window: dict[str, Any], now: dt.datetime) -> bool:
    """Évalue une fenêtre horaire dans le fuseau configuré."""
    days = window.get("days")
    if not isinstance(days, list):
        return False

    start_raw = window.get("start")
    end_raw = window.get("end")
    if not isinstance(start_raw, str) or not isinstance(end_raw, str):
        return False

    try:
        start = _parse_hhmm(start_raw)
        end = _parse_hhmm(end_raw)
    except ValueError:
        return False

    now_time = now.time().replace(tzinfo=None)

    if start <= end:
        return now.weekday() in days and start <= now_time <= end

    # Fenêtre qui traverse minuit : le jour de début porte la règle.
    if now.weekday() in days and now_time >= start:
        return True

    previous_weekday = (now - dt.timedelta(days=1)).weekday()
    return previous_weekday in days and now_time <= end
```

La règle importante est la dernière ligne : une fenêtre `22:00 → 06:00` déclarée pour lundi reste active mardi entre 00:00 et 06:00, car c'est le lundi qui porte la règle. Sans ce report au jour précédent, l'automatisation s'arrête à minuit.

## Les Pièges : Erreurs Communes à Éviter

### ❌ Ignorer l'Idempotence et la File d'Attente
```python
# Dangereux : déclenchements multiples sans protection
if temperature > max_temp:
    trigger_off_action()  # Peut s'exécuter toutes les 60 secondes
```

### ✅ Implémenter la Double Garde
```python
# Sécurisé : état supposé + file d'attente
if temperature > max_temp and state.get("assumed_aircon_power") != "off" and not _has_pending_off_repeat():
    trigger_off_action()
    update_assumed_state("off")
    schedule_off_repeat_task(now, reason="automation_winter_off")
```

### ❌ Envoyer `setAll` / `turnOff` sans Idempotence
```python
# Risqué : rafale de commandes IR identiques à chaque tick
def execute_action(action):
    return send_direct_command(action)
```

### ✅ Garde d'Idempotence + `force=True` sur `off_repeat`
```python
# Fiable : évite les doublons tout en autorisant les répétitions planifiées
if not force and already_assumed(desired_state):
    return
send_direct_command(desired_state)
```

## Patterns de Logging pour le Débogage

Le système utilise des logs structurés avec préfixes `[automation]` :

```bash
# Début de cycle
[automation] Automation tick started | trigger=scheduler, poll_interval_seconds=120

# Évaluation fenêtres
[automation] Time window evaluation | in_window=true, time_windows=[0,1,2,3,4,5,6] 00:00-23:59

# Décision température
[automation] Temperature evaluation | current_temp=17.5, min_temp=18.0, target=21.0

# Commande directe
[automation] Requesting aircon setAll | trigger=scheduler, reason=automation_winter_on, parameter=21,5,3,on

# Protection idempotence
[automation] Skipping winter_off: already assumed off

# Répétition OFF
[automation] Scheduled repeated off action | pending_repeats=2, interval=10s
[automation] Executing scheduled off repeat | remaining=1, state_reason=automation_winter_off

# Fin de cycle
[automation] Automation tick finished | outcome=winter_on
```

## Tableau Comparatif des Stratégies OFF

| Stratégie | Fiabilité | Usage quota | Complexité | Cas d'usage idéal |
|-----------|-----------|-------------|------------|-------------------|
| **OFF unique** | Moyenne | Minimal | Faible | Testing, fallback ultime |
| **OFF repeat file** | Élevée | Modéré | Moyenne | Production, arrêt garanti |

## La Règle d'Or : État Centralisé, File d'Attente Décentralisée

## The Golden Rule: Metadata Static, Execution Dynamic

Le moteur d'automatisation fonctionne parce qu'il maintient un état centralisé (`assumed_aircon_power`) tout en utilisant une file d'attente décentralisée (`pending_off_repeat`) pour les actions critiques. Cette séparation garantit la fiabilité tout en offrant une flexibilité maximale.

L'état vous protège contre les actions répétées; la file d'attente garantit l'exécution complète des séquences OFF. Ensemble, ils créent un système d'automatisation résilient qui fonctionne même lorsque les composants individuels échouent.

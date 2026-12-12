from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path
from unittest.mock import MagicMock

from flask import Flask

from bs4 import BeautifulSoup

from flask_wtf.csrf import CSRFProtect

from switchbot_dashboard.config_store import JsonStore, StoreError
from switchbot_dashboard.postgres_store import PostgresStore
from switchbot_dashboard.quota import ApiQuotaTracker
from switchbot_dashboard.routes import dashboard_bp
from switchbot_dashboard.extensions import limiter


class MemoryStore:
    active_backend = "memory"

    def __init__(self, initial: dict[str, object]) -> None:
        self._data = copy.deepcopy(initial)

    def read(self) -> dict[str, object]:
        return copy.deepcopy(self._data)

    def write(self, new_data: dict[str, object]) -> None:
        self._data = copy.deepcopy(new_data)


class DegradedStore(MemoryStore):
    active_backend = "filesystem"
    fallback_enabled = True
    degraded = True


class DummyScheduler:
    def __init__(self) -> None:
        self.called = False
        self.running = True

    def reschedule(self) -> None:
        self.called = True

    def is_running(self) -> bool:
        return self.running


class DummyClient:
    def __init__(self) -> None:
        self.scene_calls: list[str] = []
        self.command_calls: list[dict[str, object]] = []
        self._quota_tracker: ApiQuotaTracker | None = None

    def attach_quota_tracker(self, tracker: ApiQuotaTracker) -> None:
        self._quota_tracker = tracker

    def _record_quota(self) -> None:
        if self._quota_tracker:
            self._quota_tracker.record_call()

    def run_scene(self, scene_id: str) -> None:
        self._record_quota()
        self.scene_calls.append(scene_id)

    def send_command(
        self,
        device_id: str,
        *,
        command: str,
        parameter: str = "default",
        command_type: str = "command",
    ) -> None:
        self._record_quota()
        self.command_calls.append(
            {
                "device_id": device_id,
                "command": command,
                "parameter": parameter,
                "command_type": command_type,
            }
        )




def _today_iso() -> str:
    return dt.datetime.utcnow().date().isoformat()


def _extract_last_read_at(html: bytes) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for item in soup.select(".status-item"):
        label = item.select_one(".status-label")
        value = item.select_one(".status-value")
        if not label or not value:
            continue
        if "Dernière lecture" in label.get_text():
            return value.get_text(strip=True)
    return None


def _build_app(
    initial_settings: dict[str, object],
    *,
    initial_state: dict[str, object] | None = None,
    client: object | None = None,
) -> tuple[Flask, MemoryStore, MemoryStore, DummyScheduler, ApiQuotaTracker | None]:
    project_root = Path(__file__).resolve().parents[1]
    template_folder = project_root / "switchbot_dashboard" / "templates"
    static_folder = project_root / "switchbot_dashboard" / "static"
    app = Flask(__name__, template_folder=str(template_folder), static_folder=str(static_folder))
    app.secret_key = "test"
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["RATELIMIT_ENABLED"] = False
    app.config["STATE_DEBUG_TOKEN"] = "test-health-token"
    CSRFProtect(app)
    limiter.init_app(app)


    settings_store = MemoryStore(initial_settings)
    state_store = MemoryStore(initial_state or {})
    scheduler = DummyScheduler()

    quota_tracker = ApiQuotaTracker(state_store)
    app.extensions["settings_store"] = settings_store
    app.extensions["state_store"] = state_store
    if isinstance(client, DummyClient):
        client.attach_quota_tracker(quota_tracker)
    app.extensions["switchbot_client"] = client or object()
    app.extensions["automation_service"] = object()
    app.extensions["scheduler_service"] = scheduler
    app.extensions["quota_tracker"] = quota_tracker

    app.register_blueprint(dashboard_bp)
    return app, settings_store, state_store, scheduler, quota_tracker


HEALTH_AUTH_HEADERS = {"Authorization": "Bearer test-health-token"}


def _assert_quota_usage(
    state_store: MemoryStore,
    *,
    expected_used: int,
    limit: int = 10_000,
) -> dict[str, object]:
    state = state_store.read()
    assert state["api_requests_total"] == expected_used
    assert state["api_requests_remaining"] == max(limit - expected_used, 0)
    assert state.get("api_requests_limit", limit) == limit
    assert state["api_quota_day"] == _today_iso()
    return state


class FailingStore:
    def read(self) -> dict[str, object]:
        raise StoreError("boom")

    def write(self, _data: dict[str, object]) -> None:
        raise StoreError("boom")


class UntouchableDependency:
    """Fail loudly if a liveness request touches any store or scheduler attribute."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.accessed: list[str] = []

    def __getattr__(self, name: str) -> object:
        self.accessed.append(name)
        raise AssertionError(f"healthz accessed {self.label}.{name}")


class ClosedPoolPostgresStore(PostgresStore):
    """Minimal Postgres store double whose pool has already been closed."""

    def __init__(self) -> None:
        pass

    @property
    def pool(self) -> object:
        raise RuntimeError("pool is closed")

    def health_check(self) -> bool:
        return False


def test_update_settings_persists_manual_presets_and_scenes() -> None:
    initial_settings = {
        "automation_enabled": False,
        "mode": "winter",
        "trigger_mode": "direct",
        "poll_interval_seconds": 120,
        "adaptive_polling_enabled": True,
        "idle_poll_interval_seconds": 600,
        "poll_warmup_minutes": 15,
        "hysteresis_celsius": 0.3,
        "command_cooldown_seconds": 180,
        "action_on_cooldown_seconds": 0,
        "action_off_cooldown_seconds": 0,
        "turn_off_outside_windows": False,
        "meter_device_id": "meter",
        "aircon_device_id": "aircon",
        "winter": {"min_temp": 18.0, "max_temp": 24.0, "target_temp": 20.0, "fan_speed": 3, "ac_mode": 5},
        "summer": {"min_temp": 20.0, "max_temp": 28.0, "target_temp": 24.0, "fan_speed": 2, "ac_mode": 2},
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    app, settings_store, _state_store, scheduler, _tracker = _build_app(initial_settings)

    form = {
        "automation_enabled": "on",
        "mode": "summer",
        "poll_interval_seconds": "300",
        "adaptive_polling_enabled": "on",
        "idle_poll_interval_seconds": "900",
        "poll_warmup_minutes": "20",
        "hysteresis_celsius": "0.4",
        "command_cooldown_seconds": "200",
        "action_on_cooldown_seconds": "300",
        "action_off_cooldown_seconds": "90",
        "turn_off_outside_windows": "on",
        "meter_device_id": "meter",
        "aircon_device_id": "aircon",
        "winter_min_temp": "18",
        "winter_max_temp": "24",
        "winter_target_temp": "21",
        "winter_ac_mode": "5",
        "winter_fan_speed": "3",
        "summer_min_temp": "20",
        "summer_max_temp": "28",
        "summer_target_temp": "23",
        "summer_ac_mode": "2",
        "summer_fan_speed": "3",
        "scene_winter_id": "scene-w",
        "scene_summer_id": "scene-s",
        "scene_fan_id": "scene-f",
        "scene_off_id": "scene-off",
        "timezone": "Europe/Paris",
        "api_quota_warning_threshold": "250",
        "aircon_poll_cooldown_minutes": "10",
    }

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=False)

    assert response.status_code == 302
    persisted = settings_store.read()
    assert persisted["aircon_scenes"] == {
        "winter": "scene-w",
        "summer": "scene-s",
        "fan": "scene-f",
        "off": "scene-off",
    }
    assert persisted["adaptive_polling_enabled"] is True
    assert persisted["idle_poll_interval_seconds"] == 900
    assert persisted["poll_warmup_minutes"] == 20
    assert persisted["aircon_poll_cooldown_minutes"] == 10
    assert persisted["timezone"] == "Europe/Paris"
    assert persisted["api_quota_warning_threshold"] == 250
    assert persisted["command_cooldown_seconds"] == 200
    assert persisted["action_on_cooldown_seconds"] == 300
    assert persisted["action_off_cooldown_seconds"] == 90
    assert scheduler.called is True


def test_update_settings_rejects_invalid_timezone_and_keeps_previous() -> None:
    initial_settings = {
        "automation_enabled": False,
        "mode": "winter",
        "poll_interval_seconds": 120,
        "hysteresis_celsius": 0.3,
        "command_cooldown_seconds": 180,
        "action_on_cooldown_seconds": 0,
        "action_off_cooldown_seconds": 0,
        "turn_off_outside_windows": False,
        "timezone": "Europe/Paris",
        "meter_device_id": "meter",
        "aircon_device_id": "aircon",
        "winter": {"min_temp": 18.0, "max_temp": 24.0, "target_temp": 20.0, "fan_speed": 3, "ac_mode": 5},
        "summer": {"min_temp": 20.0, "max_temp": 28.0, "target_temp": 24.0, "fan_speed": 2, "ac_mode": 2},
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    app, settings_store, _state_store, _scheduler, _tracker = _build_app(initial_settings)

    form = {
        "automation_enabled": "on",
        "mode": "winter",
        "poll_interval_seconds": "300",
        "hysteresis_celsius": "0.4",
        "command_cooldown_seconds": "200",
        "action_on_cooldown_seconds": "0",
        "action_off_cooldown_seconds": "0",
        "turn_off_outside_windows": "on",
        "meter_device_id": "meter",
        "aircon_device_id": "aircon",
        "winter_min_temp": "18",
        "winter_max_temp": "24",
        "winter_target_temp": "21",
        "winter_ac_mode": "5",
        "winter_fan_speed": "3",
        "summer_min_temp": "20",
        "summer_max_temp": "28",
        "summer_target_temp": "23",
        "summer_ac_mode": "2",
        "summer_fan_speed": "3",
        "scene_winter_id": "",
        "scene_summer_id": "",
        "scene_fan_id": "",
        "scene_off_id": "",
        "timezone": "Definitely/NotAZone",
        "api_quota_warning_threshold": "250",
    }

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    assert persisted["timezone"] == "Europe/Paris"

    soup = BeautifulSoup(response.data, "html.parser")
    error = soup.select_one(".alert-danger")
    assert error is not None
    assert "Fuseau horaire invalide" in error.get_text()


def test_aircon_on_winter_runs_scene_and_updates_state() -> None:
    settings = {
        "mode": "winter",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "scene-w", "summer": "", "fan": "", "off": ""},
    }
    dummy_client = DummyClient()
    app, settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state={"assumed_aircon_power": "off"},
        client=dummy_client,
    )

    with app.test_client() as client:
        response = client.post("/actions/aircon_on_winter", follow_redirects=False)

    assert response.status_code == 302
    assert dummy_client.scene_calls == ["scene-w"]
    state = _assert_quota_usage(state_store, expected_used=1)
    assert state["assumed_aircon_power"] == "on"
    assert state["last_action"].startswith("scene(scene-w)")




def test_aircon_on_winter_falls_back_to_setall_when_missing_scene() -> None:
    settings = {
        "mode": "winter",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    dummy_client = DummyClient()
    app, _settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        client=dummy_client,
    )

    with app.test_client() as client:
        response = client.post("/actions/aircon_on_winter", follow_redirects=True)

    assert response.status_code == 200
    assert dummy_client.scene_calls == []
    assert len(dummy_client.command_calls) == 1
    call = dummy_client.command_calls[0]
    assert call["device_id"] == "aircon"
    assert call["command"] == "setAll"
    assert call["parameter"] == "22,5,3,on"
    state = state_store.read()
    assert state.get("last_action") == "setAll(22,5,3,on) (manual_winter)"


def test_aircon_on_winter_falls_back_to_setall_with_rounded_temperature() -> None:
    # Given: a winter profile with a fractional target and no winter scene
    settings = {
        "mode": "winter",
        "aircon_device_id": "aircon",
        "winter": {"target_temp": 24.6, "fan_speed": 3, "ac_mode": 5},
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    dummy_client = DummyClient()
    app, _settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        client=dummy_client,
    )

    # When: the manual winter action falls back to the direct command
    with app.test_client() as client:
        client.post("/actions/aircon_on_winter", follow_redirects=True)

    # Then: the setAll parameter uses the rounded integer temperature
    call = dummy_client.command_calls[0]
    assert call["command"] == "setAll"
    assert call["parameter"] == "25,5,3,on"
    assert state_store.read()["assumed_aircon_parameter"] == "25,5,3,on"




def test_aircon_off_runs_off_scene_when_configured() -> None:
    settings = {
        "mode": "winter",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": "scene-off"},
    }
    dummy_client = DummyClient()
    app, _settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state={"assumed_aircon_power": "on"},
        client=dummy_client,
    )

    with app.test_client() as client:
        response = client.post("/actions/aircon_off", follow_redirects=False)

    assert response.status_code == 302
    assert dummy_client.scene_calls == ["scene-off"]
    state = _assert_quota_usage(state_store, expected_used=1)
    assert state["assumed_aircon_power"] == "off"
    assert state["last_action"].startswith("scene(scene-off)")


def test_healthz_returns_static_liveness_payload() -> None:
    # Given: a healthy application with stores and scheduler available
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )

    # When: the liveness endpoint is queried with GET and HEAD
    with app.test_client() as client:
        response = client.get("/healthz")
        head_response = client.head("/healthz")

    # Then: liveness is a minimal, non-cacheable response and HEAD has no body
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert b'"status": "ok"' in response.data
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert "timestamp_utc" in payload
    assert "scheduler_running" not in payload
    assert "postgres_connected" not in payload

    assert head_response.status_code == 200
    assert head_response.headers["Cache-Control"] == "no-store"
    assert head_response.data == b""


def test_healthz_does_not_touch_stores_or_scheduler() -> None:
    # Given: stores and a scheduler that record any attribute access
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    settings_store = UntouchableDependency("settings_store")
    state_store = UntouchableDependency("state_store")
    scheduler = UntouchableDependency("scheduler")
    app.extensions["settings_store"] = settings_store
    app.extensions["state_store"] = state_store
    app.extensions["scheduler_service"] = scheduler

    # When: the liveness endpoint is queried
    with app.test_client() as client:
        response = client.get("/healthz")

    # Then: liveness remains healthy and never probes its dependencies
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json()["status"] == "ok"
    assert settings_store.accessed == []
    assert state_store.accessed == []
    assert scheduler.accessed == []


def test_readyz_returns_scheduler_state_and_tick() -> None:
    # Given: a healthy application with a scheduler tick
    settings = {"automation_enabled": True}
    last_tick = "2026-01-10T15:30:00+00:00"
    state = {"last_tick": last_tick}
    app, _settings_store, _state_store, scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )
    scheduler.running = True

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: the detailed readiness payload is returned and not cached
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["scheduler_enabled"] is True
    assert payload["scheduler_running"] is True
    assert payload["automation_enabled"] is True
    assert payload["last_tick"] == last_tick
    assert "timestamp_utc" in payload


def test_readyz_serializes_scheduler_tick_as_valid_iso_z() -> None:
    # Given: the scheduler exposes a timezone-aware UTC tick time
    app, _settings_store, _state_store, scheduler, _tracker = _build_app(
        {"automation_enabled": False}
    )
    scheduler.last_tick_time = dt.datetime(2026, 1, 10, 15, 30, tzinfo=dt.timezone.utc)

    # When: /readyz is queried with detail authorization
    with app.test_client() as client:
        payload = client.get("/readyz", headers=HEALTH_AUTH_HEADERS).get_json()

    # Then: the timestamp is a valid ISO-8601 Z string (no "+00:00Z")
    assert payload["last_scheduler_tick"] == "2026-01-10T15:30:00Z"
    assert "+00:00Z" not in payload["last_scheduler_tick"]


def test_readyz_public_response_is_minimal() -> None:
    # Given: a healthy application
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )

    # When: an unauthenticated client queries readiness
    with app.test_client() as client:
        response = client.get("/readyz")

    # Then: only the aggregate status and timestamp are exposed
    assert response.status_code == 200
    payload = response.get_json()
    assert set(payload) == {"status", "timestamp_utc"}
    assert payload["status"] == "ok"


def test_readyz_public_error_hides_details() -> None:
    # Given: failing stores
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": False}
    )
    failing = FailingStore()
    app.extensions["settings_store"] = failing
    app.extensions["state_store"] = failing

    # When: an unauthenticated client queries readiness
    with app.test_client() as client:
        response = client.get("/readyz")

    # Then: the error is reported without internal details
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["status"] == "error"
    assert "details" not in payload


def test_history_api_mock_timestamps_are_valid_iso() -> None:
    # Given: testing mode without a history service (mock data path)
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app({})
    app.testing = True

    # When: /history/api/data is queried
    with app.test_client() as client:
        payload = client.get("/history/api/data").get_json()

    # Then: every timestamp is parseable by `new Date()` in the browser
    assert payload["mock"] is True
    assert payload["start"].endswith("Z")
    assert "+00:00Z" not in payload["start"]
    assert payload["data"], "mock data should not be empty"
    for record in payload["data"]:
        assert record["timestamp"].endswith("Z")
        assert "+00:00Z" not in record["timestamp"]


def test_history_api_mock_latest_timestamps_are_valid_iso() -> None:
    # Given: testing mode without a history service
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app({})
    app.testing = True

    # When: /history/api/latest is queried
    with app.test_client() as client:
        payload = client.get("/history/api/latest").get_json()

    # Then: nested metadata timestamps are valid too
    assert payload["mock"] is True
    for record in payload["latest"]:
        assert "+00:00Z" not in record["timestamp"]
        assert "+00:00Z" not in record["metadata"]["last_read_at"]


def test_readyz_returns_503_when_store_unavailable() -> None:
    # Given: a store that raises StoreError
    settings = {"automation_enabled": False}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(settings)
    failing = FailingStore()
    app.extensions["settings_store"] = failing
    app.extensions["state_store"] = failing

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: readiness fails with a non-cacheable JSON error
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["details"] == "store_unavailable"


def test_readyz_returns_503_when_scheduler_stopped(monkeypatch) -> None:
    # Given: the scheduler is enabled but its service is not running
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    scheduler.running = False

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: HTTP and JSON both report the degraded scheduler
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.get_json()
    assert payload["status"] == "degraded"
    assert payload["scheduler_enabled"] is True
    assert payload["scheduler_running"] is False


def test_readyz_returns_503_when_state_store_degraded(monkeypatch) -> None:
    # Given: only the state store has switched to its fallback
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    app.extensions["state_store"] = DegradedStore({})

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: both stores contribute to readiness and the payload agrees
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["status"] == "degraded"
    assert payload["store_degraded"] is True
    assert payload["settings_store_degraded"] is False
    assert payload["state_store_degraded"] is True
    assert payload["state_store_backend"] == "filesystem"
    assert payload["store_fallback_enabled"] is True


def test_readyz_returns_503_when_postgres_disconnected(monkeypatch) -> None:
    # Given: two Postgres-configured stores, one of which fails its health check
    monkeypatch.setenv("STORE_BACKEND", "postgres")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    unhealthy_primary = MagicMock(spec=PostgresStore)
    unhealthy_primary.health_check.return_value = False
    settings_store = MagicMock()
    settings_store.primary = unhealthy_primary
    settings_store.degraded = False
    settings_store.active_backend = "postgres"
    settings_store.fallback_enabled = False
    settings_store.read.return_value = {"automation_enabled": True}
    app.extensions["settings_store"] = settings_store

    healthy_primary = MagicMock(spec=PostgresStore)
    healthy_primary.health_check.return_value = True
    state_store = MagicMock()
    state_store.primary = healthy_primary
    state_store.degraded = False
    state_store.active_backend = "postgres"
    state_store.fallback_enabled = False
    state_store.read.return_value = {}
    app.extensions["state_store"] = state_store

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: HTTP and JSON agree on the degraded Postgres dependency
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["status"] == "degraded"
    assert payload["postgres_configured"] is True
    assert payload["postgres_connected"] is False
    assert payload["settings_store_backend"] == "postgres"
    assert payload["state_store_backend"] == "postgres"


def test_readyz_probes_shared_postgres_pool_once(monkeypatch) -> None:
    # Given: two stores sharing the same Postgres pool
    monkeypatch.setenv("STORE_BACKEND", "postgres")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    shared_pool = object()
    settings_primary = MagicMock(spec=PostgresStore)
    settings_primary.pool = shared_pool
    settings_primary.health_check.return_value = True
    state_primary = MagicMock(spec=PostgresStore)
    state_primary.pool = shared_pool
    state_primary.health_check.return_value = True

    settings_store = MagicMock()
    settings_store.primary = settings_primary
    settings_store.degraded = False
    settings_store.active_backend = "postgres"
    settings_store.fallback_enabled = False
    settings_store.read.return_value = {"automation_enabled": True}
    app.extensions["settings_store"] = settings_store

    state_store = MagicMock()
    state_store.primary = state_primary
    state_store.degraded = False
    state_store.active_backend = "postgres"
    state_store.fallback_enabled = False
    state_store.read.return_value = {}
    app.extensions["state_store"] = state_store

    # When: readiness is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: the shared pool is probed once and the result is reused
    assert response.status_code == 200
    settings_primary.health_check.assert_called_once_with()
    state_primary.health_check.assert_not_called()


def test_readyz_handles_closed_postgres_pool(monkeypatch) -> None:
    # Given: Postgres targets whose pool property raises after closure
    monkeypatch.setenv("STORE_BACKEND", "postgres")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    for name, payload in (
        ("settings_store", {"automation_enabled": True}),
        ("state_store", {}),
    ):
        store = MagicMock()
        store.primary = ClosedPoolPostgresStore()
        store.degraded = False
        store.active_backend = "postgres"
        store.fallback_enabled = False
        store.read.return_value = payload
        app.extensions[name] = store

    # When: readiness is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: the closed pool degrades readiness instead of raising a 500
    assert response.status_code == 503
    payload = response.get_json()
    assert payload["status"] == "degraded"
    assert payload["postgres_configured"] is True
    assert payload["postgres_connected"] is False


def test_readyz_reports_filesystem_backend_without_postgres_failure(
    monkeypatch, tmp_path
) -> None:
    # Given: a non-production app explicitly configured with filesystem stores
    monkeypatch.setenv("STORE_BACKEND", "filesystem")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    settings_path = tmp_path / "settings.json"
    state_path = tmp_path / "state.json"
    settings_path.write_text('{"automation_enabled": true}', encoding="utf-8")
    state_path.write_text('{"last_tick": "2026-01-10T15:30:00+00:00"}', encoding="utf-8")
    app.extensions["settings_store"] = JsonStore(str(settings_path))
    app.extensions["state_store"] = JsonStore(str(state_path))

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: filesystem is a healthy configured backend, not a Postgres outage
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["postgres_configured"] is False
    assert payload["postgres_connected"] is False
    assert payload["active_store_backend"] == "filesystem"
    assert payload["settings_store_backend"] == "filesystem"
    assert payload["state_store_backend"] == "filesystem"
    assert payload["store_degraded"] is False


def test_readyz_accepts_filesystem_startup_fallback(monkeypatch, tmp_path) -> None:
    # Given: STORE_BACKEND=postgres but a non-production startup fallback to filesystem
    monkeypatch.setenv("STORE_BACKEND", "postgres")
    monkeypatch.setenv("SCHEDULER_ENABLED", "true")
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        {"automation_enabled": True}
    )
    settings_path = tmp_path / "settings.json"
    state_path = tmp_path / "state.json"
    settings_path.write_text('{"automation_enabled": true}', encoding="utf-8")
    state_path.write_text("{}", encoding="utf-8")
    app.extensions["settings_store"] = JsonStore(str(settings_path))
    app.extensions["state_store"] = JsonStore(str(state_path))

    # When: the readiness endpoint is queried with detail authorization
    with app.test_client() as client:
        response = client.get("/readyz", headers=HEALTH_AUTH_HEADERS)

    # Then: the usable filesystem fallback is not reported as a Postgres outage
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["status"] == "ok"
    assert payload["postgres_configured"] is False
    assert payload["postgres_connected"] is False
    assert payload["active_store_backend"] == "filesystem"
    assert payload["store_degraded"] is False


def test_history_api_data_returns_empty_payload_when_service_has_no_rows() -> None:
    # Given: a history service that returns no rows
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app({})
    history_service = MagicMock()
    history_service.get_history.return_value = []
    app.extensions["history_service"] = history_service

    # When: a valid history range is queried
    with app.test_client() as client:
        response = client.get(
            "/history/api/data",
            query_string={
                "start": "2026-01-01T00:00:00Z",
                "end": "2026-01-01T06:00:00Z",
            },
        )

    # Then: the payload is well-formed and flagged as empty
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["count"] == 0
    assert payload["data"] == []
    assert payload["message"] == "No historical data available yet"


def test_history_api_data_returns_400_for_invalid_range() -> None:
    # Given: a history service and a reversed time range
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app({})
    app.extensions["history_service"] = MagicMock()

    # When: start is after end
    with app.test_client() as client:
        response = client.get(
            "/history/api/data",
            query_string={
                "start": "2026-01-02T00:00:00Z",
                "end": "2026-01-01T00:00:00Z",
            },
        )

    # Then: the API rejects the request with a 400
    assert response.status_code == 400
    payload = response.get_json()
    assert "Invalid parameters" in payload["error"]
    assert "start time must be before end time" in payload["error"]


def test_quick_off_prefers_scene_and_disables_automation() -> None:
    settings = {
        "automation_enabled": True,
        "mode": "winter",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": "scene-off"},
    }
    dummy_client = DummyClient()
    app, settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state={"assumed_aircon_power": "on"},
        client=dummy_client,
    )

    with app.test_client() as client:
        response = client.post("/actions/quick_off", follow_redirects=False)

    assert response.status_code == 302
    assert dummy_client.scene_calls == ["scene-off"]
    persisted_settings = settings_store.read()
    assert persisted_settings["automation_enabled"] is False
    state = _assert_quota_usage(state_store, expected_used=1)
    assert state["assumed_aircon_power"] == "off"
    assert state["last_action"].startswith("scene(scene-off)")


def test_quick_off_multiple_calls_accumulate_quota_usage() -> None:
    settings = {
        "automation_enabled": True,
        "mode": "winter",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": "scene-off"},
    }
    dummy_client = DummyClient()
    app, settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state={"assumed_aircon_power": "on"},
        client=dummy_client,
    )

    with app.test_client() as client:
        client.post("/actions/quick_off", follow_redirects=False)
        client.post("/actions/quick_off", follow_redirects=False)

    state = _assert_quota_usage(state_store, expected_used=2)
    assert state["assumed_aircon_power"] == "off"
    assert state["last_action"].endswith("(quick_off)")
    persisted_settings = settings_store.read()
    assert persisted_settings["automation_enabled"] is False


def test_index_shows_quota_banner_when_threshold_hit() -> None:
    settings = {
        "api_quota_warning_threshold": 100,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_requests_remaining": 50,
        "api_quota_day": _today_iso(),
    }
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    banner = soup.select_one(".quota-banner")
    assert banner is not None
    assert "50" in banner.get_text()


def test_index_shows_quota_banner_when_remaining_equals_threshold() -> None:
    settings = {
        "api_quota_warning_threshold": 100,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_requests_remaining": 100,
        "api_quota_day": _today_iso(),
    }
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    banner = soup.select_one(".quota-banner")
    assert banner is not None


def test_index_hides_quota_banner_when_threshold_disabled() -> None:
    settings = {
        "api_quota_warning_threshold": 0,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_requests_remaining": 0,
        "api_quota_day": _today_iso(),
    }
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    banner = soup.select_one(".quota-banner")
    assert banner is None


def test_index_renders_quota_threshold_field_without_alert() -> None:
    settings = {
        "automation_enabled": False,
        "mode": "winter",
        "api_quota_warning_threshold": 350,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_requests_total": 100,
        "api_requests_remaining": 9_900,
        "api_requests_limit": 10_000,
        "api_quota_day": _today_iso(),
    }
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    alert = soup.select_one(".quota-alert")
    assert alert is None
    # Le seuil est désormais éditable depuis /reglages uniquement.
    threshold_field = soup.select_one("#api_quota_warning_threshold")
    assert threshold_field is None


def test_index_converts_last_read_at_to_configured_timezone() -> None:
    # Given: une lecture stockée en UTC et un fuseau configuré Europe/Paris
    settings = {"timezone": "Europe/Paris", "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"last_read_at": "2026-01-12T17:25:31.941049+00:00"}
    app, *_ = _build_app(settings, initial_state=state)

    # When: la page d'accueil est chargée
    with app.test_client() as client:
        response = client.get("/")

    # Then: l'heure affichée est convertie en +01:00
    assert response.status_code == 200
    displayed = _extract_last_read_at(response.data)
    assert displayed == "2026-01-12T18:25:31.941049+01:00"


def test_index_keeps_utc_when_timezone_invalid() -> None:
    # Given: une timezone invalide dans les réglages
    settings = {"timezone": "Definitely/NotAZone", "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"last_read_at": "2026-01-12T17:25:31.941049+00:00"}
    app, *_ = _build_app(settings, initial_state=state)

    # When: la page d'accueil est chargée
    with app.test_client() as client:
        response = client.get("/")

    # Then: l'heure reste en UTC
    assert response.status_code == 200
    displayed = _extract_last_read_at(response.data)
    assert displayed == "2026-01-12T17:25:31.941049+00:00"


def test_index_localizes_z_suffix_timestamp() -> None:
    # Given: une lecture ISO utilisant le suffixe Z
    settings = {"timezone": "Europe/Paris", "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"last_read_at": "2026-01-12T17:25:31.941049Z"}
    app, *_ = _build_app(settings, initial_state=state)

    # When: la page d'accueil est chargée
    with app.test_client() as client:
        response = client.get("/")

    # Then: l'heure affichée est convertie en +01:00
    assert response.status_code == 200
    displayed = _extract_last_read_at(response.data)
    assert displayed == "2026-01-12T18:25:31.941049+01:00"


def test_index_localizes_naive_timestamp_as_utc() -> None:
    # Given: une lecture ISO sans fuseau
    settings = {"timezone": "Europe/Paris", "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"last_read_at": "2026-01-12T17:25:31.941049"}
    app, *_ = _build_app(settings, initial_state=state)

    # When: la page d'accueil est chargée
    with app.test_client() as client:
        response = client.get("/")

    # Then: l'heure affichée est convertie depuis UTC vers +01:00
    assert response.status_code == 200
    displayed = _extract_last_read_at(response.data)
    assert displayed == "2026-01-12T18:25:31.941049+01:00"


def test_quota_page_displays_alert_when_threshold_hit() -> None:
    settings = {
        "api_quota_warning_threshold": 100,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_requests_total": 9_950,
        "api_requests_remaining": 50,
        "api_requests_limit": 10_000,
        "api_quota_day": _today_iso(),
        "api_quota_reset_at": "2026-01-11T00:00:00+00:00",
    }
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/quota")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    title = soup.select_one("h1")
    assert title is not None
    assert "Quota API quotidien" in title.get_text()
    remaining_value = soup.select_one(".metric-value")
    assert remaining_value is not None
    assert "50" in remaining_value.get_text()


def test_settings_page_renders_form_fields() -> None:
    settings = {
        "automation_enabled": True,
        "mode": "winter",
        "trigger_mode": "direct",
        "poll_interval_seconds": 180,
        "adaptive_polling_enabled": True,
        "idle_poll_interval_seconds": 900,
        "poll_warmup_minutes": 20,
        "command_cooldown_seconds": 120,
        "hysteresis_celsius": 0.4,
        "api_quota_warning_threshold": 200,
        "turn_off_outside_windows": True,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {"api_requests_remaining": 5000}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.get("/reglages")

    assert response.status_code == 200
    soup = BeautifulSoup(response.data, "html.parser")
    title = soup.select_one("h1")
    assert title is not None
    assert "Réglages" in title.get_text()
    form = soup.select_one("form.settings-form")
    assert form is not None
    assert form.get("method") == "post"
    threshold_input = form.select_one("#api_quota_warning_threshold")
    assert threshold_input is not None
    assert threshold_input.get("value") == "200"
    adaptive_toggle = form.select_one("#adaptive_polling_enabled")
    assert adaptive_toggle is not None
    assert adaptive_toggle.has_attr("checked")
    idle_input = form.select_one("#idle_poll_interval_seconds")
    assert idle_input is not None
    assert idle_input.get("value") == "900"
    warmup_input = form.select_one("#poll_warmup_minutes")
    assert warmup_input is not None
    assert warmup_input.get("value") == "20"


def test_quota_refresh_normalizes_state_and_shows_flash() -> None:
    settings = {
        "api_quota_warning_threshold": 100,
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    state = {
        "api_quota_day": "2000-01-01",
        "api_requests_total": 9000,
        "api_requests_remaining": 1000,
        "api_requests_limit": 10_000,
    }
    app, _settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )

    with app.test_client() as client:
        response = client.post("/quota/refresh", follow_redirects=True)

    assert response.status_code == 200
    refreshed_state = state_store.read()
    assert refreshed_state["api_quota_day"] == _today_iso()
    assert refreshed_state["api_requests_total"] == 1
    assert refreshed_state["api_requests_limit"] == 10_000
    assert refreshed_state["api_requests_remaining"] == 9_999
    soup = BeautifulSoup(response.data, "html.parser")
    success = soup.select_one(".alert-success")
    assert success is not None
    assert "Quota mis à jour" in success.get_text()


def test_debug_state_valid_token() -> None:
    settings = {"aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"last_temperature": 22.5, "last_humidity": 50.0}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )
    app.config["STATE_DEBUG_TOKEN"] = "secure-debug-token"

    with app.test_client() as client:
        response = client.get("/debug/state", headers={"Authorization": "Bearer secure-debug-token"})

    assert response.status_code == 200
    payload = response.get_json()
    assert payload["last_temperature"] == 22.5
    assert payload["last_humidity"] == 50.0


def test_debug_state_invalid_token() -> None:
    settings = {"aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"temperature": 22.5, "humidity": 50.0}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )
    app.config["STATE_DEBUG_TOKEN"] = "secure-debug-token"

    with app.test_client() as client:
        response = client.get("/debug/state", headers={"Authorization": "Bearer wrong-token"})

    assert response.status_code == 404


def test_debug_state_missing_token() -> None:
    settings = {"aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"temperature": 22.5, "humidity": 50.0}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )
    app.config["STATE_DEBUG_TOKEN"] = "secure-debug-token"

    with app.test_client() as client:
        response = client.get("/debug/state")

    assert response.status_code == 404


def test_debug_state_not_configured() -> None:
    settings = {"aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    state = {"temperature": 22.5, "humidity": 50.0}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state=state,
    )
    # Token not configured at all
    app.config["STATE_DEBUG_TOKEN"] = ""

    with app.test_client() as client:
        response = client.get("/debug/state", headers={"Authorization": "Bearer some-token"})

    assert response.status_code == 404


def test_devices_page_enriches_device_status() -> None:
    settings = {"aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""}}
    app, _settings_store, _state_store, _scheduler, _tracker = _build_app(settings)

    mock_client = MagicMock()
    mock_client.get_devices.return_value = {
        "statusCode": 100,
        "body": {
            "deviceList": [
                {"deviceId": "dev1", "deviceName": "Hub Mini", "deviceType": "Hub Mini"}
            ]
        }
    }
    mock_client.get_device_status.return_value = {
        "statusCode": 100,
        "body": {
            "deviceId": "dev1",
            "onlineStatus": "online",
            "firmwareVersion": "V3.9-2.4",
        }
    }
    app.extensions["switchbot_client"] = mock_client

    with app.test_client() as client:
        response = client.get("/devices")

    assert response.status_code == 200
    mock_client.get_devices.assert_called_once()
    mock_client.get_device_status.assert_called_once_with("dev1")
    
    html = response.data.decode("utf-8")
    assert "V3.9-2.4" in html


def test_aircon_on_fan_runs_scene_and_updates_state_with_mode() -> None:
    settings = {
        "mode": "summer",
        "aircon_device_id": "aircon",
        "aircon_scenes": {"winter": "", "summer": "", "fan": "scene-fan", "off": ""},
    }
    dummy_client = DummyClient()
    app, settings_store, state_store, _scheduler, _tracker = _build_app(
        settings,
        initial_state={"assumed_aircon_power": "off"},
        client=dummy_client,
    )

    with app.test_client() as client:
        response = client.post("/actions/aircon_on_fan", follow_redirects=False)

    assert response.status_code == 302
    assert dummy_client.scene_calls == ["scene-fan"]
    state = state_store.read()
    assert state["assumed_aircon_power"] == "on"
    assert state["assumed_aircon_mode"] == 4
    assert state["last_action"].startswith("scene(scene-fan)")


# ──────────────────────────────────────────────────────────────
# SEC-02 / SEC-03 Input Validation Tests
# ──────────────────────────────────────────────────────────────

def _default_form() -> dict[str, str]:
    """Base valid form payload for /settings POST."""
    return {
        "automation_enabled": "on",
        "mode": "winter",
        "poll_interval_seconds": "120",
        "adaptive_polling_enabled": "on",
        "idle_poll_interval_seconds": "600",
        "poll_warmup_minutes": "15",
        "hysteresis_celsius": "0.3",
        "command_cooldown_seconds": "180",
        "action_on_cooldown_seconds": "0",
        "action_off_cooldown_seconds": "0",
        "turn_off_outside_windows": "",
        "meter_device_id": "meter123",
        "aircon_device_id": "aircon456",
        "winter_min_temp": "18",
        "winter_max_temp": "24",
        "winter_target_temp": "21",
        "winter_ac_mode": "5",
        "winter_fan_speed": "3",
        "summer_min_temp": "20",
        "summer_max_temp": "28",
        "summer_target_temp": "23",
        "summer_ac_mode": "2",
        "summer_fan_speed": "3",
        "scene_winter_id": "sceneW",
        "scene_summer_id": "sceneS",
        "scene_fan_id": "sceneFan",
        "scene_off_id": "sceneOff",
        "timezone": "Europe/Paris",
        "api_quota_warning_threshold": "250",
        "aircon_poll_cooldown_minutes": "10",
    }


def _build_settings_app() -> tuple:
    initial = {
        "automation_enabled": False,
        "mode": "winter",
        "poll_interval_seconds": 120,
        "meter_device_id": "meter",
        "aircon_device_id": "aircon",
        "winter": {"min_temp": 18.0, "max_temp": 24.0, "target_temp": 20.0, "fan_speed": 3, "ac_mode": 5},
        "summer": {"min_temp": 20.0, "max_temp": 28.0, "target_temp": 24.0, "fan_speed": 2, "ac_mode": 2},
        "aircon_scenes": {"winter": "", "summer": "", "fan": "", "off": ""},
    }
    return _build_app(initial)


def test_sec02_rejects_invalid_scene_id() -> None:
    """SEC-02: Scene IDs with special characters are rejected."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["scene_winter_id"] = "scene<script>alert(1)</script>"

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    # Scene should NOT be persisted
    persisted = settings_store.read()
    assert persisted["aircon_scenes"]["winter"] == ""


def test_sec02_rejects_overlength_scene_id() -> None:
    """SEC-02: Scene IDs longer than 50 characters are rejected."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["scene_winter_id"] = "a" * 51

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    assert persisted["aircon_scenes"]["winter"] == ""


def test_sec02_temp_bounds_auto_swap() -> None:
    """SEC-02: min_temp > max_temp is auto-swapped with a flash warning."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["winter_min_temp"] = "28"
    form["winter_max_temp"] = "18"

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    # Values should be swapped
    assert persisted["winter"]["min_temp"] <= persisted["winter"]["max_temp"]


def test_sec02_temp_clamped_to_range() -> None:
    """SEC-02: temperatures outside 10-35 range are clamped."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["winter_min_temp"] = "5"   # below 10
    form["winter_max_temp"] = "40"  # above 35

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    assert persisted["winter"]["min_temp"] >= 10.0
    assert persisted["winter"]["max_temp"] <= 35.0


def test_sec03_rejects_invalid_hhmm_format() -> None:
    """SEC-03: Non-HH:MM time strings are rejected."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["time_window_days"] = "1"
    form["time_window_start"] = "8:30"   # Invalid: single-digit hour
    form["time_window_end"] = "22:00"

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    # Time window should NOT be persisted
    assert persisted.get("time_windows", []) == []


def test_sec03_rejects_out_of_range_hhmm() -> None:
    """SEC-03: HH:MM with hours > 23 or minutes > 59 are rejected."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["time_window_days"] = "1"
    form["time_window_start"] = "08:30"
    form["time_window_end"] = "25:00"  # Invalid hour

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    assert persisted.get("time_windows", []) == []


def test_sec03_accepts_valid_hhmm() -> None:
    """SEC-03: Valid HH:MM times are accepted."""
    app, settings_store, _state, _sched, _qt = _build_settings_app()
    form = _default_form()
    form["time_window_days"] = "1"
    form["time_window_start"] = "08:30"
    form["time_window_end"] = "22:00"

    with app.test_client() as client:
        response = client.post("/settings", data=form, follow_redirects=True)

    assert response.status_code == 200
    persisted = settings_store.read()
    windows = persisted.get("time_windows", [])
    assert len(windows) == 1
    assert windows[0]["start"] == "08:30"
    assert windows[0]["end"] == "22:00"

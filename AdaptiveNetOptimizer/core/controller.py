"""Phase 3: Central Decision Engine, State Machine, Hysteresis & Cooldowns."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

import psutil

import config
from core.profiles import NetworkProfile, ProfileManager
from core.qos_guard import QoSGuard
from core.router_api import RouterAPI, RouterTelemetry
from core.smart_dns import apply_dns, probe_dns_server, select_fastest_dns
from core.tcp_mtu import TcpMtuTuner
from utils.cleanup import detect_active_interface, is_admin, register_cleanup, restore_all

logger = logging.getLogger(__name__)


class HealthState(str, Enum):
    HEALTHY = "Healthy"
    DEGRADED = "Degraded"
    CRITICAL = "Critical"


@dataclass
class SystemSnapshot:
    """Live telemetry snapshot shared with the GUI."""

    state: HealthState = HealthState.HEALTHY
    rsrp_dbm: Optional[float] = None
    sinr_db: Optional[float] = None
    band: str = "Unknown"
    ping_ms: Optional[float] = None
    packet_loss_pct: float = 0.0
    download_mbps: float = 0.0
    upload_mbps: float = 0.0
    active_dns: Optional[str] = None
    active_mtu: Optional[int] = None
    auto_optimize: bool = True
    priority_mode: bool = False
    paused_count: int = 0
    is_mock: bool = config.MOCK_ROUTER
    is_admin: bool = False
    interface_name: Optional[str] = None
    active_profile: str = "Balanced"
    active_profile_desc: str = ""
    last_action: str = "Initialized"
    events: list[str] = field(default_factory=list)
    updated_at: float = field(default_factory=time.time)


class NetworkController:
    """Orchestrates telemetry polling, state classification, and safeguards."""

    def __init__(self, on_update: Optional[Callable[[SystemSnapshot], None]] = None) -> None:
        self.router = RouterAPI()
        self.mtu_tuner = TcpMtuTuner()
        self.qos_guard = QoSGuard()
        self.profile_manager = ProfileManager()
        self.on_update = on_update

        self.snapshot = SystemSnapshot(
            is_mock=self.router.mock_mode,
            is_admin=is_admin(),
            interface_name=detect_active_interface(),
            active_profile=self.profile_manager.active.name,
            active_profile_desc=self.profile_manager.active.description,
        )
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._opt_lock = threading.Lock()
        self._cleaned_up = False

        self._pending_state: Optional[HealthState] = None
        self._pending_since: Optional[float] = None
        self._last_optimization_ts: float = 0.0
        self._prev_net_io = psutil.net_io_counters()
        self._prev_net_ts = time.time()

        self._record_event("System initialized")
        register_cleanup(paused_pids_provider=self._cleanup_on_atexit)

    def _cleanup_on_atexit(self) -> list[int]:
        if self._cleaned_up:
            return []
        self._cleaned_up = True
        return list(self.qos_guard.paused_pids)

    def _record_event(self, message: str) -> None:
        stamped = f"[{time.strftime('%H:%M:%S')}] {message}"
        self.snapshot.last_action = message
        self.snapshot.events.append(stamped)
        if len(self.snapshot.events) > 30:
            self.snapshot.events = self.snapshot.events[-30:]

    def get_snapshot_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable copy of the current snapshot for PyWebView."""
        s = self.snapshot
        return {
            "state": s.state.value,
            "rsrp_dbm": s.rsrp_dbm,
            "sinr_db": s.sinr_db,
            "band": s.band,
            "ping_ms": s.ping_ms,
            "packet_loss_pct": s.packet_loss_pct,
            "download_mbps": s.download_mbps,
            "upload_mbps": s.upload_mbps,
            "active_dns": s.active_dns,
            "active_mtu": s.active_mtu,
            "auto_optimize": s.auto_optimize,
            "priority_mode": s.priority_mode,
            "paused_count": s.paused_count,
            "is_mock": s.is_mock,
            "is_admin": s.is_admin,
            "interface_name": s.interface_name,
            "active_profile": s.active_profile,
            "active_profile_desc": s.active_profile_desc,
            "profiles": self.profile_manager.list_profiles(),
            "last_action": s.last_action,
            "events": list(s.events),
        }

    @staticmethod
    def classify_state(
        telemetry: Optional[RouterTelemetry],
        packet_loss_pct: float,
    ) -> HealthState:
        """Classify connection health into Healthy, Degraded, or Critical."""
        if packet_loss_pct >= config.PACKET_LOSS_CRITICAL_PCT:
            return HealthState.CRITICAL
        if telemetry is not None:
            if (
                telemetry.rsrp_dbm <= config.RSRP_CRITICAL_MAX_DBM
                or telemetry.sinr_db <= config.SINR_CRITICAL_MAX_DB
            ):
                return HealthState.CRITICAL
            if (
                telemetry.rsrp_dbm < config.RSRP_HEALTHY_MIN_DBM
                or telemetry.sinr_db < config.SINR_HEALTHY_MIN_DB
            ):
                return HealthState.DEGRADED
        if packet_loss_pct >= config.PACKET_LOSS_DEGRADED_PCT:
            return HealthState.DEGRADED
        return HealthState.HEALTHY

    def _measure_throughput_mbps(self) -> tuple[float, float]:
        """Compute instantaneous download/upload speeds in Mbps via psutil."""
        now = time.time()
        current = psutil.net_io_counters()
        elapsed = max(now - self._prev_net_ts, 0.1)

        rx_bytes = max(0, current.bytes_recv - self._prev_net_io.bytes_recv)
        tx_bytes = max(0, current.bytes_sent - self._prev_net_io.bytes_sent)

        self._prev_net_io = current
        self._prev_net_ts = now

        dl_mbps = round((rx_bytes * 8.0) / (elapsed * 1_000_000), 2)
        ul_mbps = round((tx_bytes * 8.0) / (elapsed * 1_000_000), 2)
        return dl_mbps, ul_mbps

    def _apply_hysteresis_and_act(self, candidate: HealthState, now: float) -> None:
        """Enforce 15s hysteresis before transitions and 60s action cooldown."""
        if candidate == self.snapshot.state:
            self._pending_state = None
            self._pending_since = None
            return

        if self._pending_state != candidate:
            self._pending_state = candidate
            self._pending_since = now
            return

        profile = self.profile_manager.active
        if self._pending_since is None or (now - self._pending_since) < profile.hysteresis_seconds:
            return

        if (now - self._last_optimization_ts) < profile.cooldown_seconds:
            return

        prev_state = self.snapshot.state
        self.snapshot.state = candidate
        self._pending_state = None
        self._pending_since = None
        self._last_optimization_ts = now
        self._record_event(f"State changed: {prev_state.value} -> {candidate.value}")

        if self.snapshot.auto_optimize:
            self.trigger_optimization(candidate)

    def checkout_profile(self, profile_name: str) -> SystemSnapshot:
        """Instantly switch Config Profile (like git checkout <branch>)."""
        prev_name = self.profile_manager.active.name
        profile: NetworkProfile = self.profile_manager.checkout(profile_name)

        self.snapshot.active_profile = profile.name
        self.snapshot.active_profile_desc = profile.description

        # Reset previously paused apps before applying the new profile's policy.
        self.qos_guard.resume_all()
        self.qos_guard.set_priority_ports(profile.priority_udp_ports)
        self.set_priority_mode(profile.priority_mode, record_event=False)

        self.mtu_tuner.apply_for_state(self.snapshot.state.value, profile.mtu_targets())
        self.snapshot.active_mtu = self.mtu_tuner.current_mtu

        if profile.preferred_dns and profile.preferred_dns != self.snapshot.active_dns:
            if apply_dns(profile.preferred_dns):
                self.snapshot.active_dns = profile.preferred_dns

        if profile.pause_immediately:
            self.qos_guard.pause_background_updaters(profile.throttled_processes)

        self.snapshot.paused_count = len(self.qos_guard.paused_pids)
        self._record_event(f"Checked out profile: {prev_name} -> {profile.name}")
        if self.on_update:
            self.on_update(self.snapshot)
        return self.snapshot

    def trigger_optimization(self, state: Optional[HealthState] = None) -> None:
        """Run optimization actions for the given (or current) health state."""
        if not self._opt_lock.acquire(blocking=False):
            return

        try:
            target_state = state or self.snapshot.state
            profile = self.profile_manager.active
            self.mtu_tuner.apply_for_state(target_state.value, profile.mtu_targets())
            self.snapshot.active_mtu = self.mtu_tuner.current_mtu

            best_dns = select_fastest_dns()
            if best_dns and best_dns.server != self.snapshot.active_dns:
                if apply_dns(best_dns.server):
                    self.snapshot.active_dns = best_dns.server
                    self._record_event(f"DNS switched to {best_dns.server} ({best_dns.avg_ms}ms via {best_dns.method})")

            if target_state == HealthState.CRITICAL:
                paused = self.qos_guard.pause_background_updaters(profile.throttled_processes)
                if self.snapshot.sinr_db is not None and self.snapshot.sinr_db < config.SINR_CRITICAL_MAX_DB:
                    self.router.switch_band("B3")
                self._record_event(f"[{profile.name}] Critical safeguard active (MTU={self.snapshot.active_mtu}, paused={len(paused)})")
            elif target_state == HealthState.HEALTHY:
                if not profile.pause_immediately:
                    self.qos_guard.resume_all()
                self._record_event(f"[{profile.name}] Healthy profile active (MTU={self.snapshot.active_mtu})")
            else:
                self._record_event(f"[{profile.name}] Degraded tuning applied (MTU={self.snapshot.active_mtu})")

            self.snapshot.paused_count = len(self.qos_guard.paused_pids)
        finally:
            self._opt_lock.release()

    def set_auto_optimize(self, enabled: bool) -> None:
        self.snapshot.auto_optimize = enabled
        self._record_event(f"Auto-Optimize {'ON' if enabled else 'OFF'}")

    def set_priority_mode(self, enabled: bool, record_event: bool = True) -> None:
        self.snapshot.priority_mode = enabled
        if enabled:
            started = self.qos_guard.start_packet_prioritizer()
            if record_event:
                msg = "Gaming/Meeting Priority ON (DSCP EF)" if started else "Priority Mode requires Admin"
                self._record_event(msg)
        else:
            self.qos_guard.stop_packet_prioritizer()
            if record_event:
                self._record_event("Gaming/Meeting Priority OFF")

    def run_once(self) -> SystemSnapshot:
        """Execute one polling and decision cycle."""
        now = time.time()
        telemetry = self.router.get_telemetry()
        probe = probe_dns_server(config.DNS_SERVERS[0], count=1)
        dl_mbps, ul_mbps = self._measure_throughput_mbps()

        self.snapshot.rsrp_dbm = telemetry.rsrp_dbm if telemetry else None
        self.snapshot.sinr_db = telemetry.sinr_db if telemetry else None
        self.snapshot.band = telemetry.band if telemetry else "Offline"
        self.snapshot.ping_ms = probe.avg_ms
        self.snapshot.packet_loss_pct = probe.packet_loss_pct
        self.snapshot.download_mbps = dl_mbps
        self.snapshot.upload_mbps = ul_mbps
        self.snapshot.updated_at = now

        candidate = self.classify_state(telemetry, probe.packet_loss_pct)
        self._apply_hysteresis_and_act(candidate, now)

        if self.on_update:
            self.on_update(self.snapshot)
        return self.snapshot

    def start(self) -> None:
        """Start the background controller loop."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="ControllerLoop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop background tasks and restore default Windows network settings once."""
        self._stop_event.set()
        self.qos_guard.stop_packet_prioritizer()
        if not self._cleaned_up:
            self._cleaned_up = True
            restore_all(paused_pids=list(self.qos_guard.paused_pids))

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception as exc:
                logger.exception("Controller cycle error: %s", exc)
            self._stop_event.wait(config.ROUTER_POLL_INTERVAL_S)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    ctrl = NetworkController()
    print(ctrl.run_once())

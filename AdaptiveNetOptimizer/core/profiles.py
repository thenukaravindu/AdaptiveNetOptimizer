"""Config Profiles (Git-branch style instant settings presets)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

import config


@dataclass(frozen=True)
class NetworkProfile:
    """Immutable settings preset applied when checking out a profile."""

    name: str
    description: str
    mtu_healthy: int
    mtu_degraded: int
    mtu_critical: int
    priority_mode: bool
    priority_udp_ports: tuple[int, ...]
    throttled_processes: tuple[str, ...]
    pause_immediately: bool
    hysteresis_seconds: float
    cooldown_seconds: float
    preferred_dns: Optional[str] = None

    def mtu_targets(self) -> dict[str, int]:
        return {
            "Healthy": self.mtu_healthy,
            "Degraded": self.mtu_degraded,
            "Critical": self.mtu_critical,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "mtu_healthy": self.mtu_healthy,
            "mtu_degraded": self.mtu_degraded,
            "mtu_critical": self.mtu_critical,
            "priority_mode": self.priority_mode,
            "priority_udp_ports": list(self.priority_udp_ports),
            "pause_immediately": self.pause_immediately,
            "preferred_dns": self.preferred_dns,
        }


BUILTIN_PROFILES: dict[str, NetworkProfile] = {
    "Balanced": NetworkProfile(
        name="Balanced",
        description="Auto-adaptive baseline for general browsing",
        mtu_healthy=config.MTU_HEALTHY,
        mtu_degraded=config.MTU_DEGRADED,
        mtu_critical=config.MTU_CRITICAL,
        priority_mode=False,
        priority_udp_ports=config.PRIORITY_UDP_PORTS,
        throttled_processes=config.THROTTLED_PROCESS_NAMES,
        pause_immediately=False,
        hysteresis_seconds=config.HYSTERESIS_SECONDS,
        cooldown_seconds=config.ACTION_COOLDOWN_SECONDS,
        preferred_dns=None,
    ),
    "Gaming": NetworkProfile(
        name="Gaming",
        description="Low latency • DSCP EF on game ports • Pauses updaters",
        mtu_healthy=1440,
        mtu_degraded=1380,
        mtu_critical=1360,
        priority_mode=True,
        priority_udp_ports=(3074, 3478, 3479, 7777, 27015, 27036),
        throttled_processes=(
            "OneDrive.exe",
            "EpicGamesLauncher.exe",
            "Battle.net.exe",
            "steamwebhelper.exe",
        ),
        pause_immediately=True,
        hysteresis_seconds=10.0,
        cooldown_seconds=45.0,
        preferred_dns="1.1.1.1",
    ),
    "YouTube": NetworkProfile(
        name="YouTube",
        description="High throughput MTU 1500 • QUIC UDP 443 priority",
        mtu_healthy=1500,
        mtu_degraded=1460,
        mtu_critical=1400,
        priority_mode=True,
        priority_udp_ports=(443,),
        throttled_processes=(
            "OneDrive.exe",
            "steam.exe",
            "steamwebhelper.exe",
            "EpicGamesLauncher.exe",
            "Battle.net.exe",
        ),
        pause_immediately=True,
        hysteresis_seconds=15.0,
        cooldown_seconds=60.0,
        preferred_dns="8.8.8.8",
    ),
    "Work": NetworkProfile(
        name="Work",
        description="Zoom/Teams/Meet stability • Keeps OneDrive active",
        mtu_healthy=1480,
        mtu_degraded=1420,
        mtu_critical=1360,
        priority_mode=True,
        priority_udp_ports=(3478, 3479, 8801, 8802, 19302, 19305),
        throttled_processes=(
            "steam.exe",
            "steamwebhelper.exe",
            "EpicGamesLauncher.exe",
            "Battle.net.exe",
        ),
        pause_immediately=True,
        hysteresis_seconds=20.0,
        cooldown_seconds=60.0,
        preferred_dns=None,
    ),
}


class ProfileManager:
    """Manages active configuration profile switching like Git branches."""

    def __init__(self, initial_profile: str = "Balanced") -> None:
        self._profiles: dict[str, NetworkProfile] = dict(BUILTIN_PROFILES)
        self.active: NetworkProfile = self._profiles.get(
            initial_profile, self._profiles["Balanced"]
        )

    def list_profiles(self) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self._profiles.values()]

    def checkout(self, name: str) -> NetworkProfile:
        """Switch active profile immediately; raises KeyError if unknown."""
        for key, profile in self._profiles.items():
            if key.lower() == name.strip().lower():
                self.active = profile
                return profile
        raise KeyError(f"Unknown profile: {name}")

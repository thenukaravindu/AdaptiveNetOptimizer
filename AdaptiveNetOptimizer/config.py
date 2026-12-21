"""Central configuration for AdaptiveNetOptimizer."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def _load_dotenv() -> None:
    """Load key=value pairs from .env without overriding OS environment variables."""
    base = Path(__file__).resolve().parent
    for env_path in (base / ".env", base.parent / ".env"):
        if not env_path.is_file():
            continue
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()

# --- AI Copilot (Gemini API) ---
# Put GEMINI_API_KEY in .env (git-ignored) or set it here locally (do not commit real keys).
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()

# --- Router (ZLT S10) Settings ---
ROUTER_URL: str = os.getenv("ZLT_ROUTER_URL", "http://192.168.8.1")
ROUTER_USERNAME: str = os.getenv("ZLT_ROUTER_USER", "admin")
ROUTER_PASSWORD: str = os.getenv("ZLT_ROUTER_PASS", "")
ROUTER_POLL_INTERVAL_S: float = 5.0
ROUTER_REQUEST_TIMEOUT_S: float = 3.0
# Keep True until real ZLT S10 API endpoints are captured and wired in router_api.py
MOCK_ROUTER: bool = True

# --- Signal & Health State Thresholds ---
RSRP_HEALTHY_MIN_DBM: float = -95.0
RSRP_CRITICAL_MAX_DBM: float = -110.0

SINR_HEALTHY_MIN_DB: float = 5.0
SINR_CRITICAL_MAX_DB: float = 0.0

PACKET_LOSS_DEGRADED_PCT: float = 2.0
PACKET_LOSS_CRITICAL_PCT: float = 5.0

# --- State Machine Safeguards ---
HYSTERESIS_SECONDS: float = 15.0
ACTION_COOLDOWN_SECONDS: float = 60.0

# --- Dynamic DNS Settings ---
DNS_SERVERS: tuple[str, ...] = ("1.1.1.1", "8.8.8.8", "9.9.9.9")
PING_COUNT: int = 3
PING_TIMEOUT_MS: int = 1000

# --- Adaptive MTU Settings ---
# Leave None to auto-detect the active connected Windows network interface.
NETWORK_INTERFACE: Optional[str] = None
MTU_HEALTHY: int = 1500
MTU_DEGRADED: int = 1420
MTU_CRITICAL: int = 1360

# --- QoS & Background Process Guard ---
THROTTLED_PROCESS_NAMES: tuple[str, ...] = (
    "OneDrive.exe",
    "steam.exe",
    "steamwebhelper.exe",
    "EpicGamesLauncher.exe",
    "Battle.net.exe",
)

WHITELISTED_PROCESS_NAMES: tuple[str, ...] = (
    "System",
    "svchost.exe",
    "explorer.exe",
    "Zoom.exe",
    "Teams.exe",
    "ms-teams.exe",
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "python.exe",
)

# Common real-time voice/video/gaming ports (Zoom, Meet, WebRTC, etc.)
PRIORITY_UDP_PORTS: tuple[int, ...] = (
    3478,
    3479,
    8801,
    8802,
    19302,
    19305,
)
PRIORITY_TCP_PORTS: tuple[int, ...] = (
    443,
    8801,
    8802,
)

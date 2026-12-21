"""Module C: Adaptive MTU & TCP Tuner."""

from __future__ import annotations

import logging
import subprocess
from typing import Optional

import config
from utils.cleanup import detect_active_interface, is_admin

logger = logging.getLogger(__name__)


class TcpMtuTuner:
    """Manages dynamic IPv4 interface MTU changes via netsh."""

    def __init__(self, interface_name: Optional[str] = None) -> None:
        self.interface_name = interface_name
        self.current_mtu: Optional[int] = None

    def set_mtu(self, mtu: int) -> bool:
        """Apply a new IPv4 MTU to the active Windows interface."""
        iface = self.interface_name or detect_active_interface()
        if not iface:
            logger.warning("Cannot set MTU: no active interface detected.")
            return False
        if self.current_mtu == mtu:
            return True
        if not is_admin():
            logger.warning("Cannot set MTU=%d on '%s': Administrator privileges required.", mtu, iface)
            return False

        proc = subprocess.run(
            [
                "netsh",
                "interface",
                "ipv4",
                "set",
                "subinterface",
                iface,
                f"mtu={mtu}",
                "store=persistent",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode != 0:
            logger.error("Failed setting MTU=%d on '%s': %s", mtu, iface, proc.stderr or proc.stdout)
            return False

        self.current_mtu = mtu
        logger.info("Set MTU=%d on '%s'.", mtu, iface)
        return True

    def apply_for_state(
        self,
        state_name: str,
        mtu_targets: Optional[dict[str, int]] = None,
    ) -> bool:
        """Map connection health state name to target MTU."""
        targets = mtu_targets or {
            "Healthy": config.MTU_HEALTHY,
            "Degraded": config.MTU_DEGRADED,
            "Critical": config.MTU_CRITICAL,
        }
        target_mtu = targets.get(state_name, targets.get("Healthy", config.MTU_HEALTHY))
        return self.set_mtu(target_mtu)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print("Detected interface:", detect_active_interface())
    print("Is admin:", is_admin())

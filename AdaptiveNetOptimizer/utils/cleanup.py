"""Safe Windows network & process restoration utilities."""

from __future__ import annotations

import atexit
import ctypes
import logging
import subprocess
from typing import Iterable, Optional

import psutil

import config

logger = logging.getLogger(__name__)


def is_admin() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _run_netsh(args: list[str]) -> tuple[bool, str]:
    """Execute a netsh command and return (success, combined_output)."""
    cmd = ["netsh", *args]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        output = (result.stdout or result.stderr or "").strip()
        if result.returncode != 0:
            logger.warning("Command %s failed (%s): %s", cmd, result.returncode, output)
            return False, output
        return True, output
    except Exception as exc:
        logger.error("Failed executing %s: %s", cmd, exc)
        return False, str(exc)


def detect_active_interface() -> Optional[str]:
    """Detect the primary connected non-loopback Windows network interface name."""
    if config.NETWORK_INTERFACE:
        return config.NETWORK_INTERFACE

    ok, output = _run_netsh(["interface", "show", "interface"])
    if not ok:
        return None

    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("Admin State") or set(line) == {"-"}:
            continue
        # Format: <Admin State>  <State>  <Type>  <Interface Name>
        parts = line.split(maxsplit=3)
        if len(parts) == 4:
            _admin_state, conn_state, _if_type, if_name = parts
            if conn_state.lower() == "connected" and "loopback" not in if_name.lower():
                return if_name.strip()
    return None


def reset_mtu(interface_name: Optional[str] = None, mtu: int = config.MTU_HEALTHY) -> bool:
    """Restore IPv4 MTU on the target interface back to default (1500)."""
    iface = interface_name or detect_active_interface()
    if not iface:
        logger.warning("Cannot reset MTU: no active interface detected.")
        return False
    if not is_admin():
        logger.warning("Skipping MTU reset on '%s': Administrator privileges required.", iface)
        return False

    ok, _ = _run_netsh(
        [
            "interface",
            "ipv4",
            "set",
            "subinterface",
            iface,
            f"mtu={mtu}",
            "store=persistent",
        ]
    )
    if ok:
        logger.info("Restored MTU=%d on interface '%s'.", mtu, iface)
    return ok


def reset_dns_to_dhcp(interface_name: Optional[str] = None) -> bool:
    """Reset IPv4 DNS on the target interface back to automatic (DHCP)."""
    iface = interface_name or detect_active_interface()
    if not iface:
        logger.warning("Cannot reset DNS: no active interface detected.")
        return False
    if not is_admin():
        logger.warning("Skipping DNS reset on '%s': Administrator privileges required.", iface)
        return False

    ok, _ = _run_netsh(
        [
            "interface",
            "ip",
            "set",
            "dns",
            f"name={iface}",
            "source=dhcp",
        ]
    )
    if ok:
        logger.info("Restored automatic (DHCP) DNS on interface '%s'.", iface)
    return ok


def resume_processes(
    pids: Optional[Iterable[int]] = None,
    process_names: Optional[Iterable[str]] = None,
) -> list[int]:
    """Resume any processes suspended by QoS guard; returns resumed PIDs."""
    resumed: list[int] = []
    target_pids = set(pids or [])
    target_names = {name.lower() for name in (process_names or [])}

    for pid in target_pids:
        try:
            proc = psutil.Process(pid)
            proc.resume()
            resumed.append(pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess) as exc:
            logger.debug("Could not resume PID %s: %s", pid, exc)

    if target_names:
        for proc in psutil.process_iter(["pid", "name", "status"]):
            try:
                name = (proc.info.get("name") or "").lower()
                if name in target_names and proc.info.get("status") == psutil.STATUS_STOPPED:
                    proc.resume()
                    resumed.append(proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

    if resumed:
        logger.info("Resumed suspended processes: %s", resumed)
    return resumed


_cleanup_completed = False


def mark_cleanup_completed(completed: bool = True) -> None:
    """Prevent duplicate restoration runs during shutdown."""
    global _cleanup_completed
    _cleanup_completed = completed


def restore_all(
    interface_name: Optional[str] = None,
    paused_pids: Optional[Iterable[int]] = None,
) -> dict[str, bool]:
    """Restore default MTU, automatic DNS, and resume throttled processes."""
    global _cleanup_completed
    iface = interface_name or detect_active_interface()
    mtu_ok = reset_mtu(iface, config.MTU_HEALTHY)
    dns_ok = reset_dns_to_dhcp(iface)
    resume_processes(pids=paused_pids, process_names=config.THROTTLED_PROCESS_NAMES)
    _cleanup_completed = True
    return {"mtu_reset": mtu_ok, "dns_reset": dns_ok}


def register_cleanup(
    interface_name: Optional[str] = None,
    paused_pids_provider: Optional[object] = None,
) -> None:
    """Register atexit hook to restore network settings on application exit."""

    def _on_exit() -> None:
        if _cleanup_completed:
            return
        pids: Optional[Iterable[int]] = None
        if callable(paused_pids_provider):
            pids = paused_pids_provider()
        restore_all(interface_name=interface_name, paused_pids=pids)

    atexit.register(_on_exit)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print("Admin:", is_admin())
    print("Active interface:", detect_active_interface())
    print("Restore result:", restore_all())

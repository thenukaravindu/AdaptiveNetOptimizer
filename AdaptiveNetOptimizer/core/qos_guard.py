"""Module D: QoS Packet Prioritizer (DSCP EF) & Background Process Guard."""

from __future__ import annotations

import logging
import threading
from typing import Any, Iterable, Optional

import psutil

import config
from utils.cleanup import is_admin

logger = logging.getLogger(__name__)


class QoSGuard:
    """Suspends non-essential updaters and prioritizes real-time UDP traffic via PyDivert."""

    def __init__(self) -> None:
        self.paused_pids: set[int] = set()
        self.priority_udp_ports: tuple[int, ...] = config.PRIORITY_UDP_PORTS
        self._qos_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._handle: Optional[Any] = None

    def set_priority_ports(self, udp_ports: Iterable[int]) -> None:
        """Update prioritized UDP ports and restart PyDivert loop if running."""
        new_ports = tuple(sorted({int(p) for p in udp_ports}))
        if new_ports == self.priority_udp_ports:
            return
        self.priority_udp_ports = new_ports
        if self._qos_thread and self._qos_thread.is_alive():
            self.stop_packet_prioritizer()
            self._qos_thread.join(timeout=1.0)
            self.start_packet_prioritizer()

    def pause_background_updaters(
        self,
        target_names: Optional[Iterable[str]] = None,
    ) -> list[int]:
        """Suspend configured non-essential background processes safely."""
        source = target_names if target_names is not None else config.THROTTLED_PROCESS_NAMES
        targets = {name.lower() for name in source}
        whitelist = {name.lower() for name in config.WHITELISTED_PROCESS_NAMES}
        newly_paused: list[int] = []

        for proc in psutil.process_iter(["pid", "name", "status"]):
            try:
                name = proc.info.get("name") or ""
                lowered = name.lower()
                if lowered in whitelist or lowered not in targets:
                    continue
                if proc.info.get("status") == psutil.STATUS_STOPPED:
                    continue
                proc.suspend()
                self.paused_pids.add(proc.pid)
                newly_paused.append(proc.pid)
                logger.info("Paused background process %s (PID %d).", name, proc.pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        return newly_paused

    def resume_all(self) -> list[int]:
        """Resume all processes previously suspended by this guard."""
        resumed: list[int] = []
        for pid in list(self.paused_pids):
            try:
                psutil.Process(pid).resume()
                resumed.append(pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                pass
            finally:
                self.paused_pids.discard(pid)
        return resumed

    def _build_windivert_filter(self) -> str:
        """Filter real-time UDP ports (avoids intercepting general TCP 443 web traffic)."""
        udp_clauses = [f"udp.DstPort == {p} or udp.SrcPort == {p}" for p in self.priority_udp_ports]
        return " or ".join(udp_clauses) if udp_clauses else "false"

    def start_packet_prioritizer(self) -> bool:
        """Start background WinDivert packet loop (requires Administrator)."""
        if self._qos_thread and self._qos_thread.is_alive():
            return True
        if not is_admin():
            logger.warning("Cannot start PyDivert QoS loop: Administrator privileges required.")
            return False

        self._stop_event.clear()
        self._qos_thread = threading.Thread(
            target=self._packet_loop,
            name="QoSPacketLoop",
            daemon=True,
        )
        self._qos_thread.start()
        return True

    def stop_packet_prioritizer(self) -> None:
        """Signal the WinDivert packet loop to stop and close the handle cleanly."""
        self._stop_event.set()
        if self._handle is not None:
            try:
                self._handle.close()
            except Exception:
                pass
            self._handle = None

    def _packet_loop(self) -> None:
        """Mark real-time IPv4 UDP packets with DSCP EF (46) for QoS priority."""
        import pydivert

        win_filter = self._build_windivert_filter()
        logger.info("Starting PyDivert QoS loop (DSCP EF) with filter: %s", win_filter)
        try:
            with pydivert.WinDivert(win_filter) as handle:
                self._handle = handle
                for packet in handle:
                    if self._stop_event.is_set():
                        break
                    if packet.ipv4 is not None:
                        packet.ipv4.dscp = 46  # Expedited Forwarding (EF)
                        packet.recalculate_checksums()
                    handle.send(packet)
        except Exception as exc:
            if not self._stop_event.is_set():
                logger.error("PyDivert QoS loop stopped with error: %s", exc)
        finally:
            self._handle = None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    guard = QoSGuard()
    print("WinDivert filter:", guard._build_windivert_filter())

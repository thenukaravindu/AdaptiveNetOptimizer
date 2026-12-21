"""Module B: Hybrid Dynamic DNS Latency Probe (ICMP + TCP-53 Fallback) & Switcher."""

from __future__ import annotations

import logging
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Optional

import config
from utils.cleanup import detect_active_interface, is_admin

logger = logging.getLogger(__name__)

_AVG_LATENCY_RE = re.compile(r"Average\s*=\s*(\d+)\s*ms", re.IGNORECASE)
_LOSS_PCT_RE = re.compile(r"\((\d+)%\s*loss\)", re.IGNORECASE)


@dataclass
class DnsProbeResult:
    """Latency measurement for a single DNS resolver."""

    server: str
    avg_ms: Optional[float]
    packet_loss_pct: float
    method: str = "icmp"


def _probe_tcp_53(server: str, timeout_s: float = 1.0) -> Optional[float]:
    """Measure TCP handshake latency to port 53 when ICMP ping is blocked."""
    start = time.perf_counter()
    try:
        with socket.create_connection((server, 53), timeout=timeout_s):
            return round((time.perf_counter() - start) * 1000.0, 1)
    except OSError:
        return None


def probe_dns_server(
    server: str,
    count: int = config.PING_COUNT,
    timeout_ms: int = config.PING_TIMEOUT_MS,
) -> DnsProbeResult:
    """Ping a DNS server; fall back to TCP port 53 connect if ICMP is blocked."""
    try:
        proc = subprocess.run(
            ["ping", "-n", str(count), "-w", str(timeout_ms), server],
            capture_output=True,
            text=True,
            timeout=max(5, count * 2),
            check=False,
        )
        output = proc.stdout or ""
        loss_match = _LOSS_PCT_RE.search(output)
        loss_pct = float(loss_match.group(1)) if loss_match else 100.0
        avg_match = _AVG_LATENCY_RE.search(output)
        avg_ms = float(avg_match.group(1)) if avg_match else None
        if avg_ms is not None and loss_pct < 100.0:
            return DnsProbeResult(server=server, avg_ms=avg_ms, packet_loss_pct=loss_pct, method="icmp")
    except Exception as exc:
        logger.warning("ICMP probe failed for %s: %s", server, exc)

    tcp_ms = _probe_tcp_53(server, timeout_s=max(0.5, timeout_ms / 1000.0))
    if tcp_ms is not None:
        return DnsProbeResult(server=server, avg_ms=tcp_ms, packet_loss_pct=0.0, method="tcp-53")

    return DnsProbeResult(server=server, avg_ms=None, packet_loss_pct=100.0, method="unreachable")


def select_fastest_dns(
    servers: tuple[str, ...] = config.DNS_SERVERS,
) -> Optional[DnsProbeResult]:
    """Probe configured DNS servers in parallel and return the lowest-latency one."""
    with ThreadPoolExecutor(max_workers=max(1, len(servers))) as pool:
        results = list(pool.map(lambda ip: probe_dns_server(ip, count=1), servers))
    reachable = [r for r in results if r.avg_ms is not None and r.packet_loss_pct < 100.0]
    if not reachable:
        return None
    return min(reachable, key=lambda r: (r.packet_loss_pct, r.avg_ms or float("inf")))


def apply_dns(dns_ip: str, interface_name: Optional[str] = None) -> bool:
    """Set primary IPv4 DNS on the active Windows network interface via netsh."""
    iface = interface_name or detect_active_interface()
    if not iface:
        logger.warning("Cannot apply DNS: no active interface detected.")
        return False
    if not is_admin():
        logger.warning("Cannot apply DNS on '%s': Administrator privileges required.", iface)
        return False

    proc = subprocess.run(
        ["netsh", "interface", "ip", "set", "dns", f"name={iface}", "static", dns_ip],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if proc.returncode != 0:
        logger.error("Failed setting DNS %s on '%s': %s", dns_ip, iface, proc.stderr or proc.stdout)
        return False
    logger.info("Applied DNS %s on '%s'.", dns_ip, iface)
    return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print("Fastest DNS:", select_fastest_dns())

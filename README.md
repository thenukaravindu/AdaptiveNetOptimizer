# AdaptiveNetOptimizer

Windows network optimization tool built for 4G/LTE connections (ZLT S10 router telemetry + OS-level DNS, MTU, and QoS tuning) with a PyWebView HTML/CSS/JS dashboard and System Tray support.

## Features
- **Router Telemetry Poller (`core/router_api.py`)**: Polls RSRP/SINR and switches LTE bands (currently includes `MOCK_ROUTER` simulation mode).
- **Hybrid Smart DNS (`core/smart_dns.py`)**: Measures `1.1.1.1`, `8.8.8.8`, and `9.9.9.9` via ICMP ping with TCP port-53 fallback and applies the lowest-latency DNS via `netsh`.
- **Adaptive MTU Tuner (`core/tcp_mtu.py`)**: Adjusts IPv4 interface MTU (`1500` Healthy / `1420` Degraded / `1360` Critical).
- **QoS & Process Guard (`core/qos_guard.py`)**: Suspends configured background updaters via `psutil` and tags real-time UDP packets with DSCP EF (`46`) using `PyDivert`.
- **Decision Engine & Cleanup (`core/controller.py`, `utils/cleanup.py`)**: `Healthy` / `Degraded` / `Critical` state machine with 15s hysteresis, 60s cooldown, and automatic restoration of default MTU, DHCP DNS, and paused processes on exit.
- **Desktop UI & Tray (`ui/dashboard.py`, `ui/web/`)**: Offline-capable dark glassmorphic HTML/CSS/JS dashboard hosted in `PyWebView` with `pystray` system tray minimize/restore/exit.

## Setup & Run (Administrator Required)
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run from an **Administrator** PowerShell terminal:
```powershell
.\venv\Scripts\python.exe AdaptiveNetOptimizer\main.py
```

## Packaging (`.exe`)
```powershell
.\venv\Scripts\pyinstaller.exe --onefile --uac-admin --name NetOptimizer --add-data "AdaptiveNetOptimizer\ui\web;ui/web" AdaptiveNetOptimizer\main.py
```

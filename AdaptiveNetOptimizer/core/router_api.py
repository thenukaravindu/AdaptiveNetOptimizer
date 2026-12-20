"""Module A: ZLT S10 Router Telemetry Poller & Band Switcher."""

from __future__ import annotations

import logging
import random
from dataclasses import dataclass
from typing import Optional

import requests

import config

logger = logging.getLogger(__name__)


@dataclass
class RouterTelemetry:
    """Signal metrics polled from the ZLT S10 router."""

    rsrp_dbm: float
    sinr_db: float
    band: str = "Unknown"
    connected: bool = True
    is_mock: bool = False


class RouterAPI:
    """Client for polling RSRP/SINR and switching LTE bands on a ZLT S10 router."""

    def __init__(
        self,
        base_url: str = config.ROUTER_URL,
        username: str = config.ROUTER_USERNAME,
        password: str = config.ROUTER_PASSWORD,
        mock_mode: bool = config.MOCK_ROUTER,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.mock_mode = mock_mode
        self.session = requests.Session()
        self._logged_in = False

    def login(self) -> bool:
        """Authenticate against 192.168.8.1.

        TODO: Replace placeholder endpoint/payload with exact ZLT S10 login
        request captured from browser DevTools (Network tab).
        """
        if self.mock_mode:
            self._logged_in = True
            return True

        try:
            # Placeholder: ZLT S10 firmware variants typically expose a CGI/JSON login endpoint.
            resp = self.session.post(
                f"{self.base_url}/goform/goform_set_cmd_process",
                data={
                    "goformId": "LOGIN",
                    "username": self.username,
                    "password": self.password,
                },
                timeout=config.ROUTER_REQUEST_TIMEOUT_S,
            )
            self._logged_in = resp.ok
            return self._logged_in
        except requests.RequestException as exc:
            logger.error("Router login failed: %s", exc)
            self._logged_in = False
            return False

    def get_telemetry(self) -> Optional[RouterTelemetry]:
        """Fetch live RSRP and SINR values from the router."""
        if self.mock_mode:
            return RouterTelemetry(
                rsrp_dbm=round(random.uniform(-116.0, -88.0), 1),
                sinr_db=round(random.uniform(-3.0, 12.0), 1),
                band="B3",
                connected=True,
                is_mock=True,
            )

        if not self._logged_in and not self.login():
            return None

        try:
            # TODO: Replace with exact ZLT S10 signal telemetry endpoint & JSON keys.
            resp = self.session.get(
                f"{self.base_url}/goform/goform_get_cmd_process",
                params={"cmd": "lte_rsrp,lte_sinr,lte_band"},
                timeout=config.ROUTER_REQUEST_TIMEOUT_S,
            )
            resp.raise_for_status()
            payload = resp.json()
            return RouterTelemetry(
                rsrp_dbm=float(payload["lte_rsrp"]),
                sinr_db=float(payload["lte_sinr"]),
                band=str(payload.get("lte_band", "Unknown")),
                connected=True,
                is_mock=False,
            )
        except Exception as exc:
            logger.warning("Failed polling router telemetry: %s", exc)
            self._logged_in = False
            return None

    def switch_band(self, target_band: str) -> bool:
        """Switch LTE band on the router when SINR < 0 persists.

        TODO: Replace with exact ZLT S10 band-lock payload captured from DevTools.
        """
        if self.mock_mode:
            logger.info("[MOCK] Switched router band to %s", target_band)
            return True

        if not self._logged_in and not self.login():
            return False

        try:
            resp = self.session.post(
                f"{self.base_url}/goform/goform_set_cmd_process",
                data={"goformId": "SET_LTE_BAND", "band": target_band},
                timeout=config.ROUTER_REQUEST_TIMEOUT_S,
            )
            return resp.ok
        except requests.RequestException as exc:
            logger.error("Band switch failed: %s", exc)
            return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    api = RouterAPI()
    print("Telemetry:", api.get_telemetry())

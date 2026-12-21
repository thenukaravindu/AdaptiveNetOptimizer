"""Hybrid AI Network Copilot: Gemini / OpenAI tool-calling with offline fallback."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any, Optional

import requests

import config

if TYPE_CHECKING:
    from core.controller import NetworkController

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are the AdaptiveNetOptimizer AI Copilot embedded in a Windows 4G/LTE network optimizer. "
    "Be concise, practical, and friendly (avoid unnecessary jargon unless explaining metrics). "
    "Always inspect the live telemetry JSON provided and call tools whenever the user asks to "
    "optimize, switch modes/profiles (Balanced, Gaming, YouTube, Work), toggle priority, or fix lag. "
    "After executing tools, summarize what changed and explain any signal bottlenecks clearly."
)

_TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "checkout_profile",
        "description": "Switch the active network optimization profile immediately.",
        "parameters": {
            "type": "object",
            "properties": {
                "profile_name": {
                    "type": "string",
                    "enum": ["Balanced", "Gaming", "YouTube", "Work"],
                    "description": "Target profile preset.",
                }
            },
            "required": ["profile_name"],
        },
    },
    {
        "name": "boost_now",
        "description": "Run immediate DNS latency benchmark + MTU tuning + profile safeguards.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "set_priority_mode",
        "description": "Enable or disable PyDivert DSCP EF real-time UDP packet prioritization.",
        "parameters": {
            "type": "object",
            "properties": {"enabled": {"type": "boolean"}},
            "required": ["enabled"],
        },
    },
    {
        "name": "set_auto_optimize",
        "description": "Enable or disable automatic signal-based state optimization.",
        "parameters": {
            "type": "object",
            "properties": {"enabled": {"type": "boolean"}},
            "required": ["enabled"],
        },
    },
]


class HybridAIAgent:
    """Provides Gemini API tool-calling with deterministic offline fallback."""

    def __init__(self, controller: "NetworkController") -> None:
        self.controller = controller
        self.gemini_key: str = config.GEMINI_API_KEY
        self.gemini_model: str = config.GEMINI_MODEL
        self._history: list[dict[str, str]] = []

    def active_provider(self) -> str:
        return "gemini" if self.gemini_key else "offline"

    def _execute_tool(self, name: str, args: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Execute a controller action and return (action_label, result_payload)."""
        if name == "checkout_profile":
            profile_name = str(args.get("profile_name", "Balanced"))
            self.controller.checkout_profile(profile_name)
            return f"Profile -> {profile_name}", self.controller.get_snapshot_dict()

        if name == "boost_now":
            self.controller.trigger_optimization()
            return "Boost Now executed", self.controller.get_snapshot_dict()

        if name == "set_priority_mode":
            enabled = bool(args.get("enabled", True))
            self.controller.set_priority_mode(enabled)
            return f"Priority {'ON' if enabled else 'OFF'}", self.controller.get_snapshot_dict()

        if name == "set_auto_optimize":
            enabled = bool(args.get("enabled", True))
            self.controller.set_auto_optimize(enabled)
            return f"Auto-Optimize {'ON' if enabled else 'OFF'}", self.controller.get_snapshot_dict()

        return f"Unknown tool: {name}", {"error": "unknown_tool"}

    def _telemetry_summary(self) -> dict[str, Any]:
        s = self.controller.get_snapshot_dict()
        return {
            "state": s["state"],
            "active_profile": s["active_profile"],
            "rsrp_dbm": s["rsrp_dbm"],
            "sinr_db": s["sinr_db"],
            "band": s["band"],
            "ping_ms": s["ping_ms"],
            "packet_loss_pct": s["packet_loss_pct"],
            "download_mbps": s["download_mbps"],
            "upload_mbps": s["upload_mbps"],
            "active_dns": s["active_dns"],
            "active_mtu": s["active_mtu"],
            "priority_mode": s["priority_mode"],
            "auto_optimize": s["auto_optimize"],
            "paused_apps": s["paused_count"],
            "is_admin": s["is_admin"],
            "is_mock": s["is_mock"],
        }

    def ask(self, message: str) -> dict[str, Any]:
        """Process a user prompt using Gemini/OpenAI if available, else offline engine."""
        text = (message or "").strip()
        if not text:
            return {
                "reply": "Ask me anything — e.g. 'Optimize for gaming', 'Fix my lag', or 'Explain my signal'.",
                "actions": [],
                "mode": self.active_provider(),
                "snapshot": self.controller.get_snapshot_dict(),
            }

        if self.active_provider() == "gemini":
            try:
                reply, actions = self._ask_gemini(text)
                self._append_history(text, reply)
                return {
                    "reply": reply,
                    "actions": actions,
                    "mode": "gemini",
                    "snapshot": self.controller.get_snapshot_dict(),
                }
            except Exception as exc:
                logger.warning("Gemini API failed, falling back to offline agent: %s", exc)
                reason = str(exc) or type(exc).__name__
                if self.gemini_key:
                    reason = reason.replace(self.gemini_key, "***")
                return self._offline_response(text, fallback_reason=f"Gemini error: {reason[:120]}")

        return self._offline_response(text)

    def _append_history(self, user_msg: str, reply: str) -> None:
        self._history.append({"role": "user", "text": user_msg})
        self._history.append({"role": "assistant", "text": reply})
        if len(self._history) > 8:
            self._history = self._history[-8:]

    def _discover_flash_model(self, excluded_model: str) -> Optional[str]:
        """Query Gemini /v1beta/models to pick a supported Flash model automatically."""
        resp = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": self.gemini_key},
            timeout=(5, 8),
        )
        if not resp.ok:
            return None
        blocked_tokens = ("image", "tts", "audio", "live", "robotics", "computer", "embedding")
        candidates: list[str] = []
        for m in resp.json().get("models", []):
            raw_name = m.get("name", "")
            model_id = raw_name.removeprefix("models/")
            methods = m.get("supportedGenerationMethods") or []
            lowered = model_id.lower()
            if (
                "generateContent" in methods
                and "gemini" in lowered
                and "flash" in lowered
                and model_id != excluded_model
                and not any(tok in lowered for tok in blocked_tokens)
            ):
                candidates.append(model_id)
        if not candidates:
            return None
        stable = [c for c in candidates if "exp" not in c.lower() and "preview" not in c.lower()]
        pool = stable or candidates
        pool.sort(reverse=True)
        return pool[0]

    def _ask_gemini(self, user_msg: str) -> tuple[str, list[str]]:
        headers = {"x-goog-api-key": self.gemini_key, "Content-Type": "application/json"}
        telemetry_json = json.dumps(self._telemetry_summary())

        contents: list[dict[str, Any]] = []
        for turn in self._history[-4:]:
            role = "user" if turn["role"] == "user" else "model"
            contents.append({"role": role, "parts": [{"text": turn["text"]}]})
        contents.append(
            {
                "role": "user",
                "parts": [{"text": f"Live telemetry: {telemetry_json}\n\nUser request: {user_msg}"}],
            }
        )

        gemini_decls = []
        for t in _TOOL_SPECS:
            decl: dict[str, Any] = {
                "name": t["name"],
                "description": t["description"],
            }
            props = t["parameters"].get("properties")
            if props:
                params: dict[str, Any] = {
                    "type": "OBJECT",
                    "properties": {
                        k: {
                            "type": v["type"].upper(),
                            **{k2: v2 for k2, v2 in v.items() if k2 != "type"},
                        }
                        for k, v in props.items()
                    },
                }
                if "required" in t["parameters"]:
                    params["required"] = t["parameters"]["required"]
                decl["parameters"] = params
            gemini_decls.append(decl)

        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": contents,
            "tools": [{"functionDeclarations": gemini_decls}],
        }
        if "2.5" in self.gemini_model:
            payload["generationConfig"] = {"thinkingConfig": {"thinkingBudget": 0}}

        actions: list[str] = []
        retried_404 = False
        step = 0
        while step < 2:
            url = (
                f"https://generativelanguage.googleapis.com/v1beta/models/"
                f"{self.gemini_model}:generateContent"
            )
            resp = requests.post(url, headers=headers, json=payload, timeout=(5, 10))
            if resp.status_code == 404 and not retried_404:
                retried_404 = True
                discovered = self._discover_flash_model(self.gemini_model)
                if discovered:
                    logger.info("Switching Gemini model %s -> %s", self.gemini_model, discovered)
                    self.gemini_model = discovered
                    if "2.5" not in discovered:
                        payload.pop("generationConfig", None)
                    continue
            if not resp.ok:
                err_msg = resp.text
                try:
                    err_msg = resp.json().get("error", {}).get("message", resp.text)
                except Exception:
                    pass
                raise RuntimeError(f"HTTP {resp.status_code}: {err_msg}")
            step += 1
            data = resp.json()
            candidate = data["candidates"][0]["content"]
            parts = candidate.get("parts", [])

            fn_calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not fn_calls:
                text_parts = [p.get("text", "") for p in parts if "text" in p]
                return ("\n".join(text_parts).strip() or "Done."), actions

            contents.append(candidate)
            response_parts = []
            for call in fn_calls:
                label, result = self._execute_tool(call["name"], call.get("args") or {})
                actions.append(label)
                response_parts.append(
                    {"functionResponse": {"name": call["name"], "response": {"result": result}}}
                )
            contents.append({"role": "user", "parts": response_parts})
            payload["contents"] = contents

        return "Optimization updated.", actions

    def _offline_response(self, user_msg: str, fallback_reason: str = "") -> dict[str, Any]:
        """Deterministic intent router + signal diagnostics when offline or unkeyed."""
        q = user_msg.lower()
        actions: list[str] = []
        notes: list[str] = []

        if any(k in q for k in ("game", "gaming", "valorant", "cs2", "pubg", "apex", "fortnite")):
            label, _ = self._execute_tool("checkout_profile", {"profile_name": "Gaming"})
            actions.append(label)
            notes.append(
                "Switched to Gaming profile: DSCP EF priority enabled on gaming UDP ports, "
                "DNS set to 1.1.1.1, MTU tuned to 1440, and background updaters paused."
            )
        elif any(k in q for k in ("youtube", "stream", "video", "4k", "netflix", "buffer")):
            label, _ = self._execute_tool("checkout_profile", {"profile_name": "YouTube"})
            actions.append(label)
            notes.append(
                "Switched to YouTube profile: MTU 1500 for larger video chunks, QUIC UDP 443 "
                "prioritized, DNS set to 8.8.8.8, and game updaters paused."
            )
        elif any(k in q for k in ("work", "zoom", "teams", "meet", "call", "office", "meeting")):
            label, _ = self._execute_tool("checkout_profile", {"profile_name": "Work"})
            actions.append(label)
            label_b, _ = self._execute_tool("boost_now", {})
            actions.append(label_b)
            notes.append(
                "Switched to Work profile and probed fastest DNS: Zoom/Teams/Meet UDP ports "
                "prioritized while keeping OneDrive active."
            )
        elif any(k in q for k in ("balanced", "default", "normal", "reset")):
            label, _ = self._execute_tool("checkout_profile", {"profile_name": "Balanced"})
            actions.append(label)
            notes.append("Restored Balanced profile with default auto-adaptive thresholds.")
        elif any(k in q for k in ("fix", "lag", "boost", "fast", "speed", "slow", "optimize")):
            label, _ = self._execute_tool("boost_now", {})
            actions.append(label)
            if not self.controller.snapshot.priority_mode:
                p_label, _ = self._execute_tool("set_priority_mode", {"enabled": True})
                actions.append(p_label)
            notes.append("Ran immediate DNS + MTU optimization and enabled UDP priority mode.")

        diag = self._build_diagnostic_text()
        if notes:
            reply = f"{' '.join(notes)}\n\n{diag}"
        else:
            reply = diag

        if fallback_reason:
            reply = f"[{fallback_reason} — using Offline Engine]\n{reply}"

        return {
            "reply": reply,
            "actions": actions,
            "mode": "offline",
            "snapshot": self.controller.get_snapshot_dict(),
        }

    def _build_diagnostic_text(self) -> str:
        t = self._telemetry_summary()
        issues: list[str] = []
        if t["rsrp_dbm"] is not None and t["rsrp_dbm"] <= -110:
            issues.append(f"weak LTE signal (RSRP {t['rsrp_dbm']} dBm)")
        if t["sinr_db"] is not None and t["sinr_db"] <= 0:
            issues.append(f"high signal noise (SINR {t['sinr_db']} dB)")
        if t["packet_loss_pct"] >= 2:
            issues.append(f"packet loss at {t['packet_loss_pct']:.0f}%")
        if t["ping_ms"] is not None and t["ping_ms"] > 80:
            issues.append(f"elevated latency ({t['ping_ms']:.0f} ms)")
        if not t["is_admin"]:
            issues.append("not running as Admin (DNS/MTU/PyDivert changes restricted)")

        status_line = (
            f"Current Status: {t['state']} | Profile: {t['active_profile']} | "
            f"Ping: {t['ping_ms'] if t['ping_ms'] is not None else '--'} ms | "
            f"DNS: {t['active_dns'] or 'Auto'} | MTU: {t['active_mtu'] or 1500}."
        )
        if issues:
            return f"{status_line}\nDetected bottlenecks: {', '.join(issues)}."
        return f"{status_line}\nConnection looks clean right now."

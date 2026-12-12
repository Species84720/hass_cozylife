"""CozyLife local TCP device driver."""

from __future__ import annotations

import json
import socket
import threading
import time
from typing import Any, BinaryIO

_PORT = 5555
_TIMEOUT = 3
_CACHE_TTL = 8
_MAX_FRAME = 16384

CMD_INFO = 0
CMD_QUERY = 2
CMD_SET = 3

DP_CURRENT = 27  # mA
DP_POWER = 28  # W
DP_VOLTAGE = 29  # V
DP_TOTAL_ENERGY = 42  # Wh
_METER_DPIDS = (DP_CURRENT, DP_POWER, DP_VOLTAGE, DP_TOTAL_ENERGY)


class CozyLifeDeviceError(Exception):
    """The device did not complete a request."""


class _UnsupportedAttribute(CozyLifeDeviceError):
    """At least one requested data point is unsupported."""


class CozyLifeDevice:
    """One CozyLife device, sharing a status cache between its entities."""

    def __init__(self, ip: str) -> None:
        self.ip = ip
        self.did = ""
        self.pid = ""
        self.dmn = ""
        self.dpid: list[int] = []

        self._lock = threading.Lock()
        self._state: dict[str, Any] = {}
        self._cache_time = float("-inf")
        self._last_sequence = 0

    def query(self) -> dict[str, Any]:
        with self._lock:
            return self._query()

    def query_cached(self) -> dict[str, Any]:
        with self._lock:
            if time.monotonic() - self._cache_time < _CACHE_TTL:
                return dict(self._state)
            return self._query()

    def _query(self) -> dict[str, Any]:
        self._cache_time = float("-inf")
        with socket.create_connection((self.ip, _PORT), _TIMEOUT) as sock:
            with sock.makefile("rb") as stream:
                self._identify(sock, stream)
                state = self._query_attributes(sock, stream, [0])
                # Some plugs leave current and voltage out of the default
                # response even while returning active power and added energy.
                if set(state) & {"26", *(str(dpid) for dpid in _METER_DPIDS)}:
                    missing = [dpid for dpid in _METER_DPIDS if str(dpid) not in state]
                    state.update(self._query_meter(sock, stream, missing))

        self.dpid = [int(key) for key in state if key.isdecimal() and key != "0"]
        self._state = state
        self._cache_time = time.monotonic()
        return dict(state)

    def apply_state(self, dp: dict) -> None:
        data = {str(key): value for key, value in dp.items()}
        attrs = [int(key) for key in data]
        with self._lock:
            self._cache_time = float("-inf")
            with socket.create_connection((self.ip, _PORT), _TIMEOUT) as sock:
                with sock.makefile("rb") as stream:
                    self._identify(sock, stream)
                    self._request(sock, stream, CMD_SET, {"attr": attrs, "data": data})
                    if "1" in data:
                        actual = self._query_attributes(sock, stream, [1])
                        if actual.get("1") != data["1"]:
                            raise CozyLifeDeviceError("Device did not confirm the requested switch state")

    def _identify(self, sock: socket.socket, stream: BinaryIO) -> None:
        info = self._request(sock, stream, CMD_INFO, {})
        did = info.get("did")
        if not isinstance(did, str) or not did:
            raise CozyLifeDeviceError("Device returned no identifier")
        if self.did and self.did != did:
            raise CozyLifeDeviceError("A different device is using the configured IP address")
        self.did = did
        self.pid = info.get("pid") or ""
        self.dmn = info.get("dmn") or f"CozyLife {self.pid or self.ip}"

    def _query_attributes(
        self, sock: socket.socket, stream: BinaryIO, attrs: list[int]
    ) -> dict[str, Any]:
        result = self._request(sock, stream, CMD_QUERY, {"attr": attrs})
        data = result.get("data")
        if not isinstance(data, dict):
            raise CozyLifeDeviceError("Device returned no status data")
        return data

    def _query_meter(
        self, sock: socket.socket, stream: BinaryIO, attrs: list[int]
    ) -> dict[str, Any]:
        if not attrs:
            return {}
        try:
            return self._query_attributes(sock, stream, attrs)
        except _UnsupportedAttribute:
            if len(attrs) == 1:
                return {}

        # A single unsupported DPID can cause rejection of the entire request.
        data = {}
        for dpid in attrs:
            try:
                data.update(self._query_attributes(sock, stream, [dpid]))
            except _UnsupportedAttribute:
                continue
        return data

    def _request(
        self, sock: socket.socket, stream: BinaryIO, cmd: int, msg: dict
    ) -> dict[str, Any]:
        self._last_sequence = max(time.time_ns() // 1_000_000, self._last_sequence + 1)
        sn = str(self._last_sequence)
        packet = json.dumps(
            {"msg": msg, "pv": 0, "cmd": cmd, "sn": sn}, separators=(",", ":")
        )
        sock.sendall(packet.encode() + b"\r\n")

        deadline = time.monotonic() + _TIMEOUT
        while (remaining := deadline - time.monotonic()) > 0:
            sock.settimeout(remaining)
            line = stream.readline(_MAX_FRAME + 1)
            if not line or len(line) > _MAX_FRAME:
                raise CozyLifeDeviceError("Connection closed or invalid response length")
            try:
                response = json.loads(line)
            except ValueError:
                continue
            if not isinstance(response, dict) or str(response.get("sn")) != sn:
                continue  # Ignore unsolicited status and replies to other requests.
            result = response.get("res", 0)
            if result == 2 and cmd == CMD_QUERY and msg["attr"] != [0]:
                raise _UnsupportedAttribute("Device rejected the requested data points")
            if result != 0:
                raise CozyLifeDeviceError(f"Device rejected command {cmd} ({result})")
            payload = response.get("msg", {})
            if isinstance(payload, dict):
                return payload
            raise CozyLifeDeviceError("Invalid response payload")
        raise CozyLifeDeviceError("Timed out waiting for the device response")

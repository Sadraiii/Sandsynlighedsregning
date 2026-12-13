"""Offline guarantee: block outbound network access from the backend process.

The app must work with no internet during the exam. Installing this guard makes
any accidental network call (a library phoning home, a stray URL fetch) fail
loudly instead of hanging, and the self-check reports that it is active.
Only loopback addresses are allowed, which the local UI needs.
"""
from __future__ import annotations

import ipaddress
import socket
from typing import Any

_original_connect = socket.socket.connect
_installed = False


class NetworkBlocked(RuntimeError):
    pass


def _is_loopback(address: Any) -> bool:
    if isinstance(address, (str, bytes)):  # AF_UNIX path
        return True
    host = address[0] if isinstance(address, tuple) else address
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _guarded_connect(self: socket.socket, address: Any) -> None:
    if not _is_loopback(address):
        raise NetworkBlocked(f"outbound connection to {address!r} blocked: app runs offline")
    _original_connect(self, address)


def install() -> None:
    global _installed
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]
    _installed = True


def uninstall() -> None:
    global _installed
    socket.socket.connect = _original_connect  # type: ignore[method-assign]
    _installed = False


def is_installed() -> bool:
    return _installed

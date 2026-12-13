"""Offline guarantee: block outbound network access from the backend process.

The app must work with no internet during the exam. Installing this guard makes
any accidental network call (a library phoning home, a stray URL fetch) fail
loudly instead of hanging, and the self-check reports that it is active.
Only loopback addresses are allowed, which the local UI needs.

What is patched while the guard is installed:

- ``socket.socket.connect`` / ``connect_ex`` / ``sendto`` to a non-loopback address
- ``socket.create_connection`` to a non-local host
- ``socket.getaddrinfo`` / ``gethostbyname`` / ``gethostbyname_ex`` for a non-local
  host name (``localhost``, ``127.x`` and ``::1`` still resolve)

It also sets environment variables that tell common libraries not to phone home
(Hugging Face, telemetry) and to bypass any proxy for loopback. Every blocked
attempt is counted and the last few targets are kept in memory so the UI can
show "N network attempts blocked". ``uninstall()`` restores everything.
"""
from __future__ import annotations

import ipaddress
import os
import socket
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any

#: Environment variables set while the guard is installed.
OFFLINE_ENV: dict[str, str] = {
    "HF_HUB_OFFLINE": "1",
    "TRANSFORMERS_OFFLINE": "1",
    "HF_DATASETS_OFFLINE": "1",
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "DO_NOT_TRACK": "1",
    "NO_PROXY": "localhost,127.0.0.1,::1",
    "no_proxy": "localhost,127.0.0.1,::1",
}

RECENT_LIMIT = 10

_lock = threading.Lock()
_installed = False
_originals: dict[str, Any] = {}
_saved_env: dict[str, str | None] = {}
_blocked_count = 0
_recent: deque[dict[str, str]] = deque(maxlen=RECENT_LIMIT)


class NetworkBlocked(RuntimeError):
    pass


def _host_is_local(host: Any) -> bool:
    """True for loopback/unspecified hosts and the ``localhost`` names."""
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip().rstrip(".").lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host in ("", "localhost") or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_unspecified


def _is_loopback(address: Any) -> bool:
    """True when a socket address may be connected to while offline."""
    if isinstance(address, (str, bytes)):  # AF_UNIX path
        return True
    host = address[0] if isinstance(address, tuple) else address
    if host in ("localhost", ""):
        return True
    try:
        ip = ipaddress.ip_address(str(host).split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _block(kind: str, target: Any) -> NetworkBlocked:
    global _blocked_count
    text = repr(target)
    with _lock:
        _blocked_count += 1
        _recent.append({"kind": kind, "target": text[:200],
                        "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    return NetworkBlocked(f"{kind} to {text} blocked: app runs offline")


def _guarded_connect(self: socket.socket, address: Any) -> None:
    if not _is_loopback(address):
        raise _block("connect", address)
    _originals["connect"](self, address)


def _guarded_connect_ex(self: socket.socket, address: Any) -> int:
    if not _is_loopback(address):
        raise _block("connect_ex", address)
    return int(_originals["connect_ex"](self, address))


def _guarded_sendto(self: socket.socket, data: Any, *args: Any) -> int:
    address = args[-1] if args else None
    if address is not None and not _is_loopback(address):
        raise _block("sendto", address)
    return int(_originals["sendto"](self, data, *args))


def _guarded_create_connection(address: Any, *args: Any, **kwargs: Any) -> socket.socket:
    host = address[0] if isinstance(address, tuple) else address
    if not _host_is_local(host):
        raise _block("create_connection", address)
    return _originals["create_connection"](address, *args, **kwargs)


def _guarded_getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
    if not _host_is_local(host):
        raise _block("getaddrinfo", host)
    return _originals["getaddrinfo"](host, *args, **kwargs)


def _guarded_gethostbyname(host: Any) -> str:
    if not _host_is_local(host):
        raise _block("gethostbyname", host)
    return str(_originals["gethostbyname"](host))


def _guarded_gethostbyname_ex(host: Any) -> Any:
    if not _host_is_local(host):
        raise _block("gethostbyname_ex", host)
    return _originals["gethostbyname_ex"](host)


_SOCKET_METHODS = {"connect": _guarded_connect, "connect_ex": _guarded_connect_ex, "sendto": _guarded_sendto}
_MODULE_FUNCS = {
    "create_connection": _guarded_create_connection,
    "getaddrinfo": _guarded_getaddrinfo,
    "gethostbyname": _guarded_gethostbyname,
    "gethostbyname_ex": _guarded_gethostbyname_ex,
}


def install() -> None:
    """Install the guard. Calling it again while installed is a no-op."""
    global _installed
    with _lock:
        if _installed:
            return
        for name, fn in _SOCKET_METHODS.items():
            _originals[name] = getattr(socket.socket, name)
            setattr(socket.socket, name, fn)
        for name, fn in _MODULE_FUNCS.items():
            _originals[name] = getattr(socket, name)
            setattr(socket, name, fn)
        _saved_env.clear()
        for key, value in OFFLINE_ENV.items():
            _saved_env[key] = os.environ.get(key)
            if key in ("NO_PROXY", "no_proxy") and os.environ.get(key):
                existing = os.environ[key]
                missing = [h for h in value.split(",") if h not in existing.split(",")]
                os.environ[key] = ",".join([existing, *missing]) if missing else existing
            else:
                os.environ[key] = value
        _installed = True


def uninstall() -> None:
    """Remove the guard and restore the original socket functions and environment."""
    global _installed
    with _lock:
        if not _installed:
            return
        for name in _SOCKET_METHODS:
            setattr(socket.socket, name, _originals[name])
        for name in _MODULE_FUNCS:
            setattr(socket, name, _originals[name])
        _originals.clear()
        for key, old in _saved_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        _saved_env.clear()
        _installed = False


def is_installed() -> bool:
    return _installed


def blocked_attempts() -> dict[str, Any]:
    """Number of blocked network attempts since start (or last reset) and the most recent targets."""
    with _lock:
        return {"count": _blocked_count, "recent": list(_recent)}


def reset_blocked_attempts() -> None:
    global _blocked_count
    with _lock:
        _blocked_count = 0
        _recent.clear()


def status() -> dict[str, Any]:
    """Guard state for the UI and the readiness report."""
    return {
        "installed": _installed,
        "patched": sorted([f"socket.socket.{n}" for n in _SOCKET_METHODS] + [f"socket.{n}" for n in _MODULE_FUNCS]),
        "env": {k: os.environ.get(k) for k in OFFLINE_ENV},
        "blocked": blocked_attempts(),
    }

"""Validation of TV host addresses."""

import ipaddress
import re


def normalize_host(value: str) -> str:
    """Validate and normalize an IP address or DNS hostname."""
    host = value.strip()

    if "%" in host:
        raise ValueError("Scoped addresses are not supported")

    if host.startswith("[") and host.endswith("]"):
        return str(ipaddress.IPv6Address(host[1:-1]))

    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass

    hostname = host.removesuffix(".").encode("idna").decode("ascii")

    if not hostname or len(hostname) > 253:
        raise ValueError("Invalid hostname")

    if not all(
        re.fullmatch(
            r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?",
            label,
        )
        for label in hostname.split(".")
    ):
        raise ValueError("Invalid hostname")

    return hostname.lower()

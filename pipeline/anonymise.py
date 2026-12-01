"""IP anonymisation.

Raw client addresses are personal data under GDPR, so they are never stored. Only the
network prefix is kept: /24 for IPv4 and /48 for IPv6. That is enough to count sources
and spot a noisy network, but not to identify a single host.
"""

from __future__ import annotations

import ipaddress

IPV4_PREFIX = 24
IPV6_PREFIX = 48


def anonymise_ip(raw: str | None) -> str:
    """Return the truncated network for an address, e.g. "203.0.113.0/24"."""
    if not raw or not raw.strip():
        return "unknown"
    try:
        addr = ipaddress.ip_address(raw.strip())
    except ValueError:
        return "invalid"
    if addr.version == 6 and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    prefix = IPV4_PREFIX if addr.version == 4 else IPV6_PREFIX
    network = ipaddress.ip_network(f"{addr}/{prefix}", strict=False)
    return f"{network.network_address}/{prefix}"

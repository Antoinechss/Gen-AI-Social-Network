"""Reads `docker compose config --format json` and fails if anything but Caddy would be
reachable from the internet. Docker publishes ports past the firewall, so a bind address
is the only thing that keeps a port private."""

import ipaddress
import json
import sys

PUBLIC = {("caddy", 80), ("caddy", 443)}
"""(service, port in the container) that anyone may reach."""
TAILSCALE = (
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("fd7a:115c:a1e0::/48"),
)


def private(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_loopback or any(ip in network for network in TAILSCALE)


def problems(config: dict) -> list[str]:
    found = []
    for name, service in sorted(config.get("services", {}).items()):
        if service.get("network_mode") == "host":
            found.append(f"{name} uses the host's network")
        for port in service.get("ports", []):
            address = port.get("host_ip", "")
            if (name, port.get("target")) in PUBLIC or private(address):
                continue
            found.append(
                f"{name} would publish port {port.get('target')} on "
                f"{address or 'every interface'}: only 127.0.0.1 or a Tailscale address"
            )
    return found


if __name__ == "__main__":
    found = problems(json.load(sys.stdin))
    for problem in found:
        print(problem, file=sys.stderr)
    sys.exit(1 if found else 0)

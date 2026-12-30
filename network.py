"""Адреса комп'ютера в домашній мережі, стан порту й підказка для брандмауера."""
import ipaddress
import json
import re
import socket
import subprocess
import urllib.request
from pathlib import Path
from texts import msg

# Віртуальні мережі: телефон із Wi-Fi до них не дістанеться.
VIRTUAL = ("lo", "docker", "br-", "veth", "virbr", "vmnet", "vbox", "tun", "tap", "wg", "zt", "waydroid", "tailscale", "lxc")
UFW = Path("/etc/ufw")


def default_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # UDP: нічого не надсилається
            return s.getsockname()[0]
        except OSError:
            return None


def lan():
    """(адреса, підмережа) для телефона; (None, None), якщо мережі немає."""
    default, found = default_address(), []
    try:
        links = json.loads(subprocess.run(["ip", "-j", "-4", "addr"], capture_output=True, timeout=5, check=True).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return default, None
    for link in links:
        if link.get("ifname", "").startswith(VIRTUAL):
            continue
        for item in link.get("addr_info", []):
            if item.get("scope") == "global":
                network = ipaddress.ip_network("%s/%d" % (item["local"], item["prefixlen"]), strict=False)
                found.append((item["local"], str(network)))
    found.sort(key=lambda pair: pair[0] != default)
    return found[0] if found else (None, None)


def client_status(port):
    """Стан нашого клієнта на цьому порту, None якщо порт вільний, False якщо там інша програма."""
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:%d/status.json" % port, timeout=2) as answer:
            data = json.loads(answer.read(65536))
        return data if isinstance(data, dict) and data.get("app") == "stalker-pda" else False
    except (OSError, ValueError):
        pass
    except Exception:  # інша програма може відповідати не за HTTP
        return False
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
            return None
        except OSError:
            return False


def ufw_allows(rules, port, subnet):
    """Чи є в user.rules дозвіл вхідного TCP на порт для всієї підмережі."""
    home = ipaddress.ip_network(subnet)
    for line in rules.splitlines():
        match = re.match(r"### tuple ### (allow|limit) (tcp|any) (\S+) \S+ \S+ (\S+) in\s*$", line)
        if not match:
            continue
        _, _, ports, source = match.groups()
        try:
            wide = home.subnet_of(ipaddress.ip_network(source))
        except (ValueError, TypeError):
            continue
        for item in ports.split(","):
            low, _, high = item.partition(":")
            if wide and (item == "any" or low.isdigit() and int(low) <= port <= int(high or low)):
                return True
    return False


def firewall(port, subnet):
    """None, якщо перешкод не видно; інакше (пояснення, команда)."""
    subnet = subnet or "192.168.0.0/16"
    try:
        if "ENABLED=yes" in (UFW / "ufw.conf").read_text():
            command = "sudo ufw allow from %s to any port %d proto tcp" % (subnet, port)
            try:
                if ufw_allows((UFW / "user.rules").read_text(), port, subnet):
                    return None
                return msg("pc.wall_blocks"), command
            except OSError:
                return msg("pc.wall_maybe"), command
    except OSError:
        pass
    try:
        active = subprocess.run(["systemctl", "is-active", "--quiet", "firewalld"], timeout=5).returncode == 0
    except (OSError, subprocess.SubprocessError):
        active = False
    if active:
        return (msg("pc.wall_until"),
                "sudo firewall-cmd --add-port=%d/tcp" % port)
    return None

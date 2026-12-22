#!/usr/bin/env python3
"""Refresh Claude-Agent prefixes from https://claude.com/.well-known/sail.

Uses only the Python 3 standard library. On success, writes data/sail-ips.txt
and regenerates the sail address blocks in the nginx configurations. If the
fetch fails, the document is invalid, or the Claude-Agent list is empty, the
existing files are left unchanged and the script exits non-zero.
"""

from __future__ import annotations

import argparse
import ipaddress
import os
import re
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

SAIL_URL = "https://claude.com/.well-known/sail"
SERVICE_NAME = "Claude-Agent"
USER_AGENT = "anti-anthropic-sail-update/1.0"
TIMEOUT_SEC = 30
MAX_BYTES = 1_000_000
MIN_IPV4_PREFIX = 8
MIN_IPV6_PREFIX = 16

BEGIN_LUA = "    -- BEGIN sail-ips"
END_LUA = "    -- END sail-ips"
BEGIN_NGINX = "    # BEGIN sail-ips"
END_NGINX = "    # END sail-ips"

ROOT = Path(__file__).resolve().parent.parent


class UpdateError(Exception):
    """A recoverable update failure. Existing files must be left unchanged."""


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Update Claude-Agent IP prefixes from Anthropic's SAIL document."
    )
    p.add_argument(
        "--root",
        type=Path,
        default=ROOT,
        help="repository root (default: parent of scripts/)",
    )
    p.add_argument(
        "--url",
        default=SAIL_URL,
        help=f"SAIL document URL (default: {SAIL_URL})",
    )
    p.add_argument(
        "--source",
        type=Path,
        help="read the SAIL document from a local file instead of --url",
    )
    p.add_argument(
        "--timeout",
        type=float,
        default=TIMEOUT_SEC,
        help=f"HTTP timeout in seconds (default: {TIMEOUT_SEC})",
    )
    p.add_argument(
        "--reload-nginx",
        action="store_true",
        help="run nginx -t and nginx -s reload when files changed",
    )
    p.add_argument(
        "--on-change",
        metavar="CMD",
        help="shell command to run when files changed",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="fetch and validate, but do not write files",
    )
    return p.parse_args(argv)


def fetch_url(url: str, timeout: float) -> bytes:
    if not url.lower().startswith("https://") and not url.lower().startswith("http://"):
        raise UpdateError(f"unsupported URL scheme: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/sail+toml, application/toml, text/plain, */*"})
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = getattr(resp, "status", None) or resp.getcode()
            if status != 200:
                raise UpdateError(f"fetch failed: HTTP {status} from {url}")
            final = resp.geturl()
            if url.lower().startswith("https://") and not final.lower().startswith("https://"):
                raise UpdateError(f"refusing non-HTTPS redirect to {final}")
            data = resp.read(MAX_BYTES + 1)
    except UpdateError:
        raise
    except urllib.error.HTTPError as e:
        raise UpdateError(f"fetch failed: HTTP {e.code} from {url}") from e
    except urllib.error.URLError as e:
        raise UpdateError(f"fetch failed: {e.reason}") from e
    except TimeoutError as e:
        raise UpdateError(f"fetch timed out after {timeout} seconds") from e
    except OSError as e:
        raise UpdateError(f"fetch failed: {e}") from e
    if len(data) > MAX_BYTES:
        raise UpdateError(f"SAIL document larger than {MAX_BYTES} bytes")
    if not data.strip():
        raise UpdateError("SAIL document is empty")
    return data


def read_source(path: Path) -> bytes:
    try:
        data = path.read_bytes()
    except OSError as e:
        raise UpdateError(f"cannot read {path}: {e}") from e
    if not data.strip():
        raise UpdateError(f"{path} is empty")
    if len(data) > MAX_BYTES:
        raise UpdateError(f"{path} is larger than {MAX_BYTES} bytes")
    return data


def parse_toml(text: str) -> dict:
    try:
        import tomllib
    except ImportError:  # Python < 3.11
        tomllib = None  # type: ignore
    if tomllib is not None:
        try:
            doc = tomllib.loads(text)
        except Exception as e:
            raise UpdateError(f"invalid SAIL TOML: {e}") from e
        if not isinstance(doc, dict):
            raise UpdateError("invalid SAIL TOML: document is not a table")
        return doc
    return parse_sail_fallback(text)


def parse_sail_fallback(text: str) -> dict:
    """Parse the SAIL subset used by claude.com when tomllib is unavailable."""
    doc: dict = {"prefix_sets": [], "services": []}
    current: dict | None = None
    current_kind: str | None = None
    array_key: str | None = None
    array_buf: list[str] = []

    def finish_array() -> None:
        nonlocal array_key, array_buf
        if current is None or array_key is None:
            raise UpdateError("invalid SAIL TOML: unexpected array end")
        current[array_key] = array_buf
        array_key = None
        array_buf = []

    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if array_key is not None:
            if line == "]":
                finish_array()
                continue
            for item in re.findall(r'"([^"]*)"', line):
                array_buf.append(item)
            if line.endswith("]"):
                finish_array()
            continue
        if line == "[[prefix_sets]]":
            current = {}
            current_kind = "prefix_sets"
            doc["prefix_sets"].append(current)
            continue
        if line == "[[services]]":
            current = {}
            current_kind = "services"
            doc["services"].append(current)
            continue
        m = re.match(r'^([A-Za-z0-9_]+)\s*=\s*(.+)$', line)
        if not m:
            raise UpdateError(f"invalid SAIL TOML: cannot parse line: {raw}")
        key, value = m.group(1), m.group(2).strip()
        target = current if current is not None else doc
        if value == "[":
            array_key = key
            array_buf = []
            continue
        if value.startswith("[") and value.endswith("]"):
            target[key] = re.findall(r'"([^"]*)"', value)
            continue
        if value.startswith('"') and value.endswith('"'):
            target[key] = value[1:-1]
            continue
        if value in ("true", "false"):
            target[key] = value == "true"
            continue
        if re.fullmatch(r"-?\d+", value):
            target[key] = int(value)
            continue
        # Unquoted TOML values such as modified = 2026-12-21T04:28:58Z.
        target[key] = value
        continue
    if array_key is not None:
        raise UpdateError("invalid SAIL TOML: unclosed array")
    if current_kind is None and not doc["prefix_sets"] and "schema" not in doc:
        raise UpdateError("invalid SAIL TOML: no SAIL tables found")
    return doc


def as_str_list(value, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise UpdateError(f"invalid SAIL document: {field} must be an array of strings")
    return value


def prefix_is_global(net: ipaddress._BaseNetwork) -> bool:
    first = net.network_address
    last = net.broadcast_address
    if not first.is_global or not last.is_global:
        return False
    if first.is_multicast or first.is_private or first.is_loopback or first.is_reserved:
        return False
    if first.is_link_local or first.is_unspecified:
        return False
    return True


def normalize_prefix(raw: str, family: int) -> str:
    text = raw.strip()
    if not text or any(c in text for c in " \t,"):
        raise UpdateError(f"invalid prefix: {raw!r}")
    try:
        if "/" in text:
            addr, length_s = text.split("/", 1)
            if not length_s.isdigit():
                raise ValueError("prefix length")
            ip = ipaddress.ip_address(addr)
            net = ipaddress.ip_network((ip, int(length_s)), strict=False)
        else:
            ip = ipaddress.ip_address(text)
            net = ipaddress.ip_network(ip)
    except ValueError as e:
        raise UpdateError(f"invalid prefix: {raw!r}") from e
    if net.version != family:
        raise UpdateError(f"prefix {raw!r} is not IPv{family}")
    min_len = MIN_IPV4_PREFIX if family == 4 else MIN_IPV6_PREFIX
    if net.prefixlen < min_len:
        raise UpdateError(f"prefix {raw!r} is broader than /{min_len}")
    if not prefix_is_global(net):
        raise UpdateError(f"prefix {raw!r} is outside globally reachable unicast space")
    return str(net)


def sort_key(cidr: str):
    net = ipaddress.ip_network(cidr, strict=False)
    return (net.version, int(net.network_address), net.prefixlen)


def claude_agent_prefixes(doc: dict) -> list[str]:
    services = doc.get("services")
    if not isinstance(services, list) or not services:
        raise UpdateError("invalid SAIL document: missing services")
    agent = None
    for svc in services:
        if isinstance(svc, dict) and svc.get("name") == SERVICE_NAME:
            agent = svc
            break
    if agent is None:
        raise UpdateError(f"invalid SAIL document: service {SERVICE_NAME} not found")

    sets_by_name: dict[str, dict] = {}
    prefix_sets = doc.get("prefix_sets") or []
    if not isinstance(prefix_sets, list):
        raise UpdateError("invalid SAIL document: prefix_sets must be an array")
    for ps in prefix_sets:
        if not isinstance(ps, dict) or not isinstance(ps.get("name"), str):
            raise UpdateError("invalid SAIL document: prefix set is missing a name")
        sets_by_name[ps["name"]] = ps

    ipv4: list[str] = []
    ipv6: list[str] = []
    names = as_str_list(agent.get("prefix_sets"), f"{SERVICE_NAME}.prefix_sets")
    if not names and not agent.get("ipv4_prefixes") and not agent.get("ipv6_prefixes"):
        raise UpdateError(f"invalid SAIL document: {SERVICE_NAME} has no prefixes")
    for name in names:
        ps = sets_by_name.get(name)
        if ps is None:
            raise UpdateError(f"invalid SAIL document: unknown prefix set {name!r}")
        ipv4.extend(as_str_list(ps.get("ipv4_prefixes"), f"{name}.ipv4_prefixes"))
        ipv6.extend(as_str_list(ps.get("ipv6_prefixes"), f"{name}.ipv6_prefixes"))
    ipv4.extend(as_str_list(agent.get("ipv4_prefixes"), f"{SERVICE_NAME}.ipv4_prefixes"))
    ipv6.extend(as_str_list(agent.get("ipv6_prefixes"), f"{SERVICE_NAME}.ipv6_prefixes"))

    # Validate every prefix in the document, not only Claude-Agent's, so a
    # malformed crawler entry still fails the update instead of being ignored
    # after a partial parse.
    for ps in prefix_sets:
        if not isinstance(ps, dict):
            continue
        for raw in as_str_list(ps.get("ipv4_prefixes"), "ipv4_prefixes"):
            normalize_prefix(raw, 4)
        for raw in as_str_list(ps.get("ipv6_prefixes"), "ipv6_prefixes"):
            normalize_prefix(raw, 6)

    normalized = [normalize_prefix(x, 4) for x in ipv4] + [normalize_prefix(x, 6) for x in ipv6]
    unique = sorted(set(normalized), key=sort_key)
    if not unique:
        raise UpdateError(f"{SERVICE_NAME} prefix list is empty")
    return unique


def render_list(prefixes: list[str]) -> str:
    return "".join(p + "\n" for p in prefixes)


def render_lua(prefixes: list[str]) -> str:
    return "".join(f'    "{p}",\n' for p in prefixes)


def render_nginx(prefixes: list[str]) -> str:
    return "".join(f"    {p} 1;\n" for p in prefixes)


def replace_block(text: str, begin: str, end: str, body: str, path: Path) -> str:
    start = text.find(begin)
    stop = text.find(end)
    if start < 0 or stop < 0 or stop < start:
        raise UpdateError(f"{path}: missing {begin.strip()} / {end.strip()} markers")
    stop_end = stop + len(end)
    return text[:start] + begin + "\n" + body + end + text[stop_end:]


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as e:
        raise UpdateError(f"cannot read {path}: {e}") from e


def planned_files(root: Path, prefixes: list[str]) -> dict[Path, str]:
    sail_path = root / "data" / "sail-ips.txt"
    lua_path = root / "nginx" / "block_rewrite.lua"
    nginx_path = root / "nginx" / "plain-nginx.conf"
    lua = replace_block(read_text(lua_path), BEGIN_LUA, END_LUA, render_lua(prefixes), lua_path)
    nginx = replace_block(read_text(nginx_path), BEGIN_NGINX, END_NGINX, render_nginx(prefixes), nginx_path)
    return {
        sail_path: render_list(prefixes),
        lua_path: lua,
        nginx_path: nginx,
    }


def files_changed(planned: dict[Path, str]) -> bool:
    for path, content in planned.items():
        if not path.exists() or path.read_text(encoding="utf-8") != content:
            return True
    return False


def reload_nginx() -> None:
    commands = [
        ["nginx", "-t"],
        ["nginx", "-s", "reload"],
    ]
    for cmd in commands:
        try:
            subprocess.run(cmd, check=True)
        except FileNotFoundError:
            sudo = ["sudo", "-n", *cmd]
            try:
                subprocess.run(sudo, check=True)
            except (FileNotFoundError, subprocess.CalledProcessError) as e:
                raise UpdateError(f"nginx reload failed: {' '.join(cmd)}") from e
        except subprocess.CalledProcessError as e:
            raise UpdateError(f"nginx reload failed: {' '.join(cmd)}") from e


def run_on_change(cmd: str) -> None:
    try:
        subprocess.run(cmd, shell=True, check=True)
    except subprocess.CalledProcessError as e:
        raise UpdateError(f"--on-change command failed with exit {e.returncode}") from e


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.root.resolve()
    try:
        if args.source is not None:
            raw = read_source(args.source)
            origin = str(args.source)
        else:
            raw = fetch_url(args.url, args.timeout)
            origin = args.url
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise UpdateError("SAIL document is not valid UTF-8") from e
        prefixes = claude_agent_prefixes(parse_toml(text))
        planned = planned_files(root, prefixes)
        changed = files_changed(planned)
        if args.dry_run:
            log(f"dry-run: {len(prefixes)} {SERVICE_NAME} prefixes from {origin}")
            print("changed" if changed else "unchanged")
            return 0
        if changed:
            for path, content in planned.items():
                atomic_write(path, content)
            log(f"updated {len(prefixes)} {SERVICE_NAME} prefixes from {origin}")
        else:
            log(f"unchanged: {len(prefixes)} {SERVICE_NAME} prefixes from {origin}")
        if changed and args.reload_nginx:
            reload_nginx()
        if changed and args.on_change:
            run_on_change(args.on_change)
        print("changed" if changed else "unchanged")
        return 0
    except UpdateError as e:
        log(f"error: {e}")
        log("existing IP files and nginx configurations were left unchanged")
        return 1


if __name__ == "__main__":
    sys.exit(main())

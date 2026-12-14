# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Check SailPoint CLI (`sail`) environments for reachability and optionally prune dead ones.

Demo tenants expire and get decommissioned. This script checks either a single
environment or all environments configured in ~/.sailpoint/config.yaml via
`sail api get /v3/public-identities-config`.

For unreachable environments, it asks for confirmation before deleting the
`sail` environment (`sail env delete <name>`) and its local `.env.<name>`
metadata file (if present).

Examples:
    uv run checkSailEnvs.py                  # check all sail environments
    uv run checkSailEnvs.py example-poc      # check only 'example-poc'
    uv run checkSailEnvs.py --env example-poc
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

HERE = Path(__file__).resolve().parent
SAIL_CONFIG_PATH = Path.home() / ".sailpoint" / "config.yaml"
CHECK_ENDPOINT = "/v3/public-identities-config"


@dataclass
class CheckResult:
    name: str
    base_url: str
    ok: bool
    reason: str
    env_file: Optional[Path]


def _ensure_sail() -> str:
    binary = shutil.which("sail")
    if not binary:
        raise SystemExit(
            "`sail` binary not found in PATH (brew install sailpoint-oss/tap/sailpoint-cli)"
        )
    return binary


def _strip_yaml_value(raw: str) -> str:
    value = raw.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def list_sail_environments(path: Path = SAIL_CONFIG_PATH) -> Dict[str, str]:
    """Return {env_name: baseurl} parsed from ~/.sailpoint/config.yaml."""
    if not path.exists():
        raise SystemExit(f"SailPoint CLI config not found: {path}")

    envs: Dict[str, str] = {}
    in_envs = False
    current_env: Optional[str] = None

    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip()
        val = _strip_yaml_value(raw_val)

        if indent == 0:
            in_envs = key == "environments"
            current_env = None
        elif in_envs and indent <= 4 and not val:
            current_env = key
            envs[current_env] = ""
        elif in_envs and current_env is not None and key == "baseurl":
            envs[current_env] = val.rstrip("/")

    return envs


def _summarize_error(output: str) -> str:
    lowered = output.lower()
    if "no such host" in lowered:
        return "DNS: no such host (tenant likely decommissioned)"
    if "connection refused" in lowered:
        return "connection refused"
    if "401" in lowered or "unauthorized" in lowered:
        return "HTTP 401 Unauthorized (token/PAT invalid or expired)"
    if "403" in lowered or "forbidden" in lowered:
        return "HTTP 403 Forbidden"
    if "404" in lowered:
        return "HTTP 404 Not Found"
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    return lines[-1][:100] if lines else "unknown error"


def check_environment(binary: str, name: str, base_url: str, timeout: int) -> CheckResult:
    env_file = HERE / f".env.{name}"
    existing_file = env_file if env_file.exists() else None
    cmd = [binary, "--env", name, "api", "get", CHECK_ENDPOINT]
    try:
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return CheckResult(name, base_url, False, f"timeout after {timeout}s", existing_file)

    if res.returncode == 0:
        return CheckResult(name, base_url, True, "OK", existing_file)

    combined = (res.stderr or "") + "\n" + (res.stdout or "")
    return CheckResult(name, base_url, False, _summarize_error(combined), existing_file)


def delete_environment(binary: str, item: CheckResult) -> None:
    res = subprocess.run(
        [binary, "env", "delete", item.name],
        input="\n",
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if res.returncode != 0:
        err = _summarize_error((res.stderr or "") + "\n" + (res.stdout or ""))
        print(f"  [ERROR] sail env delete {item.name} failed: {err}", file=sys.stderr)
    else:
        print(f"  [DELETED] sail environment '{item.name}'")

    if item.env_file and item.env_file.exists():
        item.env_file.unlink()
        print(f"  [DELETED] {item.env_file.name}")


def prompt_and_prune(binary: str, failed: List[CheckResult]) -> None:
    print(f"\n{len(failed)} environment(s) unreachable:")
    for item in failed:
        file_note = f" + {item.env_file.name}" if item.env_file else ""
        print(f"  - {item.name}{file_note}  ({item.reason})")

    if len(failed) == 1:
        answer = input(
            f"\nRemove '{failed[0].name}' from sail config (and local .env file if present)? [y/N]: "
        ).strip().lower()
        if answer in {"y", "yes"}:
            delete_environment(binary, failed[0])
        else:
            print("Aborted, nothing removed.")
        return

    choice = input(
        "\nRemove unreachable environments? [a=all / s=select individually / N=none]: "
    ).strip().lower()
    if choice in {"a", "all"}:
        for item in failed:
            delete_environment(binary, item)
    elif choice in {"s", "select"}:
        for item in failed:
            file_note = f" + {item.env_file.name}" if item.env_file else ""
            ans = input(f"  Remove '{item.name}'{file_note} ({item.reason})? [y/N]: ").strip().lower()
            if ans in {"y", "yes"}:
                delete_environment(binary, item)
    else:
        print("Aborted, nothing removed.")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="checkSailEnvs.py",
        description="Check sail CLI environments and optionally remove expired/unreachable ones.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        help="Optional single tenant / sail environment name (e.g. example-poc)",
    )
    parser.add_argument(
        "-e",
        "--env",
        dest="env_flag",
        default=None,
        help="Optional single tenant / sail environment name (alternative to positional arg)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=15,
        help="Per-environment API timeout in seconds (default: 15)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    binary = _ensure_sail()
    envs = list_sail_environments()

    requested = args.env_flag or args.target
    if requested:
        if requested not in envs:
            print(f"Environment '{requested}' not found in {SAIL_CONFIG_PATH}", file=sys.stderr)
            return 1
        targets = {requested: envs[requested]}
    else:
        targets = dict(sorted(envs.items()))

    if not targets:
        print("No sail environments configured.")
        return 0

    print(f"Checking {len(targets)} sail environment(s)...\n")
    results: List[CheckResult] = []
    for name, base_url in targets.items():
        res = check_environment(binary, name, base_url, args.timeout)
        results.append(res)
        status = "OK  " if res.ok else "FAIL"
        print(f"  [{status}] {res.name:<24} {res.reason}")

    failed = [item for item in results if not item.ok]
    if not failed:
        print("\nAll checked environments are reachable.")
        return 0

    prompt_and_prune(binary, failed)
    return 0


if __name__ == "__main__":
    sys.exit(main())

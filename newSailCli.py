#!/usr/bin/python3
"""Set up a sail CLI environment for an ISC tenant from its .env file, without prompts.

Replaces the manual sequence
    sail env create <name>   -> enter tenant, API URL, ... one by one
    sail set auth pat --env <name>
    sail set pat --env <name> -> enter client ID and secret

Reads the .env file of the tenant (for example .env.example123-poc):
    id       -> PAT client ID
    secret   -> PAT client secret
    baseUrl  -> API URL, e.g. https://example123-poc.api.identitynow.com
The tenant URL is derived from baseUrl (".api." removed).

The client secret is never printed and never passed as a command-line argument.
It is sent to sail via stdin.

Default is a dry run: it prints the plan with masked values. Add --execute to write.

    cd idnfiles
    python3 newSailCli.py example123-poc
    python3 newSailCli.py example123-poc --execute
    python3 newSailCli.py example123-poc --execute --force   # replace an existing env

Requirements: sail on PATH. The sail config file ~/.sailpoint/config.yaml must be writable,
so run it outside the sandbox.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = Path.home() / ".sailpoint" / "config.yaml"


def mask(value: str) -> str:
    return value[:4] + "..." + value[-2:] if len(value) > 8 else "***"


def load_env(name: str) -> dict:
    path = HERE / f".env.{name}"
    if not path.exists():
        raise SystemExit(f"env file not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("id", "secret", "baseUrl"):
        if not data.get(key):
            raise SystemExit(f"{path.name} has no '{key}'")
    return data


def tenant_url(base_url: str) -> str:
    """https://example123-poc.api.identitynow.com -> https://example123-poc.identitynow.com"""
    return re.sub(r"\.api\.", ".", base_url.rstrip("/"), count=1)


def env_exists(name: str) -> bool:
    if not CONFIG.exists():
        return False
    return re.search(rf"^\s*{re.escape(name)}\s*:\s*$", CONFIG.read_text(encoding="utf-8"), re.M) is not None


# sail prints each question without a newline and, on end of input, retries the
# question forever (internal/terminal InputPrompt). The script therefore waits
# for each question and answers only that one. The secret goes to stdin, never
# to the command line and never into the output shown here.
PROMPTS = (
    ("Tenant name or URL", "tenant"),
    ("Tenant URL (ie:", "keep"),
    ("Base URL (ie:", "keep"),
    ("Authentication Type", "pat"),
    ("Personal Access Token Client ID:", "id"),
    ("Personal Access Token Client Secret:", "secret"),
    ("Press Enter to continue", "keep"),
)


def redact(text: str, secret: str, client_id: str) -> str:
    for value in (secret, client_id):
        if value:
            text = text.replace(value, "<redacted>")
    return text


def answer_for(kind: str, env: dict, tenant: str) -> str:
    if kind == "tenant":
        return tenant + "\n"
    if kind == "keep":
        return "\n"  # empty answer keeps the URL sail already derived
    if kind == "pat":
        return "pat\n"
    if kind == "id":
        return str(env["id"]) + "\n"
    if kind == "secret":
        return str(env["secret"]) + "\n"
    raise SystemExit(f"unknown prompt kind {kind}")


def drive(args: list, env: dict, tenant: str, timeout: int = 90) -> str:
    """Run one sail command and answer its questions as they appear."""
    proc = subprocess.Popen(
        ["sail", *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    assert proc.stdin and proc.stdout
    os.set_blocking(proc.stdout.fileno(), False)
    pending = list(PROMPTS)
    collected = ""
    started = time.time()
    finished = False
    while time.time() - started < timeout:
        match = next(((i, item) for i, item in enumerate(pending) if item[0] in collected), None)
        if match:
            index, (label, kind) = match
            del pending[index]
            proc.stdin.write(answer_for(kind, env, tenant).encode())
            proc.stdin.flush()
            collected = collected.split(label, 1)[1]
            print(f"  answered: {label}")
            continue
        ready, _, _ = select.select([proc.stdout], [], [], 0.3)
        if ready:
            chunk = proc.stdout.read()
            if chunk:
                collected += chunk.decode("utf-8", "replace")
                continue
            if proc.poll() is not None:
                finished = True
                break
        elif proc.poll() is not None:
            finished = True
            break
    if not finished:
        proc.kill()
        raise SystemExit(f"sail {' '.join(args)} timed out after {timeout}s")
    proc.stdin.close()
    proc.wait(timeout=15)
    while True:
        try:
            chunk = proc.stdout.read()
        except BlockingIOError:
            break
        if not chunk:
            break
        collected += chunk.decode("utf-8", "replace")
    shown = redact(collected, str(env["secret"]), str(env["id"])).strip()
    if proc.returncode != 0:
        tail = shown.splitlines()[-1] if shown else "no output"
        raise SystemExit(f"sail {' '.join(args)} failed (exit {proc.returncode}): {tail}")
    return shown


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", help="tenant / sail environment name, e.g. example123-poc")
    ap.add_argument("--execute", action="store_true", help="write (default: dry run)")
    ap.add_argument("--force", action="store_true", help="delete and recreate an existing environment")
    args = ap.parse_args()

    if not shutil.which("sail"):
        raise SystemExit("sail is not on PATH (brew install sailpoint-oss/tap/sailpoint-cli)")
    env = load_env(args.name)
    api_url = env["baseUrl"].rstrip("/")
    tenant = tenant_url(api_url)
    exists = env_exists(args.name)

    print(f"environment : {args.name}")
    print(f"tenant URL  : {tenant}")
    print(f"API URL     : {api_url}")
    print(f"client ID   : {mask(str(env['id']))}   (from .env.{args.name})")
    print(f"secret      : {'*' * 8}   (not printed, sent via stdin)")
    print(f"exists      : {exists}")
    print("steps       : create env (tenant, pat, client id, secret) -> verify read")

    if not args.execute:
        print("\ndry run: nothing written. Add --execute to apply.")
        return
    if exists and not args.force:
        raise SystemExit(f"environment '{args.name}' already exists. Use --force to recreate it.")
    client_id, secret = str(env["id"]), str(env["secret"])
    if len(client_id) not in (32, 36):
        raise SystemExit(f"client id has length {len(client_id)}; sail accepts only 32 or 36 characters")
    if len(secret) != 64:
        raise SystemExit(f"client secret has length {len(secret)}; sail accepts only 64 characters")

    if exists:
        drive(["env", "delete", args.name], env, tenant)
        print("deleted existing environment")

    # env create asks for the tenant, confirms the URLs when the probe fails,
    # then asks for the auth type, the client id and the secret, and stores all of it.
    shown = drive(["env", "create", args.name], env, tenant)
    if "already exists" in shown:
        raise SystemExit(f"environment '{args.name}' already exists. Use --force to recreate it.")
    print("created environment")
    if "Environment successfully created" not in shown:
        print(shown)

    res = subprocess.run(
        ["sail", "api", "get", "/v3/public-identities-config", "--env", args.name],
        text=True, capture_output=True, timeout=60,
    )
    if res.returncode != 0:
        tail = redact((res.stderr or res.stdout or "").strip(), secret, client_id).splitlines()
        raise SystemExit(f"verify read failed (exit {res.returncode}): {tail[-1] if tail else 'no output'}")
    print("verify read: OK")


if __name__ == "__main__":
    try:
        main()
    except subprocess.TimeoutExpired:
        raise SystemExit("sail timed out, check the CLI prompt sequence")

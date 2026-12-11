# sail-cli-tools

Werkzeuge für SailPoint Identity Security Cloud (ISC) — ausschließlich über die SailPoint CLI (`sail`).

- **PATs / Credentials** liegen ausschließlich in der `sail`-CLI (niemals in `.env.*`).
- **`.env.<tenant>`** speichert nur nicht-geheime Zusatzinformationen (z. B. wann die `sail`-Environment erstellt wurde, mit welcher PAT-ID und von welchem Nutzer).

| Datei | Zweck |
|---|---|
| `sailCliRunner.py` | Zentrale Helfer (`sail_api`, `run_sail`, `ensure_sail_env`, `load_env_metadata`, `update_env_metadata`). Legt fehlende `sail`-Environments per ISC Access Token an. |
| `sailTenantSummary.py` | Beispielskript: kurze Tenant-Zusammenfassung (Sources, Identity Profiles, Identities, Transforms + Metadaten). |
| `newEnvironment.py` | Liest ISC Access Token (Zwischenablage, Datei oder stdin) und dekodiert es. |
| `newSailCli.py` | Steuert den interaktiven Dialog von `sail env create`. |
| `.cursor/rules/sail-cli.mdc` | Cursor-Rule für dieses Projekt. |

## Setup auf einem frischen Mac

Kein manuelles `venv` nötig. `uv` legt die Umgebung beim ersten Start automatisch an (PEP-723 Header in den Skripten).

```bash
# Homebrew (falls noch nicht vorhanden)
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

brew install uv
brew install sailpoint-oss/tap/sailpoint-cli

uv --version
sail --version
```

## Nutzung

```bash
cd ~/repositorys/sail-cli-tools

# Environment prüfen oder neu anlegen (Access Token in Zwischenablage -> Enter)
uv run sailCliRunner.py --env <tenant-name>

# Kurze Tenant-Zusammenfassung
uv run sailTenantSummary.py --env <tenant-name>
uv run sailTenantSummary.py            # aktive sail-Environment

# Beliebiges Skript mit automatischer Environment-Prüfung starten
uv run sailCliRunner.py --env <tenant-name> --run sailTenantSummary.py
```

## `.env.<tenant>` (nur Metadaten)

Beispiel:
```json
{
    "baseUrl": "https://example-poc.api.identitynow-demo.com",
    "name": "SailCLI @ example-poc",
    "sail": {
        "env": "example-poc",
        "org": "example-poc",
        "createdAt": "2026-12-11T13:25:00+00:00",
        "patId": "...",
        "patName": "SailCLI @ example-poc",
        "createdBy": "username"
    }
}
```

`.env.*` steht in `.gitignore`.

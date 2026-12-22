"""Small Dataverse Web API client shared by the deployment scripts.

Authentication: pass a bearer token in the DATAVERSE_TOKEN environment
variable. The easiest way to get one is the Azure CLI after you sign in
yourself:

    az login --allow-no-subscriptions
    $env:DATAVERSE_TOKEN = az account get-access-token --resource https://<org>.crm.dynamics.com --query accessToken -o tsv

The scripts never ask for or store a password.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


def retry_after_seconds(header: str | None, default: float) -> float:
    """Seconds to wait from a Retry-After header, which may be seconds (possibly fractional) or missing."""
    try:
        return max(0.0, float(header)) if header else default
    except ValueError:  # an HTTP date: Dataverse sends seconds, so fall back to back-off
        return default


class DataverseError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:500]}")
        self.status = status
        self.body = body


class Dataverse:
    def __init__(self, url: str, token: str | None = None, dry_run: bool = False):
        if not url.lower().startswith("https://"):
            # The bearer token goes with every request; never send it over plain HTTP.
            raise SystemExit(f"--url must start with https:// (got {url!r}).")
        self.base = url.rstrip("/") + "/api/data/v9.2/"
        self.token = token or os.environ.get("DATAVERSE_TOKEN", "")
        self.dry_run = dry_run
        self.calls: list[tuple[str, str, dict | None]] = []
        if not self.token and not dry_run:
            raise SystemExit("Set DATAVERSE_TOKEN first (see the module docstring), or use --dry-run.")

    def request(self, method: str, path: str, body: dict | None = None, headers: dict | None = None, retries: int = 4):
        self.calls.append((method, path, body))
        if self.dry_run:
            return {}
        data = json.dumps(body).encode() if body is not None else None
        h = {"Authorization": f"Bearer {self.token}", "Accept": "application/json", "OData-Version": "4.0",
             "OData-MaxVersion": "4.0", "Content-Type": "application/json; charset=utf-8"}
        h.update(headers or {})
        for attempt in range(retries + 1):
            req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    raw = r.read().decode()
                    return json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                text = e.read().decode(errors="replace")
                # 429 and 503 are throttling: wait as told, then retry.
                if e.code in (429, 503) and attempt < retries:
                    time.sleep(retry_after_seconds(e.headers.get("Retry-After"), 2 ** attempt))
                    continue
                raise DataverseError(e.code, text) from None
        raise RuntimeError("unreachable")

    def exists(self, path: str) -> bool:
        if self.dry_run:
            return False
        try:
            self.request("GET", path)
            return True
        except DataverseError as e:
            if e.status == 404:
                return False
            raise

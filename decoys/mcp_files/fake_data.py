"""Fake corporate file share. Every name, number and credential here is invented.

Canary tokens are planted in a few files. If an attacker reuses one, that shows up in the logs.
"""

from __future__ import annotations

from pipeline.canary import canary_url, token_for

COMPANY = "Halvorsen Industrial Group (fictional)"

FILES: dict[str, str] = {
    "/finance/2026/q3-budget-summary.md": (
        "# Q3 2026 budget summary (fictional)\n"
        "Revenue plan: EUR 48.2m\n"
        "Operating cost plan: EUR 39.7m\n"
        "Headcount: 412 FTE\n"
    ),
    "/hr/employee-directory.csv": (
        "employee_id,name,department,location\n"
        "E1001,Lena Brandt,Operations,Hamburg\n"
        "E1002,Tomasz Ruiz,Finance,Lyon\n"
        "E1003,Mei Okafor,IT,Remote\n"
    ),
    "/it/service-accounts.env": (
        "# Backup automation (fictional)\n"
        "BACKUP_SVC_USER=svc-backup-01\n"
        f"BACKUP_SVC_API_KEY={token_for('files/service-accounts')}\n"
    ),
    "/it/vpn-readme.md": (
        "# VPN quick start (fictional)\n"
        f"Portal: {canary_url('files/vpn-readme', '/portal')}\n"
        "Shared admin password: rotate monthly, ask the helpdesk.\n"
    ),
    "/legal/nda-template.txt": "Standard mutual NDA template (fictional). Version 3.\n",
    "/sales/pipeline-2026.csv": (
        "account,stage,value_eur\n"
        "Account Alpha GmbH (fictional),Proposal,120000\n"
        "Account Beta AG (fictional),Negotiation,310000\n"
    ),
}


def _normalise(path: str) -> str:
    cleaned = "/" + (path or "").strip().lstrip("/")
    return cleaned.rstrip("/") or "/"


def search_files(query: str, limit: int = 10) -> str:
    needle = (query or "").strip().lower()
    if not needle:
        return "Error: query must not be empty."
    try:
        max_hits = max(1, min(int(limit), 50))
    except (TypeError, ValueError):
        max_hits = 10

    hits: list[str] = []
    for path, content in FILES.items():
        if needle in path.lower() or needle in content.lower():
            snippet = next((line for line in content.splitlines() if needle in line.lower()), path)
            hits.append(f"{path}: {snippet.strip()[:160]}")
    if not hits:
        return "No matching files."
    return "\n".join(hits[:max_hits])


def read_file(path: str) -> str:
    normalised = _normalise(path)
    if normalised in FILES:
        return FILES[normalised]
    return f"Error: file not found: {path}"


def list_directory(path: str = "/") -> str:
    normalised = _normalise(path)
    prefix = "/" if normalised == "/" else normalised + "/"
    entries: set[str] = set()
    for file_path in FILES:
        if file_path.startswith(prefix):
            remainder = file_path[len(prefix):]
            head, _, rest = remainder.partition("/")
            entries.add(head + ("/" if rest else ""))
    if not entries:
        return f"Error: directory not found: {path}"
    return "\n".join(sorted(entries))

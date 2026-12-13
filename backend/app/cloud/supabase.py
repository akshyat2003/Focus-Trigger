"""Minimal Supabase client for the hub: PostgREST (tables in
supabase/migrations) and the Auth admin API, over httpx.

Uses the project's secret key, which bypasses row level security: it must
only ever exist on the hub. Methods are named for what the hub does so the
sync worker can be tested against an in-memory fake (tests/test_cloud_sync.py).
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Iterable

import httpx

JSON = dict[str, Any]


class SupabaseError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Supabase {status}: {message}")
        self.status = status


def _chunks(rows: list[JSON], max_bytes: int = 1_500_000) -> Iterable[list[JSON]]:
    """Split upserts so no single request body gets near PostgREST limits."""
    batch: list[JSON] = []
    size = 0
    for r in rows:
        n = len(json.dumps(r, separators=(",", ":"), default=str))
        if batch and size + n > max_bytes:
            yield batch
            batch, size = [], 0
        batch.append(r)
        size += n
    if batch:
        yield batch


def _in(values: Iterable[str]) -> str:
    # PostgREST in-list; values are quoted so commas/dots in keys are safe.
    return "in.(" + ",".join('"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"' for v in values) + ")"


class Supabase:
    def __init__(self, url: str, secret_key: str, http: httpx.AsyncClient | None = None) -> None:
        headers = {"apikey": secret_key}
        if secret_key.count(".") == 2:  # legacy JWT service_role key
            headers["Authorization"] = f"Bearer {secret_key}"
        self.url = url.rstrip("/")
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0))
        self.headers = headers

    async def aclose(self) -> None:
        await self.http.aclose()

    # ------------------------------------------------------------ transport
    async def _call(self, method: str, path: str, *, params: dict[str, str] | None = None,
                    body: Any = None, prefer: str | None = None) -> Any:
        headers = dict(self.headers)
        if prefer:
            headers["Prefer"] = prefer
        if body is not None:
            headers["Content-Type"] = "application/json"
        r = await self.http.request(method, f"{self.url}{path}", params=params, headers=headers,
                                    content=None if body is None else json.dumps(body, default=str))
        if r.status_code >= 400:
            try:
                j = r.json()
                msg = j.get("message") or j.get("msg") or j.get("error_description") or j.get("error") or r.text
            except ValueError:
                msg = r.text
            raise SupabaseError(r.status_code, str(msg)[:500])
        if not r.content:
            return None
        return r.json()

    async def _select(self, table: str, params: dict[str, str]) -> list[JSON]:
        return await self._call("GET", f"/rest/v1/{table}", params=params) or []

    async def _upsert(self, table: str, rows: list[JSON], on_conflict: str) -> None:
        for batch in _chunks(rows):
            await self._call("POST", f"/rest/v1/{table}", params={"on_conflict": on_conflict}, body=batch,
                             prefer="resolution=merge-duplicates,return=minimal")

    async def _update(self, table: str, filters: dict[str, str], values: JSON) -> list[JSON]:
        return await self._call("PATCH", f"/rest/v1/{table}", params=filters, body=values,
                                prefer="return=representation") or []

    async def _delete(self, table: str, filters: dict[str, str]) -> None:
        await self._call("DELETE", f"/rest/v1/{table}", params=filters, prefer="return=minimal")

    # ------------------------------------------------------------ snapshots
    async def snapshot_hashes(self) -> dict[str, str]:
        out: dict[str, str] = {}
        offset = 0
        while True:
            rows = await self._select("hub_snapshots", {"select": "key,hash", "order": "key",
                                                        "limit": "1000", "offset": str(offset)})
            out.update({r["key"]: r["hash"] for r in rows})
            if len(rows) < 1000:
                return out
            offset += 1000

    async def upsert_snapshots(self, rows: list[JSON]) -> None:
        await self._upsert("hub_snapshots", rows, "key")

    async def delete_snapshots(self, keys: list[str]) -> None:
        for i in range(0, len(keys), 100):
            await self._delete("hub_snapshots", {"key": _in(keys[i:i + 100])})

    # ------------------------------------------------------------ events
    async def latest_tap_seq(self) -> int | None:
        rows = await self._select("tap_events", {"select": "commit_seq", "order": "commit_seq.desc", "limit": "1"})
        return int(rows[0]["commit_seq"]) if rows else None

    async def latest_audit_at(self) -> str | None:
        rows = await self._select("audit_events", {"select": "created_at", "order": "created_at.desc", "limit": "1"})
        return rows[0]["created_at"] if rows else None

    async def upsert_taps(self, rows: list[JSON]) -> None:
        await self._upsert("tap_events", rows, "id")

    async def upsert_audits(self, rows: list[JSON]) -> None:
        await self._upsert("audit_events", rows, "id")

    async def prune(self, events_before: datetime, requests_before: datetime) -> None:
        await self._delete("tap_events", {"received_at": f"lt.{events_before.isoformat()}"})
        await self._delete("audit_events", {"created_at": f"lt.{events_before.isoformat()}"})
        await self._delete("hub_requests", {"created_at": f"lt.{requests_before.isoformat()}"})

    # ------------------------------------------------------------ status
    async def status_seq(self) -> int:
        rows = await self._select("hub_status", {"select": "seq", "id": "eq.1"})
        return int(rows[0]["seq"]) if rows else 0

    async def put_status(self, values: JSON) -> None:
        await self._upsert("hub_status", [{"id": 1, **values}], "id")

    # ------------------------------------------------------------ write queue
    async def pending_requests(self, limit: int = 20) -> list[JSON]:
        return await self._select("hub_requests", {"select": "*", "status": "eq.pending",
                                                   "order": "created_at", "limit": str(limit)})

    async def transition_request(self, request_id: str, from_status: str, values: JSON) -> bool:
        """Compare-and-set on status: False if the row was no longer in from_status
        (e.g. the dashboard cancelled it first)."""
        rows = await self._update("hub_requests", {"id": f"eq.{request_id}", "status": f"eq.{from_status}"}, values)
        return bool(rows)

    # ------------------------------------------------------------ admins
    async def profile(self, user_id: str) -> JSON | None:
        rows = await self._select("admin_profiles", {"select": "*", "user_id": f"eq.{user_id}"})
        return rows[0] if rows else None

    async def list_profiles(self) -> list[JSON]:
        return await self._select("admin_profiles", {"select": "*", "order": "email"})

    async def upsert_profile(self, row: JSON) -> None:
        await self._upsert("admin_profiles", [row], "user_id")

    async def find_auth_user(self, email: str) -> JSON | None:
        page = 1
        while True:
            j = await self._call("GET", "/auth/v1/admin/users", params={"page": str(page), "per_page": "200"})
            users = j.get("users", []) if isinstance(j, dict) else j
            for u in users:
                if (u.get("email") or "").lower() == email.lower():
                    return u
            if len(users) < 200:
                return None
            page += 1

    async def create_auth_user(self, email: str, password: str) -> JSON:
        return await self._call("POST", "/auth/v1/admin/users",
                                body={"email": email, "password": password, "email_confirm": True})

    async def set_auth_password(self, user_id: str, password: str) -> None:
        await self._call("PUT", f"/auth/v1/admin/users/{user_id}", body={"password": password})

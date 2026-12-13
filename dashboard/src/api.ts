// Typed client for the Pi admin API (backend/app/api/admin.py + serializers.py).
// Cookie session + CSRF header on every write (PRD 13.1, 15.1).
// In the hosted build the same calls are answered from the Supabase copy (cloud.ts).

import { CLOUD, CloudError, cloudRequest } from "./cloud";

export type Role = "SUPER_ADMIN" | "OPERATOR" | "VIEWER";
export type PresenceStatus = "NO_ZONE" | "RECENT" | "STALE" | "EXPIRED" | "MANUAL_OVERRIDE";
export type EnforcementStatus =
  | "APPLIED" | "PENDING" | "PARTIAL" | "FAILED" | "UNAVAILABLE" | "OUT_OF_SYNC" | "SUPERSEDED";
export type Connectivity = "CONNECTED" | "DISCONNECTED" | "REVOKED";
export type ReaderHealth = "ONLINE" | "OFFLINE" | "READER_ERROR" | "UNPROVISIONED" | "REVOKED";

export interface User {
  id: string;
  username: string;
  display_name: string | null;
  role: Role;
  active: boolean;
  created_at: string | null;
  last_login_at: string | null;
}

export interface Ref { id: string; name: string }

export interface FailedPackage { package: string; reason: string }

export interface Device {
  id: string;
  status: string;
  model: string | null;
  manufacturer: string | null;
  android_version: string | null;
  sdk_int: number | null;
  app_version: string | null;
  enforcement_mode: string | null;
  enforcement_capable: boolean;
  enforcement_issue: string | null;
  device_owner: boolean;
  connectivity: Connectivity | null;
  last_seen_at: string | null;
  last_applied_sequence: number | null;
  enrolled_at: string | null;
  inventory_count: number;
  inventory_at: string | null;
  enforcement: {
    status: EnforcementStatus | null;
    desired_sequence: number | null;
    desired_policy_id: string | null;
    desired_policy_version: number | null;
    desired_zone_name: string | null;
    desired_packages: string[];
    issued_at: string | null;
    acknowledged_at: string | null;
    failed_packages: FailedPackage[];
  };
}

export interface StudentRow {
  id: string;
  student_code: string;
  display_name: string;
  status: string;
  presence: {
    status: PresenceStatus;
    zone: Ref | null;
    since: string | null;
    last_tap_at: string | null;
    source: string | null;
    last_zone_name: string | null;
    ended_at: string | null;
    end_reason: string | null;
  };
  desired_policy: { policy_id: string | null; version: number | null; packages: string[] };
  card: { id: string; fingerprint: string; type: string; enrolled_at: string | null } | null;
  device: Device | null;
  enrollment_complete: boolean;
}

export interface TapEvent {
  kind: "TAP";
  id: string;
  event_id: string;
  commit_seq: number | null;
  received_at: string | null;
  reader_time: string | null;
  reader_id: string | null;
  student_id: string | null;
  student_name: string | null;
  zone_id: string | null;
  zone_name: string | null;
  from_zone_name: string | null;
  result: string;
  transition: string | null;
  reason: string | null;
  offline_queued: boolean;
  command_id: string | null;
  policy_id: string | null;
  policy_version: number | null;
}

export interface AuditEvent {
  kind: "AUDIT";
  id: string;
  created_at: string | null;
  actor_type: string;
  actor_id: string | null;
  actor_name: string | null;
  action: string;
  entity_type: string | null;
  entity_id: string | null;
  before: unknown;
  after: unknown;
  reason: string | null;
}

export interface Command {
  id: string;
  sequence: number;
  trigger: string;
  status: EnforcementStatus;
  timed_out: boolean;
  zone_name: string | null;
  policy_id: string | null;
  policy_version: number | null;
  desired_packages: string[];
  issued_at: string | null;
  delivered_at: string | null;
  acknowledged_at: string | null;
  result: unknown;
}

export interface StudentDetail extends StudentRow {
  cards: { id: string; fingerprint: string; status: string; type: string; enrolled_at: string | null; revoked_at: string | null }[];
  devices: Device[];
  sessions: { id: string; zone_name: string; entered_at: string | null; ended_at: string | null; end_reason: string | null; source: string | null }[];
  events: TapEvent[];
  commands: Command[];
  audit: AuditEvent[];
}

export interface Reader {
  id: string;
  label: string | null;
  zone: Ref | null;
  status: string;
  health: ReaderHealth;
  firmware_version: string | null;
  hardware_revision: string | null;
  last_seen_at: string | null;
  last_event_at: string | null;
  nfc_ok: boolean | null;
  clock_skew_seconds: number | null;
  heartbeat: Record<string, unknown> | null;
  created_at: string | null;
  revoked_at: string | null;
  provisioning_secret?: string;
}

export interface Zone {
  id: string;
  zone_code: string;
  name: string;
  description: string | null;
  location_label: string | null;
  active: boolean;
  policy: { id: string; name: string | null; published_version: number | null; package_count: number } | null;
  reader: Reader | null;
  active_students: number;
  students?: StudentRow[];
}

export interface PolicyPackage { package_name: string; display_name: string | null }

export interface PolicyVersion {
  id: string;
  version: number;
  status: string;
  notes: string | null;
  packages: PolicyPackage[];
  created_at: string | null;
  published_at: string | null;
}

export interface Policy {
  id: string;
  name: string;
  created_at: string | null;
  published: PolicyVersion | null;
  draft: PolicyVersion | null;
  versions: { version: number; status: string; published_at: string | null; package_count: number }[];
  zones: Ref[];
  history?: PolicyVersion[];
}

export interface CatalogEntry {
  package_name: string;
  label: string | null;
  devices: number;
  suspendable_on: number;
  system: boolean;
  protected: boolean;
}

export interface BackupStatus {
  count: number;
  last_backup_at: string | null;
  age_hours: number | null;
  alert: boolean;
  files: { name: string; size: number }[];
  target?: string;
}

export interface Overview {
  generated_at: string;
  students: { active: number; in_zone: number; checked_out: number; stale: number; manual: number; enrollment_incomplete: number };
  readers: { total: number; online: number; offline: number; error: number };
  devices: { total: number; connected: number; disconnected: number; blocking_disabled: number };
  enforcement: Record<"APPLIED" | "PENDING" | "PARTIAL" | "FAILED" | "UNAVAILABLE" | "OUT_OF_SYNC", number>;
  offline_replays_24h: number;
  zones: Zone[];
  exceptions: {
    student_id: string;
    display_name: string;
    enforcement: EnforcementStatus | null;
    connectivity: Connectivity | null;
    issue: string | null;
    failed_packages: FailedPackage[];
    zone: string | null;
  }[];
  backup: BackupStatus;
}

export interface Page<T> { total: number; page: number; page_size: number; items: T[] }

export interface ConfigEntry { value: unknown; version: number; updated_at: string | null; editable: boolean }

export interface PairingToken {
  token_id: string;
  pairing_code: string;
  expires_at: string | null;
  qr_payload: { v: number; server: string; code: string };
  enroll_uri: string;
  /** Reasons a phone will not be able to reach or trust the hub at qr_payload.server. */
  server_warnings?: string[];
}

// ------------------------------------------------------------------ transport

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

function csrfToken(): string {
  const m = document.cookie.match(/(?:^|;\s*)ft_csrf=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  if (CLOUD) {
    try {
      return await cloudRequest<T>(method, path, body);
    } catch (e) {
      if (!(e instanceof CloudError)) throw e;
      if (e.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("focustag:unauthorized"));
      throw new ApiError(e.status, e.code, e.message);
    }
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrfToken();
  const res = await fetch(`/api/v1/admin${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let code = "HTTP_ERROR";
    let message = res.statusText || `Request failed (${res.status})`;
    try {
      const j = await res.json();
      code = j.code ?? code;
      message = j.message ?? message;
    } catch {
      /* not JSON */
    }
    if (res.status === 401 && !path.startsWith("/auth/")) window.dispatchEvent(new Event("focustag:unauthorized"));
    throw new ApiError(res.status, code, message);
  }
  return (await res.json()) as T;
}

const get = <T,>(p: string) => request<T>("GET", p);
const post = <T,>(p: string, b: unknown = {}) => request<T>("POST", p, b);
const patch = <T,>(p: string, b: unknown) => request<T>("PATCH", p, b);
const put = <T,>(p: string, b: unknown) => request<T>("PUT", p, b);
const del = <T,>(p: string) => request<T>("DELETE", p);

function qs(params: Record<string, string | number | boolean | undefined | null>): string {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") u.set(k, String(v));
  const s = u.toString();
  return s ? `?${s}` : "";
}

// ------------------------------------------------------------------ endpoints

export const api = {
  login: (username: string, password: string) =>
    post<{ user: User; csrf_token: string }>("/auth/login", { username, password }),
  logout: () => post<{ ok: boolean }>("/auth/logout"),
  me: () => get<{ user: User; csrf_token: string }>("/auth/me"),

  overview: () => get<Overview>("/overview"),

  zones: () => get<Zone[]>("/zones"),
  zone: (id: string) => get<Zone>(`/zones/${id}`),
  createZone: (b: { zone_code: string; name: string; description?: string; location_label?: string; policy_id?: string | null }) =>
    post<Zone>("/zones", b),
  patchZone: (id: string, b: Partial<{ name: string; description: string; location_label: string; policy_id: string; clear_policy: boolean; active: boolean; reason: string }>) =>
    patch<Zone>(`/zones/${id}`, b),

  readers: () => get<Reader[]>("/readers"),
  createReader: (b: { reader_id: string; zone_id?: string | null; label?: string; hardware_revision?: string }) =>
    post<Reader>("/readers", b),
  patchReader: (id: string, b: Partial<{ zone_id: string; unassign: boolean; label: string; hardware_revision: string; reason: string }>) =>
    patch<Reader>(`/readers/${id}`, b),
  revokeReader: (id: string, reason: string) => post<Reader>(`/readers/${id}/revoke`, { reason }),
  rotateReader: (id: string, reason: string) => post<Reader>(`/readers/${id}/rotate-secret`, { reason }),

  policies: () => get<Policy[]>("/policies"),
  policy: (id: string) => get<Policy>(`/policies/${id}`),
  createPolicy: (b: { name: string; policy_id?: string; packages?: PolicyPackage[]; notes?: string }) =>
    post<Policy>("/policies", b),
  renamePolicy: (id: string, name: string) => patch<Policy>(`/policies/${id}`, { name }),
  saveDraft: (id: string, packages: PolicyPackage[], notes?: string) =>
    put<Policy>(`/policies/${id}/draft`, { packages, notes }),
  discardDraft: (id: string) => del<Policy>(`/policies/${id}/draft`),
  publishPolicy: (id: string, reason: string) => post<Policy>(`/policies/${id}/publish`, { reason }),
  catalog: () => get<{ device_count: number; packages: CatalogEntry[]; protected: string[] }>("/packages/catalog"),

  students: (p: { q?: string; zone_id?: string; include_inactive?: boolean } = {}) => get<StudentRow[]>(`/students${qs(p)}`),
  student: (id: string) => get<StudentDetail>(`/students/${id}`),
  createStudent: (student_code: string, display_name: string) =>
    post<StudentRow>("/students", { student_code, display_name }),
  patchStudent: (id: string, b: Partial<{ display_name: string; status: string; reason: string }>) =>
    patch<StudentRow>(`/students/${id}`, b),
  registerCard: (id: string, b: { raw_credential?: string; from_event_id?: string }) =>
    post<StudentRow>(`/students/${id}/cards`, b),
  revokeCard: (cardId: string, reason: string) => post<StudentRow>(`/cards/${cardId}/revoke`, { reason }),
  unknownCards: (reader_id?: string) =>
    get<{ event_id: string; reader_id: string; received_at: string; fingerprint: string }[]>(
      `/cards/unknown-recent${qs({ reader_id })}`,
    ),
  pairingToken: (id: string) => post<PairingToken>(`/students/${id}/pairing-token`),
  revokeDevice: (deviceId: string, reason: string) => post<StudentRow>(`/devices/${deviceId}/revoke`, { reason }),
  checkout: (id: string, reason: string) => post<StudentRow>(`/students/${id}/checkout`, { reason }),
  move: (id: string, zone_id: string, reason: string) =>
    post<StudentRow>(`/students/${id}/move`, { zone_id, reason, confirm: true }),
  resend: (id: string, reason: string) => post<StudentRow>(`/students/${id}/resend-policy`, { reason }),

  events: (p: {
    kind: "tap" | "audit"; student_id?: string; zone_id?: string; reader_id?: string; result?: string;
    action?: string; since?: string; until?: string; page?: number; page_size?: number;
  }) => get<Page<TapEvent | AuditEvent>>(`/events${qs(p)}`),

  users: () => get<User[]>("/users"),
  createUser: (b: { username: string; password: string; role: Role; display_name?: string }) => post<User>("/users", b),
  patchUser: (id: string, b: Partial<{ role: Role; active: boolean; password: string; display_name: string }>) =>
    patch<User>(`/users/${id}`, b),

  config: () => get<Record<string, ConfigEntry>>("/config"),
  patchConfig: (values: Record<string, unknown>, reason: string) =>
    patch<Record<string, ConfigEntry>>("/config", { values, reason }),

  backups: () => get<BackupStatus>("/backups"),
  runBackup: () => post<{ status: BackupStatus } & Record<string, unknown>>("/backups/run"),
};

export const AUDIT_EXPORT_URL = "/api/v1/admin/audit/export.csv";

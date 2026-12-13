// Cloud mode: the hosted dashboard (Vercel) reads the copy the campus hub
// pushes to Supabase and queues writes for the hub to run (backend/app/cloud,
// supabase/migrations). It answers the same paths as the hub's admin API, so
// pages don't know which mode they're in.
//
// Enabled when the build has VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.
// The hub's own build (served on the campus network) leaves them unset.

import type { SupabaseClient } from "@supabase/supabase-js";

const URL_ = import.meta.env.VITE_SUPABASE_URL as string | undefined;
const KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY as string | undefined;

export const CLOUD = !!(URL_ && KEY);

// Loaded on first use so the hub's own build doesn't carry the Supabase client.
let client: Promise<SupabaseClient> | null = null;
export function sb(): Promise<SupabaseClient> {
  if (!client) {
    client = import("@supabase/supabase-js").then(({ createClient }) =>
      createClient(URL_!, KEY!, { auth: { persistSession: true, autoRefreshToken: true } }),
    );
  }
  return client;
}

export class CloudError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message);
  }
}

type Json = Record<string, unknown>;

// ------------------------------------------------------------------ auth

async function me(): Promise<Json> {
  const { data } = await (await sb()).auth.getSession();
  const session = data.session;
  if (!session) throw new CloudError(401, "UNAUTHORIZED", "Sign in required");
  const { data: prof, error } = await (await sb())
    .from("admin_profiles")
    .select("*")
    .eq("user_id", session.user.id)
    .maybeSingle();
  if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
  if (!prof || !prof.active) {
    throw new CloudError(
      403,
      "NO_DASHBOARD_ROLE",
      `Signed in as ${session.user.email}, but this account has no dashboard role. A Super Admin can grant one on the hub with: python -m app.cli cloud-user set-role ${session.user.email} --role OPERATOR`,
    );
  }
  return {
    user: {
      id: session.user.id,
      username: prof.email,
      display_name: prof.display_name,
      role: prof.role,
      active: prof.active,
      created_at: prof.created_at,
      last_login_at: session.user.last_sign_in_at ?? null,
    },
    csrf_token: "",
  };
}

async function login(body: Json): Promise<Json> {
  const { error } = await (await sb()).auth.signInWithPassword({
    email: String(body.username ?? ""),
    password: String(body.password ?? ""),
  });
  if (error) throw new CloudError(401, "LOGIN_FAILED", error.message === "Invalid login credentials" ? "Wrong email or password" : error.message);
  try {
    return await me();
  } catch (e) {
    await (await sb()).auth.signOut();
    throw e;
  }
}

export async function signOut(): Promise<void> {
  await (await sb()).auth.signOut();
}

// ------------------------------------------------------------------ reads

async function snapshot<T = unknown>(key: string): Promise<T> {
  const { data, error } = await (await sb()).from("hub_snapshots").select("data").eq("key", key).maybeSingle();
  if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
  if (!data) throw new CloudError(404, "NOT_SYNCED", "The hub hasn't sent this yet (or your role can't see it).");
  return data.data as T;
}

interface StudentRowLike {
  display_name: string;
  student_code: string;
  status: string;
  presence: { zone: { id: string } | null };
}

async function students(q: URLSearchParams) {
  const rows = await snapshot<StudentRowLike[]>("/students");
  const text = (q.get("q") ?? "").trim().toLowerCase();
  const zone = q.get("zone_id");
  const all = q.get("include_inactive") === "true";
  return rows.filter(
    (r) =>
      (all || r.status === "ACTIVE") &&
      (!zone || r.presence.zone?.id === zone) &&
      (!text || r.display_name.toLowerCase().includes(text) || r.student_code.toLowerCase().includes(text)),
  );
}

async function unknownCards(q: URLSearchParams) {
  const rows = await snapshot<{ reader_id: string }[]>("/cards/unknown-recent");
  const reader = q.get("reader_id");
  return reader ? rows.filter((r) => r.reader_id === reader) : rows;
}

async function events(q: URLSearchParams) {
  const page = Math.max(1, Number(q.get("page") ?? 1));
  const size = Math.min(200, Math.max(1, Number(q.get("page_size") ?? 50)));
  const from = (page - 1) * size;
  const since = q.get("since");
  const until = q.get("until");
  if (q.get("kind") === "audit") {
    let query = (await sb()).from("audit_events").select("data", { count: "exact" });
    if (q.get("student_id")) query = query.eq("entity_id", q.get("student_id")!);
    if (q.get("action")) query = query.eq("action", q.get("action")!);
    if (since) query = query.gte("created_at", since);
    if (until) query = query.lte("created_at", until);
    const { data, count, error } = await query.order("created_at", { ascending: false }).range(from, from + size - 1);
    if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
    return { total: count ?? 0, page, page_size: size, items: (data ?? []).map((r) => r.data) };
  }
  let query = (await sb()).from("tap_events").select("data", { count: "exact" });
  for (const k of ["student_id", "zone_id", "reader_id"]) if (q.get(k)) query = query.eq(k, q.get(k)!);
  const result = q.get("result");
  if (result) query = query.or(`result.eq.${result},transition.eq.${result}`);
  if (since) query = query.gte("received_at", since);
  if (until) query = query.lte("received_at", until);
  const { data, count, error } = await query.order("commit_seq", { ascending: false }).range(from, from + size - 1);
  if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
  return { total: count ?? 0, page, page_size: size, items: (data ?? []).map((r) => r.data) };
}

// Hosted dashboard sign-ins (not the hub's local accounts).
async function users() {
  const { data, error } = await (await sb()).from("admin_profiles").select("*").order("email");
  if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
  return (data ?? []).map((p) => ({
    id: p.user_id,
    username: p.email,
    display_name: p.display_name,
    role: p.role,
    active: p.active,
    created_at: p.created_at,
    last_login_at: null,
  }));
}

// ------------------------------------------------------------------ writes

const WAIT_MS = 20_000;
const RUNNING_WAIT_MS = 90_000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

interface HubRequest {
  status: "pending" | "running" | "done" | "cancelled" | "expired" | "rejected";
  status_code: number | null;
  result: Json | null;
}

async function queue(method: string, path: string, body: unknown): Promise<unknown> {
  const { data, error } = await (await sb())
    .from("hub_requests")
    .insert({ method, path, body: body ?? {} })
    .select("id")
    .single();
  if (error) {
    const denied = error.code === "42501";
    throw new CloudError(denied ? 403 : 503, denied ? "FORBIDDEN" : "CLOUD_UNAVAILABLE",
      denied ? "Your role does not allow this action" : error.message);
  }
  const id = data.id as string;
  const started = Date.now();
  let delay = 400;
  let cancelTried = false;
  for (;;) {
    await sleep(delay);
    delay = Math.min(1500, delay + 200);
    const { data: row } = await (await sb()).from("hub_requests").select("status,status_code,result").eq("id", id).maybeSingle<HubRequest>();
    if (row && (row.status === "done" || row.status === "rejected")) {
      const res = row.result ?? {};
      const code = row.status_code ?? 500;
      if (code >= 400) throw new CloudError(code, String(res.code ?? "HTTP_ERROR"), String(res.message ?? "The hub refused this change"));
      return res;
    }
    if (row?.status === "expired" || row?.status === "cancelled") {
      throw new CloudError(503, "HUB_OFFLINE", "The hub didn't pick this up in time, so nothing was changed. Check that the hub is online.");
    }
    const waited = Date.now() - started;
    if (row?.status === "pending" && waited > WAIT_MS && !cancelTried) {
      cancelTried = true;
      // Withdraw it so it can't run later by surprise. If the hub claimed it first, keep waiting.
      const { data: cancelled } = await (await sb())
        .from("hub_requests")
        .update({ status: "cancelled" })
        .eq("id", id)
        .eq("status", "pending")
        .select("id");
      if (cancelled && cancelled.length) {
        throw new CloudError(503, "HUB_OFFLINE", "The hub didn't respond within 20 seconds, so the change was withdrawn and nothing was changed. Check that the hub is online.");
      }
    }
    if (waited > RUNNING_WAIT_MS) {
      throw new CloudError(504, "HUB_SLOW", "The hub accepted this change but hasn't reported back yet. Refresh in a minute to see the result.");
    }
  }
}

// ------------------------------------------------------------------ router

const LOCAL_ONLY = "This is only available on the hub's own dashboard, on the campus network.";

export async function cloudRequest<T>(method: string, fullPath: string, body?: unknown): Promise<T> {
  const [path, query = ""] = fullPath.split("?");
  const q = new URLSearchParams(query);
  if (path === "/auth/login") return (await login((body ?? {}) as Json)) as T;
  if (path === "/auth/logout") {
    await signOut();
    return { ok: true } as T;
  }
  if (path === "/auth/me") return (await me()) as T;

  if (method === "GET") {
    if (path === "/students") return (await students(q)) as T;
    if (path === "/cards/unknown-recent") return (await unknownCards(q)) as T;
    if (path === "/events") return (await events(q)) as T;
    if (path === "/users") return (await users()) as T;
    if (path === "/audit/export.csv") throw new CloudError(400, "LOCAL_ONLY", LOCAL_ONLY);
    return snapshot<T>(path);
  }
  if (path.startsWith("/users")) {
    throw new CloudError(400, "MANAGED_ON_HUB",
      "Hosted dashboard sign-ins are managed on the hub: python -m app.cli cloud-user add <email> --role OPERATOR");
  }
  return (await queue(method, path, body)) as T;
}

// ------------------------------------------------------------------ audit CSV

export async function downloadAuditCsv(): Promise<void> {
  const rows: Json[] = [];
  for (let from = 0; ; from += 1000) {
    const { data, error } = await (await sb()).from("audit_events").select("data").order("created_at").range(from, from + 999);
    if (error) throw new CloudError(503, "CLOUD_UNAVAILABLE", error.message);
    rows.push(...(data ?? []).map((r) => r.data as Json));
    if (!data || data.length < 1000) break;
  }
  const cell = (v: unknown) => {
    const s = v === null || v === undefined ? "" : typeof v === "string" ? v : JSON.stringify(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const head = ["created_at", "actor_type", "actor", "action", "entity_type", "entity_id", "reason", "before", "after"];
  const lines = [head.join(",")].concat(
    rows.map((a) =>
      [a.created_at, a.actor_type, a.actor_name ?? a.actor_id, a.action, a.entity_type, a.entity_id, a.reason, a.before, a.after]
        .map(cell)
        .join(","),
    ),
  );
  const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "focustag-audit.csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ------------------------------------------------------------------ hub status

export interface HubStatus {
  last_seen_at: string | null;
  last_sync_at: string | null;
  seq: number;
  changed_keys: string[];
  hub_version: string | null;
}

export async function hubStatus(): Promise<HubStatus | null> {
  const { data } = await (await sb()).from("hub_status").select("*").eq("id", 1).maybeSingle<HubStatus>();
  return data ?? null;
}

// Snapshot key (or "events") -> dashboard query keys to refetch.
export function queryKeysFor(key: string): string[] {
  if (key === "events") return ["events", "overview"];
  const parts = key.split("/").filter(Boolean);
  const [head, id] = parts;
  const single: Record<string, string> = { zones: "zone", policies: "policy", students: "student" };
  if (id && single[head]) return [single[head]];
  if (head === "packages") return ["catalog"];
  if (head === "cards") return ["unknown-cards"];
  return [head];
}

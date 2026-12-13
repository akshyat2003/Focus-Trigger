import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, AUDIT_EXPORT_URL, type ConfigEntry, type Role, type User } from "../api";
import { CLOUD, downloadAuditCsv } from "../cloud";
import { Badge, ErrorBox, label, Loading, Modal, PageHead, ReasonDialog, Time, useAuth } from "../ui";

// ------------------------------------------------------------------ users

function UserForm({ user, onClose }: { user: User | null; onClose: () => void }) {
  const qc = useQueryClient();
  const [username, setUsername] = useState(user?.username ?? "");
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [role, setRole] = useState<Role>(user?.role ?? "OPERATOR");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const pwOk = user ? password === "" || password.length >= 10 : password.length >= 10;
  return (
    <Modal title={user ? `Edit ${user.username}` : "New admin user"} onClose={onClose}>
      <form
        className="form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            if (user) {
              await api.patchUser(user.id, {
                role,
                display_name: displayName,
                ...(password ? { password } : {}),
              });
            } else {
              await api.createUser({ username: username.trim(), password, role, display_name: displayName || undefined });
            }
            qc.invalidateQueries({ queryKey: ["users"] });
            onClose();
          } catch (x) {
            setErr(x);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="field">Username<input value={username} onChange={(e) => setUsername(e.target.value)} disabled={!!user} required autoComplete="off" /></label>
        <label className="field">Display name<input value={displayName} onChange={(e) => setDisplayName(e.target.value)} /></label>
        <label className="field">
          Role
          <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
            <option value="VIEWER">Viewer: read only</option>
            <option value="OPERATOR">Operator: students, zones, policies, corrections</option>
            <option value="SUPER_ADMIN">Super admin: also readers, users, config, backups</option>
          </select>
        </label>
        <label className="field">
          {user ? "New password (leave blank to keep)" : "Password"}
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
          <span className="small dim">At least 10 characters.</span>
        </label>
        <ErrorBox error={err} />
        <div className="actions">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={busy || !username.trim() || !pwOk}>Save</button>
        </div>
      </form>
    </Modal>
  );
}

function Users() {
  const qc = useQueryClient();
  const me = useAuth().user;
  const q = useQuery({ queryKey: ["users"], queryFn: api.users });
  const [edit, setEdit] = useState<User | null | "new">(null);
  const [err, setErr] = useState<unknown>(null);
  if (q.isLoading) return <Loading />;
  return (
    <div className="card stack">
      {CLOUD ? (
        <>
          <h2>Hosted dashboard sign-ins</h2>
          <p className="small dim">
            People who can sign in here. They're managed on the hub (the campus Pi), which also lets a local Super
            Admin cut anyone off: <span className="mono">python -m app.cli cloud-user add someone@campus.edu --role OPERATOR</span>.
            Accounts for the hub's own dashboard are separate and are managed there.
          </p>
        </>
      ) : (
        <div className="row"><h2 className="grow">Admin users</h2><button className="primary" onClick={() => setEdit("new")}>New user</button></div>
      )}
      <ErrorBox error={q.error ?? err} />
      <table>
        <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last login</th><th /></tr></thead>
        <tbody>
          {(q.data ?? []).map((u) => (
            <tr key={u.id}>
              <td>{u.display_name || u.username}<div className="mono small dim">{u.username}</div></td>
              <td>{label(u.role)}</td>
              <td><Badge value={u.active ? "ACTIVE" : "INACTIVE"} /></td>
              <td><Time at={u.last_login_at} /></td>
              <td>
                {!CLOUD && <div className="row">
                  <button className="small" onClick={() => setEdit(u)}>Edit</button>
                  {u.id !== me.id && (
                    <button
                      className={`small ${u.active ? "danger" : ""}`}
                      onClick={async () => {
                        setErr(null);
                        try {
                          await api.patchUser(u.id, { active: !u.active });
                          qc.invalidateQueries({ queryKey: ["users"] });
                        } catch (x) {
                          setErr(x);
                        }
                      }}
                    >
                      {u.active ? "Deactivate" : "Activate"}
                    </button>
                  )}
                </div>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {edit && <UserForm user={edit === "new" ? null : edit} onClose={() => setEdit(null)} />}
    </div>
  );
}

// ------------------------------------------------------------------ config

const CONFIG_META: Record<string, { label: string; unit?: string; group: string }> = {
  site_name: { label: "Site name", group: "Site" },
  timezone: { label: "Timezone", group: "Site" },
  presence_stale_after_minutes: { label: "Presence becomes stale after", unit: "minutes", group: "Presence freshness" },
  presence_expire_after_hours: { label: "Presence expires after", unit: "hours", group: "Presence freshness" },
  duplicate_guard_seconds: { label: "Ignore repeat taps within", unit: "seconds", group: "Taps and readers" },
  reader_offline_after_seconds: { label: "Reader offline after no heartbeat for", unit: "seconds", group: "Taps and readers" },
  offline_event_max_age_seconds: { label: "Offline taps older than this are audit-only", unit: "seconds", group: "Taps and readers" },
  command_ack_timeout_seconds: { label: "Policy command acknowledgement timeout", unit: "seconds", group: "Phones" },
  device_heartbeat_seconds: { label: "Phone heartbeat interval", unit: "seconds", group: "Phones" },
  device_missed_heartbeats: { label: "Phone disconnected after missed heartbeats", unit: "heartbeats", group: "Phones" },
  pairing_token_ttl_minutes: { label: "Pairing code valid for", unit: "minutes", group: "Phones" },
  protected_packages: { label: "Protected apps (never blocked), one per line", group: "Phones" },
  tap_retention_days: { label: "Keep tap events for", unit: "days", group: "Retention and backup" },
  audit_retention_days: { label: "Keep audit events for", unit: "days", group: "Retention and backup" },
  backup_keep_days: { label: "Keep backups for", unit: "days", group: "Retention and backup" },
};

const asText = (v: unknown) => (Array.isArray(v) ? v.join("\n") : String(v ?? ""));

function Config() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["config"], queryFn: api.config });
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [confirm, setConfirm] = useState(false);

  useEffect(() => {
    if (q.data) setDraft(Object.fromEntries(Object.entries(q.data).map(([k, v]) => [k, asText(v.value)])));
  }, [q.data]);

  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const data = q.data;
  const editable = Object.entries(data).filter(([, v]) => v.editable);
  const changed = editable.filter(([k, v]) => draft[k] !== undefined && draft[k] !== asText(v.value));
  const parse = (k: string, e: ConfigEntry): unknown => {
    const raw = draft[k];
    if (Array.isArray(e.value)) return raw.split("\n").map((x) => x.trim()).filter(Boolean);
    if (typeof e.value === "number") return Number(raw);
    return raw;
  };
  const groups = [...new Set(editable.map(([k]) => CONFIG_META[k]?.group ?? "Other"))];

  return (
    <div className="card stack">
      <div className="row">
        <h2 className="grow">Configuration</h2>
        {changed.length > 0 && <button onClick={() => setDraft(Object.fromEntries(Object.entries(data).map(([k, v]) => [k, asText(v.value)])))}>Reset</button>}
        <button className="primary" disabled={!changed.length} onClick={() => setConfirm(true)}>Save {changed.length || ""} change{changed.length === 1 ? "" : "s"}</button>
      </div>
      {groups.map((g) => (
        <div key={g}>
          <h3>{g}</h3>
          <div className="form">
            {editable.filter(([k]) => (CONFIG_META[k]?.group ?? "Other") === g).map(([k, e]) => {
              const meta = CONFIG_META[k] ?? { label: k };
              return (
                <label key={k} className="field">
                  {meta.label}{meta.unit ? ` (${meta.unit})` : ""}
                  {Array.isArray(e.value) ? (
                    <textarea className="mono" rows={5} value={draft[k] ?? ""} onChange={(ev) => setDraft({ ...draft, [k]: ev.target.value })} />
                  ) : (
                    <input type={typeof e.value === "number" ? "number" : "text"} min={1} value={draft[k] ?? ""} onChange={(ev) => setDraft({ ...draft, [k]: ev.target.value })} />
                  )}
                  <span className="small dim">v{e.version}{e.updated_at ? <> · changed <Time at={e.updated_at} /></> : ""}</span>
                </label>
              );
            })}
          </div>
        </div>
      ))}
      {confirm && (
        <ReasonDialog
          title="Save configuration"
          body={<ul className="small">{changed.map(([k, e]) => <li key={k}><b>{CONFIG_META[k]?.label ?? k}</b>: {asText(e.value).replace(/\n/g, ", ")} → {draft[k].replace(/\n/g, ", ")}</li>)}</ul>}
          confirmLabel="Save"
          onConfirm={async (reason) => {
            const values = Object.fromEntries(changed.map(([k, e]) => [k, parse(k, e)]));
            const next = await api.patchConfig(values, reason);
            qc.setQueryData(["config"], next);
          }}
          onClose={() => setConfirm(false)}
        />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ backups and audit

function Backups() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["backups"], queryFn: api.backups });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  if (q.isLoading) return <Loading />;
  const b = q.data;
  return (
    <div className="card stack">
      <div className="row">
        <h2 className="grow">Backups</h2>
        <button
          className="primary"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            setErr(null);
            try {
              const r = await api.runBackup();
              qc.setQueryData(["backups"], r.status);
            } catch (x) {
              setErr(x);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Backing up…" : "Back up now"}
        </button>
      </div>
      <ErrorBox error={q.error ?? err} />
      {b && (
        <>
          {b.alert && <div className="banner warn">No backup in the last 26 hours. Check the nightly backup job and the backup disk.</div>}
          <dl className="kv">
            <dt>Last backup</dt><dd>{b.last_backup_at ? <Time at={b.last_backup_at} /> : "never"}</dd>
            <dt>Backups kept</dt><dd>{b.count}</dd>
            {b.target && <><dt>Location</dt><dd className="mono small">{b.target}</dd></>}
          </dl>
          {b.files.length > 0 && (
            <table>
              <thead><tr><th>File</th><th className="num">Size</th></tr></thead>
              <tbody>{b.files.map((f) => <tr key={f.name}><td className="mono small">{f.name}</td><td className="num">{(f.size / 1024 / 1024).toFixed(1)} MB</td></tr>)}</tbody>
            </table>
          )}
        </>
      )}
    </div>
  );
}

function AuditExport() {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  if (CLOUD) {
    return (
      <div className="card stack">
        <h2>Audit export</h2>
        <p>Downloads the cloud copy of the audit log (manual corrections, policy changes, enrollment, admin changes) as CSV. The full log, including anything older than the cloud keeps, is on the hub.</p>
        <ErrorBox error={err} />
        <div>
          <button
            className="primary"
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setErr(null);
              try {
                await downloadAuditCsv();
              } catch (x) {
                setErr(x);
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "Preparing…" : "Download audit CSV"}
          </button>
        </div>
      </div>
    );
  }
  return (
    <div className="card stack">
      <h2>Audit export</h2>
      <p>Downloads every audit event (manual corrections, policy changes, enrollment, admin changes) as CSV. The export itself is recorded in the audit log.</p>
      <div><a className="btn primary" href={AUDIT_EXPORT_URL} download>Download audit CSV</a></div>
    </div>
  );
}

export function Administration() {
  const [tab, setTab] = useState<"users" | "config" | "backups" | "audit">("users");
  return (
    <>
      <PageHead title="Administration" />
      <div className="tabs">
        <button className={tab === "users" ? "on" : ""} onClick={() => setTab("users")}>Users and roles</button>
        <button className={tab === "config" ? "on" : ""} onClick={() => setTab("config")}>Configuration</button>
        <button className={tab === "backups" ? "on" : ""} onClick={() => setTab("backups")}>Backups</button>
        <button className={tab === "audit" ? "on" : ""} onClick={() => setTab("audit")}>Audit export</button>
      </div>
      {tab === "users" && <Users />}
      {tab === "config" && <Config />}
      {tab === "backups" && <Backups />}
      {tab === "audit" && <AuditExport />}
    </>
  );
}

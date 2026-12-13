import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Device, type StudentDetail } from "../api";
import { Badge, Can, ErrorBox, issueText, Loading, PageHead, ReasonDialog, Time, useCan } from "../ui";
import { StudentTable } from "./LiveZones";
import { StudentActions } from "./StudentActions";

export function Students() {
  const [q, setQ] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [inactive, setInactive] = useState(false);
  const zones = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  const params = { q: q.trim() || undefined, zone_id: zoneId || undefined, include_inactive: inactive || undefined };
  const list = useQuery({ queryKey: ["students", params], queryFn: () => api.students(params), placeholderData: (p) => p });

  return (
    <>
      <PageHead title="Students" sub={list.data ? `${list.data.length} shown` : undefined}>
        <Can min="OPERATOR"><Link to="/enrollment" className="btn primary">Enroll student</Link></Can>
      </PageHead>
      <div className="card stack">
        <div className="row">
          <input className="grow" placeholder="Search name or student ID" value={q} onChange={(e) => setQ(e.target.value)} />
          <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
            <option value="">All zones</option>
            {(zones.data ?? []).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
          <label className="row small"><input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> Include inactive</label>
        </div>
        <ErrorBox error={list.error} />
        {list.isLoading ? <Loading /> : <StudentTable rows={list.data ?? []} showZone />}
      </div>
    </>
  );
}

function DeviceCard({ d, studentId }: { d: Device; studentId: string }) {
  const qc = useQueryClient();
  const [revoke, setRevoke] = useState(false);
  const e = d.enforcement;
  const issue = issueText(d.enforcement_issue);
  return (
    <div className="card">
      <div className="row">
        <h2 className="grow">Phone</h2>
        <Badge value={d.status === "REVOKED" ? "REVOKED" : d.connectivity} />
      </div>
      {issue && <div className="banner bad">{issue}. The student must turn it back on in Settings for blocking to work.</div>}
      <dl className="kv">
        <dt>Model</dt><dd>{[d.manufacturer, d.model].filter(Boolean).join(" ") || "—"} {d.android_version && <span className="dim">· Android {d.android_version}</span>}</dd>
        <dt>App version</dt><dd>{d.app_version ?? "—"}</dd>
        <dt>Blocking mode</dt><dd>{d.enforcement_mode ?? "—"} {d.enforcement_capable ? <Badge value="ACTIVE" /> : <span className="badge bad">Not able to block</span>}</dd>
        <dt>Last seen</dt><dd><Time at={d.last_seen_at} /></dd>
        <dt>Enrolled</dt><dd><Time at={d.enrolled_at} absolute /></dd>
        <dt>Enforcement</dt><dd><Badge value={e.status} /> {e.desired_sequence != null && <span className="dim small">seq {e.desired_sequence}, phone at {d.last_applied_sequence ?? "—"}</span>}</dd>
        <dt>Desired zone</dt><dd>{e.desired_zone_name ?? <span className="dim">none (no blocking)</span>}</dd>
        <dt>Desired policy</dt><dd>{e.desired_policy_id ? <Link to={`/policies/${e.desired_policy_id}`}>v{e.desired_policy_version}</Link> : "—"} <span className="dim small">{e.desired_packages.length} apps</span></dd>
        <dt>Issued / acknowledged</dt><dd><Time at={e.issued_at} /> / <Time at={e.acknowledged_at} /></dd>
        <dt>Installed apps reported</dt><dd>{d.inventory_count} {d.inventory_at && <span className="dim small">(<Time at={d.inventory_at} />)</span>}</dd>
      </dl>
      {e.failed_packages.length > 0 && (
        <>
          <h3>Apps not blocked</h3>
          <table>
            <tbody>
              {e.failed_packages.map((f) => (
                <tr key={f.package}><td className="mono">{f.package}</td><td>{f.reason === "NOT_INSTALLED" ? <span className="dim">Not installed (fine)</span> : <Badge value={f.reason} />}</td></tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {d.status !== "REVOKED" && (
        <Can min="OPERATOR">
          <div className="row" style={{ marginTop: 12 }}>
            <button className="danger" onClick={() => setRevoke(true)}>Revoke phone</button>
          </div>
        </Can>
      )}
      {revoke && (
        <ReasonDialog
          title="Revoke phone"
          danger
          body={
            <div className="banner warn">
              The hub sends a release so the phone stops blocking. If the phone is offline it may not receive it and
              could keep blocking until it reconnects or the app is reinstalled. Use this for lost or replaced phones.
            </div>
          }
          confirmLabel="Revoke phone"
          onConfirm={async (r) => {
            await api.revokeDevice(d.id, r);
            qc.invalidateQueries({ queryKey: ["student", studentId] });
          }}
          onClose={() => setRevoke(false)}
        />
      )}
    </div>
  );
}

function EditStudent({ s, onClose }: { s: StudentDetail; onClose: () => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(s.display_name);
  const [status, setStatus] = useState(s.status);
  return (
    <ReasonDialog
      title="Edit student"
      confirmLabel="Save"
      requireReason={status !== s.status}
      onConfirm={async (reason) => {
        await api.patchStudent(s.id, {
          ...(name !== s.display_name ? { display_name: name } : {}),
          ...(status !== s.status ? { status } : {}),
          ...(reason ? { reason } : {}),
        });
        qc.invalidateQueries({ queryKey: ["student", s.id] });
        qc.invalidateQueries({ queryKey: ["students"] });
      }}
      onClose={onClose}
    >
      <label className="field">Display name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
      <label className="field">
        Status
        <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="ACTIVE">Active</option>
          <option value="INACTIVE">Inactive (taps rejected, blocking released)</option>
        </select>
      </label>
    </ReasonDialog>
  );
}

export function StudentDetailPage() {
  const { studentId = "" } = useParams();
  const qc = useQueryClient();
  const op = useCan("OPERATOR");
  const q = useQuery({ queryKey: ["student", studentId], queryFn: () => api.student(studentId) });
  const [tab, setTab] = useState<"taps" | "sessions" | "commands" | "audit">("taps");
  const [edit, setEdit] = useState(false);
  const [revokeCard, setRevokeCard] = useState<string | null>(null);
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const s = q.data;
  const p = s.presence;
  const activeDevice = s.devices.find((d) => d.status !== "REVOKED");

  return (
    <>
      <PageHead title={s.display_name} sub={<><Link to="/students">Students</Link> · <span className="mono">{s.student_code}</span> · <Badge value={s.status} /></>}>
        {op && <button onClick={() => setEdit(true)}>Edit</button>}
        {op && !s.enrollment_complete && <Link className="btn primary" to={`/enrollment?student=${s.id}`}>Finish enrollment</Link>}
      </PageHead>
      <div className="stack">
        <div className="grid c2">
          <div className="card">
            <div className="row">
              <h2 className="grow">Presence</h2>
              <Badge value={p.status} />
            </div>
            <dl className="kv">
              <dt>Zone (tap-confirmed)</dt><dd>{p.zone ? <Link to={`/live/${p.zone.id}`}>{p.zone.name}</Link> : <span className="dim">Not in a zone{p.last_zone_name ? ` (last: ${p.last_zone_name})` : ""}</span>}</dd>
              <dt>Since</dt><dd><Time at={p.since} /></dd>
              <dt>Last tap</dt><dd><Time at={p.last_tap_at} /></dd>
              <dt>Source</dt><dd>{p.source ?? "—"}</dd>
              {p.ended_at && <><dt>Ended</dt><dd><Time at={p.ended_at} /> {p.end_reason && <span className="dim small">({p.end_reason})</span>}</dd></>}
            </dl>
            <div style={{ marginTop: 12 }}><StudentActions student={s} /></div>
          </div>

          <div className="card">
            <h2>Cards</h2>
            {s.cards.length === 0 ? (
              <div className="empty">No card registered.</div>
            ) : (
              <table>
                <thead><tr><th>Fingerprint</th><th>Status</th><th>Enrolled</th><th /></tr></thead>
                <tbody>
                  {s.cards.map((c) => (
                    <tr key={c.id}>
                      <td className="mono">{c.fingerprint}</td>
                      <td><Badge value={c.status} /></td>
                      <td><Time at={c.enrolled_at} /></td>
                      <td>{op && c.status === "ACTIVE" && <button className="small danger" onClick={() => setRevokeCard(c.id)}>Revoke</button>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {activeDevice ? <DeviceCard d={activeDevice} studentId={s.id} /> : (
          <div className="card"><h2>Phone</h2><div className="empty">No enrolled phone. {op && <Link to={`/enrollment?student=${s.id}`}>Create a pairing code</Link>}</div></div>
        )}

        <div className="card">
          <div className="tabs">
            {(["taps", "sessions", "commands", "audit"] as const).map((t) => (
              <button key={t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
                {{ taps: "Taps", sessions: "Zone history", commands: "Policy commands", audit: "Audit" }[t]}
              </button>
            ))}
          </div>
          {tab === "taps" && (
            <table>
              <thead><tr><th>Received</th><th>Zone</th><th>Result</th><th>Transition</th><th>Reader</th></tr></thead>
              <tbody>
                {s.events.map((e) => (
                  <tr key={e.id}>
                    <td><Time at={e.received_at} absolute /></td>
                    <td>{e.zone_name ?? "—"}{e.from_zone_name && <span className="dim small"> from {e.from_zone_name}</span>}</td>
                    <td><Badge value={e.result} />{e.offline_queued && <span className="chip">queued offline</span>}</td>
                    <td>{e.transition ? <Badge value={e.transition} /> : "—"}</td>
                    <td className="mono small">{e.reader_id}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {tab === "sessions" && (
            <table>
              <thead><tr><th>Zone</th><th>Entered</th><th>Ended</th><th>How</th></tr></thead>
              <tbody>
                {s.sessions.map((x) => (
                  <tr key={x.id}>
                    <td>{x.zone_name}</td>
                    <td><Time at={x.entered_at} absolute /></td>
                    <td>{x.ended_at ? <Time at={x.ended_at} absolute /> : <Badge value="ACTIVE" />}</td>
                    <td className="small">{x.source}{x.end_reason ? ` → ${x.end_reason}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {tab === "commands" && (
            <table>
              <thead><tr><th className="num">Seq</th><th>Trigger</th><th>Zone</th><th>Status</th><th>Issued</th><th>Acknowledged</th></tr></thead>
              <tbody>
                {s.commands.map((c) => (
                  <tr key={c.id}>
                    <td className="num">{c.sequence}</td>
                    <td className="small">{c.trigger}</td>
                    <td>{c.zone_name ?? <span className="dim">release</span>}</td>
                    <td><Badge value={c.status} />{c.timed_out && <span className="chip bad">timed out</span>}</td>
                    <td><Time at={c.issued_at} /></td>
                    <td><Time at={c.acknowledged_at} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {tab === "audit" && (
            <table>
              <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Reason</th></tr></thead>
              <tbody>
                {s.audit.map((a) => (
                  <tr key={a.id}>
                    <td><Time at={a.created_at} absolute /></td>
                    <td>{a.actor_name ?? a.actor_type}</td>
                    <td className="mono small">{a.action}</td>
                    <td>{a.reason ?? <span className="dim">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {edit && <EditStudent s={s} onClose={() => setEdit(false)} />}
      {revokeCard && (
        <ReasonDialog
          title="Revoke card"
          danger
          body="Taps with this card will be rejected immediately. Register a replacement card afterwards."
          confirmLabel="Revoke card"
          onConfirm={async (r) => {
            await api.revokeCard(revokeCard, r);
            qc.invalidateQueries({ queryKey: ["student", s.id] });
          }}
          onClose={() => setRevokeCard(null)}
        />
      )}
    </>
  );
}

import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, type AuditEvent, type TapEvent } from "../api";
import { Badge, ErrorBox, Loading, Modal, PageHead, Time } from "../ui";

const RESULTS = [
  "ACCEPTED", "DUPLICATE", "REJECTED", "OFFLINE_REPLAY_AUDIT_ONLY",
  "CHECK_IN", "CHECK_OUT", "TRANSFER", "REJECTED_UNKNOWN_CARD", "REJECTED_INACTIVE_STUDENT", "REJECTED_READER", "STALE_OFFLINE_EVENT",
];

const toIso = (local: string) => (local ? new Date(local).toISOString() : undefined);

export function EventLog() {
  const [kind, setKind] = useState<"tap" | "audit">("tap");
  const [zoneId, setZoneId] = useState("");
  const [readerId, setReaderId] = useState("");
  const [result, setResult] = useState("");
  const [action, setAction] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [page, setPage] = useState(1);
  const [detail, setDetail] = useState<AuditEvent | null>(null);
  const pageSize = 50;

  const zones = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  const readers = useQuery({ queryKey: ["readers"], queryFn: api.readers });
  const params = kind === "tap"
    ? { kind, zone_id: zoneId || undefined, reader_id: readerId || undefined, result: result || undefined, since: toIso(since), until: toIso(until), page, page_size: pageSize }
    : { kind, action: action.trim() || undefined, since: toIso(since), until: toIso(until), page, page_size: pageSize };
  const q = useQuery({ queryKey: ["events", params], queryFn: () => api.events(params), placeholderData: (p) => p });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / pageSize)) : 1;
  const reset = (fn: () => void) => { fn(); setPage(1); };

  return (
    <>
      <PageHead title="Event log" sub={q.data ? `${q.data.total} events` : undefined} />
      <div className="card stack">
        <div className="tabs">
          <button className={kind === "tap" ? "on" : ""} onClick={() => reset(() => setKind("tap"))}>Taps</button>
          <button className={kind === "audit" ? "on" : ""} onClick={() => reset(() => setKind("audit"))}>Audit</button>
        </div>
        <div className="row" style={{ flexWrap: "wrap" }}>
          {kind === "tap" ? (
            <>
              <select value={zoneId} onChange={(e) => reset(() => setZoneId(e.target.value))}>
                <option value="">All zones</option>
                {(zones.data ?? []).map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
              </select>
              <select value={readerId} onChange={(e) => reset(() => setReaderId(e.target.value))}>
                <option value="">All readers</option>
                {(readers.data ?? []).map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
              </select>
              <select value={result} onChange={(e) => reset(() => setResult(e.target.value))}>
                <option value="">Any result</option>
                {RESULTS.map((r) => <option key={r} value={r}>{r.replace(/_/g, " ").toLowerCase()}</option>)}
              </select>
            </>
          ) : (
            <input placeholder="Action, e.g. MANUAL_MOVE" value={action} onChange={(e) => reset(() => setAction(e.target.value.toUpperCase()))} />
          )}
          <label className="row small">From <input type="datetime-local" value={since} onChange={(e) => reset(() => setSince(e.target.value))} /></label>
          <label className="row small">To <input type="datetime-local" value={until} onChange={(e) => reset(() => setUntil(e.target.value))} /></label>
        </div>
        <ErrorBox error={q.error} />
        {q.isLoading ? <Loading /> : kind === "tap" ? (
          <table>
            <thead><tr><th>Received</th><th>Student</th><th>Zone</th><th>Result</th><th>Transition</th><th>Reader</th><th>Policy</th></tr></thead>
            <tbody>
              {(q.data?.items as TapEvent[] | undefined ?? []).map((e) => (
                <tr key={e.id}>
                  <td><Time at={e.received_at} absolute />{e.offline_queued && <div className="small dim">reader time <Time at={e.reader_time} absolute /></div>}</td>
                  <td>{e.student_id ? <Link to={`/students/${e.student_id}`}>{e.student_name ?? e.student_id}</Link> : <span className="dim">unknown card</span>}</td>
                  <td>{e.zone_name ?? "—"}{e.from_zone_name && <span className="small dim"> from {e.from_zone_name}</span>}</td>
                  <td><Badge value={e.result} />{e.offline_queued && <span className="chip">queued offline</span>}</td>
                  <td>{e.transition ? <Badge value={e.transition} /> : "—"}{e.reason && <div className="small dim">{e.reason}</div>}</td>
                  <td className="mono small">{e.reader_id}</td>
                  <td className="small">{e.policy_id ? `${e.policy_id} v${e.policy_version}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <table>
            <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Entity</th><th>Reason</th><th /></tr></thead>
            <tbody>
              {(q.data?.items as AuditEvent[] | undefined ?? []).map((a) => (
                <tr key={a.id}>
                  <td><Time at={a.created_at} absolute /></td>
                  <td>{a.actor_name ?? a.actor_id ?? a.actor_type}<div className="small dim">{a.actor_type}</div></td>
                  <td className="mono small">{a.action}</td>
                  <td className="small">
                    {a.entity_type === "student" && a.entity_id ? <Link to={`/students/${a.entity_id}`}>student</Link> : a.entity_type ?? "—"}
                    {a.entity_id && a.entity_type !== "student" && <span className="mono dim"> {a.entity_id}</span>}
                  </td>
                  <td>{a.reason ?? <span className="dim">—</span>}</td>
                  <td>{(a.before != null || a.after != null) && <button className="small ghost" onClick={() => setDetail(a)}>Details</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="pager">
          <button className="small" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span className="small">Page {page} of {pages}</span>
          <button className="small" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      </div>
      {detail && (
        <Modal title={detail.action} onClose={() => setDetail(null)} wide>
          <div className="grid c2">
            <div><h3>Before</h3><pre className="json">{JSON.stringify(detail.before, null, 2)}</pre></div>
            <div><h3>After</h3><pre className="json">{JSON.stringify(detail.after, null, 2)}</pre></div>
          </div>
          <div className="actions"><button onClick={() => setDetail(null)}>Close</button></div>
        </Modal>
      )}
    </>
  );
}

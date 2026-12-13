import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Badge, ErrorBox, issueText, Kpi, Loading, PageHead, Time, useCan } from "../ui";

export function OverviewPage() {
  const q = useQuery({ queryKey: ["overview"], queryFn: api.overview });
  const superAdmin = useCan("SUPER_ADMIN");
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const o = q.data;
  const e = o.enforcement;
  const enfProblems = e.PARTIAL + e.FAILED + e.UNAVAILABLE + e.OUT_OF_SYNC;

  return (
    <>
      <PageHead title="Overview" sub={<>Updated <Time at={o.generated_at} /></>} />
      <div className="stack">
        {o.readers.offline + o.readers.error > 0 && (
          <div className="banner bad">
            {o.readers.offline + o.readers.error} reader(s) offline or in error. Taps in those zones are not reaching
            the hub. <Link to="/readers">Check readers</Link>
          </div>
        )}
        {superAdmin && o.backup.alert && (
          <div className="banner warn">
            Last backup {o.backup.last_backup_at ? <Time at={o.backup.last_backup_at} /> : "never ran"}. Backups should run
            daily. <Link to="/admin">Backup status</Link>
          </div>
        )}

        <div className="grid k4">
          <Kpi label="Students in a zone" value={o.students.in_zone} hint={`${o.students.active} active · ${o.students.checked_out} not in a zone`} />
          <Kpi
            label="Readers online"
            value={`${o.readers.online}/${o.readers.total}`}
            tone={o.readers.online < o.readers.total ? "bad" : "good"}
            hint={o.readers.error ? `${o.readers.error} need attention` : "Heartbeat within 90 s"}
          />
          <Kpi
            label="Phones connected"
            value={`${o.devices.connected}/${o.devices.total}`}
            tone={o.devices.total === 0 ? undefined : o.devices.disconnected ? "warn" : "good"}
            hint={o.devices.total === 0 ? "No phones enrolled yet" : o.devices.blocking_disabled ? `${o.devices.blocking_disabled} with blocking switched off` : "All can block apps"}
          />
          <Kpi
            label="Enforcement problems"
            value={enfProblems}
            tone={enfProblems ? "bad" : "good"}
            hint={`${e.APPLIED} applied · ${e.PENDING} pending`}
          />
        </div>

        <div className="grid c2">
          <div className="card">
            <h2>Zones</h2>
            {o.zones.length === 0 ? (
              <div className="empty">No zones yet. <Link to="/zones">Create one</Link></div>
            ) : (
              <table>
                <thead>
                  <tr><th>Zone</th><th className="num">Students</th><th>Reader</th><th>Policy</th></tr>
                </thead>
                <tbody>
                  {o.zones.filter((z) => z.active).map((z) => (
                    <tr key={z.id}>
                      <td><Link to={`/live/${z.id}`}>{z.name}</Link></td>
                      <td className="num">{z.active_students}</td>
                      <td>{z.reader ? <Badge value={z.reader.health} /> : <span className="dim">none</span>}</td>
                      <td>{z.policy?.name ?? <span className="badge warn">No policy</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          <div className="card">
            <h2>Presence</h2>
            <dl className="kv">
              <dt>Stale (no tap for 30 min+)</dt><dd>{o.students.stale}</dd>
              <dt>Manual overrides</dt><dd>{o.students.manual}</dd>
              <dt>Enrollment incomplete</dt><dd>{o.students.enrollment_incomplete ? <Link to="/students">{o.students.enrollment_incomplete}</Link> : 0}</dd>
              <dt>Offline replays (24 h, audit only)</dt><dd>{o.offline_replays_24h}</dd>
            </dl>
            <p className="small dim">Zones are tap-confirmed: they show where a student last tapped, not where they are now.</p>
          </div>
        </div>

        <div className="card">
          <h2>Exceptions</h2>
          {o.exceptions.length === 0 ? (
            <div className="empty">Every student's phone has applied its policy.</div>
          ) : (
            <table>
              <thead>
                <tr><th>Student</th><th>Zone</th><th>Enforcement</th><th>Phone</th><th>Problem</th></tr>
              </thead>
              <tbody>
                {o.exceptions.map((x) => (
                  <tr key={x.student_id}>
                    <td><Link to={`/students/${x.student_id}`}>{x.display_name}</Link></td>
                    <td>{x.zone ?? <span className="dim">—</span>}</td>
                    <td><Badge value={x.enforcement} /></td>
                    <td><Badge value={x.connectivity} /></td>
                    <td className="small">
                      {issueText(x.issue) ??
                        (x.failed_packages.length
                          ? `${x.failed_packages.length} app(s) not blocked: ${x.failed_packages.slice(0, 3).map((f) => f.package).join(", ")}${x.failed_packages.length > 3 ? "…" : ""}`
                          : "—")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </>
  );
}

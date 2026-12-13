import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, type StudentRow } from "../api";
import { Badge, ErrorBox, issueText, Kpi, Loading, PageHead, Time } from "../ui";
import { StudentActions } from "./StudentActions";

export function LiveZones() {
  const q = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const zones = q.data.filter((z) => z.active);
  return (
    <>
      <PageHead title="Live zones" sub="Tap-confirmed: each student is shown in the zone where they last tapped." />
      {zones.length === 0 ? (
        <div className="card empty">No active zones. <Link to="/zones">Set up zones</Link></div>
      ) : (
        <div className="grid cards">
          {zones.map((z) => (
            <Link key={z.id} to={`/live/${z.id}`} className="card zone-card">
              <div className="row">
                <h3 className="grow">{z.name}</h3>
                {z.reader ? <Badge value={z.reader.health} /> : <span className="badge warn">No reader</span>}
              </div>
              <div className="count">{z.active_students}</div>
              <div className="small dim">
                {z.active_students === 1 ? "student" : "students"} · {z.policy?.name ?? "no policy"}
                {z.location_label ? ` · ${z.location_label}` : ""}
              </div>
              {z.reader && <div className="small dim">Reader seen <Time at={z.reader.last_seen_at} /></div>}
            </Link>
          ))}
        </div>
      )}
    </>
  );
}

export function StudentTable({ rows, showZone, actions }: { rows: StudentRow[]; showZone?: boolean; actions?: boolean }) {
  if (rows.length === 0) return <div className="empty">No students.</div>;
  return (
    <table>
      <thead>
        <tr>
          <th>ID</th>
          <th>Name</th>
          {showZone && <th>Zone (tap-confirmed)</th>}
          <th>Last tap</th>
          <th>Freshness</th>
          <th>Phone</th>
          <th>Enforcement</th>
          {actions && <th />}
        </tr>
      </thead>
      <tbody>
        {rows.map((s) => {
          const d = s.device;
          const issue = issueText(d?.enforcement_issue);
          return (
            <tr key={s.id}>
              <td className="mono">{s.student_code}</td>
              <td>
                <Link to={`/students/${s.id}`}>{s.display_name}</Link>
                {!s.enrollment_complete && <span className="chip bad" title="Card or phone missing">incomplete</span>}
              </td>
              {showZone && <td>{s.presence.zone?.name ?? <span className="dim">—</span>}</td>}
              <td><Time at={s.presence.last_tap_at} /></td>
              <td><Badge value={s.presence.status} /></td>
              <td>
                {d ? (
                  <Badge value={d.connectivity} title={d.last_seen_at ? `Last seen ${new Date(d.last_seen_at).toLocaleString()}` : undefined} />
                ) : (
                  <span className="dim">no phone</span>
                )}
                {d?.connectivity === "DISCONNECTED" && <div className="small dim">seen <Time at={d.last_seen_at} /></div>}
              </td>
              <td>
                <Badge value={d?.enforcement.status} />
                {issue && <div className="small error">{issue}</div>}
              </td>
              {actions && <td><StudentActions student={s} compact /></td>}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function ZoneDetail() {
  const { zoneId = "" } = useParams();
  const q = useQuery({ queryKey: ["zone", zoneId], queryFn: () => api.zone(zoneId) });
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const z = q.data;
  const rows = [...(z.students ?? [])].sort((a, b) => a.display_name.localeCompare(b.display_name));
  return (
    <>
      <PageHead
        title={z.name}
        sub={<><Link to="/live">Live zones</Link> · {z.zone_code}{z.location_label ? ` · ${z.location_label}` : ""}</>}
      />
      <div className="stack">
        <div className="grid k4">
          <Kpi label="Students here" value={rows.length} hint="Tap-confirmed" />
          <Kpi
            label="Reader"
            value={z.reader ? <Badge value={z.reader.health} /> : <span className="badge warn">None assigned</span>}
            hint={z.reader ? <>{z.reader.id} · heartbeat <Time at={z.reader.last_seen_at} /></> : undefined}
          />
          <Kpi
            label="Policy"
            value={z.policy ? <Link to={`/policies/${z.policy.id}`}>{z.policy.name}</Link> : <span className="badge warn">No policy</span>}
            hint={z.policy ? `v${z.policy.published_version ?? "–"} · ${z.policy.package_count} apps blocked` : "Nothing is blocked here"}
          />
          <Kpi label="Not connected" value={rows.filter((r) => r.device?.connectivity !== "CONNECTED").length} hint="Phones in this zone that are offline or missing" />
        </div>
        <div className="card">
          <StudentTable rows={rows} actions />
        </div>
      </div>
    </>
  );
}

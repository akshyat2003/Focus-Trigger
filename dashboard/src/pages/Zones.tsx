import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Zone } from "../api";
import { Badge, Can, ErrorBox, Loading, Modal, PageHead, ReasonDialog, useCan } from "../ui";

function ZoneForm({ zone, onClose }: { zone: Zone | null; onClose: () => void }) {
  const qc = useQueryClient();
  const policies = useQuery({ queryKey: ["policies"], queryFn: api.policies });
  const [code, setCode] = useState(zone?.zone_code ?? "");
  const [name, setName] = useState(zone?.name ?? "");
  const [desc, setDesc] = useState(zone?.description ?? "");
  const [loc, setLoc] = useState(zone?.location_label ?? "");
  const [policyId, setPolicyId] = useState(zone?.policy?.id ?? "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const policyChanged = !!zone && policyId !== (zone.policy?.id ?? "");
  const affects = policyChanged && zone ? zone.active_students : 0;

  return (
    <Modal title={zone ? `Edit ${zone.name}` : "New zone"} onClose={onClose}>
      <form
        className="form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            if (zone) {
              await api.patchZone(zone.id, {
                name, description: desc, location_label: loc,
                ...(policyChanged ? (policyId ? { policy_id: policyId } : { clear_policy: true }) : {}),
                ...(reason ? { reason } : {}),
              });
            } else {
              await api.createZone({ zone_code: code.trim(), name, description: desc || undefined, location_label: loc || undefined, policy_id: policyId || null });
            }
            qc.invalidateQueries({ queryKey: ["zones"] });
            qc.invalidateQueries({ queryKey: ["zone"] });
            qc.invalidateQueries({ queryKey: ["overview"] });
            onClose();
          } catch (x) {
            setErr(x);
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="form-row">
          <label className="field">Zone code<input value={code} onChange={(e) => setCode(e.target.value)} disabled={!!zone} pattern="[A-Za-z0-9_.\-]{2,64}" required placeholder="library" /></label>
          <label className="field">Name<input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Library" /></label>
        </div>
        <label className="field">Location<input value={loc} onChange={(e) => setLoc(e.target.value)} placeholder="Block A, ground floor" /></label>
        <label className="field">Description<textarea value={desc} onChange={(e) => setDesc(e.target.value)} /></label>
        <label className="field">
          Policy (apps blocked in this zone)
          <select value={policyId} onChange={(e) => setPolicyId(e.target.value)}>
            <option value="">No policy (nothing blocked)</option>
            {(policies.data ?? []).map((p) => (
              <option key={p.id} value={p.id} disabled={!p.published}>
                {p.name}{p.published ? ` · v${p.published.version}, ${p.published.packages.length} apps` : " · not published"}
              </option>
            ))}
          </select>
        </label>
        {policyChanged && (
          <>
            <div className="banner warn">
              {affects > 0
                ? `${affects} student(s) currently in this zone will get the new policy immediately.`
                : "Students who tap in from now on get the new policy."}
            </div>
            <label className="field">Reason (recorded in the audit log)<input value={reason} onChange={(e) => setReason(e.target.value)} /></label>
          </>
        )}
        <ErrorBox error={err} />
        <div className="actions">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={busy || !name.trim() || (!zone && code.trim().length < 2)}>{busy ? "Saving…" : "Save"}</button>
        </div>
      </form>
    </Modal>
  );
}

export function Zones() {
  const qc = useQueryClient();
  const op = useCan("OPERATOR");
  const q = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  const [edit, setEdit] = useState<Zone | null | "new">(null);
  const [toggle, setToggle] = useState<Zone | null>(null);
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;

  return (
    <>
      <PageHead title="Zones" sub="Each zone has one reader and one policy.">
        <Can min="OPERATOR"><button className="primary" onClick={() => setEdit("new")}>New zone</button></Can>
      </PageHead>
      <div className="card">
        {q.data.length === 0 ? <div className="empty">No zones yet.</div> : (
          <table>
            <thead><tr><th>Zone</th><th>Code</th><th>Location</th><th>Reader</th><th>Policy</th><th className="num">Students</th><th>Status</th>{op && <th />}</tr></thead>
            <tbody>
              {q.data.map((z) => (
                <tr key={z.id}>
                  <td><Link to={`/live/${z.id}`}>{z.name}</Link></td>
                  <td className="mono small">{z.zone_code}</td>
                  <td className="small">{z.location_label ?? "—"}</td>
                  <td>{z.reader ? <><Badge value={z.reader.health} /> <span className="mono small">{z.reader.id}</span></> : <span className="badge warn">None</span>}</td>
                  <td>{z.policy ? <Link to={`/policies/${z.policy.id}`}>{z.policy.name}</Link> : <span className="dim">none</span>}{z.policy && <span className="dim small"> · {z.policy.package_count} apps</span>}</td>
                  <td className="num">{z.active_students}</td>
                  <td><Badge value={z.active ? "ACTIVE" : "INACTIVE"} /></td>
                  {op && (
                    <td>
                      <div className="row">
                        <button className="small" onClick={() => setEdit(z)}>Edit</button>
                        <button className="small" onClick={() => setToggle(z)}>{z.active ? "Deactivate" : "Activate"}</button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {edit && <ZoneForm zone={edit === "new" ? null : edit} onClose={() => setEdit(null)} />}
      {toggle && (
        <ReasonDialog
          title={`${toggle.active ? "Deactivate" : "Activate"} ${toggle.name}`}
          danger={toggle.active}
          body={toggle.active ? "Taps on this zone's reader will be rejected. The zone must be empty first." : "The zone starts accepting taps again."}
          confirmLabel={toggle.active ? "Deactivate" : "Activate"}
          onConfirm={async (reason) => {
            await api.patchZone(toggle.id, { active: !toggle.active, reason });
            qc.invalidateQueries({ queryKey: ["zones"] });
          }}
          onClose={() => setToggle(null)}
        />
      )}
    </>
  );
}

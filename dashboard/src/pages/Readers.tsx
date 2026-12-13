import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Reader } from "../api";
import { CLOUD } from "../cloud";
import { Badge, Can, Copy, ErrorBox, Loading, Modal, PageHead, ReasonDialog, Time, useCan } from "../ui";

function SecretBanner({ reader, onDone }: { reader: Reader; onDone: () => void }) {
  return (
    <div className="banner secret">
      <div className="row">
        <b className="grow">Provisioning secret for reader {reader.id}</b>
        <button className="small" onClick={onDone}>I've saved it</button>
      </div>
      <p>
        This is shown <b>once</b>. Enter it in the reader's provisioning config together with its ID and the hub
        address. It cannot be shown again: if it is lost, rotate the secret.
      </p>
      <div className="row">
        <code className="grow">{reader.provisioning_secret}</code>
        <Copy text={reader.provisioning_secret ?? ""} />
      </div>
    </div>
  );
}

function RegisterReader({ onClose, onCreated }: { onClose: () => void; onCreated: (r: Reader) => void }) {
  const zones = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  const [id, setId] = useState("");
  const [label, setLabel] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [hw, setHw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const free = (zones.data ?? []).filter((z) => z.active && !z.reader);
  return (
    <Modal title="Register reader" onClose={onClose}>
      <form
        className="form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            const r = await api.createReader({ reader_id: id.trim(), label: label || undefined, zone_id: zoneId || null, hardware_revision: hw || undefined });
            onCreated(r);
            onClose();
          } catch (x) {
            setErr(x);
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="field">Reader ID<input value={id} onChange={(e) => setId(e.target.value)} placeholder="e.g. lib-1" pattern="[A-Za-z0-9_.\-]{2,64}" required autoFocus /></label>
        <label className="field">Label<input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Library main door" /></label>
        <label className="field">
          Zone
          <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
            <option value="">Unassigned</option>
            {free.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
          </select>
          <span className="small dim">One active reader per zone. Zones that already have a reader are not listed.</span>
        </label>
        <label className="field">Hardware revision<input value={hw} onChange={(e) => setHw(e.target.value)} placeholder="optional" /></label>
        <ErrorBox error={err} />
        <div className="actions">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={busy || id.trim().length < 2}>{busy ? "Registering…" : "Register"}</button>
        </div>
      </form>
    </Modal>
  );
}

function AssignZone({ reader, onClose }: { reader: Reader; onClose: () => void }) {
  const qc = useQueryClient();
  const zones = useQuery({ queryKey: ["zones"], queryFn: api.zones });
  const [zoneId, setZoneId] = useState(reader.zone?.id ?? "");
  const free = (zones.data ?? []).filter((z) => z.active && (!z.reader || z.reader.id === reader.id));
  return (
    <ReasonDialog
      title={`Assign ${reader.id}`}
      confirmLabel="Save"
      requireReason={false}
      onConfirm={async (reason) => {
        await api.patchReader(reader.id, zoneId ? { zone_id: zoneId, reason: reason || undefined } : { unassign: true, reason: reason || undefined });
        qc.invalidateQueries({ queryKey: ["readers"] });
        qc.invalidateQueries({ queryKey: ["zones"] });
      }}
      onClose={onClose}
    >
      <label className="field">
        Zone
        <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
          <option value="">Unassigned (taps rejected)</option>
          {free.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
        </select>
      </label>
    </ReasonDialog>
  );
}

export function Readers() {
  const qc = useQueryClient();
  const sa = useCan("SUPER_ADMIN");
  const q = useQuery({ queryKey: ["readers"], queryFn: api.readers });
  const [adding, setAdding] = useState(false);
  const [secret, setSecret] = useState<Reader | null>(null);
  const [assign, setAssign] = useState<Reader | null>(null);
  const [act, setAct] = useState<{ r: Reader; kind: "rotate" | "revoke" } | null>(null);
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;

  return (
    <>
      <PageHead title="Readers" sub="A reader is online when it has sent a heartbeat in the last 90 seconds.">
        {!CLOUD && <Can min="SUPER_ADMIN"><button className="primary" onClick={() => setAdding(true)}>Register reader</button></Can>}
      </PageHead>
      <div className="stack">
        {secret && <SecretBanner reader={secret} onDone={() => setSecret(null)} />}
        <div className="card">
          {q.data.length === 0 ? <div className="empty">No readers registered.</div> : (
            <table>
              <thead>
                <tr><th>Reader</th><th>Zone</th><th>Health</th><th>Last heartbeat</th><th>Last tap</th><th>NFC</th><th className="num">Clock skew</th><th>Firmware</th>{sa && <th />}</tr>
              </thead>
              <tbody>
                {q.data.map((r) => (
                  <tr key={r.id}>
                    <td><div className="mono">{r.id}</div>{r.label && <div className="small dim">{r.label}</div>}</td>
                    <td>{r.zone ? <Link to={`/live/${r.zone.id}`}>{r.zone.name}</Link> : <span className="dim">unassigned</span>}</td>
                    <td><Badge value={r.health} /></td>
                    <td><Time at={r.last_seen_at} /></td>
                    <td><Time at={r.last_event_at} /></td>
                    <td>{r.nfc_ok == null ? <span className="dim">—</span> : r.nfc_ok ? <Badge value="ONLINE" title="NFC module OK" /> : <span className="badge bad">Fault</span>}</td>
                    <td className="num">{r.clock_skew_seconds == null ? "—" : <span className={Math.abs(r.clock_skew_seconds) > 60 ? "error" : ""}>{r.clock_skew_seconds}s</span>}</td>
                    <td className="small">{r.firmware_version ?? "—"}{r.hardware_revision && <div className="dim">{r.hardware_revision}</div>}</td>
                    {sa && (
                      <td>
                        <div className="row">
                          {r.status !== "REVOKED" && <button className="small" onClick={() => setAssign(r)}>Assign</button>}
                          {!CLOUD && <button className="small" onClick={() => setAct({ r, kind: "rotate" })}>{r.status === "REVOKED" ? "Reactivate" : "Rotate secret"}</button>}
                          {r.status !== "REVOKED" && <button className="small danger" onClick={() => setAct({ r, kind: "revoke" })}>Revoke</button>}
                        </div>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>

      {adding && <RegisterReader onClose={() => setAdding(false)} onCreated={(r) => { setSecret(r); qc.invalidateQueries({ queryKey: ["readers"] }); }} />}
      {assign && <AssignZone reader={assign} onClose={() => setAssign(null)} />}
      {act && (
        <ReasonDialog
          title={act.kind === "revoke" ? `Revoke reader ${act.r.id}` : `${act.r.status === "REVOKED" ? "Reactivate" : "Rotate secret for"} ${act.r.id}`}
          danger={act.kind === "revoke"}
          body={act.kind === "revoke"
            ? "The hub will reject every request signed by this reader. Students already in its zone stay there until they tap elsewhere or are checked out."
            : "A new provisioning secret is generated and the old one stops working at once. The reader must be re-provisioned with the new secret."}
          confirmLabel={act.kind === "revoke" ? "Revoke" : "Generate new secret"}
          onConfirm={async (reason) => {
            if (act.kind === "revoke") await api.revokeReader(act.r.id, reason);
            else setSecret(await api.rotateReader(act.r.id, reason));
            qc.invalidateQueries({ queryKey: ["readers"] });
            qc.invalidateQueries({ queryKey: ["zones"] });
          }}
          onClose={() => setAct(null)}
        />
      )}
    </>
  );
}

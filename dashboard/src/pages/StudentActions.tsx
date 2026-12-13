import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type StudentRow } from "../api";
import { ReasonDialog, useCan } from "../ui";

type Action = "checkout" | "move" | "resend" | null;

/**
 * Manual corrections from PRD 12.4. All need a reason and are audited; a move
 * also needs an explicit confirmation because it changes enforcement on a phone
 * without a physical tap.
 */
export function StudentActions({ student, compact }: { student: StudentRow; compact?: boolean }) {
  const can = useCan("OPERATOR");
  const qc = useQueryClient();
  const [open, setOpen] = useState<Action>(null);
  const [zoneId, setZoneId] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const zones = useQuery({ queryKey: ["zones"], queryFn: api.zones, enabled: open === "move" });

  if (!can) return null;
  const done = () => {
    qc.invalidateQueries({ queryKey: ["student"] });
    qc.invalidateQueries({ queryKey: ["students"] });
    qc.invalidateQueries({ queryKey: ["zone"] });
    qc.invalidateQueries({ queryKey: ["overview"] });
  };
  const cls = compact ? "small" : "";
  const inZone = !!student.presence.zone;

  return (
    <>
      <div className="row">
        <button className={cls} disabled={!inZone} onClick={() => setOpen("checkout")} title={inZone ? "" : "Not in a zone"}>
          Check out
        </button>
        <button className={cls} onClick={() => { setZoneId(""); setConfirmed(false); setOpen("move"); }}>Move</button>
        <button className={cls} disabled={!student.device} onClick={() => setOpen("resend")} title={student.device ? "" : "No enrolled phone"}>
          Resend policy
        </button>
      </div>

      {open === "checkout" && (
        <ReasonDialog
          title={`Check out ${student.display_name}`}
          body={<>Ends their presence in <b>{student.presence.zone?.name}</b> and tells their phone to lift app blocking.</>}
          confirmLabel="Check out"
          onConfirm={async (r) => { await api.checkout(student.id, r); done(); }}
          onClose={() => setOpen(null)}
        />
      )}

      {open === "move" && (
        <ReasonDialog
          title={`Move ${student.display_name}`}
          body={<>Records the student in another zone without a tap and sends that zone's policy to their phone.</>}
          confirmLabel="Move student"
          danger
          onConfirm={async (r) => {
            if (!zoneId || !confirmed) throw new Error("Choose a zone and tick the confirmation.");
            await api.move(student.id, zoneId, r);
            done();
          }}
          onClose={() => setOpen(null)}
        >
          <label className="field">
            Destination zone
            <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
              <option value="">Choose…</option>
              {(zones.data ?? []).filter((z) => z.active && z.id !== student.presence.zone?.id).map((z) => (
                <option key={z.id} value={z.id}>{z.name}{z.policy ? "" : " (no policy)"}</option>
              ))}
            </select>
          </label>
          <label className="row small">
            <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            I confirm this student is physically in the destination zone.
          </label>
        </ReasonDialog>
      )}

      {open === "resend" && (
        <ReasonDialog
          title={`Resend policy to ${student.display_name}`}
          body="Sends a fresh copy of the current zone policy. The previous pending command is superseded."
          confirmLabel="Resend"
          onConfirm={async (r) => { await api.resend(student.id, r); done(); }}
          onClose={() => setOpen(null)}
        />
      )}
    </>
  );
}

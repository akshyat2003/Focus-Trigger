import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import QRCode from "qrcode";
import { api, type PairingToken, type StudentRow } from "../api";
import { CLOUD } from "../cloud";
import { Badge, Copy, ErrorBox, issueText, PageHead, Time, useTick } from "../ui";

// PRD 9: create student -> register card -> pair phone -> verify.

function StepStudent({ onPicked }: { onPicked: (s: StudentRow) => void }) {
  const qc = useQueryClient();
  const [mode, setMode] = useState<"new" | "existing">("new");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const found = useQuery({ queryKey: ["students", { q }], queryFn: () => api.students({ q }), enabled: mode === "existing" && q.trim().length > 1 });

  return (
    <div className="card stack">
      <div className="tabs">
        <button className={mode === "new" ? "on" : ""} onClick={() => setMode("new")}>New student</button>
        <button className={mode === "existing" ? "on" : ""} onClick={() => setMode("existing")}>Existing student</button>
      </div>
      {mode === "new" ? (
        <form
          className="form"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setErr(null);
            try {
              const s = await api.createStudent(code.trim(), name.trim());
              qc.invalidateQueries({ queryKey: ["students"] });
              onPicked(s);
            } catch (x) {
              setErr(x);
            } finally {
              setBusy(false);
            }
          }}
        >
          <div className="form-row">
            <label className="field">Student ID<input value={code} onChange={(e) => setCode(e.target.value)} required autoFocus placeholder="Institution roll number" /></label>
            <label className="field">Display name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>
          </div>
          <ErrorBox error={err} />
          <div className="actions"><button className="primary" disabled={busy || !code.trim() || !name.trim()}>Create and continue</button></div>
        </form>
      ) : (
        <>
          <input placeholder="Search name or student ID" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
          <table>
            <tbody>
              {(found.data ?? []).map((s) => (
                <tr key={s.id}>
                  <td className="mono">{s.student_code}</td>
                  <td>{s.display_name}</td>
                  <td>{s.card ? "card ✓" : <span className="dim">no card</span>} · {s.device ? "phone ✓" : <span className="dim">no phone</span>}</td>
                  <td><button className="small primary" onClick={() => onPicked(s)}>Select</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}

function StepCard({ student, onDone }: { student: StudentRow; onDone: () => void }) {
  const qc = useQueryClient();
  const readers = useQuery({ queryKey: ["readers"], queryFn: api.readers });
  const [readerId, setReaderId] = useState("");
  const [uid, setUid] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const taps = useQuery({
    queryKey: ["unknown-cards", readerId],
    queryFn: () => api.unknownCards(readerId || undefined),
    refetchInterval: 2000,
  });
  useTick();

  const register = async (b: { raw_credential?: string; from_event_id?: string }) => {
    setBusy(true);
    setErr(null);
    try {
      await api.registerCard(student.id, b);
      qc.invalidateQueries({ queryKey: ["student", student.id] });
      onDone();
    } catch (x) {
      setErr(x);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card stack">
      {student.card && (
        <div className="banner info">
          {student.display_name} already has card <span className="mono">{student.card.fingerprint}</span>. Registering a new one
          replaces it. <button className="small" onClick={onDone}>Keep existing card</button>
        </div>
      )}
      <h3>Tap the new card on any reader</h3>
      <p className="small dim">Unknown cards tapped in the last 30 minutes appear here within a few seconds. Only a fingerprint is shown, never the raw UID.</p>
      <select value={readerId} onChange={(e) => setReaderId(e.target.value)}>
        <option value="">Any reader</option>
        {(readers.data ?? []).filter((r) => r.status !== "REVOKED").map((r) => <option key={r.id} value={r.id}>{r.id}{r.zone ? ` · ${r.zone.name}` : ""}</option>)}
      </select>
      <table>
        <thead><tr><th>Tapped</th><th>Reader</th><th>Card fingerprint</th><th /></tr></thead>
        <tbody>
          {(taps.data ?? []).length === 0 && <tr><td colSpan={4} className="empty">Waiting for a tap…</td></tr>}
          {(taps.data ?? []).map((t) => (
            <tr key={t.event_id}>
              <td><Time at={t.received_at} /></td>
              <td className="mono small">{t.reader_id}</td>
              <td className="mono">{t.fingerprint}</td>
              <td><button className="small primary" disabled={busy} onClick={() => register({ from_event_id: t.event_id })}>Use this card</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      {CLOUD ? (
        <p className="small dim">Typing a card UID is only possible on the hub's own dashboard: UIDs never pass through the cloud.</p>
      ) : (
      <details>
        <summary className="small">Enter the card UID manually</summary>
        <div className="row" style={{ marginTop: 8 }}>
          <input className="grow mono" value={uid} onChange={(e) => setUid(e.target.value)} placeholder="04:A2:1B:…" />
          <button disabled={busy || uid.trim().length < 4} onClick={() => register({ raw_credential: uid.trim() })}>Register</button>
        </div>
      </details>
      )}
      <ErrorBox error={err} />
    </div>
  );
}

function StepPair({ student, onDone }: { student: StudentRow; onDone: () => void }) {
  const [token, setToken] = useState<PairingToken | null>(null);
  const [qr, setQr] = useState("");
  const [err, setErr] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  useTick();

  useEffect(() => {
    if (!token) return;
    QRCode.toDataURL(token.enroll_uri, { margin: 1, width: 280, errorCorrectionLevel: "M" }).then(setQr, setErr);
  }, [token]);

  const expired = token?.expires_at ? new Date(token.expires_at).getTime() < Date.now() : false;
  const generate = async () => {
    setBusy(true);
    setErr(null);
    try {
      setToken(await api.pairingToken(student.id));
    } catch (x) {
      setErr(x);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card stack">
      {student.device && (
        <div className="banner info">
          {student.display_name} already has a phone enrolled. Pairing a new phone replaces it.{" "}
          <button className="small" onClick={onDone}>Keep current phone</button>
        </div>
      )}
      <p>
        The student installs the FocusTag app, then scans this QR code with the phone camera (or opens the app and
        types the code). The code works once and expires.
      </p>
      {!token ? (
        <div><button className="primary" disabled={busy} onClick={generate}>Create pairing code</button></div>
      ) : (
        <div className="row" style={{ alignItems: "flex-start", gap: 24 }}>
          {qr && <img className="qr" src={qr} alt="Enrollment QR code" width={280} height={280} style={{ opacity: expired ? 0.2 : 1 }} />}
          <div className="stack">
            <div className="small dim">Pairing code</div>
            <div className="row"><span className="code-big mono">{token.pairing_code}</span><Copy text={token.pairing_code} /></div>
            <div className="small">Hub address: <span className="mono">{token.qr_payload.server}</span></div>
            {!!token.server_warnings?.length && (
              <div className="banner warn stack" role="alert" style={{ maxWidth: 520 }}>
                <strong>Phones may not be able to connect with this code:</strong>
                {token.server_warnings.map((w) => <div key={w} className="small">{w}</div>)}
                <div className="small">Run <span className="mono">python -m app.cli pairing-check</span> on the Pi for details.</div>
              </div>
            )}
            {expired
              ? <div className="error">Expired. <button className="small" onClick={generate}>Create a new code</button></div>
              : <div className="small dim">Expires <Time at={token.expires_at} absolute /></div>}
            <div><button className="primary" onClick={onDone}>Student has scanned it</button></div>
          </div>
        </div>
      )}
      <ErrorBox error={err} />
    </div>
  );
}

function StepVerify({ studentId }: { studentId: string }) {
  const q = useQuery({ queryKey: ["student", studentId], queryFn: () => api.student(studentId), refetchInterval: 3000 });
  const s = q.data;
  if (!s) return <div className="card"><ErrorBox error={q.error} /></div>;
  const d = s.devices.find((x) => x.status !== "REVOKED");
  const checks: [string, boolean, string?][] = [
    ["Card registered", !!s.card, s.card?.fingerprint],
    ["Phone enrolled", !!d, d ? [d.manufacturer, d.model].filter(Boolean).join(" ") : "Waiting for the app to pair…"],
    ["Phone connected to the hub", d?.connectivity === "CONNECTED", d ? undefined : ""],
    ["App blocking switched on", !!d?.enforcement_capable, issueText(d?.enforcement_issue) ?? (d ? undefined : "")],
    ["Installed apps reported", (d?.inventory_count ?? 0) > 0, d ? `${d.inventory_count} apps` : ""],
  ];
  const ok = checks.every((c) => c[1]);
  return (
    <div className="card stack">
      <table>
        <tbody>
          {checks.map(([l, pass, hint]) => (
            <tr key={l}>
              <td>{pass ? <span className="badge good">Done</span> : <span className="badge warn">Waiting</span>}</td>
              <td>{l}</td>
              <td className="small dim">{hint}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {ok ? (
        <div className="banner info">
          Enrollment complete. {s.display_name}'s phone will block apps when they tap into a zone with a policy.
        </div>
      ) : (
        <p className="small dim">This page updates by itself. If blocking stays off, ask the student to open FocusTag and follow the Accessibility prompt.</p>
      )}
      <div className="row">
        <Link className="btn" to={`/students/${s.id}`}>Open student</Link>
        <Link className="btn primary" to="/enrollment" reloadDocument>Enroll another</Link>
      </div>
      {d && <div className="small dim">Enforcement: <Badge value={d.enforcement.status} /></div>}
    </div>
  );
}

export function Enrollment() {
  const [params, setParams] = useSearchParams();
  const preset = params.get("student");
  const pre = useQuery({ queryKey: ["student", preset], queryFn: () => api.student(preset!), enabled: !!preset });
  const [student, setStudent] = useState<StudentRow | null>(null);
  const [step, setStep] = useState(0);

  useEffect(() => {
    if (pre.data && !student) {
      setStudent(pre.data);
      setStep(pre.data.card ? 2 : 1);
    }
  }, [pre.data, student]);

  const steps = ["Student", "Card", "Phone", "Verify"];
  return (
    <>
      <PageHead title="Enrollment" sub={student ? <>Enrolling <b>{student.display_name}</b> <span className="mono">({student.student_code})</span></> : "Register a student's card and phone."}>
        {student && <button onClick={() => { setStudent(null); setStep(0); setParams({}); }}>Start over</button>}
      </PageHead>
      <div className="steps">
        {steps.map((l, i) => (
          <div key={l} className={`step ${i === step ? "on" : i < step ? "done" : ""}`}>{i + 1}. {l}</div>
        ))}
      </div>
      {step === 0 && <StepStudent onPicked={(s) => { setStudent(s); setStep(1); }} />}
      {step === 1 && student && <StepCard student={student} onDone={() => setStep(2)} />}
      {step === 2 && student && <StepPair student={student} onDone={() => setStep(3)} />}
      {step === 3 && student && <StepVerify studentId={student.id} />}
    </>
  );
}

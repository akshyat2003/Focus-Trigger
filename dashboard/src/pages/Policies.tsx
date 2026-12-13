import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Policy, type PolicyPackage } from "../api";
import { Badge, Can, ErrorBox, Loading, Modal, PageHead, ReasonDialog, Time, useCan } from "../ui";

function NewPolicy({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  return (
    <Modal title="New policy" onClose={onClose}>
      <form
        className="form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            const p = await api.createPolicy({ name: name.trim() });
            qc.invalidateQueries({ queryKey: ["policies"] });
            nav(`/policies/${p.id}`);
          } catch (x) {
            setErr(x);
            setBusy(false);
          }
        }}
      >
        <label className="field">Name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Exam hall: block social and games" autoFocus required /></label>
        <p className="small dim">A policy lists the apps blocked while a student is in a zone that uses it. It starts as a draft.</p>
        <ErrorBox error={err} />
        <div className="actions">
          <button type="button" onClick={onClose}>Cancel</button>
          <button className="primary" disabled={busy || !name.trim()}>Create</button>
        </div>
      </form>
    </Modal>
  );
}

export function Policies() {
  const q = useQuery({ queryKey: ["policies"], queryFn: api.policies });
  const [adding, setAdding] = useState(false);
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  return (
    <>
      <PageHead title="Policies" sub="Apps blocked on a student's phone while they are in a zone.">
        <Can min="OPERATOR"><button className="primary" onClick={() => setAdding(true)}>New policy</button></Can>
      </PageHead>
      <div className="card">
        {q.data.length === 0 ? <div className="empty">No policies yet.</div> : (
          <table>
            <thead><tr><th>Policy</th><th>Published</th><th className="num">Apps blocked</th><th>Draft</th><th>Used by zones</th></tr></thead>
            <tbody>
              {q.data.map((p) => (
                <tr key={p.id}>
                  <td><Link to={`/policies/${p.id}`}>{p.name}</Link><div className="mono small dim">{p.id}</div></td>
                  <td>{p.published ? <>v{p.published.version} <span className="dim small">(<Time at={p.published.published_at} />)</span></> : <span className="badge warn">Never published</span>}</td>
                  <td className="num">{p.published?.packages.length ?? "—"}</td>
                  <td>{p.draft ? <Badge value="DRAFT" /> : <span className="dim">—</span>}</td>
                  <td className="small">{p.zones.length ? p.zones.map((z) => z.name).join(", ") : <span className="dim">none</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {adding && <NewPolicy onClose={() => setAdding(false)} />}
    </>
  );
}

const PKG_RE = /^[a-zA-Z][a-zA-Z0-9_]*(\.[a-zA-Z][a-zA-Z0-9_]*)+$/;

function DraftEditor({ p }: { p: Policy }) {
  const qc = useQueryClient();
  const catalog = useQuery({ queryKey: ["catalog"], queryFn: api.catalog });
  const base = p.draft?.packages ?? p.published?.packages ?? [];
  const [pkgs, setPkgs] = useState<PolicyPackage[]>(base);
  const [notes, setNotes] = useState(p.draft?.notes ?? "");
  const [filter, setFilter] = useState("");
  const [manual, setManual] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);

  // Re-sync when the server copy changes underneath us (another operator saved).
  const serverKey = JSON.stringify(base);
  useEffect(() => setPkgs(JSON.parse(serverKey)), [serverKey]);

  const selected = useMemo(() => new Set(pkgs.map((x) => x.package_name)), [pkgs]);
  const protectedSet = new Set(catalog.data?.protected ?? []);
  const f = filter.trim().toLowerCase();
  const entries = (catalog.data?.packages ?? []).filter(
    (c) => !f || c.package_name.toLowerCase().includes(f) || (c.label ?? "").toLowerCase().includes(f),
  );
  const extra = pkgs.filter((x) => !(catalog.data?.packages ?? []).some((c) => c.package_name === x.package_name));
  const dirty = JSON.stringify(pkgs) !== serverKey || notes !== (p.draft?.notes ?? "");

  const toggle = (name: string, label: string | null) =>
    setPkgs((cur) => cur.some((x) => x.package_name === name) ? cur.filter((x) => x.package_name !== name) : [...cur, { package_name: name, display_name: label }]);

  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      await api.saveDraft(p.id, [...pkgs].sort((a, b) => a.package_name.localeCompare(b.package_name)), notes || undefined);
      qc.invalidateQueries({ queryKey: ["policy", p.id] });
      qc.invalidateQueries({ queryKey: ["policies"] });
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (x) {
      setErr(x);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card stack">
      <div className="row">
        <h2 className="grow">Edit draft</h2>
        <span className="dim small">{pkgs.length} apps selected</span>
        <button className="primary" disabled={busy || !dirty} onClick={save}>{busy ? "Saving…" : saved ? "Saved" : "Save draft"}</button>
      </div>
      <p className="small dim">
        Apps are listed from the inventories reported by {catalog.data?.device_count ?? 0} enrolled phone(s). Protected
        apps (FocusTag itself, phone, emergency) can never be blocked.
      </p>
      <input placeholder="Filter apps" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <div className="pkg-list">
        {catalog.isLoading && <div className="empty">Loading app list…</div>}
        {entries.map((c) => (
          <label key={c.package_name} title={c.protected ? "Protected: cannot be blocked" : undefined}>
            <input type="checkbox" disabled={c.protected} checked={selected.has(c.package_name)} onChange={() => toggle(c.package_name, c.label)} />
            <span className="grow">
              {c.label ?? c.package_name} <span className="mono small dim">{c.package_name}</span>
            </span>
            {c.system && <span className="chip">system</span>}
            {c.protected && <span className="chip">protected</span>}
            <span className="small dim">on {c.devices} phone(s){c.suspendable_on < c.devices ? `, blockable on ${c.suspendable_on}` : ""}</span>
          </label>
        ))}
        {extra.map((x) => (
          <label key={x.package_name}>
            <input type="checkbox" checked onChange={() => toggle(x.package_name, null)} />
            <span className="grow">{x.display_name ?? x.package_name} <span className="mono small dim">{x.package_name}</span></span>
            <span className="chip">not on any phone yet</span>
          </label>
        ))}
      </div>
      <div className="row">
        <input className="grow" placeholder="Add by package name, e.g. com.example.game" value={manual} onChange={(e) => setManual(e.target.value)} />
        <button
          disabled={!PKG_RE.test(manual.trim()) || selected.has(manual.trim()) || protectedSet.has(manual.trim())}
          onClick={() => { toggle(manual.trim(), null); setManual(""); }}
        >
          Add
        </button>
      </div>
      <label className="field">Notes<textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What changed and why" /></label>
      <ErrorBox error={err} />
    </div>
  );
}

export function PolicyDetail() {
  const { policyId = "" } = useParams();
  const qc = useQueryClient();
  const op = useCan("OPERATOR");
  const q = useQuery({ queryKey: ["policy", policyId], queryFn: () => api.policy(policyId) });
  const [publish, setPublish] = useState(false);
  const [discard, setDiscard] = useState(false);
  const [rename, setRename] = useState(false);
  const [newName, setNewName] = useState("");
  const [showVersion, setShowVersion] = useState<number | null>(null);
  if (q.isLoading) return <Loading />;
  if (!q.data) return <ErrorBox error={q.error} />;
  const p = q.data;
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["policy", p.id] });
    qc.invalidateQueries({ queryKey: ["policies"] });
    qc.invalidateQueries({ queryKey: ["zones"] });
  };
  const hist = p.history ?? [];
  const viewing = showVersion != null ? hist.find((v) => v.version === showVersion) : null;

  return (
    <>
      <PageHead title={p.name} sub={<><Link to="/policies">Policies</Link> · <span className="mono">{p.id}</span></>}>
        {op && <button onClick={() => { setNewName(p.name); setRename(true); }}>Rename</button>}
        {op && p.draft && p.published && <button onClick={() => setDiscard(true)}>Discard draft</button>}
        {op && p.draft && <button className="primary" onClick={() => setPublish(true)}>Publish v{p.draft.version}</button>}
      </PageHead>
      <div className="stack">
        {p.draft && <div className="banner info">Draft v{p.draft.version} has unpublished changes ({p.draft.packages.length} apps). Phones keep using the published version until you publish.</div>}
        <div className="grid c2">
          <div className="card">
            <h2>Published {p.published ? `v${p.published.version}` : ""}</h2>
            {p.published ? (
              <>
                <p className="small dim">Published <Time at={p.published.published_at} /> · {p.published.packages.length} apps blocked</p>
                <ul className="small">{p.published.packages.map((x) => <li key={x.package_name}>{x.display_name ?? x.package_name} <span className="mono dim">{x.package_name}</span></li>)}</ul>
              </>
            ) : <div className="empty">Not published yet. Zones using it block nothing.</div>}
          </div>
          <div className="card">
            <h2>Zones using this policy</h2>
            {p.zones.length ? <ul>{p.zones.map((z) => <li key={z.id}><Link to={`/live/${z.id}`}>{z.name}</Link></li>)}</ul> : <div className="empty">None. Assign it on the Zones page.</div>}
            <h3>Versions</h3>
            <table>
              <tbody>
                {p.versions.map((v) => (
                  <tr key={v.version}>
                    <td>v{v.version}</td>
                    <td><Badge value={v.status} /></td>
                    <td className="small"><Time at={v.published_at} /></td>
                    <td className="num">{v.package_count} apps</td>
                    <td><button className="small ghost" onClick={() => setShowVersion(v.version)}>View</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        {op && <DraftEditor p={p} />}
      </div>

      {publish && p.draft && (
        <ReasonDialog
          title={`Publish ${p.name} v${p.draft.version}`}
          body={
            <>
              {p.draft.packages.length} apps will be blocked. {p.zones.length
                ? <>Students currently in <b>{p.zones.map((z) => z.name).join(", ")}</b> receive it immediately.</>
                : "No zone uses this policy yet."}
            </>
          }
          confirmLabel="Publish"
          onConfirm={async (r) => { await api.publishPolicy(p.id, r); refresh(); }}
          onClose={() => setPublish(false)}
        />
      )}
      {discard && (
        <ReasonDialog
          title="Discard draft"
          danger
          requireReason={false}
          body="The unpublished changes are deleted. The published version is unchanged."
          confirmLabel="Discard"
          onConfirm={async () => { await api.discardDraft(p.id); refresh(); }}
          onClose={() => setDiscard(false)}
        />
      )}
      {rename && (
        <ReasonDialog
          title="Rename policy"
          requireReason={false}
          confirmLabel="Rename"
          onConfirm={async () => { await api.renamePolicy(p.id, newName.trim()); refresh(); }}
          onClose={() => setRename(false)}
        >
          <label className="field">Name<input value={newName} onChange={(e) => setNewName(e.target.value)} /></label>
        </ReasonDialog>
      )}
      {viewing && (
        <Modal title={`${p.name} v${viewing.version}`} onClose={() => setShowVersion(null)}>
          <p className="small dim"><Badge value={viewing.status} /> {viewing.notes}</p>
          <ul className="small">{viewing.packages.map((x) => <li key={x.package_name}>{x.display_name ?? x.package_name} <span className="mono dim">{x.package_name}</span></li>)}</ul>
          <div className="actions"><button onClick={() => setShowVersion(null)}>Close</button></div>
        </Modal>
      )}
    </>
  );
}

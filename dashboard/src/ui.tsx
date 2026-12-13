import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { ApiError, type Role, type User } from "./api";

// ------------------------------------------------------------------ auth context

export const AuthContext = createContext<{ user: User; logout: () => void } | null>(null);

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("AuthContext missing");
  return ctx;
}

const RANK: Record<Role, number> = { VIEWER: 0, OPERATOR: 1, SUPER_ADMIN: 2 };

/** True when the signed-in user has at least this role (PRD 10.4). */
export function useCan(min: Role): boolean {
  return RANK[useAuth().user.role] >= RANK[min];
}

export function Can({ min, children }: { min: Role; children: ReactNode }) {
  return useCan(min) ? <>{children}</> : null;
}

// ------------------------------------------------------------------ status badges (PRD 12.3 / 12.5)

type Tone = "good" | "warn" | "bad" | "info" | "";

const TONES: Record<string, Tone> = {
  // presence
  RECENT: "good", STALE: "warn", MANUAL_OVERRIDE: "info", NO_ZONE: "", EXPIRED: "",
  // enforcement
  APPLIED: "good", PENDING: "warn", PARTIAL: "warn", OUT_OF_SYNC: "warn", FAILED: "bad", UNAVAILABLE: "bad", SUPERSEDED: "",
  // connectivity
  CONNECTED: "good", DISCONNECTED: "warn", REVOKED: "",
  // reader health
  ONLINE: "good", OFFLINE: "bad", READER_ERROR: "bad", UNPROVISIONED: "warn",
  // taps
  ACCEPTED: "good", DUPLICATE: "", REJECTED: "bad", OFFLINE_REPLAY_AUDIT_ONLY: "warn",
  CHECK_IN: "good", CHECK_OUT: "info", TRANSFER: "info",
  // misc
  ACTIVE: "good", INACTIVE: "", PUBLISHED: "good", DRAFT: "warn", ARCHIVED: "",
};

const LABELS: Record<string, string> = {
  NO_ZONE: "No active zone",
  MANUAL_OVERRIDE: "Manual override",
  OUT_OF_SYNC: "Out of sync",
  OFFLINE_REPLAY_AUDIT_ONLY: "Offline replay (audit only)",
  READER_ERROR: "Reader error",
  CHECK_IN: "Check-in",
  CHECK_OUT: "Check-out",
  REJECTED_UNKNOWN_CARD: "Unknown card",
  REJECTED_INACTIVE_STUDENT: "Inactive student",
  REJECTED_READER: "Reader rejected",
  STALE_OFFLINE_EVENT: "Stale offline event",
  SUPER_ADMIN: "Super admin",
};

export function label(v: string | null | undefined): string {
  if (!v) return "—";
  return LABELS[v] ?? v.charAt(0) + v.slice(1).toLowerCase().replace(/_/g, " ");
}

export function Badge({ value, title }: { value: string | null | undefined; title?: string }) {
  if (!value) return <span className="dim">—</span>;
  const tone = TONES[value] ?? (value.startsWith("REJECTED") ? "bad" : "");
  return <span className={`badge ${tone}`} title={title}>{label(value)}</span>;
}

const ISSUES: Record<string, string> = {
  ACCESSIBILITY_SERVICE_DISABLED: "Accessibility is switched off",
  ACCESSIBILITY_SERVICE_NOT_RUNNING: "Accessibility on, service not running yet",
  NOTIFICATION_ACCESS_DISABLED: "Notification access off (replies not blocked)",
};

export function issueText(issue: string | null | undefined): string | null {
  return issue ? ISSUES[issue] ?? issue : null;
}

// ------------------------------------------------------------------ time

const tickListeners = new Set<() => void>();
setInterval(() => tickListeners.forEach((f) => f()), 15_000);

/** Re-render every 15 s so relative times and freshness stay honest. */
export function useTick() {
  const [, set] = useState(0);
  useEffect(() => {
    const f = () => set((n) => n + 1);
    tickListeners.add(f);
    return () => {
      tickListeners.delete(f);
    };
  }, []);
}

export function ago(iso: string | null | undefined): string {
  if (!iso) return "never";
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 0) return "just now";
  if (s < 45) return `${s}s ago`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 48) return `${h} h ago`;
  return `${Math.round(h / 24)} d ago`;
}

export function fmt(iso: string | null | undefined): string {
  return iso ? new Date(iso).toLocaleString() : "—";
}

export function Time({ at, absolute }: { at: string | null | undefined; absolute?: boolean }) {
  useTick();
  if (!at) return <span className="dim">never</span>;
  return <span title={fmt(at)}>{absolute ? fmt(at) : ago(at)}</span>;
}

// ------------------------------------------------------------------ surfaces

export function Kpi({ label: l, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone }) {
  return (
    <div className={`card kpi ${tone ?? ""}`}>
      <div className="label">{l}</div>
      <div className="value">{value}</div>
      {hint && <div className="hint">{hint}</div>}
    </div>
  );
}

export function PageHead({ title, sub, children }: { title: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      <div className="row">{children}</div>
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const msg = error instanceof ApiError ? `${error.message} (${error.code})` : String((error as Error)?.message ?? error);
  return <div className="banner bad">{msg}</div>;
}

export function Loading() {
  return <div className="empty">Loading…</div>;
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? "wide" : ""}`} role="dialog" aria-label={title}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

/**
 * Confirmation with a mandatory reason. Every manual correction is audited
 * with the reason (PRD 12.4, 5.5).
 */
export function ReasonDialog({
  title, body, confirmLabel, danger, requireReason = true, onConfirm, onClose, children,
}: {
  title: string;
  body?: ReactNode;
  confirmLabel: string;
  danger?: boolean;
  requireReason?: boolean;
  onConfirm: (reason: string) => Promise<unknown>;
  onClose: () => void;
  children?: ReactNode;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const ok = !requireReason || reason.trim().length >= 3;
  return (
    <Modal title={title} onClose={onClose}>
      <div className="form">
        {body && <div>{body}</div>}
        {children}
        <label className="field">
          Reason {requireReason ? "(required, recorded in the audit log)" : "(optional)"}
          <textarea value={reason} onChange={(e) => setReason(e.target.value)} autoFocus maxLength={500} />
        </label>
        <ErrorBox error={err} />
      </div>
      <div className="actions">
        <button onClick={onClose}>Cancel</button>
        <button
          className={danger ? "danger solid" : "primary"}
          disabled={!ok || busy}
          onClick={async () => {
            setBusy(true);
            setErr(null);
            try {
              await onConfirm(reason.trim());
              onClose();
            } catch (e) {
              setErr(e);
            } finally {
              setBusy(false);
            }
          }}
        >
          {busy ? "Working…" : confirmLabel}
        </button>
      </div>
    </Modal>
  );
}

export function Copy({ text }: { text: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      className="small"
      onClick={async () => {
        await navigator.clipboard.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1500);
      }}
    >
      {done ? "Copied" : "Copy"}
    </button>
  );
}

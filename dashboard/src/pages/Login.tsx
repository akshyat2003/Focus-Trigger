import { useRef, useState } from "react";
import { api, type User } from "../api";
import { ErrorBox } from "../ui";
import { CLOUD } from "../cloud";
import { AmbientNetworkCanvas } from "../components/AmbientNetworkCanvas";

export function Login({ onLogin }: { onLogin: (d: { user: User; csrf_token: string }) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [focused, setFocused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);
  const cardRef = useRef<HTMLFormElement | null>(null);

  const onMove = (e: React.MouseEvent<HTMLDivElement>) => {
    const card = cardRef.current;
    if (!card || focused) return;
    const rect = card.getBoundingClientRect();
    const nx = Math.max(-1.4, Math.min(1.4, (e.clientX - (rect.left + rect.width / 2)) / (rect.width * 0.85)));
    const ny = Math.max(-1.4, Math.min(1.4, (e.clientY - (rect.top + rect.height / 2)) / (rect.height * 0.85)));
    card.style.transform = `rotateX(${(-ny * 6).toFixed(2)}deg) rotateY(${(nx * 6).toFixed(2)}deg)`;
  };

  const resetTilt = () => {
    if (cardRef.current) {
      cardRef.current.style.transform = "rotateX(0deg) rotateY(0deg)";
    }
  };

  return (
    <div className="login-wrap" onMouseMove={onMove} onMouseLeave={resetTilt}>
      <AmbientNetworkCanvas variant="login" />
      <div className="login-halo" aria-hidden="true" />
      <form
        ref={cardRef}
        className="card login form"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            onLogin(await api.login(username.trim(), password));
          } catch (x) {
            setErr(x);
          } finally {
            setBusy(false);
          }
        }}
      >
        <div className="brand">
          FocusTag
          <small>Campus hub admin</small>
        </div>
        <label className="field">
          {CLOUD ? "Email" : "Username"}
          <input
            type={CLOUD ? "email" : "text"}
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            onFocus={() => { setFocused(true); resetTilt(); }}
            onBlur={() => setFocused(false)}
            autoComplete={CLOUD ? "email" : "username"}
            autoFocus
            required
          />
        </label>
        <label className="field">
          Password
          <div className="pw-wrap">
            <input
              type={showPw ? "text" : "password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onFocus={() => { setFocused(true); resetTilt(); }}
              onBlur={() => setFocused(false)}
              autoComplete="current-password"
              required
            />
            <button
              type="button"
              className="pw-toggle"
              aria-label={showPw ? "Hide password" : "Show password"}
              onClick={() => setShowPw((v) => !v)}
            >
              {showPw ? "Hide" : "Show"}
            </button>
          </div>
        </label>
        <ErrorBox error={err} />
        <button className="primary" disabled={busy || !username || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
        <p className="small dim">
          {CLOUD
            ? "Hosted copy of the campus hub. Sign-ins are issued by a Super Admin on the hub."
            : "This dashboard is served by the campus hub and only reachable on the campus network."}
        </p>
      </form>
    </div>
  );
}

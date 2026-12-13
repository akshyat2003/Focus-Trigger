import { useState } from "react";
import { api, type User } from "../api";
import { ErrorBox } from "../ui";
import { CLOUD } from "../cloud";

export function Login({ onLogin }: { onLogin: (d: { user: User; csrf_token: string }) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<unknown>(null);

  return (
    <div className="login-wrap">
      <form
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
            autoComplete={CLOUD ? "email" : "username"}
            autoFocus
            required
          />
        </label>
        <label className="field">
          Password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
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

import { useCallback, useEffect } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, type Role } from "./api";
import { useLiveUpdates } from "./live";
import { CLOUD, hubStatus, signOut } from "./cloud";
import { AuthContext, label, Loading, Time, useTick } from "./ui";
import { AmbientNetworkCanvas } from "./components/AmbientNetworkCanvas";
import { Login } from "./pages/Login";
import { OverviewPage } from "./pages/Overview";
import { LiveZones, ZoneDetail } from "./pages/LiveZones";
import { Students, StudentDetailPage } from "./pages/Students";
import { Readers } from "./pages/Readers";
import { Zones } from "./pages/Zones";
import { Policies, PolicyDetail } from "./pages/Policies";
import { Enrollment } from "./pages/Enrollment";
import { EventLog } from "./pages/EventLog";
import { Administration } from "./pages/Administration";

const NAV: { to: string; label: string; min: Role }[] = [
  { to: "/", label: "Overview", min: "VIEWER" },
  { to: "/live", label: "Live zones", min: "VIEWER" },
  { to: "/students", label: "Students", min: "VIEWER" },
  { to: "/enrollment", label: "Enrollment", min: "OPERATOR" },
  { to: "/readers", label: "Readers", min: "VIEWER" },
  { to: "/zones", label: "Zones", min: "VIEWER" },
  { to: "/policies", label: "Policies", min: "VIEWER" },
  { to: "/events", label: "Event log", min: "VIEWER" },
  { to: "/admin", label: "Administration", min: "SUPER_ADMIN" },
];
const RANK: Record<Role, number> = { VIEWER: 0, OPERATOR: 1, SUPER_ADMIN: 2 };

export function App() {
  const qc = useQueryClient();
  // null = not signed in. A 401 here is the normal signed-out state, not an error.
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api.me();
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    retry: false,
    staleTime: Infinity,
  });

  const signOutLocally = useCallback(() => {
    qc.cancelQueries();
    qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
    qc.setQueryData(["me"], null);
  }, [qc]);

  // Any other 401 means the session expired or was revoked.
  useEffect(() => {
    window.addEventListener("focustag:unauthorized", signOutLocally);
    return () => window.removeEventListener("focustag:unauthorized", signOutLocally);
  }, [signOutLocally]);

  const user = me.data?.user ?? null;
  const live = useLiveUpdates(qc, !!user);
  useTick(); // re-evaluate "hub silent for 90 s" even when nothing else changes
  const hub = useQuery({ queryKey: ["hub"], queryFn: hubStatus, enabled: CLOUD && !!user, refetchInterval: 30_000 });
  const hubSeen = hub.data?.last_seen_at ? Date.parse(hub.data.last_seen_at) : null;
  const hubOffline = CLOUD && !!user && hub.isFetched && (hubSeen === null || Date.now() - hubSeen > 90_000);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      signOutLocally();
    }
  }, [signOutLocally]);

  if (me.isLoading) return <Loading />;
  if (me.error) {
    const err = me.error instanceof ApiError ? me.error : null;
    return (
      <div className="login-wrap">
        <div className="card login">
          <div className="brand">
            FocusTag
            <small>Campus hub admin</small>
          </div>
          {CLOUD ? (
            <>
              <h2>{err?.code === "NO_DASHBOARD_ROLE" ? "No dashboard access" : "Can't load the dashboard"}</h2>
              <p>{err?.message ?? String((me.error as Error).message)}</p>
              <div className="row">
                <button onClick={() => me.refetch()}>Retry</button>
                <button className="ghost" onClick={async () => { await signOut(); signOutLocally(); }}>Sign out</button>
              </div>
            </>
          ) : (
            <>
              <h2>No hub connected</h2>
              <p>
                This dashboard could not reach a FocusTag hub at <span className="mono">{location.host}</span>. The
                hub (the campus Raspberry Pi) answers the dashboard's <span className="mono">/api</span> requests; until
                one is connected there is nothing to sign in to.
              </p>
              <p className="small dim">
                {err ? `${err.status} ${err.code}: ${err.message}` : String((me.error as Error).message)}
              </p>
              <button onClick={() => me.refetch()}>Retry</button>
            </>
          )}
        </div>
      </div>
    );
  }
  if (!user) {
    return (
      <Login
        onLogin={(data) => qc.setQueryData(["me"], data)}
      />
    );
  }

  const rank = RANK[user.role];
  return (
    <AuthContext.Provider value={{ user, logout }}>
      <div className="shell">
        <nav className="side">
          <AmbientNetworkCanvas variant="rail" />
          <div className="brand">
            FocusTag
            <small>Campus hub admin</small>
          </div>
          {NAV.filter((n) => rank >= RANK[n.min]).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.to === "/"}>
              {n.label}
            </NavLink>
          ))}
          <div className="spacer" />
          {CLOUD ? (
            <div
              className={`live ${live && !hubOffline ? "on" : ""}`}
              title={hubOffline ? "The campus hub isn't sending updates" : live ? "Live updates from the campus hub" : "Realtime down: refreshing every 5 s"}
            >
              <i /> {hubOffline ? "Hub offline" : live ? "Live" : "Polling"}
            </div>
          ) : (
            <div className={`live ${live ? "on" : ""}`} title={live ? "Live updates connected" : "Live feed down: refreshing every 5 s"}>
              <i /> {live ? "Live" : "Polling"}
            </div>
          )}
          <div className="who">
            <div>{user.display_name || user.username}</div>
            <div className="small dim">{label(user.role)}</div>
            <button className="ghost small" onClick={logout}>Sign out</button>
          </div>
        </nav>
        <main>
          {hubOffline && (
            <div className="banner warn">
              The campus hub {hubSeen ? <>was last heard from <Time at={hub.data!.last_seen_at} /></> : "hasn't connected yet"}.
              You're seeing the last copy it sent, and changes can't be made until it's back online.
            </div>
          )}
          <Routes>
            <Route path="/" element={<OverviewPage />} />
            <Route path="/live" element={<LiveZones />} />
            <Route path="/live/:zoneId" element={<ZoneDetail />} />
            <Route path="/students" element={<Students />} />
            <Route path="/students/:studentId" element={<StudentDetailPage />} />
            {rank >= 1 && <Route path="/enrollment" element={<Enrollment />} />}
            <Route path="/readers" element={<Readers />} />
            <Route path="/zones" element={<Zones />} />
            <Route path="/policies" element={<Policies />} />
            <Route path="/policies/:policyId" element={<PolicyDetail />} />
            <Route path="/events" element={<EventLog />} />
            {rank >= 2 && <Route path="/admin" element={<Administration />} />}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </AuthContext.Provider>
  );
}

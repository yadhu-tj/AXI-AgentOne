import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { Activity, BarChart3, BriefcaseBusiness, LayoutGrid, LogOut, Sparkles, UserRound } from "lucide-react";
import { api, post, query, restore, signIn, signOut } from "./api";
import { Axi } from "./axi";
import { Projects } from "./projects";
import { Dashboard, Reports } from "./reports";
import { Leave, Workforce } from "./workforce";
import { Badge, Form, Heading, Issue, Panel, Result, title, useLoad } from "./ui";
import "./styles.css";
import "./workspace.css";

const pages = [
  ["overview", "Overview", LayoutGrid], ["projects", "Projects", BriefcaseBusiness],
  ["reports", "Reports", BarChart3], ["leave", "Leave", Activity],
  ["workforce", "Workforce", UserRound], ["axi", "AXI assistant", Sparkles],
];

function Brand({ subtitle = "Operations ERP" }) {
  return <div className="brand"><span className="brand-icon" aria-hidden="true">A</span><div><strong>AXI Workforce</strong><small>{subtitle}</small></div></div>;
}

function SignIn({ onSignIn, notice }) {
  return <main className="entrance"><div className="signin-stack"><Brand subtitle="Operations & Resource Planning" /><div className="signin-panel">
    <h1>Sign in to your workspace</h1><p>Use your workforce account to continue.</p>
    {notice && <p className="notice" role="status">{notice}</p>}
    <Form label="Sign in" onSave={async (body) => onSignIn(await signIn(body))}>
      <label>Email<input name="email" type="email" required autoComplete="username" placeholder="name@axiworkforce.io" /></label>
      <label>Password<input name="password" type="password" required autoComplete="current-password" placeholder="Minimum 12 characters" /></label>
    </Form>
  </div></div></main>;
}

function Account({ actor }) {
  const profile = useLoad((signal) => actor.employee_id ? api(`/api/workforce/employees/${actor.employee_id}`, { signal }) : null, actor.user_id);
  return <><Heading title="Account" /><Panel title="Your profile" action={<Badge value={actor.role} />}><Result state={profile}>{(person) => person ? <ul className="plain-list"><li><span>Name</span><strong>{person.full_name}</strong></li><li><span>Employee code</span><strong>{person.employee_code}</strong></li></ul> : <p className="muted">No employee profile is linked to this account.</p>}</Result></Panel></>;
}

function App() {
  const [actor, setActor] = useState(undefined);
  const [page, setPage] = useState(location.hash.slice(1) || "overview");
  const [notice, setNotice] = useState(null);
  const [error, setError] = useState(null);
  const main = useRef(null);
  useEffect(() => {
    let mounted = true;
    restore().then((user) => { if (mounted) setActor(user); }).catch((failure) => {
      if (!mounted) return;
      if (failure.status && failure.status !== 401) setNotice(failure.message);
      setActor(null);
    });
    const change = () => setPage(location.hash.slice(1) || "overview");
    const expired = () => { setNotice("Your session expired. Sign in to continue."); setActor(null); };
    window.addEventListener("hashchange", change);
    window.addEventListener("axi-session-expired", expired);
    return () => { mounted = false; window.removeEventListener("hashchange", change); window.removeEventListener("axi-session-expired", expired); };
  }, []);
  const navigate = (next, filters = {}) => {
    const params = query(filters);
    const destination = params ? `${next}?${params}` : next;
    location.hash = destination;
    setPage(destination);
  };
  if (actor === undefined) return <div className="entrance" role="status">Opening workspace…</div>;
  if (!actor) return <SignIn notice={notice} onSignIn={(user) => { setNotice(null); setError(null); setActor(user); navigate("overview"); }} />;
  if (actor.must_change_password) return <main className="entrance"><div className="signin-panel"><Brand /><h1>Change your password</h1>
    <Form label="Set password" onSave={async (body) => {
      await post("/api/auth/change-password", body);
      setNotice("Password updated. Sign in with your new password."); setActor(null);
    }}>
      <label>Temporary password<input type="password" name="current_password" autoComplete="current-password" required /></label>
      <label>New password<input type="password" name="new_password" autoComplete="new-password" minLength={12} required /></label>
    </Form></div></main>;
  const visible = pages.filter(([key]) => !["axi", "workforce"].includes(key) || actor.role === "ADMIN");
  const [section, search] = page.split("?", 2);
  const params = new URLSearchParams(search);
  const route = visible.some(([key]) => key === section) || section === "account" ? section : "overview";
  return <div className="shell">
    <button className="skip-link" onClick={() => main.current?.focus()}>Skip to content</button>
    <aside className="sidebar"><Brand /><nav aria-label="Workspace">
      <span className="nav-label">Workspace</span>
      {visible.map(([key, label, Icon]) => <a key={key} href={`#${key}`} aria-current={route === key ? "page" : undefined}><Icon size={19} />{label}</a>)}
    </nav><div className="sidebar-bottom"><a href="#account"><UserRound size={18} /> Account</a>
    <button className="signout" onClick={async () => {
      try { await signOut(); setActor(null); }
      catch (failure) { setError(failure); }
    }}><LogOut size={17} /> Sign out</button></div></aside>
    <main className="workspace" ref={main} tabIndex={-1}>
      <div className="topbar"><span className="role-chip"><span className="avatar" aria-hidden="true">{actor.role.slice(0, 1)}</span>{title(actor.role)}</span></div>
      <div className="page-content" data-route={route}><Issue error={error} />
        {route === "overview" && <Dashboard actor={actor} navigate={navigate} />}
        {route === "projects" && <Projects actor={actor} projectId={params.get("project")} taskId={params.get("task")} navigate={navigate} />}
        {route === "reports" && <Reports actor={actor} />}
        {route === "leave" && <Leave actor={actor} />}
        {route === "workforce" && <Workforce />}
        {route === "axi" && <Axi />}
        {route === "account" && <Account actor={actor} />}
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById("root")).render(<App />);

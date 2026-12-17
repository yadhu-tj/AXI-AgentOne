import { useEffect, useState } from "react";
import { AlertCircle, Inbox } from "lucide-react";

export const title = (value) => String(value ?? "").toLowerCase().replaceAll("_", " ").replace(/(^|\s)\S/g, (part) => part.toUpperCase());
export const hours = (value) => value == null ? "—" : `${Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })} h`;
export const count = (value) => value == null ? "—" : Number(value).toLocaleString();
export const ratio = (value) => value == null ? "—" : `${Math.round(Number(value) * 100)}%`;
export function businessDate(offset = 0) {
  const date = new Date(Date.now() + offset * 86400000);
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
}
export const shortDate = (value) => value ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(value)) : "—";

export function useLoad(load, key) {
  const [revision, setRevision] = useState(0);
  const [state, setState] = useState({ loading: true, data: null, error: null });
  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true, data: null, error: null });
    Promise.resolve().then(() => load(controller.signal)).then((data) => {
      if (!controller.signal.aborted) setState({ loading: false, data, error: null });
    }).catch((error) => {
      if (!controller.signal.aborted) setState({ loading: false, data: null, error });
    });
    return () => controller.abort();
  }, [key, revision]);
  return { ...state, reload: () => setRevision((value) => value + 1) };
}

export function Issue({ error, retry }) {
  return error && <div className="issue" role="alert"><AlertCircle size={17} /><span>{error.message || error}</span>{retry && <button type="button" className="link" onClick={retry}>Retry</button>}</div>;
}

export function Empty({ children }) {
  return <div className="empty"><Inbox size={24} /><p>{children}</p></div>;
}

export function Result({ state, children }) {
  if (state.loading) return <div className="loading" role="status"><span className="loading-orbital" aria-hidden="true" /><span>Loading…</span></div>;
  if (state.error) return <Issue error={state.error} retry={state.reload} />;
  return children(state.data);
}

export function Badge({ value }) {
  return <span className={`badge badge-${String(value).toLowerCase()}`}>{title(value)}</span>;
}

export function Heading({ title: name, children, action }) {
  return <header className="page-heading"><div><h1>{name}</h1>{children && <p>{children}</p>}</div>{action}</header>;
}

export function Panel({ title: name, action, children, className = "" }) {
  return <section className={`panel ${className}`}>{(name || action) && <header className="panel-header"><h2>{name}</h2>{action}</header>}{children}</section>;
}

export function Metrics({ items }) {
  return <div className="metrics">{items.map(([name, value, Icon]) => <article className="metric" key={name}>{Icon && <span className="metric-icon"><Icon size={19} /></span>}<div><span>{name}</span><strong>{value}</strong></div></article>)}</div>;
}

export function Form({ onSave, children, label = "Save", onCancel }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  return <form className="form" onSubmit={async (event) => {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try { await onSave(Object.fromEntries(fields), fields); } catch (failure) { setError(failure); }
    finally { setBusy(false); }
  }}>
    {children}<Issue error={error} />
    <div className="form-actions"><button className="primary" disabled={busy}>{busy ? "Saving…" : label}</button>{onCancel && <button type="button" className="secondary" onClick={onCancel}>Cancel</button>}</div>
  </form>;
}

export function SkillChoices({ skills, selected = [], legend = "Skills" }) {
  return <fieldset className="skill-choices"><legend>{legend}</legend>
    {skills.length ? skills.map((skill) => <label key={skill.id}>
      <input type="checkbox" name="skill_ids" value={skill.id} defaultChecked={selected.includes(skill.id)} /><span>{skill.name}</span>
    </label>) : <p className="muted">No skills in the catalog yet.</p>}
  </fieldset>;
}

export function Pagination({ offset, size, count, hasNext, onChange }) {
  return <div className="pagination">
    <span>{count ? `Showing ${offset + 1}–${offset + count}` : "No matches"}</span>
    <button type="button" className="secondary" disabled={offset === 0} onClick={() => onChange(offset - size)}>Previous</button>
    <button type="button" className="secondary" disabled={!hasNext} onClick={() => onChange(offset + size)}>Next</button>
  </div>;
}

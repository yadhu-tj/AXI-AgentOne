import { useState } from "react";
import { Plus } from "lucide-react";
import { AdminControls } from "./admin-controls";
import { api, listAll, post, put, query } from "./api";
import { Badge, businessDate, Empty, Form, Heading, hours, Issue, Pagination, Panel, Result, shortDate, SkillChoices, title, useLoad } from "./ui";

const pageSize = 25;

function useQueue(path, filters = {}) {
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const url = `${path}?${query({ ...filters, q: search, offset, limit: pageSize + 1 })}`;
  const result = useLoad((signal) => api(url, { signal }), url);
  return { result, offset, setOffset, search, find: (term) => { setSearch(term.trim()); setOffset(0); } };
}

function QueueSearch({ queue, label }) {
  return <Form label="Search" onSave={async ({ search }) => queue.find(search)}>
    <label>{label}<input type="search" name="search" defaultValue={queue.search} maxLength={150} /></label>
  </Form>;
}

function QueuePages({ queue, rows }) {
  return <Pagination offset={queue.offset} size={pageSize} count={Math.min(pageSize, rows.length)} hasNext={rows.length > pageSize} onChange={queue.setOffset} />;
}

export function Workforce() {
  const queue = useQueue("/api/workforce/employees");
  const departments = useLoad((signal) => listAll("/api/workforce/departments", signal), "employee-departments");
  const [mode, setMode] = useState(null);
  const [selected, setSelected] = useState(null);
  const [notice, setNotice] = useState("");
  const edit = (kind, person) => { setMode(kind); setSelected(person); setNotice(""); };
  const close = () => { setMode(null); setSelected(null); };
  return <>
    <Heading title="Workforce">Manage employee records, departments, and skills.</Heading>
    <Panel title="Employees" action={<button className="primary" onClick={() => edit("employee", null)}><Plus size={17} /> Add employee</button>}>
      {notice && <p className="notice" role="status">{notice}</p>}
      {mode === "employee" && <Result state={departments}>{(rows) => <Form label="Create employee" onCancel={close} onSave={async (data) => {
        const person = await post("/api/workforce/employees", data);
        queue.result.reload(); edit("account", person);
      }}>
        <div className="field-row"><label>Full name<input name="full_name" required /></label><label>Designation<input name="designation" required /></label><label>Department<select name="department_id" required defaultValue=""><option value="">Select department</option>{rows.filter((row) => row.is_active).map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label></div>
        <div className="field-row"><label>Weekly capacity<input name="weekly_capacity_hours" type="number" min="0.01" max="168" step="0.01" defaultValue="40" required /></label><label>Weekly buffer<input name="weekly_buffer_hours" type="number" min="0" max="168" step="0.01" defaultValue="0" required /></label><label>Joining date<input name="joining_date" type="date" defaultValue={businessDate()} required /></label></div>
      </Form>}</Result>}
      {mode === "skills" && <EmployeeSkills key={selected.id} person={selected} close={close} onSaved={() => { close(); setNotice(`Skills saved for ${selected.full_name}.`); }} />}
      {mode === "account" && <EmployeeAccount key={selected.id} person={selected} close={close} onSaved={(account) => {
        close(); queue.result.reload(); setNotice(`Sign-in created for ${account.email}. Share the temporary password privately. A new password is required at first sign-in.`);
      }} />}
      <QueueSearch queue={queue} label="Find employee by name or code" />
      <Issue error={departments.error} retry={departments.reload} />
      <Result state={queue.result}>{(rows) => <>
        {rows.length ? <div className="table-wrap"><table><thead><tr><th>Employee</th><th>Department</th><th>Capacity</th><th>Profile</th><th>Sign-in</th><th>Actions</th></tr></thead><tbody>{rows.slice(0, pageSize).map((person) => <tr key={person.id}>
          <td><strong>{person.full_name}</strong><small>{person.employee_code} · {person.designation}</small></td><td>{departments.data?.find((dept) => dept.id === person.department_id)?.name || "—"}</td><td>{hours(person.weekly_capacity_hours)}</td><td><Badge value={person.is_active ? "ACTIVE" : "INACTIVE"} /></td>
          <td>{person.user_id ? "Account linked" : "No account"}</td>
          <td>{person.is_active && <><button className="link" onClick={() => edit("skills", person)}>Edit skills</button>{!person.user_id && <button className="link" onClick={() => edit("account", person)}>Create sign-in</button>}</>}</td>
        </tr>)}</tbody></table></div> : <Empty>No matching employees.</Empty>}
        <QueuePages queue={queue} rows={rows} />
      </>}</Result>
    </Panel>
    <div className="dashboard-grid"><Catalog resource="departments" name="department" onCreated={departments.reload} /><Catalog resource="skills" name="skill" /></div>
    <AdminControls />
  </>;
}

function Catalog({ resource, name, onCreated }) {
  const path = `/api/workforce/${resource}`;
  const queue = useQueue(path);
  const [creating, setCreating] = useState(false);
  return <Panel title={title(resource)} action={<button className="link" onClick={() => setCreating(!creating)}>Add {name}</button>}>
    {creating && <Form label={`Create ${name}`} onCancel={() => setCreating(false)} onSave={async (data) => {
      await post(path, data); setCreating(false); queue.result.reload(); onCreated?.();
    }}><label>Name<input name="name" maxLength={100} required /></label></Form>}
    <QueueSearch queue={queue} label={`Find ${name} by name`} />
    <Result state={queue.result}>{(rows) => <>
      {rows.length ? <ul className="plain-list">{rows.slice(0, pageSize).map((row) => <li key={row.id}>{row.name}</li>)}</ul> : <Empty>No matching {resource}.</Empty>}
      <QueuePages queue={queue} rows={rows} />
    </>}</Result>
  </Panel>;
}

function EmployeeSkills({ person, close, onSaved }) {
  const path = `/api/workforce/employees/${person.id}/skills`;
  const details = useLoad((signal) => Promise.all([listAll("/api/workforce/skills", signal), api(path, { signal })]), path);
  return <Panel title={`Skills for ${person.full_name}`}><Result state={details}>{([skills, current]) => <Form label="Save skills" onCancel={close} onSave={async (_, fields) => {
    await put(path, { skill_ids: fields.getAll("skill_ids") }); onSaved();
  }}><SkillChoices skills={skills} selected={current.map((skill) => skill.id)} /></Form>}</Result></Panel>;
}

function EmployeeAccount({ person, close, onSaved }) {
  return <Panel title={`Create sign-in for ${person.full_name}`}><Form label="Create account" onCancel={close} onSave={async (data) => {
    onSaved(await post("/api/accounts", { ...data, employee_id: person.id }));
  }}>
    <label>Work email<input type="email" name="email" required maxLength={255} /></label>
    <label>Role<select name="role" defaultValue="EMPLOYEE"><option value="EMPLOYEE">Employee</option><option value="TEAM_LEAD">Team lead</option><option value="ADMIN">Administrator</option></select></label>
    <label>Temporary password<input type="password" autoComplete="new-password" name="temporary_password" minLength={12} required /></label>
  </Form></Panel>;
}

export function Leave({ actor }) {
  const [filter, setFilter] = useState("");
  const queue = useQueue("/api/leave-requests", { status: filter });
  const state = queue.result;
  const [newRequest, setNewRequest] = useState(false);
  const [error, setError] = useState(null);
  const [warning, setWarning] = useState(null);
  const [busy, setBusy] = useState(false);
  async function decide(id, status, acknowledgement) {
    if (busy) return;
    setBusy(true); setWarning(null); setError(null);
    try {
      await put(`/api/leave-requests/${id}/status`, { status, ...(acknowledgement && { acknowledged_overload: acknowledgement }) });
      state.reload();
    } catch (failure) {
      if (failure.code === "LEAVE_OVERLOAD_CONFIRMATION_REQUIRED" && failure.details?.acknowledged_overload?.length) {
        setWarning({ id, weeks: failure.details.acknowledged_overload });
      } else setError(failure);
    } finally { setBusy(false); }
  }
  return <>
    <Heading title="Leave requests" action={actor.employee_id && <button className="primary" onClick={() => setNewRequest(!newRequest)}><Plus size={17} /> Request leave</button>}>Track requests and review their status.</Heading>
    <Issue error={error} />
    {warning && <Panel title="Approval will exceed capacity"><ul className="plain-list">{warning.weeks.map((week) => <li key={week.week_start}>Week of {shortDate(week.week_start)}<strong>{hours(week.remaining_hours)}</strong></li>)}</ul><div className="toolbar"><button className="primary" onClick={() => decide(warning.id, "APPROVED", warning.weeks)}>Approve despite overload</button><button className="secondary" onClick={() => setWarning(null)}>Cancel</button></div></Panel>}
    {newRequest && <Panel title="New leave request"><Form label="Submit request" onCancel={() => setNewRequest(false)} onSave={async (data) => {
      await post("/api/leave-requests", data); setNewRequest(false); state.reload();
    }}><div className="field-row">
      <label>Type<select name="leave_type"><option value="CASUAL">Casual</option><option value="SICK">Sick</option><option value="OTHER">Other</option></select></label>
      <label>Start date<input name="start_date" type="date" defaultValue={businessDate()} required /></label>
      <label>End date<input name="end_date" type="date" defaultValue={businessDate()} required /></label>
      <label>Duration<select name="day_fraction"><option value="1">Full day</option><option value="0.5">Half day</option></select></label>
    </div><label>Reason<textarea name="reason" maxLength={2000} /></label></Form></Panel>}
    <Panel title="Requests">
      <div className="queue-tools"><label>Status filter<select value={filter} onChange={(event) => { queue.setOffset(0); setFilter(event.target.value); }}><option value="">All statuses</option>{["PENDING", "APPROVED", "REJECTED", "CANCELLED"].map((status) => <option key={status} value={status}>{title(status)}</option>)}</select></label>
      {actor.role === "ADMIN" && <QueueSearch queue={queue} label="Find requester by name or code" />}</div>
      <Result state={state}>{(rows) => <>{rows.length ? <div className="table-wrap"><table><thead><tr><th>Type</th><th>Dates</th><th>Status</th><th>Actions</th></tr></thead><tbody>{rows.slice(0, pageSize).map((row) => <tr key={row.id}><td>{title(row.leave_type)}{actor.role === "ADMIN" && <small>{row.employee_name} · {row.employee_code}</small>}{row.reason && <small className="leave-reason">{row.reason}</small>}</td><td>{shortDate(row.start_date)}–{shortDate(row.end_date)}</td><td><Badge value={row.status} /></td><td>
      {actor.role === "ADMIN" && row.status === "PENDING" && <><button className="link" disabled={busy} onClick={() => decide(row.id, "APPROVED")}>Approve</button><button className="link" disabled={busy} onClick={() => decide(row.id, "REJECTED")}>Reject</button></>}
      {((row.status === "PENDING" && row.employee_id === actor.employee_id) || (actor.role === "ADMIN" && row.status === "APPROVED")) && <button className="link" disabled={busy} onClick={() => decide(row.id, "CANCELLED")}>Cancel request</button>}
    </td></tr>)}</tbody></table></div> : <Empty>No matching leave requests.</Empty>}<QueuePages queue={queue} rows={rows} /></>}</Result></Panel>
  </>;
}

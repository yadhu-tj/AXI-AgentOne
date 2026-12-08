import { useState } from "react";
import { Plus } from "lucide-react";
import { api, post, put } from "./api";
import { Badge, businessDate, Empty, Form, Heading, hours, Issue, Panel, Result, shortDate, title, useLoad } from "./ui";

export function Workforce() {
  const state = useLoad((signal) => Promise.all(["employees", "departments", "skills"].map((resource) => api(`/api/workforce/${resource}?limit=100`, { signal }))), "workforce");
  const [mode, setMode] = useState(null);
  return <>
    <Heading title="Workforce">Manage employee records, departments, and skills.</Heading>
    <Result state={state}>{([employees, departments, skills]) => <>
      <Panel title="Employees" action={<button className="primary" onClick={() => setMode(mode === "employee" ? null : "employee")}><Plus size={17} /> Add employee</button>}>
        {mode === "employee" && <Form label="Create employee" onCancel={() => setMode(null)} onSave={async (data) => { await post("/api/workforce/employees", data); setMode(null); state.reload(); }}>
          <div className="field-row"><label>Full name<input name="full_name" required /></label><label>Designation<input name="designation" required /></label><label>Department<select name="department_id" required defaultValue=""><option value="">Select department</option>{departments.filter((row) => row.is_active).map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}</select></label></div>
          <div className="field-row"><label>Weekly capacity<input name="weekly_capacity_hours" type="number" min="0.01" max="168" step="0.01" defaultValue="40" required /></label><label>Weekly buffer<input name="weekly_buffer_hours" type="number" min="0" max="168" step="0.01" defaultValue="0" required /></label><label>Joining date<input name="joining_date" type="date" defaultValue={businessDate()} required /></label></div>
        </Form>}
        {employees.length ? <div className="table-wrap"><table><thead><tr><th>Employee</th><th>Department</th><th>Capacity</th><th>Status</th></tr></thead><tbody>{employees.map((person) => <tr key={person.id}><td><strong>{person.full_name}</strong><small>{person.employee_code} · {person.designation}</small><small>{person.id}</small></td><td>{departments.find((dept) => dept.id === person.department_id)?.name || "—"}</td><td>{hours(person.weekly_capacity_hours)}</td><td><Badge value={person.is_active ? "ACTIVE" : "INACTIVE"} /></td></tr>)}</tbody></table></div> : <Empty>No employees yet.</Empty>}
      </Panel>
      <div className="dashboard-grid">{[["departments", departments], ["skills", skills]].map(([resource, items]) => <Panel key={resource} title={title(resource)} action={<button className="link" onClick={() => setMode(mode === resource ? null : resource)}>Add {resource === "skills" ? "skill" : "department"}</button>}>
        {mode === resource && <Form label="Add" onCancel={() => setMode(null)} onSave={async (data) => { await post(`/api/workforce/${resource}`, data); setMode(null); state.reload(); }}><label>Name<input name="name" maxLength={100} required /></label></Form>}
        {items.length ? <ul className="plain-list">{items.map((row) => <li key={row.id}>{row.name}</li>)}</ul> : <Empty>No {resource} yet.</Empty>}
      </Panel>)}</div>
    </>}</Result>
  </>;
}

export function Leave({ actor }) {
  const state = useLoad((signal) => api("/api/leave-requests", { signal }), actor.user_id);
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
    <Panel title="Requests"><Result state={state}>{(rows) => rows.length ? <div className="table-wrap"><table><thead><tr><th>Type</th><th>Dates</th><th>Status</th><th>Actions</th></tr></thead><tbody>{rows.map((row) => <tr key={row.id}><td>{title(row.leave_type)}{actor.role === "ADMIN" && <small>{row.employee_id}</small>}</td><td>{shortDate(row.start_date)}–{shortDate(row.end_date)}</td><td><Badge value={row.status} /></td><td>
      {actor.role === "ADMIN" && row.status === "PENDING" && <><button className="link" disabled={busy} onClick={() => decide(row.id, "APPROVED")}>Approve</button><button className="link" disabled={busy} onClick={() => decide(row.id, "REJECTED")}>Reject</button></>}
      {((row.status === "PENDING" && row.employee_id === actor.employee_id) || (actor.role === "ADMIN" && row.status === "APPROVED")) && <button className="link" disabled={busy} onClick={() => decide(row.id, "CANCELLED")}>Cancel request</button>}
    </td></tr>)}</tbody></table></div> : <Empty>No leave requests.</Empty>}</Result></Panel>
  </>;
}

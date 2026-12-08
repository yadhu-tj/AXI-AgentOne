import { useState } from "react";
import { CalendarDays, ClipboardList, Plus, Users } from "lucide-react";
import { api, listAll, post, put } from "./api";
import { Badge, businessDate, Empty, Form, Heading, hours, Panel, Result, shortDate, title, useLoad } from "./ui";

const statuses = ["TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED"];
const projectTransitions = { PLANNED: ["ACTIVE", "CANCELLED"], ACTIVE: ["ON_HOLD", "COMPLETED", "CANCELLED"], ON_HOLD: ["ACTIVE", "CANCELLED"] };

export function Projects({ actor }) {
  const list = useLoad((signal) => listAll("/api/projects", signal), "projects");
  const [selected, setSelected] = useState(null);
  const [creating, setCreating] = useState(false);
  return <>
    <Heading title="Projects" action={actor.role === "ADMIN" && <button className="primary" onClick={() => setCreating((value) => !value)}><Plus size={17} /> New project</button>}>Manage project delivery and task progress.</Heading>
    {creating && <Panel title="New project"><Form label="Create project" onCancel={() => setCreating(false)} onSave={async (data) => {
      const project = await post("/api/projects", { ...data, description: data.description || null });
      setCreating(false); setSelected(project.id); list.reload();
    }}><ProjectFields /><label>Lead employee ID<input name="lead_employee_id" required placeholder="Employee UUID" /></label></Form></Panel>}
    <Result state={list}>{(projects) => {
      const current = projects.find((project) => project.id === selected) || projects[0];
      if (!current) return <Panel><Empty>No projects in your workspace.</Empty></Panel>;
      return <>
        <div className="project-picker"><label>Project<select value={current.id} onChange={(event) => setSelected(event.target.value)}>{projects.map((project) => <option value={project.id} key={project.id}>{project.name} · {project.project_code}</option>)}</select></label></div>
        <Board projectId={current.id} actor={actor} key={current.id} />
      </>;
    }}</Result>
  </>;
}

function ProjectFields() {
  return <><label>Project name<input name="name" required maxLength={150} /></label>
    <label>Description<textarea name="description" maxLength={4000} /></label>
    <div className="field-row"><label>Start date<input name="start_date" type="date" required defaultValue={businessDate()} /></label><label>Due date<input name="due_date" type="date" required defaultValue={businessDate(7)} /></label></div></>;
}

function Board({ projectId, actor }) {
  const path = `/api/projects/${projectId}`;
  const state = useLoad((signal) => Promise.all([api(path, { signal }), listAll(`${path}/tasks`, signal)]), projectId);
  const [mode, setMode] = useState(null);
  const [detail, setDetail] = useState(null);
  return <Result state={state}>{([project, tasks]) => {
    const manage = actor.role === "ADMIN" || (actor.role === "TEAM_LEAD" && actor.employee_id === project.lead_employee_id);
    return <>
      <Panel title={project.name} action={<Badge value={project.status} />}>
        <div className="project-meta"><span><ClipboardList size={16} />{project.project_code}</span><span><CalendarDays size={16} />Due {shortDate(project.due_date)}</span></div>
        {project.description && <p className="project-description">{project.description}</p>}
        {manage && <div className="toolbar">
          {["PLANNED", "ACTIVE"].includes(project.status) && <button className="primary" onClick={() => setMode(mode === "task" ? null : "task")}><Plus size={16} /> Add task</button>}
          <button className="secondary" onClick={() => setMode(mode === "members" ? null : "members")}><Users size={16} /> Members</button>
          {projectTransitions[project.status] && <button className="secondary" onClick={() => setMode(mode === "status" ? null : "status")}>Change project status</button>}
        </div>}
      </Panel>
      {mode === "members" && <Members path={path} lead={project.lead_employee_id} immutable={!projectTransitions[project.status]} />}
      {mode === "status" && <Panel title="Project status"><Form onCancel={() => setMode(null)} onSave={async (data) => { await put(`${path}/status`, data); setMode(null); state.reload(); }}><label>Status<select name="status" required defaultValue=""><option value="" disabled>Select status</option>{projectTransitions[project.status].map((status) => <option value={status} key={status}>{title(status)}</option>)}</select></label></Form></Panel>}
      {mode === "task" && <Panel title="New task"><Form label="Create task" onCancel={() => setMode(null)} onSave={async (data) => { await post(`${path}/tasks`, data); setMode(null); state.reload(); }}>
        <label>Title<input name="title" required maxLength={200} /></label><label>Description<textarea name="description" maxLength={4000} /></label>
        <div className="field-row"><label>Priority<select name="priority" defaultValue="MEDIUM">{["LOW","MEDIUM","HIGH","URGENT"].map((item) => <option value={item} key={item}>{title(item)}</option>)}</select></label><label>Estimate (hours)<input name="estimated_hours" type="number" min="0.01" step="0.01" required /></label><label>Due date<input name="due_date" type="date" defaultValue={project.due_date} required /></label></div>
      </Form></Panel>}
      <div className="section-title"><h2>Task board</h2><span>{tasks.length} tasks</span></div>
      <div className="kanban">{statuses.map((status) => {
        const items = tasks.filter((task) => task.status === status);
        return <section className="column" key={status}><header><h3>{title(status)}</h3><span>{items.length}</span></header>
          {items.length ? items.map((task) => <button type="button" className="task" key={task.id} onClick={() => setDetail(task.id)}><span className="task-code">{task.task_code}</span><strong>{task.title}</strong><span className="task-footer"><Badge value={task.priority} /><span>{shortDate(task.due_date)}</span></span></button>) : <p className="column-empty">No tasks</p>}
        </section>;
      })}</div>
      {detail && <TaskDetail path={path} task={tasks.find((task) => task.id === detail)} actor={actor} manage={manage} active={project.status === "ACTIVE"} close={() => setDetail(null)} reload={state.reload} />}
    </>;
  }}</Result>;
}

function Members({ path, lead, immutable }) {
  const state = useLoad((signal) => listAll(`${path}/members`, signal), path);
  const [error, setError] = useState(null);
  return <Panel title="Project members"><Result state={state}>{(members) => <ul className="plain-list">{members.map((member) =>
    <li key={member.employee_id}><span>{member.employee_id} {member.employee_id === lead ? "· Lead" : member.is_active ? "" : "· Inactive"}</span>{!immutable && member.employee_id !== lead && member.is_active && <button className="link" onClick={async () => {
      setError(null); try { await api(`${path}/members/${member.employee_id}`, { method: "DELETE" }); state.reload(); } catch (failure) { setError(failure); }
    }}>Remove</button>}</li>)}</ul>}</Result>
    {!immutable && <Form label="Add member" onSave={async ({ employee }) => { await put(`${path}/members/${encodeURIComponent(employee.trim())}`); state.reload(); }}><label>Employee ID<input name="employee" required placeholder="Employee UUID" /></label></Form>}
    {error && <p className="issue" role="alert">{error.message}</p>}
  </Panel>;
}

function TaskDetail({ path, task, actor, manage, active, close, reload }) {
  const [assignment, showAssignment] = useState(false);
  if (!task) return null;
  const terminal = ["DONE", "CANCELLED"].includes(task.status);
  const assigned = Boolean(actor.employee_id && task.assigned_employee_id === actor.employee_id);
  const transitions = [];
  if (assigned && task.status === "TO_DO") transitions.push("IN_PROGRESS");
  if (assigned && task.status === "IN_PROGRESS") transitions.push("IN_REVIEW");
  if (manage && task.status === "IN_REVIEW") transitions.push("DONE", "IN_PROGRESS");
  if (manage && !terminal) transitions.push("CANCELLED");
  const target = `${path}/tasks/${task.id}`;
  return <Panel title={task.title} action={<button className="secondary" onClick={close}>Close task</button>} className="task-detail">
    <div className="project-meta"><Badge value={task.status} /><span>{hours(task.estimated_hours)} estimated</span><span>{task.assigned_employee_id ? `Assignee ${task.assigned_employee_id}` : "Unassigned"}</span></div>
    {task.description && <p>{task.description}</p>}
    {transitions.length > 0 && <Form label="Update task" onSave={async (data) => { await put(`${target}/status`, data); close(); reload(); }}>
      <label>Move to<select name="status">{transitions.map((status) => <option value={status} key={status}>{title(status)}</option>)}</select></label>
    </Form>}
    {manage && active && !terminal && <button className="secondary" onClick={() => showAssignment(!assignment)}>Assignment options</button>}
    {assignment && <Assignment target={target} onSaved={() => { close(); reload(); }} />}
    {(manage || assigned) && <TimeEntries target={target} editable={assigned && !terminal} />}
  </Panel>;
}

function Assignment({ target, onSaved }) {
  const candidates = useLoad((signal) => api(`${target}/recommendations`, { signal }), target);
  return <Result state={candidates}>{(rows) => <Form label="Update assignment" onSave={async (data) => {
    await put(`${target}/assignment`, { employee_id: data.employee_id || null, override_reason: data.override_reason || null }); onSaved();
  }}>
    <label>Assignee<select name="employee_id" defaultValue=""><option value="">Unassigned</option>{rows.filter((candidate) => candidate.project_member && !candidate.reasons.includes("EMPLOYEE_INACTIVE")).map((candidate) => <option key={candidate.employee_id} value={candidate.employee_id}>{candidate.full_name} · {hours(candidate.remaining_hours)} available{candidate.reasons.length ? ` · ${candidate.reasons.map(title).join(", ")}` : ""}</option>)}</select></label>
    <label>Override reason, if required<input name="override_reason" maxLength={1000} /></label>
  </Form>}</Result>;
}

function TimeEntries({ target, editable }) {
  const state = useLoad((signal) => api(`${target}/time-logs`, { signal }), target);
  return <div className="time-section"><h3>Actual hours</h3>
    <Result state={state}>{(data) => <><p>{hours(data.total_hours)} logged</p><ul className="plain-list">{data.entries.map((entry) => <li key={entry.id}><span>{shortDate(entry.work_date)} · {hours(entry.hours)}</span>{entry.description}</li>)}</ul></>}</Result>
    {editable && <Form label="Log time" onSave={async (data) => { await post(`${target}/time-logs`, data); state.reload(); }}><div className="field-row"><label>Work date<input type="date" name="work_date" max={businessDate()} defaultValue={businessDate()} required /></label><label>Hours<input type="number" name="hours" min="0.01" max="24" step="0.01" required /></label></div><label>Note<input name="description" maxLength={2000} /></label></Form>}
  </div>;
}

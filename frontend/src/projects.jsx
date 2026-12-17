import { useEffect, useRef, useState } from "react";
import { CalendarDays, ClipboardList, Plus, Users } from "lucide-react";
import { api, listAll, post, put, query } from "./api";
import { Badge, businessDate, Empty, Form, Heading, hours, Issue, Panel, Result, shortDate, SkillChoices, title, useLoad } from "./ui";

const statuses = ["TO_DO", "IN_PROGRESS", "IN_REVIEW", "DONE", "CANCELLED"];
const projectTransitions = { PLANNED: ["ACTIVE", "CANCELLED"], ACTIVE: ["ON_HOLD", "COMPLETED", "CANCELLED"], ON_HOLD: ["ACTIVE", "CANCELLED"] };

export function Projects({ actor, projectId, taskId, navigate }) {
  const list = useLoad((signal) => listAll("/api/projects", signal), "projects");
  const [creating, setCreating] = useState(false);
  return <>
    <Heading title="Projects" action={actor.role === "ADMIN" && <button className="primary" onClick={() => setCreating((value) => !value)}><Plus size={17} /> New project</button>}>Manage project delivery and task progress.</Heading>
    {creating && <NewProject onCancel={() => setCreating(false)} onCreated={(project) => {
      setCreating(false); navigate("projects", { project: project.id }); list.reload();
    }} />}
    <Result state={list}>{(projects) => {
      const current = projectId ? projects.find((project) => project.id === projectId) : projects[0];
      if (projectId && !current) return <Panel><Empty>This project is unavailable. <button className="link" onClick={() => navigate("projects")}>View available projects</button></Empty></Panel>;
      if (!current) return <Panel><Empty>No projects in your workspace.</Empty></Panel>;
      return <>
        <div className="project-picker"><label>Project<select value={current.id} onChange={(event) => navigate("projects", { project: event.target.value })}>{projects.map((project) => <option value={project.id} key={project.id}>{project.name} · {project.project_code}</option>)}</select></label></div>
        <Board projectId={current.id} detail={taskId} openTask={(task) => navigate("projects", { project: current.id, task })} actor={actor} key={current.id} />
      </>;
    }}</Result>
  </>;
}

function NewProject({ onCancel, onCreated }) {
  const employees = useLoad((signal) => listAll("/api/workforce/employees", signal), "project-leads");
  return <Panel title="New project"><Result state={employees}>{(rows) => {
    const leads = rows.filter((person) => person.is_active);
    if (!leads.length) return <Empty>Add an active employee in Workforce before creating a project.</Empty>;
    return <Form label="Create project" onCancel={onCancel} onSave={async (data) => {
      if (data.due_date < data.start_date) throw new Error("The due date must be on or after the start date.");
      onCreated(await post("/api/projects", { ...data, description: data.description || null }));
    }}>
      <label>Project name<input name="name" required maxLength={150} /></label>
      <label>Project lead<select name="lead_employee_id" required defaultValue=""><option value="">Select an employee</option>{leads.map((person) => <option key={person.id} value={person.id}>{person.full_name} · {person.employee_code}</option>)}</select></label>
      <label>Description<textarea name="description" maxLength={4000} /></label>
      <div className="field-row"><label>Start date<input name="start_date" type="date" required defaultValue={businessDate()} /></label><label>Due date<input name="due_date" type="date" required defaultValue={businessDate(7)} /></label></div>
    </Form>;
  }}</Result></Panel>;
}

function Board({ projectId, actor, detail, openTask }) {
  const path = `/api/projects/${projectId}`;
  const state = useLoad((signal) => Promise.all([api(path, { signal }), listAll(`${path}/tasks`, signal)]), projectId);
  const [mode, setMode] = useState(null);
  const [projectError, setProjectError] = useState(null);
  const selectedCard = useRef(null);
  return <Result state={state}>{([project, tasks]) => {
    const manage = actor.role === "ADMIN" || (actor.role === "TEAM_LEAD" && actor.employee_id === project.lead_employee_id);
    const nextStatuses = projectTransitions[project.status]?.filter((status) => status !== "CANCELLED") || [];
    const unfinished = tasks.filter((task) => !["DONE", "CANCELLED"].includes(task.status)).length;
    const selectedTask = tasks.find((task) => task.id === detail);
    return <>
      <Panel title={project.name} action={<Badge value={project.status} />}>
        <div className="project-meta"><span><ClipboardList size={16} />{project.project_code}</span><span><CalendarDays size={16} />Due {shortDate(project.due_date)}</span></div>
        {project.description && <p className="project-description">{project.description}</p>}
        {manage && <div className="toolbar">
          {["PLANNED", "ACTIVE"].includes(project.status) && <button className="primary" onClick={() => setMode(mode === "task" ? null : "task")}><Plus size={16} /> Add task</button>}
          <button className="secondary" onClick={() => setMode(mode === "members" ? null : "members")}><Users size={16} /> Members</button>
          {projectTransitions[project.status] && <button className="secondary" onClick={() => setMode(mode === "edit" ? null : "edit")}>Edit project</button>}
          {nextStatuses.length > 0 && <button className="secondary" onClick={() => setMode(mode === "status" ? null : "status")}>Change project status</button>}
          {projectTransitions[project.status] && <button className="danger-link" onClick={() => { setProjectError(null); setMode("cancel"); }}>Cancel project</button>}
        </div>}
      </Panel>
      {mode === "members" && <Members path={path} role={actor.role} lead={project.lead_employee_id} immutable={!projectTransitions[project.status]} />}
      {mode === "edit" && <Panel title="Edit project"><Form label="Save project" onCancel={() => setMode(null)} onSave={async (data) => {
        if (data.due_date < data.start_date) throw new Error("The due date must be on or after the start date.");
        await put(path, data); setMode(null); state.reload();
      }}><label>Project name<input name="name" required maxLength={150} defaultValue={project.name} /></label>
        <label>Description<textarea name="description" maxLength={4000} defaultValue={project.description || ""} /></label>
        <div className="field-row"><label>Start date<input name="start_date" type="date" required defaultValue={project.start_date} /></label><label>Due date<input name="due_date" type="date" required defaultValue={project.due_date} /></label></div>
      </Form></Panel>}
      {mode === "status" && <Panel title="Project status"><Form onCancel={() => setMode(null)} onSave={async (data) => { await put(`${path}/status`, data); setMode(null); state.reload(); }}><label>Status<select name="status" required defaultValue=""><option value="" disabled>Select status</option>{nextStatuses.map((status) => <option value={status} key={status}>{title(status)}</option>)}</select></label></Form></Panel>}
      {mode === "cancel" && <Panel title={`Cancel ${project.name}?`} className="cancellation">
        <p>{unfinished ? `This will also cancel ${unfinished} unfinished ${unfinished === 1 ? "task" : "tasks"}.` : "This project has no unfinished tasks."}</p>
        <Issue error={projectError} />
        <Form label="Confirm project cancellation" onCancel={() => setMode(null)} onSave={async () => {
          try {
            await put(`${path}/status`, { status: "CANCELLED", expected_cancel_count: unfinished });
          } catch (error) {
            if (error.code !== "CANCELLATION_PREVIEW_CHANGED") throw error;
            setProjectError(error); state.reload(); return;
          }
          setMode(null); state.reload();
        }} />
      </Panel>}
      {mode === "task" && <NewTask path={path} dueDate={project.due_date} onCancel={() => setMode(null)} onCreated={() => { setMode(null); state.reload(); }} />}
      <div className="section-title"><h2>Task board</h2><span>{tasks.length} tasks</span></div>
      <div className="kanban" role="region" aria-label="Task board columns" tabIndex={0}>{statuses.map((status) => {
        const items = tasks.filter((task) => task.status === status);
        return <section className="column" data-status={status.toLowerCase()} key={status}><header><h3>{title(status)}</h3><span>{items.length}</span></header>
          {items.length ? items.map((task) => <button type="button" className="task" key={task.id} aria-expanded={detail === task.id} onClick={(event) => { selectedCard.current = event.currentTarget; openTask(task.id); }}><span className="task-code">{task.task_code}</span><strong>{task.title}</strong><span className="task-footer"><Badge value={task.priority} /><span>{shortDate(task.due_date)}</span></span><span className="task-owner">{assigneeName(task)}</span></button>) : <p className="column-empty">No tasks</p>}
        </section>;
      })}</div>
      {detail && !selectedTask && <Panel><Empty>This task is unavailable in your project view.</Empty></Panel>}
      {selectedTask && <TaskDetail key={detail} path={path} task={selectedTask} actor={actor} manage={manage} active={project.status === "ACTIVE"} close={() => { openTask(); selectedCard.current?.focus(); }} reload={state.reload} />}
    </>;
  }}</Result>;
}

function assigneeName(task) {
  return task.assigned_employee_name || (task.assigned_employee_id ? "Assigned" : "Unassigned");
}

function NewTask({ path, dueDate, onCancel, onCreated, task }) {
  const skills = useLoad((signal) => listAll("/api/workforce/skills", signal), "task-skills");
  return <Panel title={task ? "Edit task" : "New task"}><Result state={skills}>{(catalog) => <Form label={task ? "Save task" : "Create task"} onCancel={onCancel} onSave={async (data, fields) => {
    const { skill_ids, override_reason, ...values } = data;
    const body = { ...values, required_skill_ids: fields.getAll("skill_ids") };
    if (task) await put(`${path}/tasks/${task.id}`, { ...body, override_reason: override_reason?.trim() || null });
    else await post(`${path}/tasks`, body);
    onCreated();
  }}>
    <label>Title<input name="title" required maxLength={200} defaultValue={task?.title} /></label><label>Description<textarea name="description" maxLength={4000} defaultValue={task?.description || ""} /></label>
    <div className="field-row"><label>Priority<select name="priority" defaultValue={task?.priority || "MEDIUM"}>{["LOW","MEDIUM","HIGH","URGENT"].map((item) => <option value={item} key={item}>{title(item)}</option>)}</select></label><label>Estimate (hours)<input name="estimated_hours" type="number" min="0.01" step="0.01" required defaultValue={task?.estimated_hours} /></label><label>Due date<input name="due_date" type="date" defaultValue={task?.due_date || dueDate} required /></label></div>
    <SkillChoices skills={catalog} selected={task?.required_skill_ids || []} legend="Required skills" />
    {task?.assigned_employee_id && <label>Override reason, if required<input name="override_reason" maxLength={1000} /></label>}
  </Form>}</Result></Panel>;
}

function Members({ path, role, lead, immutable }) {
  const state = useLoad((signal) => listAll(`${path}/members`, signal), path);
  const [error, setError] = useState(null);
  const [search, setSearch] = useState("");
  return <Panel title="Project members"><Result state={state}>{(members) => <ul className="plain-list">{members.map((member) =>
    <li key={member.employee_id}><span>{member.full_name}<small>{member.employee_code} {member.employee_id === lead ? "· Lead" : member.is_active ? "" : "· Inactive"}</small></span>{!immutable && member.employee_id !== lead && member.is_active && <button className="link" onClick={async () => {
      setError(null); try { await api(`${path}/members/${member.employee_id}`, { method: "DELETE" }); state.reload(); } catch (failure) { setError(failure); }
    }}>Remove</button>}</li>)}</ul>}</Result>
    {!immutable && role === "TEAM_LEAD" && <p className="muted">Find employees from your projects. Ask an admin to add someone outside that scope.</p>}
    {!immutable && <Form label="Find employee" onSave={async ({ employee }) => setSearch(employee.trim())}><label>Employee name or code<input name="employee" required maxLength={150} placeholder="Name or EMP code" /></label></Form>}
    {!immutable && search && state.data && <MemberPicker key={search} search={search} path={path} members={state.data} onAdded={() => { setSearch(""); state.reload(); }} />}
    {error && <p className="issue" role="alert">{error.message}</p>}
  </Panel>;
}

function MemberPicker({ search, path, members, onAdded }) {
  const result = useLoad((signal) => api(`${path}/member-options?${query({ q: search })}`, { signal }), search);
  return <Result state={result}>{(rows) => {
    const choices = rows.filter((row) => !members.some((member) => member.is_active && member.employee_id === row.employee_id));
    if (!choices.length) return <Empty>No matching employees can be added.</Empty>;
    return <Form label="Add member" onSave={async ({ employee }) => { await put(`${path}/members/${employee}`); onAdded(); }}>
      <label>Employee<select name="employee" required defaultValue=""><option value="">Select an employee</option>{choices.map((row) => <option key={row.employee_id} value={row.employee_id}>{row.full_name} · {row.employee_code}</option>)}</select></label>
    </Form>;
  }}</Result>;
}

function TaskDetail({ path, task, actor, manage, active, close, reload }) {
  const [assignment, showAssignment] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [editing, setEditing] = useState(false);
  const closeButton = useRef(null);
  useEffect(() => { closeButton.current?.focus(); }, []);
  if (!task) return null;
  const terminal = ["DONE", "CANCELLED"].includes(task.status);
  const assigned = Boolean(actor.employee_id && task.assigned_employee_id === actor.employee_id);
  const transitions = [];
  if (assigned && task.status === "TO_DO") transitions.push("IN_PROGRESS");
  if (assigned && task.status === "IN_PROGRESS") transitions.push("IN_REVIEW");
  if (manage && task.status === "IN_REVIEW") transitions.push("DONE", "IN_PROGRESS");
  const target = `${path}/tasks/${task.id}`;
  return <Panel title={task.title} action={<button ref={closeButton} className="secondary" onClick={close}>Close task</button>} className="task-detail">
    <div className="project-meta"><Badge value={task.status} /><span>{hours(task.estimated_hours)} estimated</span><span>{assigneeName(task)}</span></div>
    {task.description && <p>{task.description}</p>}
    {transitions.length > 0 && <Form label="Update task" onSave={async (data) => { await put(`${target}/status`, data); close(); reload(); }}>
      <label>Move to<select name="status" required defaultValue=""><option value="" disabled>Select a status</option>{transitions.map((status) => <option value={status} key={status}>{title(status)}</option>)}</select></label>
    </Form>}
    {manage && active && !terminal && <button className="secondary" onClick={() => showAssignment(!assignment)}>Assignment options</button>}
    {manage && !terminal && <button className="secondary" onClick={() => setEditing(!editing)}>Edit task</button>}
    {editing && <NewTask task={task} path={path} onCancel={() => setEditing(false)} onCreated={() => { setEditing(false); reload(); }} />}
    {manage && !terminal && !cancelling && <button className="danger-link" onClick={() => setCancelling(true)}>Cancel task</button>}
    {cancelling && <div className="cancellation"><p>Cancel <strong>{task.title}</strong>?</p><Form label="Confirm task cancellation" onCancel={() => setCancelling(false)} onSave={async () => {
      await put(`${target}/status`, { status: "CANCELLED" }); close(); reload();
    }} /></div>}
    {assignment && <Assignment target={target} current={task.assigned_employee_id} onSaved={() => { close(); reload(); }} />}
    {(manage || assigned) && <TimeEntries target={target} editable={assigned && !terminal} manage={manage} actorId={actor.employee_id} />}
  </Panel>;
}

function Assignment({ target, current, onSaved }) {
  const candidates = useLoad((signal) => api(`${target}/recommendations`, { signal }), target);
  return <Result state={candidates}>{(rows) => {
    const choices = rows.filter((candidate) => candidate.project_member && !candidate.reasons.includes("EMPLOYEE_INACTIVE"));
    return <Form label="Update assignment" onSave={async (data) => {
      await put(`${target}/assignment`, { employee_id: data.employee_id || null, override_reason: data.override_reason || null }); onSaved();
    }}>
      <label>Assignee<select name="employee_id" defaultValue={current || ""}><option value="">Unassigned</option>
        {current && !choices.some((candidate) => candidate.employee_id === current) && <option value={current}>Keep current assignee</option>}
        {choices.map((candidate) => <option key={candidate.employee_id} value={candidate.employee_id}>{candidate.full_name} · {hours(candidate.remaining_hours)} available{candidate.reasons.length ? ` · ${candidate.reasons.map(title).join(", ")}` : ""}</option>)}
      </select></label>
      <label>Override reason, if required<input name="override_reason" maxLength={1000} /></label>
    </Form>;
  }}</Result>;
}

function TimeEntries({ target, editable, manage, actorId }) {
  const state = useLoad((signal) => api(`${target}/time-logs`, { signal }), target);
  const [editing, setEditing] = useState(null);
  return <div className="time-section"><h3>Actual hours</h3>
    <Result state={state}>{(data) => <><p>{hours(data.total_hours)} logged</p><ul className="plain-list">{data.entries.map((entry) => <li key={entry.id}><span>{shortDate(entry.work_date)} · {hours(entry.hours)}</span>{entry.description}{(manage || (editable && entry.employee_id === actorId)) && <button className="link" onClick={() => setEditing(entry)}>Edit time entry</button>}</li>)}</ul></>}</Result>
    {editing && <Form key={editing.id} label="Save time correction" onCancel={() => setEditing(null)} onSave={async (data) => {
      await put(`${target}/time-logs/${editing.id}`, { ...data, correction_reason: data.correction_reason?.trim() || null }); setEditing(null); state.reload();
    }}><label>Work date<input type="date" name="work_date" max={businessDate()} required defaultValue={editing.work_date} /></label><label>Hours<input type="number" name="hours" min="0.01" max="24" step="0.01" required defaultValue={editing.hours} /></label><label>Note<input name="description" maxLength={2000} defaultValue={editing.description || ""} /></label>{manage && <label>Reason for correction<input name="correction_reason" maxLength={1000} required /></label>}</Form>}
    {editable && <Form label="Log time" onSave={async (data) => { await post(`${target}/time-logs`, data); state.reload(); }}><div className="field-row"><label>Work date<input type="date" name="work_date" max={businessDate()} defaultValue={businessDate()} required /></label><label>Hours<input type="number" name="hours" min="0.01" max="24" step="0.01" required /></label></div><label>Note<input name="description" maxLength={2000} /></label></Form>}
  </div>;
}

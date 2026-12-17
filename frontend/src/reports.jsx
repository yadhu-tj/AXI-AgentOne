import { useState } from "react";
import { BriefcaseBusiness, CircleCheck, Clock3, Users } from "lucide-react";
import { api, listAll, query } from "./api";
import { Badge, businessDate, count, Empty, Form, Heading, hours, Metrics, Panel, ratio, Result, shortDate, title, useLoad } from "./ui";

export function Dashboard({ actor, navigate }) {
  const admin = actor.role === "ADMIN";
  const state = useLoad(async (signal) => {
    const requests = [listAll("/api/projects", signal), api(`/api/reports/tasks?${query({ start_date: businessDate(-30), end_date: businessDate(30), limit: 5 })}`, { signal })];
    if (admin) requests.push(api("/api/reports/organization", { signal }));
    else if (actor.employee_id) requests.push(api(`/api/reports/workload/${actor.employee_id}?week_of=${businessDate()}`, { signal }));
    return Promise.all(requests);
  }, actor.user_id);
  return <>
    <Heading title="Workspace overview" action={<span className="date-label"><Clock3 size={15} />{shortDate(businessDate())}</span>}>Track projects, capacity, and work in progress.</Heading>
    <Result state={state}>{([projects, tasks, extra]) => <>
      <Metrics items={admin ? [
        ["Active employees", count(extra.active_employee_count), Users],
        ["Active projects", count(extra.project_status_counts.ACTIVE), BriefcaseBusiness],
        ["Overdue tasks", count(extra.tasks.overdue_count), Clock3],
        ["Tasks completed", count(extra.tasks.status_counts.DONE), CircleCheck],
      ] : [
        ["Visible projects", count(projects.length), BriefcaseBusiness],
        ["Overdue in period", count(tasks.totals.overdue_count), Clock3],
        ["Available this week", hours(extra?.capacity.positive_availability), Users],
        ["Logged this week", hours(extra?.actual_hours), CircleCheck],
      ]} />
      <div className="dashboard-grid">
        <Panel title="Projects" action={<button className="link" onClick={() => navigate("projects")}>View board</button>}>
          {projects.length ? <ul className="plain-list">{projects.slice(0, 6).map((project) => <li key={project.id}><div><a className="record-link" href={`#projects?${query({ project: project.id })}`}><strong>{project.name}</strong></a><small>{project.project_code} · Due {shortDate(project.due_date)}</small></div><Badge value={project.status} /></li>)}</ul> : <Empty>No projects in your workspace.</Empty>}
        </Panel>
        <Panel title="Task breakdown" action={<span className="muted">60-day due window</span>}>
          <StatusBars counts={tasks.totals.status_counts} />
        </Panel>
      </div>
      <Panel title="Due tasks" action={<button className="link" onClick={() => navigate("reports")}>Open reports</button>}><TaskTable entries={tasks.entries} /></Panel>
    </>}</Result>
  </>;
}

function StatusBars({ counts }) {
  const maximum = Math.max(1, ...Object.values(counts));
  return <div className="status-bars">{Object.entries(counts).map(([status, total]) =>
    <div className="status-row" key={status}><span>{title(status)}</span><div className="track"><div className={`fill fill-${status.toLowerCase()}`} style={{ width: `${100 * total / maximum}%` }} /></div><strong>{total}</strong></div>
  )}</div>;
}

function TaskTable({ entries }) {
  return entries.length ? <div className="table-wrap"><table className="task-report-table"><thead><tr><th>Task</th><th>Status</th><th>Priority</th><th>Due</th><th>Estimate</th></tr></thead><tbody>
    {entries.map((task) => <tr key={task.id}><td><a className="record-link" href={`#projects?${query({ project: task.project_id, task: task.id })}`}><strong>{task.title}</strong></a><small>{task.task_code}</small></td><td data-label="Status"><Badge value={task.status} /></td><td data-label="Priority">{title(task.priority)}</td><td data-label="Due">{shortDate(task.due_date)}</td><td data-label="Estimate">{hours(task.estimated_hours)}</td></tr>)}
  </tbody></table></div> : <Empty>No tasks match this period.</Empty>;
}

export function Reports({ actor }) {
  const [kind, setKind] = useState("tasks");
  const [filters, setFilters] = useState(null);
  const projects = useLoad((signal) => listAll("/api/projects", signal), "report-projects");
  const employees = useLoad((signal) => actor.role === "ADMIN" && kind === "workload" ? listAll("/api/workforce/employees", signal) : [], kind);
  return <>
    <Heading title="Reports">See delivery, capacity, leave, and actual hours within your access scope.</Heading>
    <div className="tabs" role="group" aria-label="Report categories">{["tasks","projects","workload","leave","time", ...(actor.role === "ADMIN" ? ["organization"] : [])].map((item) => <button className={kind === item ? "selected" : ""} aria-pressed={kind === item} key={item} onClick={() => { setKind(item); setFilters(null); }}>{title(item)}</button>)}</div>
    <Panel title={`${title(kind)} report`}>
      <Form label="Run report" key={kind} onSave={async (data) => {
        if (data.start_date && data.start_date > data.end_date) throw new Error("The end date must be on or after the start date.");
        const { project_id, employee_id, ...period } = data;
        let path = `/api/reports/${kind}`;
        if (kind === "projects") path += `/${encodeURIComponent(project_id)}`;
        if (kind === "workload") path += `/${encodeURIComponent(employee_id || actor.employee_id)}`;
        const params = query({ ...period, ...(["tasks","time"].includes(kind) && { project_id }) });
        setFilters({ path: params ? `${path}?${params}` : path, id: Date.now() });
      }}>
        <div className="field-row">
          {["tasks", "time", "leave"].includes(kind) && <><label>Start date<input type="date" name="start_date" required defaultValue={businessDate(-30)} /></label><label>End date<input type="date" name="end_date" required defaultValue={businessDate(kind === "tasks" ? 30 : 0)} /></label></>}
          {["tasks", "time", "projects"].includes(kind) && <label>Project<select name="project_id" required={kind === "projects"}><option value="">{kind === "projects" ? "Select project" : "All visible projects"}</option>{projects.data?.map((project) => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label>}
          {kind === "workload" && <><label>Week of<input type="date" name="week_of" defaultValue={businessDate()} required /></label>{actor.role === "ADMIN" ?
            <label>Employee<select name="employee_id" required><option value="">Select employee</option>{employees.data?.map((person) => <option key={person.id} value={person.id}>{person.full_name}</option>)}</select></label>
            : <label>Employee ID<input name="employee_id" defaultValue={actor.employee_id || ""} required readOnly={actor.role === "EMPLOYEE" && Boolean(actor.employee_id)} /></label>}</>}
        </div>
      </Form>
    </Panel>
    {filters && <ReportData key={filters.id} path={filters.path} kind={kind} />}
  </>;
}

function ReportData({ path, kind }) {
  const [offset, setOffset] = useState(0);
  const reportPath = kind === "tasks" ? `${path}&limit=50&offset=${offset}` : path;
  const state = useLoad((signal) => api(reportPath, { signal }), reportPath);
  return <Result state={state}>{(data) => {
    if (kind === "workload") return <><Metrics items={[["Available", hours(data.capacity.positive_availability)], ["Allocated", hours(data.capacity.allocated_hours)], ["Actual hours", hours(data.actual_hours)], ["Utilization", ratio(data.utilization)]]} /><Panel title="Capacity breakdown"><ul className="plain-list">{["contractual_hours","approved_leave_hours","buffer_hours","assignable_hours","overallocation_hours"].map((key) => <li key={key}><span>{title(key)}</span><strong>{hours(data.capacity[key])}</strong></li>)}</ul></Panel></>;
    if (kind === "organization") return <><Metrics items={[["Employees", count(data.employee_count)], ["Active employees", count(data.active_employee_count)], ["Departments", count(data.department_count)], ["Skills", count(data.skill_count)]]} /><Panel title="Projects by status"><StatusBars counts={data.project_status_counts} /></Panel></>;
    if (kind === "leave") return <Panel title="Leave by status"><div className="table-wrap"><table><thead><tr><th>Status</th><th>Requests</th><th>Workdays</th></tr></thead><tbody>{Object.entries(data.totals).map(([status, row]) => <tr key={status}><td><Badge value={status} /></td><td>{row.requests}</td><td>{row.workdays}</td></tr>)}</tbody></table></div></Panel>;
    if (kind === "time") return <><Metrics items={[["Actual hours", hours(data.actual_hours)], ["Estimated hours due", hours(data.estimated_due_hours)], ["Variance", hours(data.variance_hours)], ["Entries", count(data.log_count)]]} /><Panel title="Daily work"><ul className="plain-list">{data.days.map((day) => <li key={day.work_date}><span>{shortDate(day.work_date)}</span><strong>{hours(day.actual_hours)}</strong></li>)}</ul></Panel></>;
    const total = Object.values(data.totals.status_counts).reduce((sum, value) => sum + value, 0);
    return <><Metrics items={[["Completion", ratio(data.totals.completion_ratio)], ["Overdue", count(data.totals.overdue_count)], ["Estimated", hours(data.totals.estimated_hours)], ...(kind === "projects" ? [["Actual", hours(data.actual_hours)]] : [])]} /><Panel title={kind === "projects" ? data.name : "Tasks in period"}>{kind === "projects" ? <StatusBars counts={data.totals.status_counts} /> : <>
      <TaskTable entries={data.entries} />
      {(offset > 0 || offset + data.entries.length < total) && <div className="toolbar"><button className="secondary" disabled={offset === 0} onClick={() => setOffset(offset - 50)}>Previous</button><button className="secondary" disabled={offset + data.entries.length >= total} onClick={() => setOffset(offset + 50)}>Next</button></div>}
    </>}</Panel></>;
  }}</Result>;
}

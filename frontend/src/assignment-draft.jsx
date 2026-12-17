import { useRef, useState } from "react";
import { api, listAll, post } from "./api";
import { Empty, Form, hours, Panel, Result, useLoad } from "./ui";

export function AssignmentDraft({ endpoint, onCreated, onCancel }) {
  const projects = useLoad((signal) => listAll("/api/projects", signal), "proposal-projects");
  const [projectId, setProjectId] = useState("");

  return <Panel title="Draft an assignment" className="assignment-draft" action={<button className="link" onClick={onCancel}>Close draft</button>}>
    <p className="muted">Choose a task and an assignee. AXI will show a proposal for you to approve.</p>
    <Result state={projects}>{(rows) => {
      const active = rows.filter((project) => project.status === "ACTIVE");
      if (!active.length) return <Empty>Activate a project before drafting an assignment.</Empty>;
      return <div className="draft-field"><label htmlFor="assignment-project">Project</label><select id="assignment-project" value={projectId} onChange={(event) => setProjectId(event.target.value)}>
        <option value="">Select a project</option>
        {active.map((project) => <option value={project.id} key={project.id}>{project.name}</option>)}
      </select></div>;
    }}</Result>
    {projectId && <DraftTask key={projectId} projectId={projectId} endpoint={endpoint} onCreated={onCreated} />}
  </Panel>;
}

function DraftTask({ projectId, endpoint, onCreated }) {
  const path = `/api/projects/${projectId}/tasks`;
  const tasks = useLoad((signal) => listAll(path, signal), path);
  const [taskId, setTaskId] = useState("");

  return <Result state={tasks}>{(rows) => {
    const openTasks = rows.filter((task) => !["DONE", "CANCELLED"].includes(task.status));
    if (!openTasks.length) return <Empty>This project has no open tasks.</Empty>;
    const task = openTasks.find((row) => row.id === taskId);
    return <>
      <div className="draft-field"><label htmlFor="assignment-task">Task</label><select id="assignment-task" value={taskId} onChange={(event) => setTaskId(event.target.value)}>
        <option value="">Select a task</option>
        {openTasks.map((row) => <option value={row.id} key={row.id}>{row.title} · {row.task_code}</option>)}
      </select></div>
      {task && <DraftAssignee key={task.id} task={task} path={`${path}/${task.id}`} endpoint={endpoint} onCreated={onCreated} />}
    </>;
  }}</Result>;
}

function DraftAssignee({ path, task, endpoint, onCreated }) {
  const candidates = useLoad((signal) => Promise.all([
    api(`${path}/recommendations`, { signal }),
    task.required_skill_ids?.length ? listAll("/api/workforce/skills", signal) : [],
  ]), path);
  const requestIds = useRef(new Map());

  return <Result state={candidates}>{([rows, catalog]) => {
    const eligible = rows.filter((candidate) => candidate.employee_id !== task.assigned_employee_id && candidate.reasons.every((reason) => reason === "PROJECT_MEMBERSHIP_REQUIRED"));
    const required = catalog.filter((skill) => task.required_skill_ids.includes(skill.id));
    return <>
      {required.length > 0 && <CandidateSkills required={required} candidates={rows} />}
      {!eligible.length ? <Empty>No other employees meet the skill and capacity requirements for this task.</Empty> : <Form label="Create proposal" onSave={async ({ employee }) => {
      const person = eligible.find((candidate) => candidate.employee_id === employee);
      if (!person) return;
      if (!requestIds.current.has(employee)) requestIds.current.set(employee, crypto.randomUUID());
      const actionType = person.project_member ? "ASSIGN_TASK" : "ADD_MEMBER_AND_ASSIGN_TASK";
      const content = person.project_member ? `Draft an assignment for ${task.task_code} to ${person.full_name}.` : `Draft a proposal to add ${person.full_name} to the project and assign ${task.task_code}.`;
      await post(`${endpoint}/messages`, {
        content,
        client_request_id: requestIds.current.get(employee),
        proposal: { action_type: actionType, task_id: task.id, employee_id: employee },
      });
      onCreated();
    }}>
      <label>Assignee<select name="employee" required defaultValue="">
        <option value="">Select an employee</option>
        {eligible.map((person) => <option key={person.employee_id} value={person.employee_id}>
          {person.full_name} · {hours(person.remaining_hours)} available{person.project_member ? "" : " · add to project"}
        </option>)}
      </select></label>
    </Form>}</>;
  }}</Result>;
}

function CandidateSkills({ required, candidates }) {
  return <div className="candidate-skills">
    <p><strong>Required skills</strong> · {required.map((skill) => skill.name).join(", ")}</p>
    <div className="table-wrap"><table><thead><tr><th>Employee</th><th>Skill fit</th><th>Capacity after assignment</th></tr></thead>
      <tbody>{candidates.map((candidate) => {
        const missing = required.filter((skill) => candidate.missing_skill_ids.includes(skill.id));
        return <tr key={candidate.employee_id}><td>{candidate.full_name}</td><td>{missing.length ? `Missing ${missing.map((skill) => skill.name).join(", ")}` : "Meets all required skills"}</td><td>{hours(candidate.projected_remaining_hours)}</td></tr>;
      })}</tbody>
    </table></div>
  </div>;
}

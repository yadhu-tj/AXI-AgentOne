import { useState } from "react";
import { api, post, put } from "./api";
import { Empty, Form, Pagination, Panel, Result, title, useLoad } from "./ui";

export function AdminControls() {
  const [tab, setTab] = useState("accounts");
  return <Panel title="Administration">
    <div className="tabs" role="group" aria-label="Administration views">
      <button aria-pressed={tab === "accounts"} onClick={() => setTab("accounts")}>Accounts</button>
      <button aria-pressed={tab === "audit"} onClick={() => setTab("audit")}>Audit history</button>
    </div>
    {tab === "accounts" ? <AdminRecords key="accounts" path="/api/accounts" /> : <AdminRecords key="audit" path="/api/admin/audit" audit />}
  </Panel>;
}

function AdminRecords({ path, audit = false }) {
  const [offset, setOffset] = useState(0);
  const [edit, setEdit] = useState(null);
  const [notice, setNotice] = useState("");
  const size = 20;
  const state = useLoad((signal) => api(`${path}?limit=${size + 1}&offset=${offset}`, { signal }), offset);
  const finish = (message) => { setEdit(null); setNotice(message); state.reload(); };
  return <div className="admin-records">
    {notice && <p role="status">{notice}</p>}
    {edit?.mode === "role" && <Panel title={`Change role for ${edit.account.email}`}><Form label="Save role" onCancel={() => setEdit(null)} onSave={async (body) => {
      await put(`${path}/${edit.account.id}/role`, body);
      finish("Role saved. Affected sessions are signed out.");
    }}><label>Account role<select name="role" defaultValue={edit.account.role}>{["EMPLOYEE", "TEAM_LEAD", "ADMIN"].map((role) => <option value={role} key={role}>{title(role)}</option>)}</select></label></Form></Panel>}
    {edit?.mode === "password" && <Panel title={`Reset password for ${edit.account.email}`}><Form label="Set temporary password" onCancel={() => setEdit(null)} onSave={async (body) => {
      await post(`${path}/${edit.account.id}/reset-password`, body);
      finish("Password reset. Share it privately. The employee must change it at their next sign-in.");
    }}><label>Temporary password<input name="temporary_password" type="password" required minLength={12} autoComplete="new-password" /></label></Form></Panel>}
    <Result state={state}>{(rows) => <>
      {rows.length ? <div className="table-wrap"><table>
        <thead><tr>{(audit ? ["Time", "Action", "Record", "Actor", "Source"] : ["Account", "Role", "Status", "Actions"]).map((name) => <th key={name}>{name}</th>)}</tr></thead>
        <tbody>{rows.slice(0, size).map((row) => audit ? <tr key={row.id}><td>{new Date(row.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}</td><td>{title(row.action)}</td><td>{title(row.entity_type)}</td><td>{row.actor_email || "System"}</td><td>{title(row.source)}</td></tr> : <tr key={row.id}>
          <td>{row.email}</td><td>{title(row.role)}</td><td>{!row.is_active ? "Inactive" : row.must_change_password ? "Password change required" : "Active"}</td>
          <td><button className="link" onClick={() => setEdit({ mode: "role", account: row })}>Change role</button><button className="link" onClick={() => setEdit({ mode: "password", account: row })}>Reset password</button></td>
        </tr>)}</tbody>
      </table></div> : <Empty>{audit ? "No audit events." : "No accounts."}</Empty>}
      <Pagination offset={offset} size={size} count={Math.min(rows.length, size)} hasNext={rows.length > size} onChange={(next) => { setEdit(null); setOffset(next); }} />
    </>}</Result>
  </div>;
}

-- Phase 11 controlled fixture. Run inside a rollback-only test transaction with one admin.
INSERT INTO departments (id, name) VALUES (gen_random_uuid(), 'Product Engineering'), (gen_random_uuid(), 'Platform Engineering'), (gen_random_uuid(), 'Quality Engineering');
INSERT INTO employees (id, employee_code, full_name, department_id, designation, weekly_capacity_hours, weekly_buffer_hours, joining_date)
SELECT gen_random_uuid(), 'EMP-' || lpad(nextval('employee_code_seq')::text, 6, '0'), staff.name, departments.id, staff.role, 40, 6, DATE '2026-12-09' - 120
FROM (VALUES
    ('Asha Menon', 'Product Engineering', 'Engineering Lead'),
    ('Neel Varma', 'Platform Engineering', 'Backend Engineer'),
    ('Mira Das', 'Quality Engineering', 'QA Engineer'),
    ('Ananya Rao', 'Platform Engineering', 'Site Reliability Engineer')
) AS staff(name, department, role) JOIN departments ON departments.name = staff.department;

INSERT INTO skills (id, name) SELECT gen_random_uuid(), name FROM (VALUES ('React'), ('Documentation'), ('PostgreSQL'), ('QA'), ('Observability')) AS names(name);
INSERT INTO employee_skills (employee_id, skill_id)
SELECT e.id, s.id FROM (VALUES
    ('Asha Menon','React'), ('Asha Menon','Documentation'), ('Neel Varma','PostgreSQL'),
    ('Mira Das','QA'), ('Ananya Rao','Observability'), ('Ananya Rao','PostgreSQL')
) AS fit(person, skill) JOIN employees e ON e.full_name = fit.person JOIN skills s ON s.name = fit.skill;

INSERT INTO projects (id, project_code, name, description, lead_employee_id, status, start_date, due_date, created_by)
SELECT gen_random_uuid(), 'PRJ-' || lpad(nextval('project_code_seq')::text, 6, '0'), scope.name, scope.description, e.id, scope.status, DATE '2026-12-09' - 14, DATE '2026-12-09' + scope.due, u.id
FROM (VALUES
    ('Billing Platform', 'Make subscription changes and invoice webhooks safe to retry.', 'Asha Menon','ACTIVE',2),
    ('Customer Portal', 'Ship account access improvements and the next customer release.', 'Asha Menon','ACTIVE',9),
    ('Archive', 'Standardize service dashboards and incident alerts.', 'Asha Menon','COMPLETED',-1)
) AS scope(name,description,lead,status,due) JOIN employees e ON e.full_name = scope.lead CROSS JOIN users u WHERE u.role = 'ADMIN' AND u.is_active;

INSERT INTO project_members (project_id, employee_id, added_by, joined_at)
SELECT p.id, e.id, p.created_by, now() - interval '10 days'
FROM projects p CROSS JOIN employees e
WHERE e.id = p.lead_employee_id
   OR (p.name = 'Billing Platform' AND e.full_name IN ('Neel Varma','Mira Das'))
   OR (p.name = 'Customer Portal' AND e.full_name IN ('Ananya Rao'));

INSERT INTO tasks (id, task_code, project_id, title, description, assigned_employee_id, status, priority, estimated_hours, due_date, created_by, completed_at)
SELECT gen_random_uuid(), 'TSK-' || lpad(nextval('task_code_seq')::text, 6, '0'), p.id, scope.title, scope.description, e.id, scope.status, scope.priority, scope.hours, DATE '2026-12-09' + scope.due, p.created_by,
       CASE WHEN scope.status = 'DONE' THEN now() - interval '1 day' END
FROM (VALUES
 ('Billing Platform','Investigate slow invoice queries','',NULL,'TO_DO','HIGH',8,-2),
 ('Billing Platform','Document subscription upgrade edge cases','',NULL,'TO_DO','MEDIUM',4,0),
 ('Billing Platform','Review invoice retries','','Mira Das','IN_REVIEW','HIGH',8,1),
 ('Customer Portal','Fix keyboard navigation','',NULL,'TO_DO','HIGH',6,2),
 ('Billing Platform','Publish billing notes','',NULL,'TO_DO','MEDIUM',2,5),
 ('Billing Platform','Asha finished','','Asha Menon','DONE','MEDIUM',4,-2),
 ('Billing Platform','Neel finished','','Neel Varma','DONE','MEDIUM',30,-2),
 ('Billing Platform','Mira finished','','Mira Das','DONE','MEDIUM',26,-2),
 ('Billing Platform','Cancelled','','Asha Menon','CANCELLED','MEDIUM',20,0)
) AS scope(project,title,description,person,status,priority,hours,due) JOIN projects p ON p.name = scope.project LEFT JOIN employees e ON e.full_name = scope.person ORDER BY CASE scope.title WHEN 'Investigate slow invoice queries' THEN 1 WHEN 'Document subscription upgrade edge cases' THEN 2 WHEN 'Review invoice retries' THEN 3 WHEN 'Fix keyboard navigation' THEN 4 WHEN 'Publish billing notes' THEN 5 ELSE 6 END;
INSERT INTO task_required_skills (task_id,skill_id)
SELECT t.id,s.id FROM tasks t JOIN skills s ON s.name=CASE t.title
WHEN 'Investigate slow invoice queries' THEN 'PostgreSQL'
WHEN 'Document subscription upgrade edge cases' THEN 'Documentation'
WHEN 'Review invoice retries' THEN 'QA'
WHEN 'Fix keyboard navigation' THEN 'React'
WHEN 'Publish billing notes' THEN 'Documentation' END;

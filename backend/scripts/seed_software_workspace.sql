\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM projects) OR EXISTS (SELECT 1 FROM employees) OR EXISTS (SELECT 1 FROM departments) OR EXISTS (SELECT 1 FROM skills) THEN
        RAISE EXCEPTION 'Seed requires a fresh software workspace database';
    END IF;
    IF (SELECT count(*) FROM users WHERE role = 'ADMIN' AND is_active) <> 1 THEN
        RAISE EXCEPTION 'Create one active administrator before seeding';
    END IF;
END $$;

INSERT INTO departments (id, name) VALUES (gen_random_uuid(), 'Product Engineering'), (gen_random_uuid(), 'Platform Engineering'), (gen_random_uuid(), 'Quality Engineering');
INSERT INTO employees (id, employee_code, full_name, department_id, designation, weekly_capacity_hours, weekly_buffer_hours, joining_date)
SELECT gen_random_uuid(), 'EMP-' || lpad(nextval('employee_code_seq')::text, 6, '0'), staff.name, departments.id, staff.role, 40, 6, current_date - 120
FROM (VALUES
    ('Asha Menon', 'Product Engineering', 'Engineering Lead'),
    ('Neel Varma', 'Platform Engineering', 'Backend Engineer'),
    ('Mira Das', 'Quality Engineering', 'QA Engineer'),
    ('Rohan Iyer', 'Product Engineering', 'Frontend Engineer'),
    ('Ananya Rao', 'Platform Engineering', 'Site Reliability Engineer')
) AS staff(name, department, role) JOIN departments ON departments.name = staff.department;

INSERT INTO skills (id, name) SELECT gen_random_uuid(), name FROM (VALUES ('React'), ('Python'), ('PostgreSQL'), ('Test Automation'), ('Observability')) AS names(name);
INSERT INTO employee_skills (employee_id, skill_id)
SELECT e.id, s.id FROM (VALUES
    ('Asha Menon','React'), ('Rohan Iyer','React'), ('Neel Varma','Python'), ('Neel Varma','PostgreSQL'),
    ('Mira Das','Test Automation'), ('Ananya Rao','Observability'), ('Ananya Rao','PostgreSQL')
) AS fit(person, skill) JOIN employees e ON e.full_name = fit.person JOIN skills s ON s.name = fit.skill;

INSERT INTO projects (id, project_code, name, description, lead_employee_id, status, start_date, due_date, created_by)
SELECT gen_random_uuid(), 'PRJ-' || lpad(nextval('project_code_seq')::text, 6, '0'), scope.name, scope.description, e.id, scope.status, current_date - 14, current_date + scope.due, u.id
FROM (VALUES
    ('Billing Platform', 'Make subscription changes and invoice webhooks safe to retry.', 'Asha Menon','ACTIVE',14),
    ('Customer Portal', 'Ship account access improvements and the next customer release.', 'Rohan Iyer','ACTIVE',9),
    ('Observability Rollout', 'Standardize service dashboards and incident alerts.', 'Ananya Rao','PLANNED',25)
) AS scope(name,description,lead,status,due) JOIN employees e ON e.full_name = scope.lead CROSS JOIN users u WHERE u.role = 'ADMIN' AND u.is_active;

INSERT INTO project_members (project_id, employee_id, added_by, joined_at)
SELECT p.id, e.id, p.created_by, now() - interval '10 days'
FROM projects p CROSS JOIN employees e
WHERE e.id = p.lead_employee_id
   OR (p.name = 'Billing Platform' AND e.full_name IN ('Neel Varma','Mira Das'))
   OR (p.name = 'Customer Portal' AND e.full_name IN ('Asha Menon','Mira Das'));

INSERT INTO tasks (id, task_code, project_id, title, description, assigned_employee_id, status, priority, estimated_hours, due_date, created_by, completed_at)
SELECT gen_random_uuid(), 'TSK-' || lpad(nextval('task_code_seq')::text, 6, '0'), p.id, scope.title, scope.description, e.id, scope.status, scope.priority, scope.hours, current_date + scope.due, p.created_by,
       CASE WHEN scope.status = 'DONE' THEN now() - interval '1 day' END
FROM (VALUES
    ('Billing Platform','Add webhook idempotency keys','Persist delivery IDs and verify duplicate events leave invoice state unchanged.','Neel Varma','IN_PROGRESS','HIGH',10,2),
    ('Billing Platform','Review invoice retry regression tests','Cover duplicate, out-of-order and failed invoice notifications.','Mira Das','IN_REVIEW','HIGH',6,1),
    ('Billing Platform','Investigate slow invoice queries','Compare query plans for customers with long invoice histories.',NULL,'TO_DO','HIGH',8,-2),
    ('Billing Platform','Document subscription upgrade edge cases','Record expected proration and retry behavior for reviewers.',NULL,'TO_DO','MEDIUM',4,4),
    ('Customer Portal','Fix account switcher keyboard navigation','Keep focus order stable and cover it with a browser test.','Rohan Iyer','IN_PROGRESS','HIGH',6,1),
    ('Customer Portal','Add account settings empty state','Show how to contact an administrator when settings are unavailable.','Asha Menon','DONE','MEDIUM',4,1),
    ('Customer Portal','Verify password reset flow','Exercise expired links, successful reset and invalid email handling.',NULL,'TO_DO','MEDIUM',5,3),
    ('Observability Rollout','Define billing service alert thresholds','Use the incident history to pick latency and error-rate thresholds.',NULL,'TO_DO','MEDIUM',5,12)
) AS scope(project,title,description,person,status,priority,hours,due) JOIN projects p ON p.name = scope.project LEFT JOIN employees e ON e.full_name = scope.person;

INSERT INTO task_required_skills (task_id, skill_id)
SELECT t.id,s.id FROM (VALUES
    ('Add webhook idempotency keys','Python'), ('Review invoice retry regression tests','Test Automation'),
    ('Investigate slow invoice queries','PostgreSQL'), ('Fix account switcher keyboard navigation','React'),
    ('Verify password reset flow','Test Automation'), ('Define billing service alert thresholds','Observability')
) AS fit(task,skill) JOIN tasks t ON t.title = fit.task JOIN skills s ON s.name = fit.skill;

INSERT INTO task_assignment_history (id, task_id, employee_id, assigned_by, assigned_at, unassigned_at)
SELECT gen_random_uuid(), id, assigned_employee_id, created_by, now() - interval '5 days', completed_at FROM tasks WHERE assigned_employee_id IS NOT NULL;

INSERT INTO time_logs (id, task_id, employee_id, hours, work_date, description)
SELECT gen_random_uuid(),t.id,t.assigned_employee_id,work.hours,current_date - 1,work.note
FROM (VALUES ('Add webhook idempotency keys',3.5,'Implemented delivery ID persistence.'),
             ('Review invoice retry regression tests',2,'Ran duplicate event cases.'),
             ('Fix account switcher keyboard navigation',2.5,'Reproduced and fixed focus return.')) AS work(task,hours,note)
JOIN tasks t ON t.title = work.task;

COMMIT;

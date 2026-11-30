\set ON_ERROR_STOP on
\getenv migrator_password ERP_MIGRATOR_PASSWORD
\getenv runtime_password ERP_RUNTIME_PASSWORD

BEGIN;

SELECT format('CREATE ROLE %I', role_name)
FROM (VALUES ('erp_migrator'), ('erp_runtime')) AS roles(role_name)
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = role_name)
\gexec

ALTER ROLE erp_migrator WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD :'migrator_password';
ALTER ROLE erp_runtime WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE
    NOREPLICATION NOBYPASSRLS NOINHERIT PASSWORD :'runtime_password';

-- NOINHERIT alone does not prevent SET ROLE. Use dedicated roles without memberships.
DO $$
BEGIN
    IF EXISTS (
        SELECT FROM pg_auth_members AS membership
        JOIN pg_roles AS member ON member.oid = membership.member
        WHERE member.rolname IN ('erp_migrator', 'erp_runtime')
    ) THEN
        RAISE EXCEPTION 'ERP database roles must have no role memberships';
    END IF;
END $$;

SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database()) \gexec
SELECT format('GRANT CONNECT, CREATE ON DATABASE %I TO erp_migrator', current_database()) \gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO erp_runtime', current_database()) \gexec

REVOKE ALL ON SCHEMA public FROM PUBLIC, erp_runtime;
GRANT USAGE, CREATE ON SCHEMA public TO erp_migrator;
GRANT USAGE ON SCHEMA public TO erp_runtime;

COMMIT;

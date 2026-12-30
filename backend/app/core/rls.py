"""Row-level security and grants, used by migrations.

Any later migration that adds a school-owned table must call ``secure(connection)`` again. A test fails
if a table with a tenant_id is left without a policy.
"""

from sqlalchemy import Connection, text

APP, PLATFORM = "satrika_app", "satrika_platform"

READ_ONLY = {"subscriptions", "saas_invoices", "saas_payments", "usage_snapshots"}
APPEND_ONLY = {"audit_logs", "fee_ledger", "receipts"}
NO_DELETE = {"payments", "refunds", "payment_events", "payment_orders", "certificates", "consent_records"}
PUBLIC_READ = {"boards", "plans", "platform_notices"}
USER_COLUMNS = "id, full_name, email, username, phone, status, last_login_at, created_at, updated_at"
SCHOOL_COLUMNS = ("name, board_code, email, phone, website, address, city, state, pincode, principal_name, "
                  "affiliation_no, udise_code, logo_file_id, brand_color, settings, onboarding, updated_at")


def _app_grants(table: str) -> str:
    if table in READ_ONLY:
        return "SELECT"
    if table in APPEND_ONLY:
        return "SELECT, INSERT"
    if table in NO_DELETE:
        return "SELECT, INSERT, UPDATE"
    return "SELECT, INSERT, UPDATE, DELETE"


def secure(connection: Connection) -> None:
    def run(sql: str) -> None:
        connection.execute(text(sql))

    run("""CREATE OR REPLACE FUNCTION app_current_tenant() RETURNS uuid LANGUAGE sql STABLE PARALLEL SAFE
           AS $$ SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid $$""")
    tables = set(connection.scalars(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")))
    owned = set(connection.scalars(text(
        "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name = 'tenant_id'")))
    owned &= tables

    run(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {APP}, {PLATFORM}")
    run(f"GRANT EXECUTE ON FUNCTION app_current_tenant() TO {APP}, {PLATFORM}")
    for table in sorted(tables):
        writable = "SELECT, INSERT" if table in APPEND_ONLY else "SELECT, INSERT, UPDATE, DELETE"
        run(f"GRANT {writable} ON {table} TO {PLATFORM}")
    run(f"GRANT SELECT ON alembic_version TO {PLATFORM}")  # shown on the console's system page
    for table in sorted(PUBLIC_READ):
        run(f"GRANT SELECT ON {table} TO {APP}")

    policies = {table: "tenant_id = (SELECT app_current_tenant())" for table in owned}
    policies["tenants"] = "id = (SELECT app_current_tenant())"
    policies["users"] = "EXISTS (SELECT 1 FROM memberships m WHERE m.user_id = users.id)"
    for table, rule in sorted(policies.items()):
        run(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        run(f"DROP POLICY IF EXISTS school_isolation ON {table}")
        run(f"CREATE POLICY school_isolation ON {table} FOR ALL TO {APP} USING ({rule}) WITH CHECK ({rule})")
        if table in owned:
            run(f"GRANT {_app_grants(table)} ON {table} TO {APP}")
    # The app can see who works at the school, but never a password hash or another table of credentials.
    run(f"GRANT SELECT ({USER_COLUMNS}) ON users TO {APP}")
    run(f"GRANT SELECT ON tenants TO {APP}")
    run(f"GRANT UPDATE ({SCHOOL_COLUMNS}) ON tenants TO {APP}")

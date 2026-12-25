CREATE TABLE tenants (tenant_id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE users (user_id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(tenant_id));
CREATE TABLE projects (project_id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(tenant_id));
CREATE TABLE invoices (invoice_id INTEGER PRIMARY KEY, tenant_id INTEGER NOT NULL REFERENCES tenants(tenant_id), amount_cents BIGINT NOT NULL);

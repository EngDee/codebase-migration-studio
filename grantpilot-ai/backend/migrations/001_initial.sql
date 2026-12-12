-- GrantPilot isolated schema (PostgreSQL)
-- Apply against an EMPTY GrantPilot database only. Never the CCAK database.

CREATE TABLE IF NOT EXISTS organisations (
    id VARCHAR(36) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS users (
    id VARCHAR(36) PRIMARY KEY,
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(255),
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS memberships (
    id VARCHAR(36) PRIMARY KEY,
    user_id VARCHAR(36) NOT NULL REFERENCES users(id),
    organisation_id VARCHAR(36) NOT NULL REFERENCES organisations(id),
    role VARCHAR(32) NOT NULL DEFAULT 'founder',
    UNIQUE (user_id, organisation_id)
);

CREATE TABLE IF NOT EXISTS startup_profiles (
    id VARCHAR(36) PRIMARY KEY,
    organisation_id VARCHAR(36) NOT NULL UNIQUE REFERENCES organisations(id),
    company_name VARCHAR(255) NOT NULL,
    country VARCHAR(100),
    sector VARCHAR(100),
    stage VARCHAR(100),
    summary TEXT,
    updated_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS funding_opportunities (
    id VARCHAR(36) PRIMARY KEY,
    title VARCHAR(500) NOT NULL,
    funder VARCHAR(255),
    source_url VARCHAR(1000),
    opportunity_type VARCHAR(64) DEFAULT 'grant',
    deadline TIMESTAMPTZ,
    summary TEXT,
    verification_status VARCHAR(32) DEFAULT 'unverified'
);

CREATE TABLE IF NOT EXISTS saved_opportunities (
    id VARCHAR(36) PRIMARY KEY,
    organisation_id VARCHAR(36) NOT NULL REFERENCES organisations(id),
    opportunity_id VARCHAR(36) NOT NULL REFERENCES funding_opportunities(id),
    status VARCHAR(64) DEFAULT 'saved',
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    UNIQUE (organisation_id, opportunity_id)
);

CREATE TABLE IF NOT EXISTS documents (
    id VARCHAR(36) PRIMARY KEY,
    organisation_id VARCHAR(36) NOT NULL REFERENCES organisations(id),
    uploaded_by VARCHAR(36) REFERENCES users(id),
    filename VARCHAR(512) NOT NULL,
    content_type VARCHAR(128),
    category VARCHAR(64) DEFAULT 'other',
    size_bytes INTEGER DEFAULT 0,
    storage_key VARCHAR(1024) NOT NULL,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_events (
    id VARCHAR(36) PRIMARY KEY,
    organisation_id VARCHAR(36),
    user_id VARCHAR(36),
    action VARCHAR(128) NOT NULL,
    detail TEXT,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_memberships_org ON memberships(organisation_id);
CREATE INDEX IF NOT EXISTS idx_saved_org ON saved_opportunities(organisation_id);
CREATE INDEX IF NOT EXISTS idx_documents_org ON documents(organisation_id);
CREATE INDEX IF NOT EXISTS idx_audit_org ON audit_events(organisation_id);

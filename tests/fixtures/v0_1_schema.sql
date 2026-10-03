CREATE TABLE vacancies (
  id INTEGER PRIMARY KEY,
  external_id VARCHAR NOT NULL, source VARCHAR NOT NULL, source_url TEXT NOT NULL,
  fingerprint VARCHAR(64) NOT NULL UNIQUE, title VARCHAR NOT NULL, company VARCHAR NOT NULL,
  description TEXT NOT NULL, country VARCHAR, city VARCHAR, location_raw VARCHAR,
  remote_type VARCHAR, employment_type VARCHAR, seniority VARCHAR, salary_min FLOAT,
  salary_max FLOAT, currency VARCHAR, language VARCHAR, category VARCHAR,
  tags_json TEXT NOT NULL DEFAULT '[]', published_at DATETIME, discovered_at DATETIME NOT NULL,
  skills_json TEXT NOT NULL DEFAULT '[]', is_ai_related BOOLEAN NOT NULL DEFAULT 0,
  CONSTRAINT uq_source_external_id UNIQUE (source, external_id)
);

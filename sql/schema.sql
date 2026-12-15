-- ScanLytix PostgreSQL schema. The Flask application can also create these tables automatically.
CREATE TABLE IF NOT EXISTS roles (
  id BIGSERIAL PRIMARY KEY,
  name VARCHAR(30) NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS users (
  id BIGSERIAL PRIMARY KEY,
  role_id BIGINT NOT NULL REFERENCES roles(id),
  full_name VARCHAR(100) NOT NULL,
  email VARCHAR(150) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  account_status VARCHAR(20) NOT NULL DEFAULT 'active'
);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE TABLE IF NOT EXISTS scans (
  id BIGSERIAL PRIMARY KEY,
  uploaded_by_user_id BIGINT NOT NULL REFERENCES users(id),
  patient_user_id BIGINT REFERENCES users(id),
  file_name VARCHAR(255) NOT NULL,
  file_path VARCHAR(600) NOT NULL,
  file_format VARCHAR(20) NOT NULL,
  scan_type VARCHAR(30) NOT NULL DEFAULT 'CT Chest',
  upload_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  scan_status VARCHAR(30) NOT NULL DEFAULT 'uploaded'
);
CREATE TABLE IF NOT EXISTS analysis_runs (
  id BIGSERIAL PRIMARY KEY,
  scan_id BIGINT NOT NULL REFERENCES scans(id) ON DELETE CASCADE,
  model_name VARCHAR(100) NOT NULL,
  model_version VARCHAR(50) NOT NULL,
  analysis_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  started_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  completed_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS predictions (
  id BIGSERIAL PRIMARY KEY,
  analysis_id BIGINT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
  disease_name VARCHAR(100) NOT NULL,
  confidence_score NUMERIC(5,2) NOT NULL CHECK (confidence_score >= 0 AND confidence_score <= 100),
  severity_level VARCHAR(30) NOT NULL,
  prediction_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS findings (
  id BIGSERIAL PRIMARY KEY,
  prediction_id BIGINT NOT NULL REFERENCES predictions(id) ON DELETE CASCADE,
  finding_type VARCHAR(100) NOT NULL,
  location_description VARCHAR(255),
  image_region VARCHAR(255),
  heatmap_path VARCHAR(500),
  finding_description TEXT
);
CREATE TABLE IF NOT EXISTS reports (
  id BIGSERIAL PRIMARY KEY,
  analysis_id BIGINT NOT NULL UNIQUE REFERENCES analysis_runs(id) ON DELETE CASCADE,
  reviewed_by_user_id BIGINT REFERENCES users(id),
  report_title VARCHAR(150) NOT NULL,
  report_content TEXT NOT NULL,
  report_date TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  review_status VARCHAR(30) NOT NULL DEFAULT 'pending',
  report_file_path VARCHAR(500)
);
INSERT INTO roles(name) VALUES ('patient'),('doctor'),('radiologist'),('admin') ON CONFLICT (name) DO NOTHING;

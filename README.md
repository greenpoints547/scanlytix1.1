# ScanLytix — See Beyond Scans

A React + Flask academic prototype for the three agreed ScanLytix specifications:
1. User registration/login, role-based access, and CT image upload.
2. AI analysis workflow integration point for lung CT scan use cases.
3. Structured report generation, report history/download, and doctor/radiologist review status.

> **Medical safety:** This repository does not contain a trained or clinically validated medical imaging model. The `/analyze` endpoint intentionally creates a clearly marked demonstration record; it does not inspect image pixels or diagnose disease. Do not use demo output for patient care. Connect and validate an appropriate model and obtain required clinical/regulatory review before any real-world use.

## Technology
- Frontend: React 18, Vite, React Router, Axios, Lucide React, Recharts
- Backend: Python 3.12+, Flask, Flask-SQLAlchemy
- Local database: SQLite (created automatically)
- Production database: PostgreSQL (e.g. Supabase)
- Production image storage: Supabase Storage (optional env configuration)
- Deployment target: Vercel

## Run locally (Windows)

### 1. Requirements
Install Node.js LTS and Python 3.12 or newer.

### 2. Start the backend
Open a terminal in the project root:

```powershell
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
py app.py
```

Backend health check: http://localhost:5000/api/health

### 3. Start the frontend
Open a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open the URL printed by Vite, normally http://localhost:5173.

The Vite dev server forwards API requests to Flask only when a proxy is configured. For the easiest local run, create `frontend/vite.config.js` with the existing configuration plus:

```js
server: { port: 5173, proxy: { '/api': 'http://localhost:5000' } }
```

## Local test workflow
1. Register an account as Patient, Doctor, or Radiologist.
2. Sign in.
3. Upload a JPG/JPEG/PNG chest CT image (max 12 MB).
4. Click **Continue to demo workflow** after upload.
5. Open Reports to view/download the demonstration report.
6. Register a separate Doctor/Radiologist account to test the review action. A doctor/radiologist can mark a report reviewed or needs follow-up.

The current implementation supports basic role gating and owner-scoped patient records. This is a classroom prototype, not a production-ready medical records system. Before production use, add stronger token management, rate limiting, audit trails, consent management, malware scanning, encryption/key management, backup/retention policies, and comprehensive authorization tests.

## Database
- SQL schema: `sql/schema.sql`
- Flask SQLAlchemy models are in `backend/app.py`.
- Tables: roles, users, scans, analysis_runs, predictions, findings, reports.
- Without `DATABASE_URL`, SQLite is used locally.
- For production, set `DATABASE_URL` to a PostgreSQL connection string. Prefer the Supabase pooler/connection option recommended for serverless workloads.

## Supabase production configuration
Create a Supabase project and:
1. Create a private Storage bucket named `ct-scans`.
2. Copy the PostgreSQL connection string from Supabase Database settings.
3. Configure these Vercel environment variables (never put secrets in frontend `VITE_` variables):
   - `DATABASE_URL` — PostgreSQL connection string
   - `SECRET_KEY` — long random secret
   - `SUPABASE_URL` — project URL
   - `SUPABASE_SERVICE_ROLE_KEY` — server-only service role key
   - `SUPABASE_STORAGE_BUCKET` — `ct-scans`

The backend uses the service-role key only on the server to write/read private bucket objects. Never expose it in React code or commit it to Git. Apply private bucket policies and review Supabase's security guidance before using real medical data.

## Deploy to Vercel
1. Push this project to a private GitHub repository.
2. In Vercel, choose **Add New → Project**, import the repository, and keep the repository root as the project root.
3. Confirm the build command from `vercel.json` is used. The project uses the root Flask `app.py` as the Python application and builds React into `frontend/dist`.
4. Add the server-side environment variables listed above in Vercel Project Settings → Environment Variables.
5. Deploy, then test `/api/health`, registration, upload, report creation, and report download on the deployed URL.

Vercel deployment requires the user to sign in to Vercel and configure the hosted database/storage secrets. A deployment URL cannot be created from this source package without access to the user's Vercel and Supabase projects.

## Important implementation notes
- Uploaded files are stored on local disk for development. When `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are configured, uploads use Supabase Storage so they persist beyond a serverless function invocation.
- SQLite is for local development only; use PostgreSQL for Vercel.
- The model inference section is an integration placeholder. No fabricated confidence score is displayed as a medical result.

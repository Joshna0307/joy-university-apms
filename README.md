# Joy University — Academic Progress Monitoring System (APMS)

A role-based academic portal foundation for Joy University, built with React, Flask and PostgreSQL.

## Technology
- Frontend: React 18, Vite, Tailwind CSS, Lucide React
- Backend: Python Flask, Flask-Login, Flask-SQLAlchemy, Flask-Migrate
- Database: Neon PostgreSQL for deployment; SQLite for local development
- Frontend hosting: Vercel
- Backend hosting: Render or another Python-compatible host

**Hosting note:** Vercel deploys the React frontend. The Flask API must be deployed separately. The frontend uses `VITE_API_BASE_URL` to reach the backend.

## Current implementation status
- Role-aware sign-in shell for Admin, Faculty and Student.
- Secure administrator bootstrap script; no default credentials are committed. Student self-registration requires an official university email, a strong password and administrator approval.
- Admin APIs and screens for departments, courses, students, faculty, semesters and course enrollments.
- Role-specific dashboard summary API.
- QR attendance: faculty creates a five-minute course QR; students scan and check in; backend checks enrollment, expiry and duplicate attendance; faculty sees a live check-in list refreshing every three seconds.
- Assignment creation and student link submissions.
- Assessment creation, faculty mark entry and student results view.
- PTM request, faculty scheduling and meeting status view.
- Student faculty feedback with five rating categories and optional anonymous submission.
- Student transcript view with estimated CGPA, verification code and print-to-PDF support.
- Vercel and Render deployment templates plus GitHub Actions frontend-build and backend-syntax checks. The React frontend has a Vercel production build; the Flask API and Neon database are not yet connected.

**Still required before production use:** create and review a versioned initial schema migration; complete end-to-end testing with synthetic accounts; review audit logging, backups, account password reset, privacy and institutional approval; verify the university's official grading and transcript rules. The transcript CGPA is explicitly an estimate from recorded marks, not an official university result. Assignment submissions currently store a link, not an uploaded file.

## Local setup (Windows PowerShell)

### 1. Backend
```powershell
cd backend
py -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
py run.py
```
The API runs at `http://127.0.0.1:5000`. Local and test runs create missing tables for convenience.

### 2. Frontend (open a second terminal)
```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```
Open the Vite URL shown in the terminal, usually `http://localhost:5173`.

## Database migration workflow

Flask-Migrate is registered with SQLAlchemy model type comparison enabled. It does **not** apply migrations automatically at application startup.

For a new development database, initialize the migration repository once:
```powershell
cd backend
flask --app run db init
flask --app run db migrate -m "Initial APMS schema"
```

Review the generated revision in `backend/migrations/versions` before applying it. Test the revision against a disposable, empty database first:
```powershell
flask --app run db upgrade
flask --app run db current
```

For every later model change, generate a revision with `flask --app run db migrate -m "Describe schema change"`, review the generated operations, test upgrade (and downgrade where safe) on a disposable database, then apply only through an explicitly approved deployment change.

**Existing database warning:** do not run the initial migration blindly against a database that already contains APMS tables. Compare its actual schema with the reviewed initial revision first. A baseline/stamp operation is appropriate only after confirming that every migration-created object already exists with the expected definition. Never use `stamp` to conceal schema differences. Production Neon migrations remain a manual, reviewed operation and require explicit approval.

## Deployment overview

### Neon PostgreSQL
1. Create a Neon project and database.
2. Copy the pooled connection string from Neon.
3. Add it to the backend host as `DATABASE_URL`; never put it in the frontend or commit it to GitHub.
4. **Production startup does not run `db.create_all()`.** Review and test the migration workflow above, then obtain approval before applying migrations to production.

### Render backend
1. Create a new **Web Service** from this GitHub repository.
2. Set **Root Directory** to `backend`.
3. Build command: `pip install -r requirements.txt`.
4. Start command: `gunicorn run:app`.
5. Set environment variables: `DATABASE_URL`, `SECRET_KEY` (a long random secret), `FLASK_ENV=production`, and `FRONTEND_ORIGIN` (the exact Vercel production origin; comma-separated origins are supported when intentionally required).
6. After an approved migration has been applied, deploy and confirm `https://YOUR-BACKEND-URL/api/health` returns healthy.

### Vercel frontend
1. Import this repository into Vercel.
2. Set **Root Directory** to `frontend`.
3. Build command: `npm run build`; output directory: `dist`.
4. Add `VITE_API_BASE_URL=https://YOUR-BACKEND-URL/api`.
5. Deploy, then set backend `FRONTEND_ORIGIN` to the exact Vercel production origin.

The camera scanner requires HTTPS and browser camera permission.

## Initial administrator
Use the secure bootstrap script from the backend environment after the database is configured and migrated:
```powershell
py -m scripts.create_admin
```
It prompts for the official university email, name and a strong password. Do not commit credentials or share the password in chat.

## Important production checks
- Configure CORS for the exact frontend origin and secure session cookies.
- Apply reviewed, versioned database migrations before starting the production API; production startup intentionally does not create tables.
- Verify authentication, role permissions, record ownership, backups and audit requirements.
- Test all workflows with synthetic data before importing real student records.
- Confirm university-approved attendance thresholds, grading rules and transcript formats.

## Documentation
- [Architecture](docs/architecture.md)
- [Database design](docs/database-design.md)
- [API documentation](docs/api-documentation.md)
- [Security and data model](docs/security-and-data-model.md)
- [QR attendance API](docs/qr-attendance-api.md)

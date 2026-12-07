# Puntland Verify (Phase 1)

Central QR verification platform for ministry IDs and official papers.

## Run
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env   # then export the variables (or use direnv / python-dotenv)
    python manage.py makemigrations ministries documents verify
    python manage.py migrate
    python manage.py createsuperuser
    python manage.py runserver

## Flow (staff use the portal at /portal/, not the admin)
1. Admin: create a Ministry, a DocumentType, and Memberships (issuer / approver / admin).
2. Issuer creates a Document (draft).
3. A different approver runs "Approve and issue" -> status ACTIVE, expiry set.
4. Approving generates the PDF automatically (ID card front/back, or A4 letter) with the signed QR and stores its SHA-256. Use the admin action "Download issued PDF(s)" (several at once gives a zip).
5. Anyone scanning /v/<token> sees VALID / EXPIRED / REVOKED.

## Phase 2 additions
- DocumentType.layout: `card` (CR80, 2 sides) or `letter` (A4). Letter text comes from `body_template`, e.g. `Granted to {holder_name}, plot {plot_no}.`
- Ministry.primary_color / logo / signatory_title brand the output.
- `/check-file`: anyone can upload a PDF to confirm it is exactly the issued file.
- Re-run `python manage.py makemigrations ministries documents verify` then `migrate` (new fields).
- PDFs are stored in MEDIA_ROOT/issued/. Back this folder up and keep it private in production if the papers are sensitive.

## Phase 3: staff portal (/portal/)
- Login (rate limited), dashboard, searchable document list, create / edit draft, approve, revoke, delete draft, PDF download.
- Roles per ministry: issuer (create/edit drafts), approver (approve drafts created by someone else), admin (everything, plus revoke). Superusers see all ministries.
- `DocumentType.fields_schema` drives the form, e.g. `{"plot_no": "text", "dob": "date", "area": "number", "notes": "textarea"}`
  or `{"plot_no": {"type": "text", "label": "Plot number", "required": false}}`.
- Every create / edit / approve / revoke / download / delete is written to `AuditLog` (visible per document and in the admin; read-only).
- Run `python manage.py makemigrations portal` plus the earlier apps, then `migrate`. Keep Django admin for superusers only.
- In production serve /media/ from the web server (nginx), not Django, and run behind HTTPS.

## Phase 4: API and bulk tools
- JSON API under /api/v1/ (see API.md). Create keys in Django admin > API keys (superuser). Keys are stored hashed and shown once.
- `auto_approve` on a key skips the two-person rule for that trusted system; leave it off unless the ministry's own system already has its own approval step.
- CSV bulk import: portal > New > "Bulk import (CSV)". All-or-nothing: one bad row stops the whole file and lists every problem.
- Document list now has checkboxes: "Approve selected" and "Download selected (zip)".
- New model fields (Document.external_ref) and the ApiKey model: run `python manage.py makemigrations api documents portal` then `migrate`.

## Deploying on Render FREE tier (Docker)
Free-tier facts that shape this setup: no persistent disk, the web service sleeps after ~15 minutes idle, and Render's free Postgres is deleted after 30 days.
So: database = external free Postgres (Neon), files stored in that database (`FILE_STORAGE=database`).

1. **Generate migrations once** and commit them (needs Docker locally):

       docker compose run --rm --entrypoint "" web python manage.py makemigrations ministries documents verify portal api

2. **Create a free Postgres at neon.tech.** Copy its connection string (it ends with `?sslmode=require`).
3. Push this folder as the root of a Git repo. In Render: New > Blueprint > pick the repo (`render.yaml`, free plan).
4. Set when asked: `DATABASE_URL` (the Neon string), `VERIFY_SIGNING_KEY` (40+ random chars, keep an offline copy),
   `VERIFY_BASE_URL` (your `https://<name>.onrender.com` URL), `DJANGO_SUPERUSER_USERNAME` and `DJANGO_SUPERUSER_PASSWORD`.
5. Open `/healthz` (ok), then `/portal/login/`. Delete `DJANGO_SUPERUSER_PASSWORD` from the dashboard afterwards.
6. **Keep it awake:** free services sleep, so a QR scan after idle waits up to a minute. Add a free UptimeRobot monitor
   on `https://<name>.onrender.com/healthz` every 5 minutes. (`/healthz/db` also checks the database but keeps it awake too; use `/healthz` for pings.)

Limits of the free setup (fine for a pilot, not for production):
- Cold starts, 512 MB RAM, and Render may change free-tier rules. Free Neon storage is small (photos are auto-resized to ~80 KB, PDFs are a few KB).
- Back up the database yourself (Neon branches/exports, or `pg_dump` on a schedule). Everything, including issued PDFs, lives there.
- For real government use, move to the paid blueprint `render.paid.yaml` (managed Postgres + disk) or your own server.
- Never change `VERIFY_SIGNING_KEY` once documents are printed.
- Only photos and logos are public; issued PDFs are reachable only via the login-protected portal and API.

## Demo features
- **Demo data:** set `SEED_DEMO=1` and `DEMO_PASSWORD`. On start it creates 3 demo ministries, staff in each role (e.g. `interior_issuer`, `interior_approver`, `interior_admin`) and documents that are valid, expired, revoked and draft. Credentials and verification links are printed in the deploy log. Remove `SEED_DEMO` before real use.
- **Home page** `/`: explains the service and lets people type a code or paste a link if a QR will not scan.
- **Somali / English:** language switch on all public pages (choice is remembered). Have a native Somali speaker review `verify/i18n.py` before official use.
- **Scan analytics** `/portal/analytics/`: scans per day, results, per ministry, most scanned, and a warning for documents scanned from 10+ devices in 24 hours (possible copied QR).
- **Public reports:** "Report this document as suspicious" on the verify page (limited to 5 per hour per IP). Reviewed in `/portal/reports/`; ministry admins close them.
- New model `verify.Report`: re-run `makemigrations` (include `verify`) before deploying.

## Super admin
The account created from `DJANGO_SUPERUSER_USERNAME` / `DJANGO_SUPERUSER_PASSWORD` is a super admin (Django superuser). It can:
- see and manage every ministry in the portal, analytics and reports; create ministries, document types, staff and API keys in `/admin/`;
- issue documents **without a second approver**: tick "Issue immediately" when creating one, or approve its own drafts later (also in bulk and after CSV import);
- revoke any document and close any public report.
Every such action is recorded in the audit log with the user name. Create more super admins with `python manage.py createsuperuser`, or in `/admin/` (tick "Superuser status"). Keep their number tiny and protect them with strong, unique passwords.

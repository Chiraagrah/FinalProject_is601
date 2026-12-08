# Calculations App: IS601 Final Project

A FastAPI application where registered users can **B**rowse, **R**ead, **E**dit, **A**dd, and **D**elete their own calculations. It uses JWT authentication with **email two-step verification**, PostgreSQL via SQLAlchemy with **Alembic migrations**, Jinja2/Tailwind front-end pages, pytest + Playwright tests, Docker, and a GitHub Actions pipeline that tests, scans the image with Trivy, and deploys to Docker Hub.

## Links

- **GitHub repository:** [github.com/Chiraagrah/FinalProject_is601](https://github.com/Chiraagrah/FinalProject_is601)
- **Docker Hub image:** [hub.docker.com/r/choreazam/601_final_project](https://hub.docker.com/r/choreazam/601_final_project)
- **Reflection:** [REFLECTION.md](REFLECTION.md)

## Final project features

All three suggested features are implemented, plus two-step login as the extra feature.

| Feature | What it does | API | Page |
| --- | --- | --- | --- |
| **User profile & password change** | Update first/last name, username, and email; change the password (stored as a new bcrypt hash). Changing the email requires the current password. A password change signs out every session. | `GET /users/me`, `PUT /users/me`, `POST /users/me/change-password` | `/profile` |
| **New calculation types** | `power` (exponents applied left to right, e.g. `2, 3, 2` gives 64) and `modulus` (remainder left to right, e.g. `100, 7, 3` gives 2). Rejects modulus by zero, zero to a negative power, negative bases with fractional exponents, and overflowing results. | `POST /calculations` with `"type": "power"` or `"modulus"` | `/dashboard` |
| **Report / history** | Your Stats on the dashboard: total calculations, most-used operation, average operands, average result and range, a per-operation breakdown, and the five most recent calculations. | `GET /reports/summary` | `/dashboard` |
| **Two-step verification (extra)** | Every login is password, then a 6-digit code emailed to the user. Only tokens from a verified code can access the app. | `POST /auth/login`, `POST /auth/verify-otp`, `POST /auth/resend-otp` | `/login` |

### How two-step login works

1. `POST /auth/login` with username (or email) and password. If they are correct, the server emails a one-time code and returns a `challenge_id` and a masked email address. **No tokens are returned yet.**
2. `POST /auth/verify-otp` with the `challenge_id` and the code returns the access and refresh tokens.
3. `POST /auth/resend-otp` sends a new code for the same login.

Security rules:

- Codes come from Python's `secrets` module. Only an HMAC-SHA256 of the code is stored, in the `login_otps` table.
- Codes expire after 5 minutes and can be used once. Starting a new login invalidates older codes.
- After 5 wrong codes, the login is locked and the user must enter the password again.
- Resends have a 30-second cooldown and a limit of 3 per login.
- `/auth/token` (Swagger's password form) is disabled because it cannot ask for a code. To use Swagger, run the two steps above and paste the `access_token` into **Authorize**.

Tokens carry the password version. After a password change, older tokens get `401`.

### Email delivery

Set the SMTP variables (see [.env.example](.env.example)) to send real emails. For Gmail, turn on 2-Step Verification and create an [App Password](https://myaccount.google.com/apppasswords):

```bash
cp .env.example .env
```

Then edit `.env`. If `SMTP_HOST` is empty, the app uses a **development outbox**: it logs each email and appends it to `outbox/emails.jsonl`, where you can read the code. The tests and CI use this outbox.

## Project contents

| Area | Location |
| --- | --- |
| Routes (auth, two-step login, profile, BREAD, reports, web pages) | [app/main.py](app/main.py) |
| Calculation models (polymorphic `Addition`, `Subtraction`, `Multiplication`, `Division`, `Power`, `Modulus`) | [app/models/calculation.py](app/models/calculation.py) |
| User model (hashing, credentials, tokens, profile, and password changes) | [app/models/user.py](app/models/user.py) |
| Login code model | [app/models/otp.py](app/models/otp.py) |
| Two-step verification logic | [app/auth/otp.py](app/auth/otp.py) |
| Auth dependency (database-backed; rejects refresh tokens and tokens from before a password change) | [app/auth/dependencies.py](app/auth/dependencies.py) |
| Email service (SMTP or development outbox) | [app/services/email.py](app/services/email.py) |
| Report statistics | [app/services/reports.py](app/services/reports.py) |
| Pydantic schemas | [app/schemas/](app/schemas/) |
| Alembic migrations | [alembic/versions/](alembic/versions/) |
| Front-end pages | [templates/](templates/), [static/](static/) |
| Unit, integration, and end-to-end tests | [tests/](tests/) |
| GitHub Actions workflow (test, Trivy scan, deploy) | [.github/workflows/test.yml](.github/workflows/test.yml) |

### BREAD endpoints

All `/calculations` routes require a `Bearer` token from `/auth/verify-otp`. Users can only see and change their own calculations.

| Operation | Method and path | Front-end page |
| --- | --- | --- |
| Browse | `GET /calculations` (newest first) | `/dashboard` |
| Read | `GET /calculations/{id}` | `/dashboard/view/{id}` |
| Edit | `PUT /calculations/{id}` | `/dashboard/edit/{id}` |
| Add | `POST /calculations` | `/dashboard` |
| Delete | `DELETE /calculations/{id}` | `/dashboard`, `/dashboard/view/{id}` |

## Run the application

### Option 1: Docker Compose (recommended)

Starts the app, PostgreSQL, and pgAdmin. The app container runs `alembic upgrade head` before it starts.

```bash
docker compose up --build
```

- App: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs
- pgAdmin: http://localhost:5050

Compose passes `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, and `EMAIL_FROM` from your shell or `.env` file. Without them, login codes go to `./outbox/emails.jsonl` and the `web` container logs.

### Option 2: Pull the published image from Docker Hub

```bash
docker pull choreazam/601_final_project:latest
```

The container needs a PostgreSQL database (migrations run on start) and, for real emails, the SMTP settings:

```bash
docker run -p 8000:8000 -e DATABASE_URL=postgresql://postgres:postgres@host.docker.internal:5432/fastapi_db -e SMTP_HOST=smtp.gmail.com -e SMTP_USERNAME=you@gmail.com -e SMTP_PASSWORD=your-app-password -e "EMAIL_FROM=Calculations App <you@gmail.com>" choreazam/601_final_project:latest
```

Each deployment also publishes a commit-specific tag: `choreazam/601_final_project:<commit-sha>`.

### Option 3: Run locally with Python

Requires Python 3.15 (the version used by the Dockerfile and CI).

```bash
python3.15 -m venv venv
```

```bash
source venv/bin/activate
```

```bash
pip install -r requirements.txt
```

Start PostgreSQL (for example, only the database service from Compose):

```bash
docker compose up -d db
```

Apply the database migrations:

```bash
alembic upgrade head
```

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The app connects to `postgresql://postgres:postgres@localhost:5432/fastapi_db` by default. Set `DATABASE_URL` to use a different database.

## Database migrations (Alembic)

The schema is managed by Alembic. [alembic/env.py](alembic/env.py) reads `DATABASE_URL` from the app settings.

| Revision | Changes |
| --- | --- |
| `0001_baseline` | `users` and `calculations` tables (the Module 14 schema) |
| `0002_login_otps` | `login_otps` table for two-step login codes |
| `0003_password_changed_at` | `users.password_changed_at` column (revokes tokens after a password change) |

Both migrations skip tables and columns that already exist, so a database created by the old `create_all` startup upgrades cleanly. `power` and `modulus` need no schema change because they reuse the polymorphic `calculations.type` column.

Apply all migrations:

```bash
alembic upgrade head
```

Show the current revision:

```bash
alembic current
```

Check that the models and migrations match (CI runs this):

```bash
alembic check
```

Create a new migration after changing a model:

```bash
alembic revision --autogenerate -m "describe the change"
```

Roll back one migration:

```bash
alembic downgrade -1
```

## Run the tests locally

The tests need PostgreSQL running (`docker compose up -d db`) and the virtual environment activated. They use the separate `fastapi_test_db` database (created by [init-db.sh](init-db.sh)), never the app's own data. They never send real email: [tests/conftest.py](tests/conftest.py) points the outbox at a temporary folder, and the tests read login codes from it.

Install the Playwright browser once:

```bash
playwright install --with-deps chromium
```

Run the full suite with a coverage report (configured in [pytest.ini](pytest.ini)):

```bash
pytest
```

Or run each suite on its own, the way CI does:

```bash
pytest tests/unit/
```

```bash
pytest tests/integration/
```

```bash
pytest tests/e2e/
```

| Suite | Covers |
| --- | --- |
| `tests/unit/` | Power and modulus math, report statistics, code generation, hashing, and email masking, the email service with SMTP mocked, and password and profile schema rules |
| `tests/integration/` | Routes and the database through FastAPI's `TestClient`: the two-step login lifecycle (expiry, lockout, resend, reuse), profile updates and conflicts, password change and token revocation, reports, the new calculation types, and Alembic upgrade and downgrade against a scratch database |
| `tests/e2e/` | A real uvicorn server, tested with `requests` and with **Playwright** in Chromium: register, password, and code login (wrong and right code, resend, wrong password), power and modulus on the dashboard with the stats updating, client-side validation, profile edits, and changing the password then signing in again |

Current result: **350 passed, 100% coverage** of the `app` package. The HTML coverage report is written to `htmlcov/index.html`.

## CI/CD pipeline

[.github/workflows/test.yml](.github/workflows/test.yml) runs on every push and pull request to `main`:

1. **test**: starts PostgreSQL and installs dependencies and Chromium on Python 3.15. It runs `alembic upgrade head`, `alembic check`, and `alembic downgrade base`, then the unit, integration, and end-to-end suites, and fails if combined coverage is below 95%. It uploads JUnit and coverage reports as artifacts.
2. **security**: builds the Docker image and scans it with Trivy. It fails on any fixable CRITICAL or HIGH vulnerability.
3. **deploy** (on `main` only): builds a multi-platform image and pushes it to Docker Hub as `choreazam/601_final_project:latest` and `choreazam/601_final_project:<commit-sha>`.

The deploy job needs the GitHub repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`.

## Screenshots

### Final project features

**Two-step login**: after the password is accepted, the user is asked for the emailed code. The resend button has a cooldown, and the code shows its expiry time.

![Login page asking for the 6-digit code sent to a masked email address](docs/screenshots/two-step-otp-prompt.png)

![Error shown after entering a wrong code, with remaining attempts](docs/screenshots/two-step-wrong-code.png)

**Power and modulus with the usage report**

![Dashboard with power and modulus calculations and the Your Stats report](docs/screenshots/dashboard-power-modulus-stats.png)

![Client-side error for modulus by zero](docs/screenshots/dashboard-modulus-zero-error.png)

**Profile and password change**: the live password checklist, and the forced sign-in after the change.

![Profile page with profile form and change-password form](docs/screenshots/profile-page.png)

![Login page after a password change asking the user to sign in again](docs/screenshots/password-changed-relogin.png)

### GitHub Actions workflow

Successful CI/CD runs on `main` for the final project: tests (unit, integration, Playwright e2e), the Trivy scan, and the Docker Hub deploy.

![GitHub Actions showing successful CI/CD runs of the final project on main](docs/screenshots/github-actions-run.png)

### Docker Hub deployment

![Docker image pushed to Docker Hub](docs/screenshots/docker-hub-push.png)

### BREAD functionality (Module 14)

**Home page**

![Home page with Login and Register buttons](docs/screenshots/home-page.png)

**Registration**: a successful registration, and the error shown when the username or email is already taken.

![Successful registration redirecting to login](docs/screenshots/register-success.png)

![Registration rejected because the username or email already exists](docs/screenshots/register-duplicate-error.png)

**Add**, **Read**, **Edit**, **Browse**, **Delete**

![Dashboard after adding a calculation](docs/screenshots/bread-add-calculation.png)

![Calculation details page](docs/screenshots/bread-read-calculation.png)

![Edit page with a live result preview](docs/screenshots/bread-edit-calculation.png)

![Calculation history after the edit](docs/screenshots/bread-browse-after-edit.png)

![Browser confirmation dialog asking to delete the calculation](docs/screenshots/bread-delete-confirm.png)

![Dashboard after deleting a calculation](docs/screenshots/bread-delete-calculation.png)

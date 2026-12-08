# Calculations App: BREAD Operations with JWT Authentication

A FastAPI application where registered users can **B**rowse, **R**ead, **E**dit, **A**dd, and **D**elete their own calculations (addition, subtraction, multiplication, division). It uses JWT authentication, PostgreSQL via SQLAlchemy, Jinja2 front-end pages, pytest with 100% coverage, Docker, and a GitHub Actions pipeline that tests, scans the image with Trivy, and deploys to Docker Hub.

## Links

- **GitHub repository:** [github.com/Chiraagrah/module14_is601](https://github.com/Chiraagrah/module14_is601)
- **Docker Hub image:** [hub.docker.com/r/choreazam/601_module14](https://hub.docker.com/r/choreazam/601_module14)
- **Reflection:** [REFLECTION.md](REFLECTION.md)

## Project contents

| Area | Location |
| --- | --- |
| BREAD API endpoints (`/calculations`) and auth endpoints (`/auth/*`) | [app/main.py](app/main.py) |
| Calculation models (polymorphic `Addition`, `Subtraction`, `Multiplication`, `Division`) | [app/models/calculation.py](app/models/calculation.py) |
| User model (hashing, registration, authentication) | [app/models/user.py](app/models/user.py) |
| Pydantic schemas | [app/schemas/](app/schemas/) |
| JWT and auth dependencies | [app/auth/](app/auth/) |
| Front-end pages | [templates/](templates/), [static/](static/) |
| Unit, integration, and end-to-end tests | [tests/](tests/) |
| GitHub Actions workflow (test, Trivy scan, deploy) | [.github/workflows/test.yml](.github/workflows/test.yml) |

### BREAD endpoints

All `/calculations` routes require a `Bearer` token from `/auth/login`. Users can only see and change their own calculations.

| Operation | Method and path | Front-end page |
| --- | --- | --- |
| Browse | `GET /calculations` | `/dashboard` |
| Read | `GET /calculations/{id}` | `/dashboard/view/{id}` |
| Edit | `PUT /calculations/{id}` | `/dashboard/edit/{id}` |
| Add | `POST /calculations` | `/dashboard` |
| Delete | `DELETE /calculations/{id}` | `/dashboard`, `/dashboard/view/{id}` |

## Run the application

### Option 1: Docker Compose (recommended)

Starts the app, PostgreSQL, and pgAdmin:

```bash
docker compose up --build
```

- App: http://localhost:8000
- API docs (Swagger): http://localhost:8000/docs
- pgAdmin: http://localhost:5050

### Option 2: Pull the published image from Docker Hub

```bash
docker pull choreazam/601_module14:latest
```

The container needs a PostgreSQL database. Point it at one with `DATABASE_URL`:

```bash
docker run -p 8000:8000 -e DATABASE_URL=postgresql://postgres:postgres@host.docker.internal:5432/fastapi_db choreazam/601_module14:latest
```

Each deployment from GitHub Actions also publishes a commit-specific tag: `choreazam/601_module14:<commit-sha>`.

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

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

The app connects to `postgresql://postgres:postgres@localhost:5432/fastapi_db` by default. Set `DATABASE_URL` to use a different database.

## Run the tests locally

The tests need PostgreSQL running (`docker compose up -d db`) and the virtual environment activated.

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

The end-to-end tests start their own uvicorn server on a free port. Install the Playwright browser once before running browser-based tests:

```bash
playwright install --with-deps chromium
```

Current result: **161 passed, 100% coverage** of the `app` package. An HTML coverage report is written to `htmlcov/index.html`.

## CI/CD pipeline

[.github/workflows/test.yml](.github/workflows/test.yml) runs on every push and pull request to `main`:

1. **test**: starts a PostgreSQL service, installs dependencies on Python 3.15, and runs the unit, integration, and end-to-end suites.
2. **security**: builds the Docker image and scans it with Trivy, failing on any fixable CRITICAL or HIGH vulnerability.
3. **deploy** (on `main` only): builds a multi-platform image and pushes it to Docker Hub as `choreazam/601_module14:latest` and `choreazam/601_module14:<commit-sha>`.

The deploy job needs these GitHub repository secrets: `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`.

## Screenshots

### GitHub Actions workflow

Successful CI/CD runs (tests, Trivy security scan, and Docker Hub deploy) on `main`:

![GitHub Actions showing successful CI/CD workflow runs on main](docs/screenshots/github-actions-run.png)

### Docker Hub deployment

![Docker image pushed to Docker Hub as choreazam/601_module14:latest](docs/screenshots/docker-hub-push.png)

### Application functionality

**Home page**

![Home page with Login and Register buttons](docs/screenshots/home-page.png)

**Registration**: successful registration, and the error shown when the username or email is already taken.

![Successful registration redirecting to login](docs/screenshots/register-success.png)

![Registration rejected because the username or email already exists](docs/screenshots/register-duplicate-error.png)

**Login**

![Login page](docs/screenshots/login-page.png)

**Add**: creating an addition of 5 and 10 on the dashboard.

![Dashboard after adding a calculation, showing "Calculation complete: 15"](docs/screenshots/bread-add-calculation.png)

**Read**: viewing a single calculation's details.

![Calculation details page showing result 15 for 5 + 10](docs/screenshots/bread-read-calculation.png)

**Edit**: changing the inputs to 5, 10, 13, -24 with a live result preview.

![Edit page with updated inputs and a result preview of 4](docs/screenshots/bread-edit-calculation.png)

**Browse**: the calculation history after the edit.

![Dashboard history listing the updated calculation with result 4](docs/screenshots/bread-browse-after-edit.png)

**Delete**: adding a calculation (10 + 20 + 40), confirming the delete, and the empty history afterwards.

![Dashboard with a calculation of 10, 20, 40 and result 70 in the history](docs/screenshots/bread-delete-before.png)

![Browser confirmation dialog asking to delete the calculation](docs/screenshots/bread-delete-confirm.png)

![Dashboard showing "Calculation deleted successfully" and an empty history](docs/screenshots/bread-delete-calculation.png)

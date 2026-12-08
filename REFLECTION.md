# Reflection: Module 14 (BREAD Calculations with CI/CD)

## What I built

This module extended the calculator API into a full BREAD (Browse, Read, Edit, Add, Delete) application. Authenticated users manage their own calculations through REST endpoints and matching front-end pages. The calculation model uses SQLAlchemy polymorphic inheritance, so each operation (`Addition`, `Subtraction`, `Multiplication`, `Division`) is its own subclass with its own `get_result()`, and a factory method picks the right one. Every calculation query filters on the current user's ID, so one user can never read, edit, or delete another user's data.

## Key experiences

- **Separating validation layers.** Pydantic schemas reject bad input (wrong type, fewer than two numbers, dividing by zero) before it reaches the database. The models then repeat those checks for anything that bypasses the API. Seeing which layer caught which error made the value of defense in depth concrete.
- **The front end and API are separate clients.** The Jinja pages are only shells; JavaScript calls the same `/calculations` endpoints that the tests and Swagger use, with the JWT stored on the client. Debugging a front-end issue usually meant checking the API response first.
- **CI/CD as a gate.** The GitHub Actions workflow only deploys to Docker Hub after the tests pass and the Trivy image scan is clean, so a broken or vulnerable build never reaches the published image.

## Challenges and how I solved them

1. **Tests failing on a newer Python.** Login and registration returned 500 errors because the `aioredis` package imports `distutils`, which Python 3.12 removed. I replaced it with `redis.asyncio`, the maintained successor that ships inside the `redis` package. Password hashing also failed because passlib's `bcrypt` backend wasn't installed, so I added a compatible `bcrypt` version.

2. **Coverage stuck at 0% for `main.py`.** The end-to-end tests run the app in a separate uvicorn process, which coverage can't measure. I added in-process tests using FastAPI's `TestClient` that exercise every route and error branch (invalid IDs, missing calculations, bad credentials). I also used mocks for Redis and token verification to reach error paths that are hard to trigger for real. This took coverage from 43% to 100%.

3. **Unreachable validator lines.** Some validator branches (such as "at least two numbers") can never run through normal input, because the field-level constraint (`min_items=2`) rejects the data first. To cover them honestly, I called the validators directly on models built with `model_construct()` instead of deleting the defensive code.

4. **Upgrading to Python 3.15 and the latest dependencies.** The Trivy scan in GitHub Actions failed on known CVEs in old packages, so I upgraded the base image and CI to Python 3.15 and re-pinned every dependency to the newest versions. That caused new breakages:
   - SQLAlchemy 2.1 changed the default PostgreSQL driver from `psycopg2` to `psycopg` 3, so I switched to `psycopg[binary]`.
   - Starlette 1.x expects `TemplateResponse(request=..., name=...)`, so I updated the page routes.
   - I removed `gcc`, the `-dev` packages, and `curl` from the image, since every dependency now ships a prebuilt wheel. Fewer OS packages means fewer vulnerabilities to scan.

5. **A Trivy false positive.** After the upgrades, Trivy still reported a setuptools CVE even though setuptools wasn't installed. The finding came from pip's own bundled package list (`pip/_vendor/bom.cdx.json`), and the vulnerable code isn't part of what pip ships. I excluded that one file in the workflow with `skip-files` rather than lowering the scan's severity threshold.

## What I would do differently

I would pin and scan dependencies from the start of the project instead of upgrading everything at the end; doing it at once meant several unrelated breakages surfaced together. I would also add Playwright browser tests for the full BREAD flow so the front end is covered by CI, not just the API.

# Reflection: Final Project

## What I built

I added four features to my calculator app: a profile page with password change, two new calculation types (power and modulus), a stats report on the dashboard, and two-step login. With two-step login, after you enter your password, the app emails you a 6-digit code, and you only get in after you enter that code.

## Design decisions

- **Two-step login.** A stolen password alone is no longer enough to get into an account.
- **The code is stored like a password.** I save only a hash of it, so someone who reads the database still can't use it.
- **Limits on the code.** It expires in 5 minutes, works only once, and locks after 5 wrong tries. You can only ask for a new code every 30 seconds. Each rule blocks a different attack, like guessing the code or flooding someone's inbox.
- **Changing your email needs your password.** Login codes go to your email. Without this check, someone with a stolen session could change the email and get every future code.
- **Stats logic is separate from the route.** The math lives in its own function, which makes it easy to unit test.

## Bugs I found and fixed

1. **Old sessions still worked after a password change.** My first fix compared times, but token times only count whole seconds. A token made in the same second as the change stayed valid. I fixed it by putting a password version number in each token. When the password changes, the number changes, and old tokens stop working.
2. **The login check never looked at the database.** It trusted the token and made up a placeholder user, so a deleted user's token still worked. Now it loads the real user on every request.
3. **Editing a calculation to divide by zero crashed the server.** It now shows a clear error instead.
4. **The register page and the server had different password rules.** The page didn't ask for a special character, but the server did, so users only found out after they submitted. Now both use the same rules.

## Testing challenges

- **Testing email without a mail server.** In tests, emails are saved to a local file instead of being sent. The tests read the code from that file and log in like a real user.
- **A test that failed only in the full run.** Each test file passed on its own, but running everything together failed. The Playwright browser stayed open and blocked another test file. Closing the browser after each file fixed it.
- **Keeping 100% coverage.** This pushed me to test the error cases too, like wrong codes, expired codes, and the mail server failing.

## Database migrations

My database tables already existed because the app used to create them at startup. A normal first migration would fail because the tables were already there. I wrote the migrations to skip anything that already exists. CI also runs `alembic check`, which fails if the models and migrations don't match.

## CI/CD and Docker

The pipeline runs the tests, scans the Docker image for security issues, and pushes to Docker Hub only if both pass. Email passwords come from environment variables, never from the code. The repo has an `.env.example` file but no real secrets.

## Git

I gave each feature its own branch and committed the tests together with the code. I also had to rewrite commits I had already pushed, which taught me to use `--force-with-lease`. It refuses to overwrite a branch if someone else pushed to it in the meantime.

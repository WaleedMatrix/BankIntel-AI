# Run the live workstation locally

## Prerequisites

Use Python 3.11 with the repository's pinned development requirements, Node.js with the locked frontend dependencies, Docker with PostgreSQL 17 and pgvector, and an existing verified Qwen bundle. The grounded model is optional for the financial and compliance paths. Keep all database credentials, local account passphrases and generated profile JSON private. The recorded workstation has a separate launch path in the [README](../../README.md).

Install the matching Windows or Linux development constraints in a Python 3.11 virtual environment. Use Node.js 22.17.1 for the web build. [Pinned Python setup](local-development.md) · [Secret-free private API template](../../configs/local-live.env.example)

Provision the already selected local Qwen bundle when needed and verify it before starting the API. Provisioning retrieves only the artifacts pinned in the generation registry. Private inference uses the verified local files.

```powershell
python -m scripts.provision_generation --model qwen --root models/task306
python -m scripts.provision_generation --model qwen --root models/task306 --verify-only
```

Keep the model and its runtime in the ignored model directory. The registry specifies the model revision, file hashes, runtime archives and applicable platform limits. MCP runs as a child of the local API per workflow, with the server-selected profile and artifacts. [Pinned generation registry](../../configs/generation-models.json)

## One-command validation

From the checkout, install the frontend lockfile with `npm ci` in `apps/web`. Then run the following from the repository root with the Python environment active.

```powershell
python -m scripts.validate_live_frontend --model-root models/task306 --screenshots reports/full-stack-screenshots --browser msedge
```

The command creates disposable PostgreSQL, applies the existing migration chain, seeds governed synthetic inputs, builds the live frontend and runs the browser journey. It generates session credentials in memory and stops its owned API process and database at exit. On Linux, install Chromium with `npx playwright install --with-deps chromium` and omit `--browser msedge`. Ports 48162 and 3417 are used for the API and the browser server, respectively. The first can be changed with `--api-port`.

## Interactive local launch

Use a separate disposable PostgreSQL container for the synthetic seed. Set `BANKINTEL_DB_PASSWORD` privately in the API terminal before running the following commands. The container binds only to loopback and uses the same pinned pgvector image as the project Compose setup.

```powershell
$env:BANKINTEL_DB_HOST = '127.0.0.1'
$env:BANKINTEL_DB_PORT = '5441'
$env:BANKINTEL_DB_NAME = 'bankintel_live_demo'
$env:BANKINTEL_DB_USER = 'bankintel_live_demo'
$env:BANKINTEL_ENVIRONMENT = 'development'
$env:POSTGRES_PASSWORD = $env:BANKINTEL_DB_PASSWORD
$image = 'pgvector/pgvector:0.8.7-pg17-bookworm@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd'
docker run --detach --rm --name bankintel-live-demo --publish 127.0.0.1:5441:5432 `
  --env POSTGRES_PASSWORD --env POSTGRES_DB=bankintel_live_demo `
  --env POSTGRES_USER=bankintel_live_demo $image
docker exec bankintel-live-demo pg_isready -h 127.0.0.1 -U bankintel_live_demo -d bankintel_live_demo
python -m alembic upgrade head
```

Run `python -m scripts.prepare_live_workspace <private-artifact-directory> <new-private-profile.json>` once for the disposable database. Set `BANKINTEL_LIVE_ARTIFACTS` and `BANKINTEL_LIVE_PROFILE` to those paths. Set `BANKINTEL_LIVE_MODELS` to the absolute path of the already verified repository model bundle. Supply distinct random passphrases of at least 24 characters as `BANKINTEL_LIVE_ANALYST_SECRET` and `BANKINTEL_LIVE_REVIEWER_SECRET` in the API process environment. Start the API from the checkout root so the pinned model registry is available.

```powershell
python -m scripts.run_live_api --port 8000
```

In a separate terminal, set only the frontend port configuration and start the web app.

```powershell
cd apps/web
npm ci
$env:BANKINTEL_LIVE_API_PORT = "8000"
$env:NEXT_TELEMETRY_DISABLED = "1"
npm run dev -- --hostname 127.0.0.1
```

Keep `BANKINTEL_PUBLIC_DEMO` unset for this private build. The static public build intentionally rejects a configured live port.

Open `http://127.0.0.1:3000` and sign in as `analyst` or `reviewer`. Use a separate browser session to inspect the analyst and reviewer experience. Restarting the API invalidates existing sessions and run links. Stop the API and frontend from their launch terminals when the session ends. Stop the disposable database with `docker stop bankintel-live-demo`. [Architecture](../architecture/28-full-stack-integration.md)

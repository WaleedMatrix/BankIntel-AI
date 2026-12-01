# Local development runbook

Run commands from the repository root. Use CPython 3.11 x64, PowerShell on Windows or Bash on glibc Linux, and Docker with a Linux engine and the Compose plugin. See the [validation report](../../reports/phase-01-foundation-validation.md) for executed checks. Setup commands preserve an existing environment.

## Install

Windows PowerShell:

```powershell
if (-not (Test-Path .\.venv\Scripts\python.exe)) { py -3.11 -m venv .venv }
.\.venv\Scripts\Activate.ps1
python --version
python -m pip install pip==26.3
python -m pip install -c constraints-windows-py311.txt --build-constraint constraints-windows-py311.txt -e '.[dev]'
python -m pip check
if (-not (Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Linux Bash:

```bash
[ -x .venv/bin/python ] || python3.11 -m venv .venv
. .venv/bin/activate
python --version
python -m pip install pip==26.3
python -m pip install -c constraints-linux-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev]'
python -m pip check
(umask 077; [ -e .env ] || cp .env.example .env)
```

If PowerShell activation is blocked, use `.\.venv\Scripts\python.exe` in place of `python`. Set a private local password in the ignored `.env` before initializing a new database. For an existing database, use the existing PostgreSQL role credentials. Keep the file private and avoid printing resolved Compose environment values. OS variables can override the file.

## Start PostgreSQL and migrate

```bash
docker info --format '{{.OSType}}'
docker compose version
docker compose config --quiet
docker compose up -d --wait db
docker compose ps db
docker compose exec -T db pg_isready -h 127.0.0.1
python -m alembic heads
python -m alembic upgrade head
python -m alembic current
```

Expect a healthy service and `0005_lexical_retrieval (head)` in both revision commands. `pg_isready` checks server availability. Alembic and API readiness check the application's actual connection. Host connections default to `127.0.0.1:5433`. Use an authorized extension installer on first migration and separate runtime and migration accounts for production-like environments.

## Start the API and check health

Run the Windows command in a dedicated terminal. Psycopg async needs the selector loop on Windows.

```powershell
python -m uvicorn bankintel.main:app --loop asyncio:SelectorEventLoop
```

Linux:

```bash
python -m uvicorn bankintel.main:app --reload
```

From another terminal:

```bash
curl -i http://127.0.0.1:8000/health/live
curl -i http://127.0.0.1:8000/health/ready
```

Use `curl.exe` on Windows PowerShell. Liveness returns 200 even when the database is down. Readiness returns 200 when `SELECT 1` succeeds or 503 on database error or timeout. Check migration compatibility separately with Alembic. Stop Uvicorn with Ctrl+C and stop PostgreSQL with `docker compose stop db` when finished. The named volume persists across restarts.

## Test, audit and smoke-check

```bash
python -m ruff check .
python -m ruff format --check .
python -m mypy src migrations scripts
python -m pytest tests/unit
python -m pytest -m 'not database' --cov=bankintel --cov-config=.coveragerc-unit --cov-fail-under=90 --cov-report=term-missing
python -m pytest -v -m database --database --require-database -rs
python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs
docker build --platform linux/amd64 -t bankintel-ai:validation .
python -u scripts/validate_container.py
```

The PostgreSQL test fixture starts a separate temporary database on a random loopback port. The smoke script builds the image, starts an independent Compose project, validates the runtime package and user, applies migrations, checks health and documentation restrictions, then checks graceful shutdown and cleans up that project.

Use the matching constraints file for audits. These commands need Python registry and advisory service access.

```bash
python scripts/audit_dependencies.py constraints-linux-py311.txt
python scripts/audit_dependencies.py constraints-linux-py311.txt --dev
```

```powershell
python scripts/audit_dependencies.py constraints-windows-py311.txt
python scripts/audit_dependencies.py constraints-windows-py311.txt --dev
```

## Offline OCR setup

The provisioned runtime image includes Debian Bookworm Tesseract 5.3.0 and fast English data 4.1.0. Build the image before testing with networking disabled. The existing Compose and database test setup is independent of OCR.

On Debian Bookworm, install the same versioned system packages:

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends tesseract-ocr=5.3.0-2 tesseract-ocr-eng=1:4.1.0-2 tesseract-ocr-osd=1:4.1.0-2
export BANKINTEL_TESSERACT=/usr/bin/tesseract
export BANKINTEL_TESSDATA=/usr/share/tesseract-ocr/5/tessdata
tesseract --version
python scripts/evaluate_ocr.py --require-engine
```

On Windows, use the verified UB Mannheim x64 Tesseract 5.4.0.20240606 release. Check the installer SHA-256 against the publisher URL entry in the Winget community manifest before provisioning. Keep an English fast 4.1.0 data file in a directory controlled by the operator. Set both absolute paths in the PowerShell session:

```powershell
$env:BANKINTEL_TESSERACT = 'C:\Program Files\Tesseract-OCR\tesseract.exe'
$env:BANKINTEL_TESSDATA = 'C:\Program Files\Tesseract-OCR\tessdata'
& $env:BANKINTEL_TESSERACT --version
python scripts/evaluate_ocr.py --require-engine
```

The upstream fast English file and the Debian English package matched SHA-256 `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`. Verify the configured file with `sha256sum` on Linux or `Get-FileHash -Algorithm SHA256 (Join-Path $env:BANKINTEL_TESSDATA 'eng.traineddata')` on Windows. Download or replace the file during setup. The application reads the installed data at execution time.

Set these operating-system variables separately from the application dotenv file. Ordinary unit tests use synthetic adapter responses. CI requires a working engine and English pack in a network-disabled application container. Missing prerequisites fail the benchmark. [Windows release](https://github.com/UB-Mannheim/tesseract/releases/tag/v5.4.0.20240606) ? [Winget fingerprint](https://github.com/microsoft/winget-pkgs/blob/master/manifests/u/UB-Mannheim/TesseractOCR/5.4.0.20240606/UB-Mannheim.TesseractOCR.installer.yaml) ? [Fast language data](https://github.com/tesseract-ocr/tessdata_fast/tree/4.1.0)

## Private document persistence

Configure the same private absolute root for every catalog instance that shares a database. Create it before constructing `LocalArtifactStore`. Use a dedicated service-account ACL on Windows or owner-only permissions on Linux. For repository-local development use the ignored `artifacts/` directory. Off-repository private storage is also supported. The Docker build allowlist excludes stored bytes.

Configure OCR using the steps above before running the required PostgreSQL suite. The tests provision a disposable PostgreSQL server and clean their temporary artifact roots. To run inside its Compose test network, use `--database-service` with the existing disposable marker. Each integration module creates and drops its own database in that service. The Windows and Linux unit/HTTP gate uses `.coveragerc-unit` for the database-independent code. The required PostgreSQL job covers all application modules and applies the same 90% threshold.

Downgrade testing must use disposable PostgreSQL. Revision `0002_document_persistence` is destructive to its own metadata and extraction rows on downgrade. An ordinary rollback or downgrade leaves filesystem objects. Use `DocumentCatalog.orphan_candidates()` for read-only inspection. Review the [recovery rules](../architecture/08-document-persistence.md) before any manual retention action.

## Run the ingestion worker

Apply the migration explicitly and pre-create a private absolute artifact root. The trusted submitter and worker use the same root. Grant write permission only to the service account or submitter that publishes verified originals. Provide existing `BANKINTEL_DB_*` values through the environment and configure the optional offline OCR engine as described above. Use a separate worker database principal. It needs SELECT on document and artifact records, SELECT and the required INSERT and UPDATE privileges on queue and extraction rows, and USAGE on the schema. Keep schema ownership, migration privileges and redistribution policy controls with their distinct principals.

```powershell
python -m bankintel.documents.ingestion_worker --artifact-root D:\bankintel-private --concurrency 2
```

The defaults are one second between idle polls, a 45-second lease, and 70 seconds to drain work on shutdown. Override them with `--poll-seconds`, `--lease-seconds` and `--shutdown-seconds`. Use `--retry-base-seconds`, `--retry-max-seconds` and `--retry-jitter-fraction` to set bounded backoff. Ctrl+C or SIGTERM stops new polling and drains existing work. After a forced exit, outstanding claims remain recoverable by expiry. For a container, use the same module command with an explicitly mounted private root owned or readable by UID 10001. The API process does not launch this worker.

Run `python -m scripts.benchmark_ingestion` with the local OCR setup for a disposable offline benchmark. In an isolated Compose test network use `python -m scripts.benchmark_ingestion --database-service`. See the [job lifecycle and retry policy](../architecture/09-ingestion-worker-and-job-lifecycle.md).

## Phase 2 evaluation

Use `python -m pytest --database --require-database --cov=bankintel --cov-fail-under=90 --cov-report=term-missing -rs` to run the existing manifest, persistence, migration and worker checks. Run the native and OCR evaluation commands above separately to retain the quality counts. For an uncached container check, run `docker build --no-cache --progress plain --tag bankintel-ai:task206-clean .` followed by `python -u scripts/validate_container.py --image bankintel-ai:task206-clean --skip-build`. A package hash mismatch stops acceptance of the failed download. Retry with clean inputs and keep the resulting smoke and offline OCR evidence separate.

The [public evaluation manifest](../../reports/public-document-corpus.json) names the exact approved capture bytes. Confirm permitted local use, acquire and hash the files, and keep the staging and output roots outside Git. Provide a newly migrated scratch PostgreSQL instance with server setting `bankintel.disposable=on`, a separate private artifact root and local English OCR. For a container, use an internal-only database network, a read-only input mount and a non-root worker. Point `BANKINTEL_DB_*` to the disposable service explicitly.

```text
python scripts/evaluate_public_documents.py reports/public-document-corpus.json <private-staging> <private-artifact-root>
```

The evaluator checks for the disposable marker and an empty catalog. It prints operational counts and retains submitted originals and derivatives in the caller's private environment for reviewed retention. Dataset revisions require new fingerprints and source review. See the [public findings and annotation scope](../../reports/real-world-document-evaluation.md).

For Task 207 comparison, first run the recorded Task 206 evaluator and corpus at the baseline revision in a disposable catalog. Keep its private root and PostgreSQL service available. Run the current evaluator against the same verified originals with `--reprocess` to create independent jobs and compare prior runs. The evaluator requires the same accepted manifests. The current corpus declares H.8 table expectations on physical pages 2, 5, 9 and 20. Only a trusted operator may add expectations to a processing request.

`ocr_page_limit` means the fixed per-document allowance was reached. Use an explicit new reviewed request for configuration changes. `ocr_slot_busy` uses existing bounded backoff. A missing OCR executable or English language data is a terminal configuration failure. Retained partial evidence stays available for review. See [the human-review worksheet](../../reports/public-document-human-review.csv) and keep filled reference text and reviewer notes private.

The reviewed native ranges evaluator processes a specific approved original through a serial worker and a marked disposable database. Its one-attempt configuration uses `0006_reviewed_pdf_ranges`. Keep ordinary development database migrations separate from this pilot. Review the sealed run and its restrictions before downstream use. [Reviewed PDF procedure](sbp-data-acquisition.md#reviewed-native-range-extraction)

## Troubleshooting

| Symptom | Diagnostic and recovery |
| --- | --- |
| Compose reports missing `BANKINTEL_DB_PASSWORD` | Confirm the root `.env` exists and contains the key or inject the variable privately. Use `docker compose config --quiet` to validate. |
| PostgreSQL authentication fails | Check host, port, database, role, and OS variable overrides without printing secrets. Try `python -m alembic current` after correction. |
| Volume initialized using different credentials | PostgreSQL applies its initialization variables only to empty storage. Use an authorized database session to rotate the existing role credential, then update local settings and restart the app. Preserve the volume. |
| Port 5433 or 8000 is in use | Identify the listener with `Get-NetTCPConnection -LocalPort 5433,8000 -State Listen` on Windows or `ss -ltn` on Linux. Pick an unused API port with Uvicorn `--port`. For PostgreSQL, align the Compose loopback mapping and `BANKINTEL_DB_PORT` if a local override is needed. |
| Docker daemon unavailable | Start Docker Desktop or the Linux service. Verify `docker info --format '{{.OSType}}'` returns `linux` and inspect `docker context show`. |
| Windows async Psycopg rejects the event loop | Launch Uvicorn with the selector command above. Alembic already selects that loop. |
| Alembic fails | Compare `heads` and `current`, verify the database and migration role, and inspect the failing revision locally. For initial extension creation, use an authorized installer or have an administrator provision pgvector. Preserve data and avoid stamping past an unapplied migration. |
| Required database tests report skips | Run the marked tests with `--database --require-database -rs`. Verify the Linux engine and pinned image. Diagnose the reported skip reason before treating the run as valid. |
| Pinned installation fails | Verify Python 3.11 x64 and pip 26.3, correct platform pins, package registry connectivity, and compatible wheels. Retry in a fresh project venv and retain both constraints flags. |


## Optional CPU embedding validation

Keep model files under the ignored `models/task302` root or a private directory outside the checkout. Use a separate local Python environment for the optional CPU dependencies. Install with the base OS pins and the embedding constraints. The command below uses Linux pins. On Windows substitute `constraints-windows-py311.txt` in both places.

```bash
python -m pip install -c constraints-linux-py311.txt -c constraints-embedding-py311.txt --build-constraint constraints-linux-py311.txt -e '.[dev,embedding]'
python -m pip check
python -m scripts.provision_embedding --model e5 --root models/task302
export BANKINTEL_EMBEDDING_MODEL=e5
export BANKINTEL_MODEL_ROOT="$PWD/models/task302"
python -m pytest tests/embedding_runtime.py -q
python -m scripts.evaluate_embeddings --model e5 --root models/task302 --split held
python -m pip_audit --no-deps -r constraints-embedding-py311.txt
```

In PowerShell set the two `BANKINTEL` variables through `$env:BANKINTEL_EMBEDDING_MODEL` and `$env:BANKINTEL_MODEL_ROOT`. Model and inference tests require explicit provisioning. A missing or corrupt bundle fails with an artifact error. Restore from the exact reviewed revision and SHA-256 manifest. Keep upstream cards and applicable license notices with the verified files.

Use a read-only model mount and a network-disabled container after provisioning. The dedicated image layers optional CPU wheels onto a separately built application image. Mount the repository's `src`, `scripts`, `tests/fixtures` and `configs` read-only for development evaluator runs. The app's installed wheel supplies `bankintel` when code is packaged from the current task.

```bash
docker build -t bankintel-ai:validation .
docker build -f Dockerfile.embedding -t bankintel-ai:embedding .
```

Run the PostgreSQL migrations explicitly. The embedding worker requires existing evidence read access and limited embedding-table read/insert privileges plus permission to update the generation seal. Keep migration ownership separate. Grant downstream access only after selecting explicit, authorized generation IDs. PostgreSQL test downgrades run against a disposable database. Downgrading from `0004_versioned_embeddings` removes embedding metadata and vectors while earlier document history remains available.


## Internal lexical and semantic retrieval

A trusted caller selects an accepted document version, its sealed extraction run and the corresponding published index generation. Construct a `TrustedRetrievalScope` with explicitly permitted access and allowed selections. Pass the plain `SearchQuery` and method configuration separately. The caller establishes resource authorization independently, including for later source resolution.

Use `LexicalIndex.publish` to create a lexical generation for an approved extraction and explicit profile. Lexical search works with `RetrievalService` without a model provider. Semantic search uses the verified E5 provider and an explicit compatible embedding generation. The ranked result carries original evidence, source anchors, and the method's raw score.

To reproduce the evaluation, point the existing database environment settings at a disposable PostgreSQL instance configured with `bankintel.disposable=on`. Set `BANKINTEL_ENVIRONMENT=test`, use a fresh private artifact directory, and apply `0005_lexical_retrieval` with the regular migration command. The evaluator checks the marker before registering synthetic evidence. Use the approved E5 bundle from the model provisioning section.

```bash
python -m scripts.evaluate_retrieval --split dev \
  --model-root models/task302 --artifact-root /tmp/bankintel-retrieval-dev \
  --output /tmp/bankintel-retrieval-dev.json

python -m scripts.evaluate_retrieval --split held --selected-profile english-field \
  --model-root models/task302 --artifact-root /tmp/bankintel-retrieval-held \
  --output /tmp/bankintel-retrieval-held.json
```

Set the held-out profile to the frozen development choice recorded in the report. Use separate disposable databases when comparing storage footprints. The local offline validation used network-disabled containers connected by a shared PostgreSQL Unix socket. Keep four mount categories distinct when running a container, including source/evaluator code, verified model artifacts, synthetic fixtures and the disposable socket. [Retrieval architecture](../architecture/13-retrieval-services.md) · [Evaluation report](../../reports/retrieval-baseline-evaluation.md)

## Internal hybrid retrieval

Reuse a single `RetrievalService` configured with the verified E5 provider. Supply it to `HybridRetrievalService` and pass the trusted candidate selections for both branches. Check branch status and any degraded marker before handing evidence downstream. Concurrent execution requires enough database pool capacity for separate sessions. [Hybrid architecture](../architecture/14-hybrid-retrieval.md)

Use the disposable PostgreSQL settings from the retrieval evaluation above. Save the development result before running the regression holdout. The evaluator reads the selected configuration and judgment fingerprint from the development file.

```bash
python -m scripts.evaluate_hybrid --split dev --model-root models/task302 \
  --artifact-root /tmp/bankintel-hybrid-artifacts --output /tmp/bankintel-hybrid-dev.json
python -m scripts.evaluate_hybrid --split held --selection /tmp/bankintel-hybrid-dev.json \
  --model-root models/task302 --artifact-root /tmp/bankintel-hybrid-artifacts \
  --output /tmp/bankintel-hybrid-held.json
```

Keep evaluation output and verified models in private ignored paths. Preview experiment results, branch depths and resource costs in the [fusion report](../../reports/hybrid-retrieval-evaluation.md).

## Offline cross-encoder validation

Reuse the optional E5 CPU package environment. Provision only reviewed model keys in a private model directory. The operator commands fetch the pinned graph, tokenizer and upstream model card once. The runtime verifies the same bytes on every model initialization.

```bash
python -m scripts.provision_reranker --model minilm-l6 --root models/task305
python -m scripts.provision_reranker --model minilm-l12 --root models/task305
export BANKINTEL_MODEL_ROOT="$PWD/models/task305"
export BANKINTEL_RERANKER=minilm-l6
python -m pytest tests/reranker_runtime.py -q
```

Use the disposable PostgreSQL procedure and the verified E5 bundle above. Save the development selection before running the regression split. Explicit model paths are operator configuration.

```bash
python -m scripts.evaluate_reranking --split dev --model-root models/task305 \
  --embedding-root models/task302 --artifact-root /tmp/bankintel-rerank-artifacts \
  --output /tmp/bankintel-rerank-dev.json
python -m scripts.evaluate_reranking --split held --selection /tmp/bankintel-rerank-dev.json \
  --model-root models/task305 --embedding-root models/task302 \
  --artifact-root /tmp/bankintel-rerank-artifacts --output /tmp/bankintel-rerank-held.json
```

Use read-only model mounts and the isolated PostgreSQL socket procedure for a network-disabled Linux evaluation. [Reranking architecture](../architecture/15-reranking-and-query-understanding.md) · [Evaluation report](../../reports/neural-reranking-evaluation.md)

## Verified local generation runner

Use a provisioned Windows x64 or glibc Linux x64 runner with no GPU requirement. Give one model process up to four CPU threads. Use 4 GiB as the development memory budget for the generation and orchestration process group. Provision outside the inference namespace, preserve model cards and applicable license notices, then verify the private artifacts from the isolated runner.

```bash
python -m scripts.provision_generation --model qwen --root models/task306
python -m scripts.provision_generation --model qwen --root models/task306 --verify-only
export BANKINTEL_GENERATION_ROOT="$PWD/models/task306"
export BANKINTEL_GENERATION_MODEL=qwen
python -m pytest tests/generation_runtime.py -q
```

Repeat with `smollm` for the comparison candidate. A missing variable, missing model or digest mismatch fails the dedicated genuine test. The hosted workflow has no separately provisioned generation job. The release procedure requires genuine generation on both platforms as a separate gate alongside the existing hosted checks.

Use a fresh disposable PostgreSQL database with the existing marker and a verified E5 embedding bundle. Keep result JSON in a private scratch path.

```bash
python -m scripts.evaluate_generation --model qwen --artifact-root /tmp/task306-artifacts \
  --output /tmp/task306-qwen.json
```

Mount the operator's model directory read-only in an isolated Linux container with a shared disposable PostgreSQL Unix socket. On Windows-hosted Docker, stage the pinned GGUF and CPU runtime into disposable native Linux storage before inference, and pass that staged root to the loader for SHA-256 reverification. A Windows bind mount can delay model initialization relative to the runtime deadline. Use a writable executable scratch directory for the extracted binary. Use a local Windows Python process with a disposable loopback PostgreSQL instance. The inference server has a private authenticated loopback listener. [Generation architecture](../architecture/16-rag-generation-and-citations.md)

## Frozen Phase 3 RAG evaluation

Freeze the requests, PDFs and reference judgments before running the candidate. From the repository root with pinned development dependencies, create a fresh ignored artifact directory.

```bash
python -m scripts.final_rag_corpus --out artifacts/task307-replay/holdout
```

Save the printed request and judgment SHA-256 digests, the application commit, the two runner hashes, the resource limits and model configuration. See the [evaluation manifest](../../reports/final-rag-evaluation.md).

Start the disposable PostgreSQL 17 and pgvector test database with `bankintel.disposable=on` and no TCP listener. Share its socket with a Linux application container using `--network none`. Set `BANKINTEL_ENVIRONMENT=test` and point the test database settings at the shared Unix socket. Mount the approved generation and embedding bundles read-only. Stage the native Qwen runtime and model into the container's disposable filesystem on Windows hosts. Mount the emitted `holdout/input` directory at `/input` and a separate private results directory at `/validation`. Mount the application source, migrations, Alembic configuration, model configuration and four required scripts individually. They are `scripts/evaluate_final_rag.py`, `scripts/generation_resources.py`, `scripts/provision_embedding.py`, and `scripts/provision_generation.py`. Keep the `truth` directory and the authoring and scoring scripts outside the inference container. Set `PYTHONPATH=/repo/src` and run from `/repo`.

```bash
mkdir /tmp/staged /tmp/evidence
cp -r /models/task306/runtime /models/task306/qwen /tmp/staged/
python -m alembic upgrade head
python -m scripts.evaluate_final_rag --input /input --artifacts /tmp/evidence \
  --model-root /tmp/staged --embedding-root /models/task302 \
  --output /validation/observed.jsonl --request-sha256 "$REQUEST_SHA"
```

After the inference container exits, compare the holdout hashes with the frozen manifest. Score in the local development environment. The scorer requires one observation per frozen request.

```bash
python -m scripts.score_final_rag --holdout artifacts/task307-replay/holdout \
  --observed artifacts/task307-replay/results/observed.jsonl \
  --output artifacts/task307-replay/metrics.json
```

Retain partial observation files and failed logs under their original run names. Use a new results directory for a replay. Stop the disposable containers after completion and preserve the development database, its volume and existing artifacts. Report kernel and runtime changes when comparing measurements.

### Task 308 regression replay

Use the historical frozen Task 307 request and judgment hashes in the [Task 308 report](../../reports/query-understanding-and-financial-evidence-evaluation.md). Use a new private results directory. Run the same network-disabled inference setup with the Task 308 application. Append `--include-default-ocr` to the `scripts.evaluate_final_rag` invocation. This option verifies that the Public OCR fixture has a published generation before evaluation. Keep the separate truth mount outside the inference container.

```bash
python -m scripts.evaluate_query_preparation --output "$RESULTS/development.json"
python -m scripts.score_final_rag --holdout "$FROZEN/holdout" \
  --observed "$RESULTS/observed.jsonl" --output "$RESULTS/metrics.json" --use-query-plan
python -m scripts.replay_query_controls --requests "$FROZEN/holdout/input/requests.json" \
  --observed "$FROZEN/results-v2/observed.jsonl" --metrics "$FROZEN/metrics.json"
```

The last command uses the historic Task 307 observation and scoring artifacts to replay its 110 recorded controls against the unchanged verifier. Run the existing `scripts.diagnose_generation --prepare-only` command in separate disposable infrastructure for the other 19 controls. Treat the Task 307 replay as regression evidence. [Hosted validation procedure](../../reports/phase-03-rag-validation.md#hosted-ci)


## Task 309 independent Phase 3 re-evaluation

Freeze the application commit, capability boundary, request manifest, PDF digests and separate reference digest before inference. Run with the existing network-disabled disposable PostgreSQL socket procedure. The holdout manifest carries explicit authorized groups and a default group. The runner verifies that every declared eligible document, including the Public OCR target, has an indexed generation before opening the local generator.

```bash
python -m scripts.phase309_corpus --out "$FINAL/holdout"
python -m scripts.evaluate_final_rag --input /input --artifacts /tmp/evidence \
  --model-root /tmp/staged --embedding-root /models/task302 \
  --output /validation/observed.jsonl --request-sha256 "$REQUEST_SHA"
python -m scripts.score_phase309 --holdout "$FINAL/holdout" \
  --observed "$FINAL/replay/observed.jsonl" --output "$FINAL/metrics.json" \
  --judgment-sha256 "$TRUTH_SHA"
```

Stage the two model bundles and migrate the disposable database using the frozen-run procedure above. Mount only application code, required runner files, pinned registries and weights, the `holdout/input` directory and the chosen private results directory. The authoring module, scorer and `holdout/truth` directory stay outside the inference namespace. Verify both manifests and source-code hashes before a retry. Retain the interrupted observations and use new result and disposable database paths.

Run the historical controls in separate disposable infrastructure using the Task 308 recipes. Reuse only the original synthetic anchor preparations for the verifier-only checks. Execute the older 200-case corpus separately as regression evidence. Per-case scoring joins reference anchors after inference. [Independent evaluation](../../reports/phase-03-independent-reevaluation.md) and [acceptance decision](../../reports/phase-03-acceptance-decision.md)


### Synthetic banking data exchange and validation

Run the structured corpus evaluator locally with the existing pinned development dependencies.

```text
python -m scripts.evaluate_banking_data --out artifacts/task401
python -m pytest tests/integration/test_banking_document_evidence.py --database --require-database -q
```

Use a private ignored output path. Keep the generator, seed, schema, manifest and artifact digests together when comparing runs. Use the existing offline English OCR environment for the PostgreSQL evidence test. The database fixture provides disposable PostgreSQL and applies the existing migration chain. The generated artifacts remain subject to explicit export approval. [Validation report](../../reports/banking-domain-data-validation.md)

### Synthetic financial calculations

```text
python -m scripts.evaluate_financial_calculations --measure --output artifacts/task402-summary.json
```

Create the private output directory first if needed. Compare the result digest across environments and keep timing metadata separate. Use `CalculationResult.diagnostic()` for ordinary logs and avoid emitting model dumps, raw excerpts or validation error input details. The detailed audit record is for access-controlled callers. Reverify PDF and dataset operands before granting a snapshot. Task 401C-R source excerpts stay out of further diagnostics. [Calculation report](../../reports/financial-calculation-evaluation.md)

### Regulatory extraction evaluation

```text
python -m scripts.evaluate_regulatory_extraction --split dev
python -m scripts.evaluate_regulatory_extraction --split fresh
```

The first split selects configuration. Freeze the strategy and fixture inventory before the fresh run. The two commands work on fictional evidence offline. PostgreSQL evidence integration uses the existing disposable service. [Regulatory report](../../reports/regulatory-obligation-extraction-evaluation.md)

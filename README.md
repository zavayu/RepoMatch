# RepoMatch

Find open-source projects by what you want to build and the skills you know.

## Run locally

Install **Python 3.12+** and **Node.js 22.13+**, then open a terminal in the repository root.

### 1. Set up Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

On macOS or Linux, use `source .venv/bin/activate` in place of the PowerShell activation command.

### 2. Set the session secret

```sh
python -c "import secrets; print(secrets.token_hex(32))"
```

Create `.env` in the repository root and replace the placeholder with the printed value.

```dotenv
REPOMATCH_AUTH_SECRET=your_generated_key
```

The API requires this secret at startup and creates `src/users.db` automatically for accounts and saved skills.

### 3. Start the API

```sh
python -m repomatch.semantic
python -m repomatch.api
```

The index command downloads the embedding model on first use. Run it once for each dataset you use. You can skip it for BM25-only search. The API listens on `127.0.0.1:8000`.

### 4. Start the frontend

In a second terminal, start from the repository root.

```sh
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints, usually [http://localhost:5173](http://localhost:5173). Leave both terminals running. You can search as a guest or create an account to save skills.

## Optional

- **Use another dataset.** Set `REPOMATCH_DATASET` in `.env` to a local JSONL path relative to the repository root, then repeat step 3. The default is the bundled 30-repository sample.
- **Collect repositories.** Set `GITHUB_TOKEN` in `.env` and run `python -m repomatch collect --snapshot new-sample --limit 30`. Set `REPOMATCH_DATASET=data/snapshots/new-sample/repos.jsonl` to use the result.
- **Try the CLI.** Run `python demo.py` from the repository root. Add `--dataset path/to/repos.jsonl` to use a different snapshot.

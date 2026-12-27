# Tech Trends

## Output language

All text produced by code in this repository must be in English. Apply this rule to new and modified code throughout the repository.

- Write Streamlit labels, help text, notifications, CLI output, Airflow task messages, logs, warnings, and exceptions in English.
- Use English for generated reports, summaries, chart labels, and human-readable text in exported files and API responses.
- Instruct language models to answer in English even when the question or retrieved context is in another language.
- Preserve original source content, direct quotations, identifiers, and URLs when reproducing them verbatim. Write surrounding explanations in English.
- When changing a component that emits text, verify representative output, including error paths. For RAG changes, include a non-English input in the checks.

This rule governs software output. Respond to the developer in their preferred language.

## Code Style

- Write code identifiers, comments, docstrings, and documentation in English.
- Add type hints to Python function parameters and return values. Use Ruff for formatting and linting.

## Architecture

- Keep reusable business logic in `src/tech_trends/`. Import it from both Airflow and Streamlit.
- Keep DAGs focused on scheduling, task dependencies, and orchestration. Avoid duplicating collection, indexing, or retrieval logic.

## Dependency Management

- Use `uv` for local Python environments, dependency changes, and command execution.
- Keep `pyproject.toml` and `uv.lock` in sync. Check that the Astro runtime includes all dependencies used by its tasks.

## Git Workflow

- Use a dedicated branch for each feature and follow Conventional Commits.
- Never push directly to `main` unless the user explicitly requests it.

### Pull Request Descriptions

Write every pull request description in concise English Markdown. Use exactly the four level-two headings below, in this order. Replace all placeholders and use as many bullets as needed. Keep Summary and Impact as short paragraphs.

Report only verified results in Validation. Mention any failed or skipped checks and why. If no checks ran, say so. Use figures specific to the current PR.

```markdown
## Summary

<Explain what the PR accomplishes and why.>

## Changes

- <Describe a concrete change in the imperative mood.>

## Validation

- <Name a check and report its outcome.>

## Impact

<Explain how the change affects users, existing workflows or compatibility. Mention any required action.>
```

## Testing

- Add tests for each new feature and regression tests for bug fixes.
- Before every commit, run `uv run python -m unittest discover -s tests`, `uv run ruff check .`, and `uv run ruff format --check .`. If Ruff is not installed in the project, use `uvx ruff` for the Ruff commands.
- Report failures and any checks that could not run. Validate changes to DAGs in the Astro runtime.

## Security

- Keep secrets, personal identifiers, and machine-specific absolute paths out of version control.
- Use environment variables or a secret manager for credentials. Redact sensitive values from logs and error messages.

## LLM Cost Optimization

- Route requests to the least expensive model that meets the task's quality and privacy requirements.
- Use prompt caching for eligible, frequently repeated prefixes and batch APIs for asynchronous workloads when they reduce cost.

## RAG

- Ground factual answers in retrieved evidence and cite the supporting sources.
- State when evidence is missing or conflicting. Never invent claims or citations.

## Observability

- Log processing volumes, durations, failures, and retry outcomes with enough context to identify the run and task.
- Track model usage and costs where available. Distinguish estimated costs from billed amounts.

## Documentation

- Update affected READMEs and Mermaid diagrams whenever the architecture changes.
- Keep setup steps, configuration examples, and commands consistent with the implementation.

## Cloud & FinOps

- Estimate costs before introducing a paid cloud service. Document the region, expected usage, pricing assumptions, and recurring charges.

## Data Governance

- Keep raw datasets, vector databases, backups, and sensitive files out of Git.
- Check staged changes for generated data and confidential content before committing.

## Long-running processes

- Log progress at regular intervals, including completed items, remaining items, throughput and estimated completion time.
- Ensure interrupted processes can resume without recomputing previously completed work.

## Data Protection

- Never delete, reset or rebuild an existing vector database without explicit user approval.
- Preserve existing embeddings whenever compatible.
- Prefer incremental updates over full refreshes.

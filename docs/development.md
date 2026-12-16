# Development

This section describes how to set up a development environment and how to contribute to `DetectMateService`.

!!! note

    Read the [Contribution Guide](contribution.md) to follow and understand the development workflow.


## Set up a development environment

For development we recommend using [uv](https://docs.astral.sh/uv/). You can install all optional dependencies:

```bash title="Sync dependencies"
uv sync --dev
```

*Please note that this step is not necessary. `uv run --dev` will automatically download all dependencies.*


## Use prek to run code checks

Every code contributor must use [`prek`](https://github.com/j178/prek) to run basic checks at commit time.
`prek` is configured via the existing `.pre-commit-config.yaml`
and is installed as part of the `dev` dependency group. To ensure pre-commit hooks run before each commit, run:

```bash title="Install PreCommit"
uv run prek install
```

To run the checks manually, you can execute:

```bash title="Run PreCommit"
uv run prek run -a
```

## Add tests and run pytest

To run the tests, run the following command:

```bash title="Run Pytests"
uv run --dev pytest
```

### Cross-repo checks

Every pull request runs the Ecosystem check from
[DetectMateWorkspace](https://github.com/ait-detectmate/DetectMateWorkspace). It tests the
PR's Service commit together with DetectMateLibrary and DetectMatePerformance at their last
known-good commits, using the cross-repo tests in DetectMateWorkspace.

If your change needs an open PR in another DetectMate repo, add a line to the PR description,
so the check tests the two PRs together:

```text title="Pair two PRs"
Depends-On: ait-detectmate/<Repo>#<number>
```

To run the same tests locally, clone DetectMateWorkspace and follow its README; the main
command is `uv run ws suite fast`.

The integration tests that run DetectMateLibrary components inside the Service are in
DetectMateWorkspace's `tests/fast/`. Add new ones there; see its README section
[Where tests go](https://github.com/ait-detectmate/DetectMateWorkspace#where-tests-go).

## Hot-reloading the Docker Compose stack

`docker-compose.hotreload.yml` is an overlay for the stack from
[Docker Compose reference](docker-compose.md): it bind-mounts `./src` into
`parser`, `detector`, and `detector-rule`, and wraps each service's command
in [`watchfiles`](https://watchfiles.helpmanual.io/) (already installed as a
transitive dependency of `uvicorn[standard]`), which restarts the process
whenever a `.py` file under `src/` changes. `uv sync` already installs
`detectmateservice` in editable mode, the restarted process picks up
edits immediately without a rebuild.

```bash title="Run Docker"
docker compose -f docker-compose.yml -f docker-compose.hotreload.yml up --build
```

Restarting resets in-memory state (e.g. `NewValueDetector`'s learned
values) unless persistence with `auto_load` is configured — see
[Persistency Endpoints](configuration.md#persistency-endpoints).

## Developing against a local DetectMateLibrary checkout

`docker-compose.library-source.yml.example` is a template overlay that
installs `detectmatelibrary` from a local source checkout instead of PyPI,
for the `parser`, `detector` and `detector-rule` services. Copy it to `docker-compose.library-source.yml`
(gitignored, so your local path never ends up in version control) and point
the volume at your checkout:

```bash title="Developing agians a local DetectMateLibrary"
cp docker-compose.library-source.yml.example docker-compose.library-source.yml
# edit the volume path in docker-compose.library-source.yml, then:
docker compose -f docker-compose.yml -f docker-compose.library-source.yml up --build
```

To run the Service against a local Library without Docker, use a
[DetectMateWorkspace](https://github.com/ait-detectmate/DetectMateWorkspace) clone. Its `env/`
project installs the clones of all DetectMate repos inside it editable and overrides the
Library pin, so `uv run --project env detectmate --settings <settings.yaml>`, run from the
DetectMateWorkspace folder, uses your Library checkout.

## TLS between parser and detector

`docker-compose.tls.yml` is an overlay that switches the parser → detector
link from IPC to `tls+tcp`, leaving the rest of the stack unchanged. Generate
a throwaway CA + server certificate once before first use:

```bash title="CA + server certificate"
bash scripts/gen_tls_certs.sh
```

Then start the stack with the overlay applied:

```bash title="Start Docker with certificate"
docker compose -f docker-compose.yml -f docker-compose.tls.yml up --build
```

See the comments in `docker-compose.tls.yml` for how to verify the
connection is actually encrypted with `openssl s_client`.

## Updating the DetectMateLibrary version

[DetectMateLibrary](https://github.com/ait-detectmate/DetectMateLibrary) ships optional
extras (`llm`, `dataframes`, `polars-rtcompat`) that the service passes through in
`pyproject.toml`. The version is pinned in one place:
`detectmatelibrary==X.Y.Z` entry in `dependencies`. The `llm`/`dataframes`/
`polars-rtcompat` extras deliberately reference `detectmatelibrary[extra]` with no
version of their own.
1. Update the single `detectmatelibrary==X.Y.Z` pin in `pyproject.toml`.
2. Run `uv lock` to regenerate `uv.lock`.
3. Run `uv sync --extra full && uv run --dev pytest` to confirm every extra still resolves and installs correctly.
4. Run `uv run python scripts/gen_component_links.py` so the component tables in the docs match the new version.

## Regenerating the component tables

The parser and detector tables in [Component configuration](configuration.md#library-component-reference)
are generated, not written by hand:

```bash title="Regenerating the component tables"
uv run python scripts/gen_component_links.py           # rewrite the tables
uv run python scripts/gen_component_links.py --check    # exit 1 if they are out of date
```

The entries are whatever the published DetectMateLibrary documentation lists under its
`parsers/` and `detectors/` sections, read from its `sitemap.xml`, and each one is named by
the headline of its page. A component that gets a page in the library therefore appears here
on the next run without anyone editing markdown. The script only rewrites the text between
the `<!-- Start parsers -->` / `<!-- End parsers -->` and `<!-- Start detectors -->` / `<!-- End detectors -->` markers. The docs workflow runs it
before publishing, so the published tables stay current even between library bumps.



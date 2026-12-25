# InvariantGuard

InvariantGuard verifies PostgreSQL state-modifying actions against declared
pre/post-state invariants before allowing real execution. The static analyzer
may only prove `satisfied`; every case it cannot prove safe falls back to an
isolated `SERIALIZABLE` shadow transaction that is always rolled back.

## Reproducible setup

```bash
cp .env.example .env
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps -e .
docker compose up -d --wait postgres
python scripts/smoke_db.py
pytest -q
```

The pinned image is `postgres:16.4-bookworm`. If Docker Desktop cannot reach
Docker Hub, configure its proxy/registry mirror, or load the exact image from
an offline tarball:

```bash
docker load --input postgres-16.4-bookworm.tar
docker compose up -d --wait postgres
```

For an internal mirror containing the same immutable tag, set
`POSTGRES_IMAGE` in `.env` to that mirror's fully qualified image name. Do not
substitute a different PostgreSQL major/minor version for a benchmark run.

The notebooks under `notebooks/` are the primary handoff. Run them in numeric
order. Every notebook executes the preceding milestone's tests before doing
new work. Notebooks contain no stored experiment outputs.

GPU hardware is not used: the verifier is CPU- and PostgreSQL-I/O-bound. An
RTX GPU only matters if the optional LLM self-evaluation baseline is pointed
at a separately hosted local model.

## Safety boundary

Only database calls routed through `invariantguard.connection_proxy` receive
the verification guarantee. Unsupported or malformed write actions fail
closed. Shadow execution must use the disposable fixture or a configured
verification target; the included development database is recreated from the
versioned fixture on every container start.

## Benchmark status

`datasets/ig_bench/candidates/` contains generated v2 candidate records across
three fixtures and seven PostgreSQL operation families. It is not a release.
The v2 release requires an independent committed oracle, two blinded human
annotations with distinct timestamps and notes, non-zero disagreements,
adjudication where needed, Cohen's kappa, oracle agreement, and fixture
checksums. The release command enforces those gates.

The certified-bound provider is configured in `config/bounds.yaml`. Optimizer
estimates are always marked uncertified; only a valid certificate snapshot or
an exact scan can support a static `satisfied` verdict. A stale certificate
fails closed to shadow execution.

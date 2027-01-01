# Regimes Rust workspace

The Rust workspace runs alongside the existing Python research project. It currently
provides a local stdio MCP server and reusable research functions. It is not yet
the complete cloud deployment described in the approved plan.

## Development

Place the Statsaas checkouts in `/home/con/repos/statsaas` when this repository
is at `/home/con/repos/quantfin/regimes`, or preserve the equivalent relative
layout. The active path dependencies are numkit and hypotest.

```sh
cargo test --workspace --locked
cargo clippy --workspace --locked --all-targets -- -D warnings
cargo run --locked -p regimes-mcp
```

The MCP server speaks JSON-RPC over stdio. It exposes discovery, historical
filtering, conditional linear fitting, covariance, exposure geometry and
allocation of supplied estimates. It never places trades.

## Methods and limitations

Historical filtering uses equal weights for completed episodes and excludes
unknown or future availability. Callers must supply comparable return periods.
Conditional fitting uses ordinary least squares with an intercept and rejects
numerically redundant columns. It does not perform out-of-sample validation.
Exposure similarity uses the supplied covariance matrix and a relative
eigenvalue cutoff of 1e-10. Zero variance directions have undefined similarity.
Allocation uses an illustrative uncertainty discount and processes clusters
in input order. It is not a portfolio optimizer. Calibrate the penalty and
replace sequential sizing before relying on it for investment decisions.

## Remaining roadmap

- Implement source onboarding, versioned datasets and the congressional data
  adapter, including point-in-time availability and benchmark coverage.
- Implement durable owner-scoped PostgreSQL history, job checkpoints, cancellation
  and recovery, with Cloud Storage for artifacts and encrypted off-site backups.
- Add validated cluster discovery and construction, temporal validation,
  security screening and replication, and constrained portfolio optimization.
- Implement authenticated HTTP MCP, Google OAuth, Cloud Run and Cloud Run Jobs
  deployment, Cloud SQL and Cloud Storage infrastructure.
- Verify ChatGPT Plus write operations and cross-chat retrieval in the live
  deployment. Verify restore and account isolation before production use.

No provider data is included. Existing local snapshots remain untouched.

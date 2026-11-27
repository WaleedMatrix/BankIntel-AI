# Technical debt register

Target phases are planning assignments. See the [roadmap](roadmap.md) and [foundation validation](../reports/phase-01-foundation-validation.md).

| ID | Limitation | Severity | Impact | Proposed remediation | Target | Status |
| --- | --- | --- | --- | --- | --- | --- |
| TD-01 | Platform constraints omit artifact hashes | Medium | Version pins alone leave artifact variation and integrity risk | Adopt hash-verified artifact resolution per platform and verify build inputs | 10 | Open |
| TD-02 | Container OS and bundled native libraries fall outside Python dependency audits | High | Vulnerable system components can pass CI | Generate an SBOM, scan runtime layers and define remediation gates | 10 | Open |
| TD-03 | Runtime configuration supports environment credentials without managed rotation | High | Production secret lifecycle and access remain unverified | Integrate a managed secret store and exercise rotation | 10 | Open |
| TD-04 | Hosted branch protection | High | CI success alone does not enforce merge gates | Enable repository plan support and require reviewed changes and all five CI checks | 1 follow-up | GitHub reports `main` unprotected. Rules and protection detail endpoints returned HTTP 403 for repository plan eligibility |
| TD-05 | Production database privilege model | High | Safety depends on operator grants. Smoke test verifies a split role only in disposable infrastructure | Define runtime and migration privileges, administrator extension provisioning and tested denied operations | 7, 10 | Partial |
| TD-06 | Coordinated PostgreSQL and artifact backup and recovery absent | High | Persistent data loss and unverified recovery time | Define objectives and run encrypted backup and restore drills | 10 | Open |
| TD-07 | Readiness probes connectivity independently of migration compatibility | Medium | Reachable database may have an incompatible revision | Gate deployment with explicit revision verification and define compatibility rules before schema-dependent routes | 2 | Partial |
| TD-08 | API authentication and authorization absent | High | Public health surface only. Adding protected endpoints requires authorization first | Validate principal identity and test resource authorization before accepting protected workflows | 2, 7 | Planned |
| TD-09 | Production banking compliance certification absent | High | Portfolio evidence cannot establish regulatory readiness | Obtain independent assessment if a regulated deployment becomes an objective | Outside portfolio scope | Unassessed |
| TD-10 | API version and log-level settings are validated but are unused in routing and server logging | Low | Configuration can imply behavior the runtime does not implement | Define routing and logging semantics with the first relevant workflows | 2, 8 | Open |
| TD-11 | No general TLS, abuse controls or production telemetry deployment | High | External exposure could leak information or exhaust shared resources | Specify network boundary, transport policy and limits before cloud exposure. Add metrics as modules ship | 2, 7–8, 10 | Planned |
| TD-12 | Hosted matrix runs the full PostgreSQL suite only on Linux | Medium | Windows DB regressions rely on manual full-suite checks | Evaluate a dedicated Windows database validation path and document its operating cost | 2 | Open |
| TD-13 | Local artifact reconciliation is manual | High | Files left after crashes can consume space. Unsafe cleanup could delete in-flight or referenced data. | Coordinate backups, maintenance windows and authorized retention. Exercise restore and reconciliation drills. | 7, 10 | Open |
| TD-14 | Evidence selection remains an internal policy boundary | Medium | Declared applicability and unresolved extraction conflicts need independent review. | Add explicit audited decisions before publishing evidence to downstream users. | 7 | Planned |

# Documentation

Single-owner documentation map for `statelog`.

| File | Scope |
| --- | --- |
| [README.md](../README.md) | Package overview, quick start, public-surface summary, 0.3.0 migration note |
| [CONTEXT.md](../CONTEXT.md) | Domain glossary and retired-term vocabulary |
| [usage.md](usage.md) | Public caller API, configuration, `DataRouter`, `AnsiStreamHandler`, `StateFormatter` |
| [testing.md](testing.md) | Layered test runner, static gates, test layout, test-writing conventions |
| [performance.md](performance.md) | State-read/update complexity model and benchmark commands |
| [adr/0001-logging-adapter-and-records.md](adr/0001-logging-adapter-and-records.md) | Logging adapter, `log_state` grammar, `StateRecord`, `StateFormatter` |
| [adr/0002-series-library-and-identity.md](adr/0002-series-library-and-identity.md) | `SeriesId`/`ATag` identity, `SeriesLibrary` locking, creation rollback, `drop` |
| [adr/0003-stateful-series-and-float-maintainers.md](adr/0003-stateful-series-and-float-maintainers.md) | `StatefulSeries`/`StateMaintainer` protocols, `WindowedFloatingSeries`, maintainers |
| [adr/0004-level-palette.md](adr/0004-level-palette.md) | `BuiltinLevelPalette` level resolution and ANSI formatting |
| [agents/domain.md](agents/domain.md) | Agent instructions for domain glossary and ADR checks |
| [agents/issue-tracker.md](agents/issue-tracker.md) | Local `.scratch/` issue-tracker conventions |
| [agents/triage-labels.md](agents/triage-labels.md) | Canonical triage label mapping |

## Documentation rules

1. **Current truth only**: Document only shipped behavior in `src/statelog/`. Do not add chronological amendment logs, superseded designs, or unshipped proposals; git owns history and `.scratch/` owns open work.
2. **One owner per fact**: Put each detail in its designated file above and link to it instead of duplicating prose across files.
3. **No volatile counts**: Never hardcode test counts, test file counts, or coverage statement counts.

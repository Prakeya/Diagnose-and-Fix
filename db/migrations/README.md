# Database Migrations

Per `docs/work_plan.md` Sections 4 and 9:

- **Role 1** owns migrations for `runs` and `answers` (live results only).
- **Role 2** owns migrations for `suites`, `cases`, `diagnoses`, `arm_results`, `checks`, and `fix_map`.
- **Role 3** owns no tables.
- **Role 4** owns Docker Compose and `scripts/seed_db.py` (which applies these migrations and invokes Role 2's import scripts), and does not define tables of its own.

## Naming Convention

Use zero-padded numeric prefixes so two teammates never collide:

```text
001_role2_suites_and_cases.sql
002_role1_runs_and_answers.sql
003_role2_arm_results_checks_diagnoses.sql
```

Migrations must be idempotent (`CREATE TABLE IF NOT EXISTS ...`) so `scripts/seed_db.py` can be re-run safely. Announce new migration numbers in the team chat before opening a PR.

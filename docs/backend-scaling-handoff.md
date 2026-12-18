# Production storage handoff

BuildPlay uses the Firestore query store in the default database, namespace
`production_v3`. Keep the private configuration, including
`allow_default_database_query`, intact. A local install defaults to a JSON file.

- Read the [storage contract](scaling-storage.md) for indexes, paginated reads,
  durable jobs and maintenance. Preserve translation memory when exporting or
  recovering data.
- Use [match kinds and cloud saves](match-kinds.md) for access controls,
  spectator views, offline work and recovery.
- Preserve [recruitment history](recruitment-history.md) and
  [campaign attribution](ab-experiments.md) independently of the Portal UI.
- Run privileged operations through the [VM listener](../README.md#vm-loopback-listener).
  Keep exports and backup files private. Restore from Firestore backups or
  a verified namespace export. The old snapshot backend is retired.

Keep synthetic data in a separate test database. Do not increase the test
allowance or run paid load tests without authorization. Capacity at ten million
users, one billion matches and one hundred thousand games remains unverified.

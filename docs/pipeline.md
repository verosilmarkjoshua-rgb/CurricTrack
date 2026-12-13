# Grade-history processing pipeline

```mermaid
flowchart LR
 A[Acquire: uploaded CSV] --> B[Validate: schema, status, grade range]
 B -->|valid rows| C[Clean: normalize and deduplicate with sets]
 B -->|invalid rows| R[Rejected rows with reason]
 C --> D[Process: apply 1.00–3.00 passing rule]
 D --> E[(SQLite: enrollments + pipeline logs)]
 E --> F[Serve: Flask REST API]
 F --> G[Role dashboards + printable advising sheet]
```

1. **Acquire** reads the CSV upload.
2. **Validate** checks required fields, allowed status and grade range; rejected rows retain a reason.
3. **Clean** trims text, normalizes status and removes duplicate student-subject-term records using a set.
4. **Process** identifies passing completed grades.
5. **Store** inserts valid student grade records into SQLite with parameterized queries.
6. **Serve** exposes the updated records to the Flask pages and REST API.

Each stage logs status, input/output counts and duration in `pipeline_stage_logs`.

# ELEC4 demonstration and defense guide

## Suggested 10–15 minute presentation
1. **Problem and users (1–2 min):** irregular enrollment can happen when prerequisites are not checked against grade history. Introduce student, adviser and program chair roles.
2. **Architecture and pipeline (2 min):** open `/architecture` and `/pipeline`; explain Acquire → Validate → Clean → Process → Store → Serve.
3. **Live workflow (4–5 min):** sign in as a student, show checklist and eligible subjects; sign in as adviser, open a student, import CSV, inspect rejected rows and print an advising sheet; show the program-chair subject management/API path.
4. **Tests and local run (1–2 min):** run `pip list`, `python -m unittest discover -s tests -v`, `python -m pipeline.run` only after database seed, and `python app.py`.
5. **UI review and repository (1–2 min):** show genuine before/after screenshots, comparison evidence, README, contributors and real pull requests.

## Practice questions
- **Why is 3.00 passing?** The project rule uses the institution's lower-is-better scale: a numeric grade greater than zero and less than or equal to 3.00 passes.
- **How is eligibility determined?** Collect passed subject codes in a set. A subject is eligible when all prerequisite codes are members of that set and it is not already completed or active.
- **Where is recursion?** `PrerequisiteResolver.dependency_tree()` recursively walks prerequisite dependencies. It uses a visited set as its base/loop guard.
- **Where are inheritance and polymorphism?** `PipelineStage` defines the stage interface; concrete stages override `process()`.
- **Why parameterized SQL?** `?` placeholders keep data separate from SQL text and reduce SQL injection risk.
- **What if the holiday API is down?** The request has a timeout; `HolidayServiceError` is caught by the calendar route and a friendly fallback is displayed. Results are cached by year.
- **Are grades manually entered by advisers?** No. Advisers import official grade-history CSV files. The pipeline validates, cleans, processes and stores those records.
- **Is the 24-unit limit official?** No. It is a configurable demo default; replace it with the institution's approved unit-load policy before real use.
- **Does a generated advising sheet approve enrollment?** No. It is an advising aid; final enrollment remains subject to official institutional approval.

Every member should rehearse the entire application and explain code they did not personally write. Replace all demo records with approved curriculum data only when authorized.

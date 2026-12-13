# 013 traceability (Addendum 2026-12-10)

Requirements 1–9 are traced in `tasks.md`; this file maps the 2026-12-10 addendum (Req 10–13) from review finding to code and test.

| Req | Review finding | Code | Test |
|---|---|---|---|
| 10.1–10.4 | MEDIUM `/resume` self-approval | `patterns/hitl/src/patterns_hitl/auth.py`, `app.py` (`_handle_resume`, `_principal`), `store.py` (`SessionRecord.requester`), `harness.py` (`start(requester=)`) | `patterns/hitl/tests/unit/test_requester_approver_separation.py` |
| 10.5 | (audit of 10.1) | `audit.py` (`approver`, `requester`) | `test_requester_approver_separation.py::test_audit_event_records_approver_and_requester` |
| 11.1–11.6 | MEDIUM `SessionStore` unbounded | `store.py` (`SessionStore`), `settings.py` | `test_requester_approver_separation.py` (store tests), `test_consumption.py`, `test_store.py` |
| 12.1, 12.2 | MEDIUM HITL prompt unbounded; hardening `Decision.message` | `app.py` (`_handle_run`, `Decision`), `settings.py` | `test_requester_approver_separation.py` |
| 12.3, 12.4 | MEDIUM SSE query unbounded; LOW SSE error leak | `patterns/sse/src/patterns_sse/app.py` | `patterns/sse/tests/unit/test_error_termination.py` |
| 13.1–13.3 | LOW `HitlHarness` empty `HitlDeps` | `harness.py` (`deps_factory`, taint restore), `store.py` (`tainted`) | `test_requester_approver_separation.py::test_deps_factory_wires_...` |

Source: [security review](../../security-review/2026-12-10/security-review.md).

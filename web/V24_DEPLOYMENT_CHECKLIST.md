# V24 Deployment / Final Integration Gate Checklist

This is an operator checklist, not an assertion that the system is deployed.

- [ ] Clone latest original `hemant7311/altron` repository; inspect actual source and dependencies.
- [ ] Back up data, OAuth tokens, and existing YouTube integration in private storage.
- [ ] Fix GitHub app write 403, create development branch, compare and merge safely.
- [ ] Install independent security scanning, dependency vulnerability scanning, and secret scanning.
- [ ] Configure domain, valid TLS certificate and trusted reverse proxy; make the app reachable only through that proxy.
- [ ] Generate unique owner setup token; remove after setup and rotate secrets as needed.
- [ ] Pass `python -m altron_web.preflight --strict` on target host/container.
- [ ] Run authenticated frontend tests in actual Chrome/Firefox/mobile browsers; keyboard and screen reader check.
- [ ] Confirm database backup and recovery in staging (including user-generated content and media, which SQLite backup alone does not include).
- [ ] Configure a real alerting destination for worker failures and disk pressure; avoid exporting message contents to logs.
- [ ] Confirm third-party platform API account permissions, rate limits and allowed automated actions.
- [ ] Live verification: job discovery, application receipts, YouTube upload, Instagram/Facebook publishing, WhatsApp/email, Google Calendar.
- [ ] Verify source provenance, message approvals, and prevention of duplicate side effects.
- [ ] Load/stress testing, production security assessment and incident/rollback plan.
- [ ] Publish a release only after all blockers are resolved; never claim end-to-end completion on local mock tests.

## V25 additional gates

- [ ] Supply a local checkout of `hemant7311/altron`, run `python -m altron_web.integration_audit --original /path/to/clone`, inspect mismatches and test a development branch without overwriting working YouTube code.
- [ ] On a staging snapshot, run `python -m altron_web.recovery_drill --database /path/to/private/control_center.sqlite3`; independently back up and restore media, tokens and configuration.
- [ ] Test dashboard external links, login/CSRF/origin/logout in Chrome, Firefox and mobile devices; local HTTP smoke is not visual QA.
- [ ] Resolve original repository merge, GitHub access, live provider verification and independent security audit before calling ALTRON production-ready.

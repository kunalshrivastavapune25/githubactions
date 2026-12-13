Now the code changes. First the check register's short names, so `"check_ids": ["waf"]` works.

Now I'll update the tests that expected console links, and point them at the moved trigger functions.

Code and tests are done: all 6 suites pass, including the new `test_routing.py`. Real botocore signs the links correctly. The LLD now has a **Release 2026-12-13.1** section with a four-part diagram, the pre-signed link logic and its IAM caveats, a sample email, the routing schema, the SNS proof and the FinOps governance matrix. I've also brought the older sections up to date. Next I'm updating the 15-minute deck.

Release 2026-12-13.1 is finished and tested. All 6 test suites pass (316 checks, including the new `test_routing.py`). A 100-account run with real botocore peaked at 121 MB.

**What changed in the code** (in `ops-monitor-release-2026-12-13.1.zip`, under `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/`):
- **`opsmon.py`** (scheduler and triggers): the trigger code moved here. A report or event now runs every check in its `categories` plus every check in its `check_ids`.
- **`report.py`** (report generator): saves the copies to S3, signs the time-bound links, and adds a footer line saying how long they work.
- **`config.py`**: now holds configuration only.
- **`state.py`**: no longer saves the report copies.
- **`checks/__init__.py`** and **`checks/waf_amr.py`**: add short names, so `"waf"` works.
- **`settings.json`**: has the new `report_links` section and renamed team reports.
- **The other 18 files**: only the VERSION line changed. The notification engine stays in `notify.py`, unchanged.

**`settings.json` replaces yours**, so copy your exceptions and real addresses across. The team reports are now `waf_team` (WAF check only), `finops_team`, `ops_team`, `security_team` and `management`. The old names `checks` and `recipients` still work.

**Pipelines:**
1. "CloudFormation Stack using S3 as required": run with deploy=no, then deploy=yes.
2. "ops-monitor-run-now", for example with `{"source":"on-demand","emails":["<you>"],"check_ids":["waf"]}`.

You don't need to run the reader-role StackSet.

**Link expiry is the one thing to know.** A link signed by a role stops working when the role's session ends, even if it was given a longer expiry. AWS also warns that the Lambda execution role's credentials don't always follow the role's session duration settings. Signing through a second role assumed from the Lambda doesn't help either, because that caps the session at one hour. So with today's setup the links will usually work for hours, not 7 days, and the email says so.

Only an IAM user's key gives the full 7 days. That's the optional `signing_secret`, and it would need:
- an IAM user that can only `s3:GetObject` on `reports/*`
- a Secrets Manager secret holding its key
- `secretsmanager:GetSecretValue` on that secret for the Lambda role

Either way the bucket stays private. Links will also fail if the bucket policy only allows a VPC endpoint or set IP ranges.

**SNS check:** nothing in the code calls unsubscribe, and the test version of SNS fails any test that does. Changing NOTIFY_EMAIL, the team reports, and on-demand `emails` plus `check_ids` all reach only the addresses named. The Lambda role still has an `sns:Unsubscribe` permission from v4; nothing uses it, so you can drop it at the next role change.

**LLD:** it has a new "Release 2026-12-13.1" section, and the older sections are updated to match. The section covers:

- a diagram of the four parts
- how the links are made, and the IAM expiry limits
- the sample email's header and footer
- the routing settings, and the SNS proof
- the FinOps governance plan: tagging, budgets and anomalies, Savings Plans and RIs, rightsizing and storage, data transfer/NAT and unit economics

**Deck:** still about 15 minutes; the speaker notes add up to exactly 15.
- **New slides:** "One Lambda, four parts" (slide 3) and "Safe by design: private and time-bound" (slide 9).
- **Reworked:** "FinOps roadmap: five areas to govern spend" (slide 7).
- **Updated:** the team reports table and the demo, plus a new backup slide on how long a report link works.

The files are `ops-monitor-release-2026-12-13.1.zip`, `ops-monitor-tests-2026-12-13.1.zip`, `Ops-Monitor-Management-15min.pptx`, `ops-monitor-sample-email.txt` and `sample-email-snippet.txt`.

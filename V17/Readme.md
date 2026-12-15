Adding the "patched in last 35 days" figure to the patching scan. Now updating the old tests that don't know about it.

Now add a dedicated test, then run everything.

Package 14.5.

Release 14.5 adds the patched-in-35-days figure to BAU Scan 02. All 7 test suites pass, including from a fresh unzip. It has not been run against your real accounts.

**What you get**
- **Highlight:** the executive summary line now reads "EC2 Patching: Infrastructure OU 39/47, Workload 35/49 OK; patched in last 35d: 46/46 nodes; …". The sample email shows 46/46, but that figure comes from fake test data.
- **Summary row:** the patching summary has a new row, "Patched in last 35 days: N of M managed nodes (x%)".
- **Problem nodes:** a managed node with no patch install in 35 days is reported as an issue: "no patch install in the last 35 days (last on …): it follows no patch schedule, or its patching fails". It is also counted in the new "No install in N days" part of the breakdown, which comes with its own recommended action.
- **Setting:** `patch-compliance.max_days_since_patch` in `settings.json` is 35 by default. Set it to 0 to switch the check off.

Be aware of these before you deploy:
- **How "patched" is read:** the date comes from `LastNoRebootInstallOperationTime` in Patch Manager, or from the last operation when that was an install. A scan alone does not count as a patch.
- **Issue count:** a node with no install in 35 days now adds an issue, so your patching issue count may rise on the first run. Those are the nodes you described, outside every tag and schedule.
- **Nodes with no patch data:** they are listed once, as "no patch data". They count as not patched in the figure but get no second issue.
- **Workload accounts:** the 35-day figure covers the Infrastructure OU only. The Workload accounts are still counted as before, without it.
- **Deploy:** same as before. Unzip over the repo, commit the `lambda/` folder, and run the "CloudFormation Stack using S3 as required" pipeline.



Working on your cosmetic list: Infra/Workload labels in the summary, a short "how each scan reads" line, per-scan account setting, and a shorter email body. Coding and testing now.

Core changes are in. Fixing the old tests that hard-code section numbers, then I'll add new tests, build the sample email and package release 14.4.

Rewrite this test for the new shipped scope and add the new-feature tests.

Now add a test for the "how each scan reads" section and summary mode, bump version, build the sample.

Add a short test for section 2 content, bump versions, and build the sample.

Sample text is written; the PNG step just needs updated markers (images are optional).

Release 14.4 is ready. All 7 test suites pass (also from a fresh unzip), but I haven't run it against your real accounts.

**What changed**
- **Infra label:** the backup and patching highlights now say "Infrastructure OU 136/138, Workload 24/24 jobs". Patching reads the same way.
- **Security scans 1 to 7:** they scan only the Infrastructure OU. They already did, and each one is now pinned in `scan_scope` as well. The sample email shows "5/5 accounts" for each. Scan 8 (CSPM) still reads once from Core Audit.
- **Per-scan accounts:** in `settings.json`, `scan_scope` takes a scan ID (for example `"root-account"`). In a check's own section, use `"accounts"`. Either takes `"all"`, a group name such as `"infrastructure"`, or a list of 12-digit IDs in quotes. A check's own `"accounts"` wins over `scan_scope`, so it is the one to use for a single scan.
- **One-liner per scan:** a new section 2, "How each scan reads", has one line per scan with the AWS command, then `|`, then where it reads. That is either each of N accounts, or the named delegated account such as "121212121212 (Backup_Services)".
- **Shorter email:** `email.details` is now `"summary"`. The email carries only the executive summary, section 2 and the links. The per-scan blocks and the issue lists are in the web page, PDF and text report. The sample email is about 142 lines.

To get the old long email back, set `email.details` to `"none"` (a block per category) or `"all"` (also lists every issue).

**Deploy:** unzip over the repo (the release zip already has the repo path) and commit only the files under `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/`. Then run the "CloudFormation Stack using S3 as required" pipeline for the ops-monitor stack, as in the last release.

**Open question for you:** are Backup_Services (117837574201), Restore Services (899867382346) and Shared Services PRD (356666487118) in the Infrastructure OU? If they are, add their IDs to `account_groups.infrastructure`, and the scans will include them.

I left the "Read centrally" line in the About footer. It now repeats section 2, so I can remove it if you prefer.

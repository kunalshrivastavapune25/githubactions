Release 14.7 is ready in `ops-monitor-lambda-folder-2026-12-16.7.zip`. Missing patches that are just waiting for the node's next scheduled install are no longer reported as problems.

**What changes in the report**
- **Waiting nodes are no longer issues.** A node whose last scheduled install ran and succeeded, with no patch failed, now shows its missing patches as waiting, with the next install date. For sev-02 it would say: "8 missing patch(es) wait for the scheduled install on Fri 18 Dec 04:00 UTC (PatchConfig=slow2; the last install, on 2026-12-11, succeeded)".
- **New figure in the highlight:** the patching line now includes "N waiting for scheduled install".
- **Still reported as issues:**
  - an install that failed
  - an install that was missed, with the date it was due
  - a patch that failed
  - a node with no install schedule

**Two bugs in my earlier releases, now fixed**
- **"Patched in last 35 days" (14.5):** it showed nodes that reboot after patching as "none on record". Patch Manager doesn't keep their install time once the next scan runs, and all your policies use RebootIfNeeded. The install time now comes from the node's install association instead.
- **"Why" line (14.6):** it read the wrong field, so it always said that no patch association targets the node.

**Step 1: reader role (do this first)**
In `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/`, the `PatchCompliance` statement's actions should be:

`ssm:DescribeInstanceInformation, ssm:DescribeInstancePatchStates, ec2:DescribeInstances, ssm:DescribeInstanceAssociationsStatus, ssm:DescribeAssociation, ssm:ListCommandInvocations`

- `ssm:DescribeAssociation` is the only new action. The other two came with 14.6, in case you haven't added them yet.
- Run the "CloudFormation Stack using S3 as required" pipeline for that folder in the management account.
- If the Lambda runs before this is in place, it still works. It adds a note and reports missing patches the way it did before.

**Step 2: Lambda**
- Replace everything in `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/` with the `lambda` folder from the zip (extract it inside `ops-monitor/`).
- Only `checks/patch_compliance.py` really changes. The other files just get the new version number, so replace them all.
- `settings.json` only adds three optional settings with defaults. If you've edited yours since 14.6, keep your version.
- Run the same pipeline for the `ops-monitor` folder, account `Infrastructure-PRD-SecurityInfra`, region `us-east-1`, with your usual stack name.

All 7 test suites pass from a fresh unzip, including new tests for the waiting logic. I also checked the new API calls against the real SSM API definitions using sev-02's actual data. It hasn't run against your accounts yet, so the first real report is the real test.

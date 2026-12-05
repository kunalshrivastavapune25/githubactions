# Today: deploy ops-monitor and get the first report

**Goal for today.** The ops-monitor Lambda runs, when you start it, and emails one report. The report lists what is missing on the WAF side, for example:

- "No email subscription for … (… Firewall Manager policies: …)"
- missing alerts topics
- missing expiry alarms

**Not today.** The WAF setup itself (subscriptions, topics, alarm, metric sharing, IaC export) is Wednesday's work. Today's report is the to-do list for it. Git and the daily schedule can come later too.

Everything below was tested offline with exactly these values. The samples are real output of that test, from a test organization in us-east-1 and eu-west-1.

---

## What went wrong in your screenshot

The StackSet `ops-monitor-reader-stackset` was created on the **StackSets** page with **`ops-monitor.yaml`**, the Lambda template. It is the only file with a `CodeS3Bucket` parameter, which is why the error names it. The Lambda must be deployed **once, in one account**. Only a small read-only role goes to every account, and you don't create that StackSet by hand: a normal stack creates it for you (Task 3).

Nothing was created anywhere: the first stack instance failed on its parameters, and the other 91 were cancelled before they started. Task 1 deletes that StackSet.

**Today you never use the StackSets page to create anything.** You create two normal stacks, both under **CloudFormation → Stacks**:

| File from the zip | What you do with it | Account | Region |
|---|---|---|---|
| `ops-monitor/ops-monitor-reader.yaml` | Only **upload it to S3** (Task 2). You never deploy it yourself. | IMS | us-east-1 |
| `ops-monitor/ops-monitor-reader-stackset.yaml` | **Stacks → Create stack** (Task 3). This stack creates the StackSet `ops-monitor-reader`, which puts the role in every account. | IMS | us-east-1 |
| `ops-monitor/ops-monitor.yaml` | **Stacks → Create stack** (Task 5). This is the Lambda. | security_infra | us-east-1 |
| `ops-monitor/lambda/` | Zipped and uploaded to S3 (Task 4). The Lambda stack reads it. | security_infra | us-east-1 |

---

## Your values (fill these in first)

| What | Value | Where to find it |
|---|---|---|
| IMS account (management account) | `390403857119` | Your screenshot. **Organizations → AWS accounts** shows it as the management account. |
| security_infra account ID | `____________` | Organizations → AWS accounts (the Firewall Manager administrator) |
| Root ID | `r-____` | Organizations → AWS accounts → **Root**, the ID under the name |
| **Region for everything you do today** | **US East (N. Virginia) us-east-1** | Top right of the console, on every page |
| Regions the Lambda checks | `us-east-1,eu-west-1` | Already set in the files |
| Template bucket (in IMS) | `ops-monitor-templates-390403857119` | Created in Task 2 |
| Code bucket (in security_infra) | `ops-monitor-<security_infra ID>` | Created in Task 4 |
| Team email (a distribution list) | `____________` | Used in Task 7 |
| One member account ID, for the first test | `____________` | Any workload account, for example one from your screenshot |

---

## Task 0. Get today's zip (laptop, 5 minutes)

1. Download today's `waf-amr-ops-monitor.zip` and unzip it. Delete older copies, so you can't pick a file from an earlier version.
2. Check that you have today's version:
   - In `ops-monitor/ops-monitor.yaml`, line 3 starts with "ops-monitor Lambda: daily checks across every account, one email report. Deploy this template ONCE".
   - `ops-monitor/lambda/settings.json` has the Regions `us-east-1` and `eu-west-1`:

```json
  "waf-amr": {
    "expiry_warn_days": 60,
    "expiry_alarm_name": "waf-amr-DaysToExpiry",
    "alerts_topic_name": "waf-amr-alerts",
    "alert_regions": ["us-east-1", "eu-west-1"],
    "filter_mode": "none",
    "auto_subscribe": false,
    "alarm_mode": "central",
    "fms_regions": ["us-east-1", "eu-west-1"]
  }
```

**Done when:** both checks are true.

---

## Task 1. Delete the wrong StackSet (IMS, us-east-1, about 15 minutes)

1. Sign in to **IMS (390403857119)** and check the Region: **N. Virginia**.
2. Open **CloudFormation → StackSets** and open **`ops-monitor-reader-stackset`**.
3. Note its deployment targets: open the **Stack instances** tab and note the OU or root ID they were deployed to (the **Organizational unit ID** column). If it isn't shown there, open the **Operations** tab and then the first operation.
4. Choose **Actions → Delete stacks from StackSet**.
5. **Accounts**: **Deploy to organizational units (OUs)**, and enter the same OU or root ID. If the page asks for account numbers instead, paste the account IDs from the **Stack instances** tab. **Specify regions**: add **US East (N. Virginia)** and **Europe (Ireland)**, the two Regions in your screenshot.
6. **Deployment options**:
   - **Maximum concurrent accounts**: Percentage, 100.
   - **Failure tolerance**: Percentage, 100.
   - **Region concurrency**: Parallel.
   - **Retain stacks**: off.
7. Choose **Next**, then **Submit**.
8. On the **Operations** tab, wait until the operation is **SUCCEEDED**. The **Stack instances** tab is then empty.
9. Choose **Actions → Delete StackSet**, and confirm.

The same with CloudShell in IMS, if you prefer (replace `r-xxxx` with the ID from step 3):

```bash
aws cloudformation delete-stack-instances --region us-east-1 --stack-set-name ops-monitor-reader-stackset \
  --deployment-targets OrganizationalUnitIds=r-xxxx --regions us-east-1 eu-west-1 --no-retain-stacks \
  --operation-preferences FailureTolerancePercentage=100,MaxConcurrentPercentage=100,RegionConcurrencyType=PARALLEL
# wait until this shows SUCCEEDED, then:
aws cloudformation list-stack-set-operations --region us-east-1 --stack-set-name ops-monitor-reader-stackset \
  --query "Summaries[0].Status"
aws cloudformation delete-stack-set --region us-east-1 --stack-set-name ops-monitor-reader-stackset
```

**Done when:** `ops-monitor-reader-stackset` is gone from **CloudFormation → StackSets**.

---

## Task 2. Upload the reader template to S3 (IMS, us-east-1, 5 minutes)

1. Still in IMS, us-east-1, open **Amazon S3 → Buckets → Create bucket**.
2. **Bucket type**: General purpose. **Bucket name**: `ops-monitor-templates-390403857119`. Keep every other default, and choose **Create bucket**. If you already have a bucket in IMS for templates, you can use it instead.
3. Open the bucket and choose **Create folder**. Name it `ops-monitor`, then choose **Create folder**.
4. Open the `ops-monitor` folder and choose **Upload → Add files**. Choose **`ops-monitor/ops-monitor-reader.yaml`** from the zip (not `ops-monitor.yaml`), then choose **Upload**.
5. Open the uploaded file and copy its **Object URL**: `https://ops-monitor-templates-390403857119.s3.us-east-1.amazonaws.com/ops-monitor/ops-monitor-reader.yaml`. Copy the one that starts with `https://`, not the **S3 URI** (`s3://...`).

**Done when:** you have the Object URL, and it ends with `ops-monitor-reader.yaml`.

---

## Task 3. Create the reader stack (IMS, us-east-1, 20 to 40 minutes)

1. Still in IMS, us-east-1, open **CloudFormation**. In the left menu, choose **Stacks**, not StackSets.
2. Choose **Create stack → With new resources (standard)**.
3. **Prepare template**: Choose an existing template. **Specify template**: Upload a template file. Choose **`ops-monitor/ops-monitor-reader-stackset.yaml`**, then **Next**.
   - Check: the description shown starts with "Creates the StackSet ops-monitor-reader". If it says "ops-monitor Lambda", you picked the wrong file.
4. **Stack name**: `ops-monitor-reader-stackset`.
5. **Parameters**:

| Parameter | Enter | Note |
|---|---|---|
| **Where the reader role goes** | | |
| `TargetOuIds` | **your root ID, r-xxxx** | From Organizations → AWS accounts → Root. The root covers every account. |
| `CallAs` | keep `SELF` | IMS is the management account. |
| **Who may use it** | | |
| `CentralAccountId` | **`<security_infra ID>`** | Only this account's ops-monitor-lambda role can use the reader role. |
| `LambdaRoleName` | keep `ops-monitor-lambda` |  |
| `ReaderRoleName` | keep `OpsMonitorReader` |  |
| **Member template and extra policies** | | |
| `MemberTemplateUrl` | **the Object URL from Task 2** | Starts with https://, ends with ops-monitor-reader.yaml. |
| `ExtraManagedPolicyArns` | leave empty |  |

6. Choose **Next**. On **Configure stack options**, change nothing and choose **Next**.
7. On **Review and create**, choose **Submit**. If a **Capabilities** box appears, tick it.
8. Wait. The stack shows **CREATE_IN_PROGRESS** until the role is in every account: 25% of the accounts at a time, about 20 to 40 minutes for about 46 accounts. Refresh now and then.

**Done when:**

- [ ] The stack `ops-monitor-reader-stackset` is **CREATE_COMPLETE**.
- [ ] **CloudFormation → StackSets** now shows **`ops-monitor-reader`**, created by the stack. Its **Stack instances** tab has **one row per account, all in us-east-1** (no eu-west-1), and all show **CURRENT**. With 46 accounts, that's 46 rows, not 92.
- [ ] In security_infra, **IAM → Roles** lists **`OpsMonitorReader`**. Sign in there to check.

**If it fails:** open the stack's **Events** tab, find the first **CREATE_FAILED**, and send me its **Status reason**.

---

## Task 4. Code bucket and Lambda zip (security_infra, us-east-1, 10 minutes)

1. Sign in to **security_infra** and check the Region: **N. Virginia**.
2. **Code bucket:** open **Amazon S3 → Create bucket**. **Bucket name**: `ops-monitor-<security_infra ID>`. Keep every default, and choose **Create bucket**.
3. **Open CloudShell:** choose the **CloudShell** icon at the bottom left of the console, and wait for the `$` prompt.
4. **Upload the zip:** choose **Actions → Upload file**, then choose `waf-amr-ops-monitor.zip`, today's version.
5. **Build and copy the Lambda zip.** Paste these lines one at a time, replacing `<security_infra ID>`:

```bash
unzip -o -q waf-amr-ops-monitor.zip
cd waf-amr-ops-monitor
python3 ops-monitor/build_lambda_zip.py
aws s3 cp ops-monitor-lambda.zip s3://ops-monitor-<security_infra ID>/ops-monitor/ops-monitor-lambda-v1.zip
aws s3 ls s3://ops-monitor-<security_infra ID>/ops-monitor/
```

What `build_lambda_zip.py` prints (ignore its second line today; it's for Git later):

```text
Wrote ops-monitor-lambda.zip: 9 files (checks/__init__.py, checks/backup_jobs.py, checks/ebs_unattached.py, checks/iam_unused_policies.py, checks/log_retention.py, checks/patch_compliance.py, checks/waf_amr.py, opsmon.py, settings.json)
S3 key the pipeline would use: ops-monitor/ops-monitor-lambda-aa2d5180adcb7a5e.zip
```

**Done when:** the last command lists `ops-monitor-lambda-v1.zip`, about 25 KB.

---

## Task 5. Create the ops-monitor stack (security_infra, us-east-1, 5 minutes)

1. In security_infra, us-east-1, open **CloudFormation**. In the left menu, choose **Stacks**, not StackSets.
2. Choose **Create stack → With new resources (standard)**. Choose **Upload a template file**, choose **`ops-monitor/ops-monitor.yaml`**, then **Next**.
   - Check: the description starts with "ops-monitor Lambda".
3. **Stack name**: `ops-monitor`.
4. **Parameters**: the console shows them in groups, in this order. Type the **bold** values; leave everything else as the console shows it.

| Parameter | Enter | Note |
|---|---|---|
| **Lambda code (the zip in S3)** | | |
| `CodeS3Bucket` | **`ops-monitor-<security_infra ID>`** | The bucket name only: no s3://, no folder. |
| `CodeS3Key` | **`ops-monitor/ops-monitor-lambda-v1.zip`** | The folder and file name inside the bucket. |
| **Rollout switches: change these step by step** | | |
| `NotifyEmail` | leave empty | Leave it EMPTY now. Task 7 sets it. |
| `ScheduleState` | keep `DISABLED` | No automatic runs. Task 8, optional, sets ENABLED. |
| **What to check** | | |
| `EnabledChecks` | keep `waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention` |  |
| `Regions` | **`us-east-1,eu-west-1`** | Type this; the default is ALL. |
| `AccountIds` | leave empty |  |
| `IncludeManagementAccount` | keep `false` |  |
| **Report** | | |
| `StateBucket` | **`ops-monitor-<security_infra ID>`** | The same bucket as CodeS3Bucket. |
| `StatePrefix` | keep `ops-monitor/` |  |
| `ReportAlways` | keep `true` |  |
| `ReportName` | keep `Ops Monitor` |  |
| `ReportUtcOffset` | keep `+05:30` |  |
| `AutoSubscribe` | keep `true` |  |
| **Schedules (used only when ScheduleState is ENABLED)** | | |
| `ScheduleExpression` | keep `cron(0 6 * * ? *)` |  |
| `ScheduleTimezone` | keep `Asia/Kolkata` |  |
| `ExtraScheduleExpression` | **`cron(0 7 ? * MON *)`** | Type this; the default is empty. Used only once the schedule is on. |
| `ExtraScheduleChecks` | **`iam-unused-policies`** | Type this; the default is empty. |
| **Sign-in and tuning** | | |
| `ReaderRoleName` | keep `OpsMonitorReader` |  |
| `LambdaRoleName` | keep `ops-monitor-lambda` |  |
| `HubRoleArn` | leave empty |  |
| `MaxWorkers` | keep `8` |  |

5. Choose **Next**. On **Configure stack options**, at the bottom under **Capabilities**, tick **I acknowledge that AWS CloudFormation might create IAM resources with custom names**. Choose **Next**.
6. On **Review and create**, choose **Submit**. Wait 1 to 2 minutes.

**Done when:**

- [ ] The stack `ops-monitor` is **CREATE_COMPLETE**.
- [ ] **Lambda** shows the function `ops-monitor`. Under **Configuration → Environment variables**, `NOTIFY_EMAIL` is empty and `REGIONS` is `us-east-1,eu-west-1`.
- [ ] **Amazon EventBridge → Scheduler → Schedules** shows `ops-monitor-daily` and `ops-monitor-extra`, both **Disabled**.
- [ ] **Amazon SNS → Topics → ops-monitor-reports** has no subscriptions.

**If it fails:** the **Events** tab shows the reason. A parameter error now says in plain words what to enter.

---

## Task 6. Test without email (security_infra, Lambda console, about 30 minutes)

**How to run one test.** Repeat these steps for each event in the table:

1. Open **Lambda**, open the function **`ops-monitor`**, then the **Test** tab.
2. Choose **Create new event**. Type the **Event name**, and keep **Event sharing settings** at Private.
3. In **Event JSON**, delete what is there, and paste the event. Replace the account IDs with yours.
4. Choose **Save**, then **Test**.
5. Read **Executing function: succeeded → Details**. The response shows `"checks"` (each check's status), `"errors"` and `"report"` (the full report, one line per item).

| # | Event name | Event JSON | Pass when |
|---|---|---|---|
| 1 | `one-account-ebs` | `{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["<member ID>"], "email": false}` | succeeded, `"errors": []`, status OK or ATTENTION. Proves that the zip, the Lambda role and the sign-in to one account work. |
| 2 | `central-account` | `{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["<security_infra ID>"], "email": false}` | The same. Proves that the central account has its reader role. |
| 3 | `all-accounts-ebs` | `{"source": "console-test", "checks": ["ebs-unattached"], "email": false}` | The same, and the report's "Run:" line shows all your accounts, 2 Region(s). Proves that the Lambda lists the accounts and can sign in to each. |
| 4 | `waf-amr` | `{"source": "console-test", "checks": ["waf-amr"], "email": false}` | ATTENTION with the items in the sample below, and **one** COULD NOT CHECK line: "NOTIFY_EMAIL is not set…". That line is expected until Task 7. |
| 5 | `backup-jobs` | `{"source": "console-test", "checks": ["backup-jobs"], "email": false}` | OK or ATTENTION, `"errors": []` |
| 6 | `patch-compliance` | `{"source": "console-test", "checks": ["patch-compliance"], "email": false}` | OK or ATTENTION, `"errors": []` |
| 7 | `log-retention` | `{"source": "console-test", "checks": ["log-retention"], "email": false}` | OK or ATTENTION, `"errors": []` |
| 8 | `iam-unused-policies` | `{"source": "console-test", "checks": ["iam-unused-policies"], "email": false}` | OK or ATTENTION, `"errors": []` |
| 9 | `daily-set` | `{"source": "console-test", "email": false}` | All five daily checks. Under **Summary**, **Duration** is well below 900000 ms (15 minutes). |

`"email": false` means nothing is sent and nothing is saved as "seen", so you can repeat these tests as often as you like. ATTENTION is good news here: the check works and found something.

**Sample of test 4, the WAF check, before email is on.** From the offline test organization. Your policy names and counts will differ.

```text
[Ops Monitor (console-test)] 2026-12-04: 4 issue(s) need attention
==================================================================

Run: 2026-12-04 06:00 (UTC+05:30), console-test run, 3 account(s), 2 Region(s), 5 s.

CHECKS
  ATTENTION   waf-amr  AWS WAF managed rule groups: 4 issue(s); 1 place(s) could not be checked

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (4)
      (central): The central account isn't a CloudWatch monitoring account in eu-west-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
      (central): The central account isn't a CloudWatch monitoring account in us-east-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
      (central): The expiry alarm waf-amr-DaysToExpiry is missing in eu-west-1, where versioned rule groups are in use. Create it in the central account.
      (central): The expiry alarm waf-amr-DaysToExpiry is missing in us-east-1, where versioned rule groups are in use. Create it in the central account.
COULD NOT CHECK (1)
  - NOTIFY_EMAIL is not set, so the SNS subscriptions were not checked
SUMMARY
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  Firewall Manager WAF policies: 2, with 3 managed rule group(s), 2 of them pinned to a version.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
ABOUT THIS REPORT
  Email: none set (NotifyEmail is empty), so ops-monitor subscribes nobody
  Full report: s3://ops-monitor-111111111111/ops-monitor/reports/2026/12/04/060000-console-test.txt
  This run limited accounts, changed settings or sent no email, so it didn't update the saved state.
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.
```

### If a test fails

| What you see | Why | Fix |
|---|---|---|
| `Unable to import module 'opsmon'` or `No module named 'checks'` | The zip isn't the one `build_lambda_zip.py` made | Repeat Task 4 step 5 |
| `Could not list accounts or sign in to the hub role: AccessDeniedException` | security_infra may not call Organizations `ListAccounts` | Send me the full message. As a stopgap, update the stack with `AccountIds` = your account IDs, comma-separated. |
| In `"errors"`: "`<account>`: cannot sign in with OpsMonitorReader or list its Regions (AccessDenied)" | That account has no reader role yet | Check Task 3 again: is the account in the StackSet's instances, and is it CURRENT? |
| `Task timed out after 900.00 seconds` | Too much work for one run | Send me test 9's numbers; we raise `MaxWorkers` |
| `waf-amr`: "cannot read the Firewall Manager policies in …" | This account isn't the Firewall Manager administrator | Check that security_infra is the Firewall Manager administrator account |
| Anything else | | Send me the **Details** text |

**Done when:** tests 1 to 9 pass.

---

## Task 7. Turn on the email and get the first report (about 15 minutes)

1. **Set the email.** Open **CloudFormation → Stacks → ops-monitor → Update** (or **Update stack → Make a direct update**). Choose **Use existing template** (or **Use current template**), then **Next**.
2. Change **only** `NotifyEmail` to the team address. Choose **Next**, tick the **Capabilities** box, choose **Next**, then **Submit**. Wait for **UPDATE_COMPLETE**.
3. **Run once.** In **Lambda → ops-monitor → Test**, create the event `first-email` with `{"source": "on-demand"}`, then choose **Test**.
   - **Expect:** `"report_sent": true`. The report's last section says "Email: … - subscription created now: confirm the AWS Notifications email".
   - This run's email goes nowhere yet, because the subscription isn't confirmed.
4. **Confirm the subscription, with authentication.** The team receives "AWS Notification - Subscription Confirmation" from `no-reply@sns.amazonaws.com`.
   - In the email, **copy** the **Confirm subscription** link. Don't click it.
   - In security_infra, us-east-1, open **Amazon SNS → Subscriptions**. Select the subscription that shows **Pending confirmation**, choose **Confirm subscription**, paste the link, and confirm.
   - The status becomes **Confirmed**. Confirming this way means nobody can unsubscribe the team from a link in an email. Do it within 48 hours.
5. **Run again.** Run the `first-email` test once more. The report email arrives within a minute, with the subject `[Ops Monitor (on-demand)] <date>: … issue(s) need attention`.

**Sample of today's report, the WAF part.** From the offline test organization, with nothing set up on the WAF side yet. Each item is a Wednesday task:

```text
Subject: [Ops Monitor (on-demand)] 2026-12-04: 7 issue(s) need attention

[Ops Monitor (on-demand)] 2026-12-04: 7 issue(s) need attention
===============================================================

Run: 2026-12-04 06:00 (UTC+05:30), on-demand run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 7 issue(s)
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (7)
      (central): No email subscription for cloud-ops@example.com to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet; Firewall Manager policies: shop-cloudfront, shop-regional). Subscribe it and confirm the email (auto_subscribe is off).
      (central): The alerts topic arn:aws:sns:eu-west-1:111111111111:waf-amr-alerts does not exist. Create it in eu-west-1, or remove eu-west-1 from alert_regions in settings.json.
      (central): The alerts topic arn:aws:sns:us-east-1:111111111111:waf-amr-alerts does not exist. Create it in us-east-1, or remove us-east-1 from alert_regions in settings.json.
      (central): The central account isn't a CloudWatch monitoring account in eu-west-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
      (central): The central account isn't a CloudWatch monitoring account in us-east-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
      (central): The expiry alarm waf-amr-DaysToExpiry is missing in eu-west-1, where versioned rule groups are in use. Create it in the central account.
      (central): The expiry alarm waf-amr-DaysToExpiry is missing in us-east-1, where versioned rule groups are in use. Create it in the central account.
SUMMARY
  Subscription to arn:aws:sns:eu-west-1:111111111111:waf-amr-alerts: TOPIC MISSING (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: TOPIC MISSING (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: MISSING (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet; Firewall Manager policies: shop-cloudfront, shop-regional).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  Firewall Manager WAF policies: 2, with 3 managed rule group(s), 2 of them pinned to a version.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

What each item means for Wednesday:

| Item in today's report | Wednesday's task (README.md in the zip) |
|---|---|
| "No email subscription for … aws-managed-waf-rule-notifications (… Firewall Manager policies: …)" | Step 2a: subscribe the team to AWS's topic |
| "The alerts topic … waf-amr-alerts does not exist" (us-east-1 and eu-west-1) | Step 2b: create the topics |
| "The central account isn't a CloudWatch monitoring account in …" | Step 3: share the metrics with security_infra |
| "The expiry alarm waf-amr-DaysToExpiry is missing in …" | Step 4: create the alarms |
| "… expires in N days. Pinned by: …", if you have any | Change the version in the Firewall Manager policy |

**Done when:** the team has the report email.

---

## Task 8 (optional today). Turn on the daily 06:00 report

Do this only if you want a report every morning from tomorrow, before you move ops-monitor to Git:

1. In **CloudFormation → Stacks → ops-monitor → Update**, choose **Use existing template**. Change only `ScheduleState` to `ENABLED`, then **Submit**.
2. In **EventBridge → Scheduler → Schedules**, both schedules now show **Enabled**. The daily one runs at 06:00 IST; the extra one runs the IAM check on Mondays at 07:00.

**When you move to Git later:** before your first Git deploy, put the same values in `ops-monitor/params/ops-monitor.json`: `NotifyEmail` = the team address and `ScheduleState` = `ENABLED`. Otherwise Git switches them back.

---

## To stop or undo

| You want to | Do this |
|---|---|
| Stop the daily runs | Stack `ops-monitor` → Update → `ScheduleState` = `DISABLED` |
| Stop the emails | **SNS → Subscriptions**: delete the subscription, and set `NotifyEmail` back to empty |
| Remove everything from today | Delete the stack `ops-monitor` (security_infra), then the stack `ops-monitor-reader-stackset` (IMS); this removes the role from every account. The two buckets stay. |

---

## Today's checklist

- [ ] Task 0: today's zip unzipped; `settings.json` shows us-east-1 and eu-west-1
- [ ] Task 1: the StackSet `ops-monitor-reader-stackset` is deleted
- [ ] Task 2: `ops-monitor-reader.yaml` is in S3, and you have its Object URL
- [ ] Task 3: the stack `ops-monitor-reader-stackset` is CREATE_COMPLETE; the StackSet `ops-monitor-reader` has one CURRENT row per account, us-east-1 only
- [ ] Task 4: `ops-monitor-lambda-v1.zip` is in the code bucket
- [ ] Task 5: the stack `ops-monitor` is CREATE_COMPLETE; the schedules are disabled
- [ ] Task 6: tests 1 to 9 pass
- [ ] Task 7: the report email arrived
- [ ] Task 8 (optional): the schedules are enabled

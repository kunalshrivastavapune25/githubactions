# ops-monitor: deploy step by step (console first, then Git)

This runbook deploys ops-monitor in five phases, in the order you asked for:

| Phase | Where | What you do | Email | Schedule | Done when |
|---|---|---|---|---|---|
| [0. Prepare](#phase-0-prepare) | Your laptop | Collect the values, create the files | Off | Off | The values table is filled in and the files exist |
| [1. Deploy in the console](#phase-1-deploy-in-the-console) | AWS console | S3 bucket, reader role in every account, code zip, Lambda stack | Off | Off | Both stacks are `CREATE_COMPLETE` |
| [2. Test in the console](#phase-2-test-in-the-console) | Lambda console | Test events, one check and one account at a time | Off | Off | Every check runs and you can read its report |
| [3. Move to Git](#phase-3-move-to-git) | GitHub | The pipeline takes over the same two stacks; test with `run-now` | Off | Off | The change sets show only the expected changes, and `run-now` passes |
| [4. Turn on email](#phase-4-turn-on-email) | GitHub, SNS console | Set `NotifyEmail`, run, confirm the email, run again | **On** | Off | The report email arrives |
| [5. Turn on the schedule](#phase-5-turn-on-the-schedule) | GitHub | Set `ScheduleState` to `ENABLED` | On | **On** | The next morning's email arrives on time |

**Why nothing has to be redone.** Phases 1 and 3 deploy the same two stacks, `ops-monitor-reader-stackset` and `ops-monitor`, from the same templates. In Phase 3, Git takes over the stacks that the console created, so nothing is created twice. Email and the schedule are two stack parameters, `NotifyEmail` and `ScheduleState`, so turning each one on is a normal, reviewed change set.

**One Lambda, several checks.** There is one Lambda, `ops-monitor`. It runs every check (`waf-amr`, `backup-jobs`, `patch-compliance`, `ebs-unattached`, `log-retention`, and `iam-unused-policies` on demand). You test the checks one by one with test events.

**Where the files are.** All the code and templates are in `README-ops-monitor.md`. This runbook says what to do with them, in order. Both READMEs were updated together today, so take every file from the new `README-ops-monitor.md`. The changes are listed at the end: [What changed in the code](#what-changed-in-the-code).

Everything was tested offline against simulated AWS responses, and the samples below are real output of those tests. None of it has run against a real AWS account yet.

Last checked against AWS documentation: 5 December 2026.

---

## Contents

1. [Phase 0. Prepare](#phase-0-prepare)
2. [Phase 1. Deploy in the console](#phase-1-deploy-in-the-console)
3. [Phase 2. Test in the console](#phase-2-test-in-the-console)
4. [Phase 3. Move to Git](#phase-3-move-to-git)
5. [Phase 4. Turn on email](#phase-4-turn-on-email)
6. [Phase 5. Turn on the schedule](#phase-5-turn-on-the-schedule)
7. [Pause, change or remove](#pause-change-or-remove)
8. [What changed in the code](#what-changed-in-the-code)
9. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
10. [References](#references)

---

## Phase 0. Prepare

### 0a. Fill in your values

| What | Example | Used in |
|---|---|---|
| **Central account**: runs the Lambda. Use the Firewall Manager administrator account (`security_infra`), so the `waf-amr` check can read the Firewall Manager policies. | `111111111111` | 1, 3 |
| **Region**: always us-east-1 | `us-east-1` | everywhere |
| **StackSets account**: your StackSets delegated administrator, or the management account | `999999999999` | 1b, 3 |
| **CallAs**: `DELEGATED_ADMIN` in a delegated administrator account, `SELF` in the management account | `DELEGATED_ADMIN` | 1b, 3 |
| **Target OUs**: the root ID (`r-...`) for every account, or OU IDs (`ou-...`). Include the central account's OU, because the Lambda checks the central account too. | `r-ab12` | 1b, 3 |
| **Code bucket**: a new S3 bucket in the central account, us-east-1. It holds the code zips, the saved state and a copy of every report. | `ops-monitor-111111111111` | 1a, 1d, 1e, 3 |
| **Template bucket**: any S3 bucket in the StackSets account, us-east-1 | `stackset-templates-999999999999` | 1b, 3 |
| **Team email**: needed only from Phase 4 | `cloud-ops@example.com` | 4 |

### 0b. Check the prerequisites (once)

- **StackSets with AWS Organizations.** Trusted access is on, and the StackSets account is registered as a delegated administrator (or you use the management account). If your WAF StackSet works, this is done.
- **Listing the accounts.** The Lambda calls Organizations `ListAccounts`, which AWS allows only in the management account or in a delegated administrator account. A Firewall Manager default administrator account is registered as a delegated administrator for Firewall Manager automatically, so `security_infra` qualifies. In any other account, set the `AccountIds` parameter.
- **Your access.** Administrator access in the central account and in the StackSets account (your SSO admin role).

### 0c. Create the files

Copy each file from `README-ops-monitor.md` into this layout on your laptop. Keep the names exactly. `checks/__init__.py` must exist, because it makes `checks` a Python package.

```text
ops-monitor/
├── ops-monitor.yaml                      README-ops-monitor.md → Templates
├── ops-monitor-reader.yaml               README-ops-monitor.md → Templates
├── ops-monitor-reader-stackset.yaml      README-ops-monitor.md → Templates
├── lambda/                               README-ops-monitor.md → Code
│   ├── opsmon.py
│   ├── settings.json
│   └── checks/
│       ├── __init__.py
│       ├── waf_amr.py
│       ├── backup_jobs.py
│       ├── patch_compliance.py
│       ├── ebs_unattached.py
│       ├── log_retention.py
│       └── iam_unused_policies.py
└── params/                               README-ops-monitor.md → Deploy from Git
    ├── ops-monitor.json
    └── ops-monitor-reader-stackset.json
```

**Edit `lambda/settings.json` now**, because it goes into the zip. For the console-first WAF approach, replace its `"waf-amr"` block with the one in `README-WAF-AMR-console-first.md` (Step 5). The other checks' defaults are fine to start with.

---

## Phase 1. Deploy in the console

Four steps, in this order: the bucket, the reader role in every account, the code zip, then the Lambda stack.

### 1a. Create the code bucket (central account)

1. Sign in to the central account and choose **US East (N. Virginia)**.
2. Open **Amazon S3 → Buckets → Create bucket**.
3. **Bucket type**: General purpose. **Bucket name**: your code bucket name, for example `ops-monitor-111111111111`.
4. Keep the defaults: **ACLs disabled**, **Block all public access** on, encryption **SSE-S3**.
5. Choose **Create bucket**.

### 1b. Put the reader role in every account (StackSets account)

The Lambda signs in to every account through a read-only role, `OpsMonitorReader`. A StackSet puts it in every account of your target OUs, and in new accounts as they join.

You create a **stack** from `ops-monitor-reader-stackset.yaml`, and that stack creates the StackSet. Don't create the StackSet directly on the StackSets page: Git takes over this stack in Phase 3.

1. Sign in to the StackSets account and choose **US East (N. Virginia)**.
2. **Upload the member template.** Open **Amazon S3**, open your template bucket, and choose **Create folder** `ops-monitor`. Upload `ops-monitor-reader.yaml` into it. Open the uploaded file and copy its **Object URL**, for example `https://stackset-templates-999999999999.s3.us-east-1.amazonaws.com/ops-monitor/ops-monitor-reader.yaml`.
3. Open **CloudFormation → Stacks → Create stack → With new resources (standard)**.
4. **Prepare template**: Choose an existing template. **Specify template**: Upload a template file, choose `ops-monitor-reader-stackset.yaml`, then choose **Next**.
5. **Stack name**: `ops-monitor-reader-stackset`. Type it exactly, because the pipeline uses this name.
6. **Parameters**: the console shows them in three groups.

| Parameter | Enter | Notes |
|---|---|---|
| **Where the reader role goes** | | |
| `TargetOuIds` | your root ID (`r-...`) or OU IDs, comma-separated | Include the central account's OU. Use the same value in the params file (it has the placeholder `r-xxxx`). |
| `CallAs` | `DELEGATED_ADMIN` | `SELF` if you're in the management account. |
| **Who may use it** | | |
| `CentralAccountId` | your central account ID | From Phase 3 the workflow sets it. |
| `LambdaRoleName` | keep the default `ops-monitor-lambda` | Must match `LambdaRoleName` in the ops-monitor stack. |
| `ReaderRoleName` | keep the default `OpsMonitorReader` |  |
| **Member template and extra policies** | | |
| `MemberTemplateUrl` | the Object URL from step 2 | From Phase 3 the workflow uploads the file and sets it. |
| `ExtraManagedPolicyArns` | (leave empty) | Optional extra read-only policies, such as `SecurityAudit`. |

7. Choose **Next**. On **Configure stack options**, keep the defaults (**Stack failure options**: Roll back all stack resources). Choose **Next**.
8. On **Review and create**, choose **Submit**. If the console asks you to acknowledge **Capabilities**, tick the box.
9. Wait for **CREATE_COMPLETE**. The stack waits until the StackSet has created the role in every account, 25% of the accounts at a time, so this takes a few minutes to an hour, depending on how many accounts you have.

**Check:**

- In **CloudFormation → StackSets → ops-monitor-reader → Stack instances**, every account shows **Status** CURRENT.
- In one member account, **IAM → Roles** lists `OpsMonitorReader`.
- The central account has the role too.

### 1c. Zip the Lambda code (your laptop)

Zip what is **inside** the `lambda` folder, not the folder itself. Lambda looks for `opsmon.py` at the top of the zip.

- **Windows:** open the `lambda` folder and select `opsmon.py`, `settings.json` and the `checks` folder. Right-click, choose **Send to → Compressed (zipped) folder**, and name the zip `ops-monitor-lambda-v1.zip`. Don't use `Compress-Archive` in Windows PowerShell 5.1: it writes folder names with backslashes, so Lambda can't find `checks/`.
- **Mac:** select the same three items, right-click, choose **Compress 3 Items**, and rename `Archive.zip` to `ops-monitor-lambda-v1.zip`.

Check: open the zip. You should see `opsmon.py`, `settings.json` and `checks/` at the top, not a `lambda/` folder.

### 1d. Upload the zip (central account)

1. Open **Amazon S3**, open your code bucket and choose **Create folder** `ops-monitor`.
2. Open the folder, choose **Upload → Add files**, choose `ops-monitor-lambda-v1.zip`, then **Upload**.

The S3 key is now `ops-monitor/ops-monitor-lambda-v1.zip`.

### 1e. Create the ops-monitor stack (central account)

1. In the central account and us-east-1, open **CloudFormation → Stacks → Create stack → With new resources (standard)**.
2. **Specify template**: Upload a template file, choose `ops-monitor.yaml`, then choose **Next**.
3. **Stack name**: `ops-monitor`. Type it exactly.
4. **Parameters**: the console shows them in groups. Enter these values. They match `params/ops-monitor.json`, so Git finds nothing to change in Phase 3. Two values differ from the console's defaults; the table says so.

| Parameter | Enter | Notes |
|---|---|---|
| **Lambda code (the zip in S3)** | | |
| `CodeS3Bucket` | your code bucket, for example `ops-monitor-111111111111` | From Phase 3 the workflow sets it (`ARTIFACT_BUCKET`). |
| `CodeS3Key` | `ops-monitor/ops-monitor-lambda-v1.zip` | The zip from 1d. From Phase 3 the workflow sets it. |
| **Rollout switches: change these step by step** | | |
| `NotifyEmail` | (leave empty) | Empty until Phase 4: nobody is subscribed and nothing is emailed. |
| `ScheduleState` | `DISABLED` | No automatic runs until Phase 5. |
| **What to check** | | |
| `EnabledChecks` | `waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention` |  |
| `Regions` | `ALL` | Or only the Regions you use, for example `us-east-1,eu-west-2,ap-south-1`, for faster runs. Then use the same value in the params file. |
| `AccountIds` | (leave empty) | Empty = every active account. |
| `IncludeManagementAccount` | keep the default `false` |  |
| **Report** | | |
| `StateBucket` | the same code bucket, for example `ops-monitor-111111111111` | State and reports go under `ops-monitor/`. From Phase 3 the workflow sets it. |
| `StatePrefix` | keep the default `ops-monitor/` |  |
| `ReportAlways` | `true` |  |
| `ReportName` | keep the default `Ops Monitor` |  |
| `ReportUtcOffset` | `+05:30` |  |
| `AutoSubscribe` | keep the default `true` |  |
| **Schedules (used only when ScheduleState is ENABLED)** | | |
| `ScheduleExpression` | `cron(0 6 * * ? *)` |  |
| `ScheduleTimezone` | `Asia/Kolkata` |  |
| `ExtraScheduleExpression` | `cron(0 7 ? * MON *)` | Type this: the console's default is empty. |
| `ExtraScheduleChecks` | `iam-unused-policies` | Type this: the console's default is empty. |
| **Sign-in and tuning** | | |
| `ReaderRoleName` | keep the default `OpsMonitorReader` |  |
| `LambdaRoleName` | keep the default `ops-monitor-lambda` | Must match `LambdaRoleName` in the reader stack. |
| `HubRoleArn` | (leave empty) |  |
| `MaxWorkers` | keep the default `8` |  |

5. Choose **Next**. On **Configure stack options**, keep the defaults. Under **Capabilities**, tick the box that acknowledges IAM resources with custom names: the stack creates the role `ops-monitor-lambda`. Choose **Next**.
6. On **Review and create**, choose **Submit**. The stack takes a minute or two.

**Check:**

| Where | What you should see |
|---|---|
| **Lambda** console, function `ops-monitor` | Runtime Python 3.13, handler `opsmon.handler`, timeout 15 min. Under **Configuration → Environment variables**, `NOTIFY_EMAIL` is empty. |
| **Amazon EventBridge → Scheduler → Schedules** | `ops-monitor-daily` and `ops-monitor-extra`, both **Disabled** |
| **Amazon SNS → Topics → ops-monitor-reports** | **Subscriptions**: none |

---

## Phase 2. Test in the console

Nothing runs on a schedule and nothing is emailed yet. Every test is a **test event** in the Lambda console. The console runs the Lambda synchronously and shows its response: a summary, plus the full report as `"report"`, one item per line.

### How to run a test event

1. Open the **Lambda** console and open the function `ops-monitor`.
2. Open the **Test** tab and choose **Create new event**. Enter an **Event name**, keep **Event sharing settings** at Private, and paste the event JSON into **Event JSON**.
3. Choose **Save**, then **Test**.
4. Read the result under **Executing function: succeeded → Details**. The response is first, then the **Log output** (only its last 4 KB). For the full log, open **Monitor → View CloudWatch logs**, or **CloudWatch → Log groups → /aws/lambda/ops-monitor**, and search for `Report text`.

Every test event below has `"email": false`, so nothing is sent even after email is on. A run with `"email": false` doesn't save the state, so it never changes what a later daily email calls NEW. Replace `333333333333` with a real member account ID.

### The test events, in order

**1. `one-account-ebs`**: one simple check, one member account. This proves that the zip, the Lambda role and the sign-in to one account work.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["333333333333"], "email": false}
```

**2. `central-account`**: the same check in the central account. This proves that the central account has its own reader role. Use your central account ID.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["111111111111"], "email": false}
```

**3. `all-accounts-ebs`**: every account. This proves that the Lambda can list the accounts, and that every account has the reader role.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "email": false}
```

**4. One event per check**, every account. Save each one under the check's name.

```json
{"source": "console-test", "checks": ["backup-jobs"], "email": false}
```

```json
{"source": "console-test", "checks": ["patch-compliance"], "email": false}
```

```json
{"source": "console-test", "checks": ["log-retention"], "email": false}
```

```json
{"source": "console-test", "checks": ["waf-amr"], "email": false}
```

```json
{"source": "console-test", "checks": ["iam-unused-policies"], "email": false}
```

**5. `daily-set`**: all the daily checks together, as the schedule will run them. This shows how long a real run takes.

```json
{"source": "console-test", "email": false}
```

### What a good result looks like

The response of test 1 in the offline test. One unattached volume was found, which means the check works:

```json
{
  "subject": "[Ops Monitor (console-test)] 2026-12-04: 1 issue(s) need attention",
  "report_sent": false,
  "report_s3": "s3://ops-monitor-111111111111/ops-monitor/reports/2026/12/04/060000-console-test.txt",
  "accounts": 1,
  "checks": {
    "ebs-unattached": {
      "status": "ATTENTION",
      "issues": 1,
      "new": 0,
      "errors": 0
    }
  },
  "errors": [],
  "report": [
    "[Ops Monitor (console-test)] 2026-12-04: 1 issue(s) need attention",
    "==================================================================",
    "",
    "Run: 2026-12-04 06:00 (UTC+05:30), console-test run, 1 account(s), 2 Region(s), 1 s.",
    "",
    "CHECKS",
    "  ATTENTION   ebs-unattached  Unattached EBS volumes: 1 issue(s)",
    "",
    "----------------------------------------------------------------------",
    "ebs-unattached: Unattached EBS volumes  [ATTENTION]",
    "NEEDS ATTENTION (1)",
    "      333333333333 dev-app us-east-1: vol-old (old-data): 100 GiB gp3, not attached, created 2026-11-04 (30 days ago).",
    "SUMMARY",
    "  333333333333 us-east-1: 1 unattached volume(s), 100 GiB in total.",
    "",
    "----------------------------------------------------------------------",
    "ABOUT THIS REPORT",
    "  Email: none set (NotifyEmail is empty), so ops-monitor subscribes nobody",
    "  Full report: s3://ops-monitor-111111111111/ops-monitor/reports/2026/12/04/060000-console-test.txt",
    "  This run limited accounts, changed settings or sent no email, so it didn't update the saved state.",
    "  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git."
  ]
}
```

A test passes when:

- **Executing function** says **succeeded**, and `"errors"` is `[]`.
- Each check's `"status"` is `OK` or `ATTENTION`. ATTENTION means the check found something to look at, so it works.
- The report has no **COULD NOT CHECK** section. The one exception: until Phase 4, `waf-amr` lists "NOTIFY_EMAIL is not set, so the SNS subscriptions were not checked". That's expected, because no email is set yet.
- For test 5, the **Duration** under Summary is well below 900,000 ms (15 minutes). If it's over 10 minutes, set `Regions` to the Regions you use, or raise `MaxWorkers`.

### If a test fails

| What you see | Why | Fix |
|---|---|---|
| `Unable to import module 'opsmon'`, or `No module named 'checks'` | The zip has a `lambda/` folder at the top, or folder names with backslashes | Zip again (1c) as `ops-monitor-lambda-v2.zip`, upload it, and change `CodeS3Key` (below) |
| `Could not list accounts or sign in to the hub role: AccessDeniedException` | The central account isn't the management account or a delegated administrator | Set `AccountIds`, or run ops-monitor in the Firewall Manager administrator account |
| An account in `"errors"`: "cannot sign in with OpsMonitorReader or list its Regions (AccessDenied)", and "not checked, because the run could not sign in to this account" in each check | That account has no `OpsMonitorReader` role, or the role trusts another account or role name | Check its stack instance (1b). Is its OU in `TargetOuIds`? Is `LambdaRoleName` the same in both stacks? |
| `Task timed out after 900.00 seconds` | Too many accounts × Regions for one run | Set `Regions` to the Regions you use, raise `MaxWorkers` to 16, or move a check to the extra schedule |
| `Could not read the saved state ...` | `StateBucket` is wrong, or a bucket policy or KMS key blocks the Lambda role | Use the code bucket from 1a, with SSE-S3 |
| `waf-amr`: "cannot read the Firewall Manager policies in ..." | The central account isn't the Firewall Manager administrator | Run ops-monitor there, or set `fms_regions` to `[]` in `settings.json` |

**To change the code or `settings.json` during Phase 2:**

1. Zip again with a new name (`-v2`, `-v3`, ...) and upload it (1c, 1d).
2. In **CloudFormation → Stacks → ops-monitor**, choose **Update → Use existing template**, then **Next**.
3. Change only `CodeS3Key`. Choose **Next**, tick the IAM acknowledgement, then choose **Update stack** (or **Submit**).

Don't edit the code in the Lambda console's editor. The next stack update replaces it, and so does Git in Phase 3.

---

## Phase 3. Move to Git

From here on, the pipeline deploys both stacks. It updates the stacks that the console created; it doesn't create new ones.

### 3a. Put the files in your repository

Use the repository that already has `waf-amr-deploy.yml`, so your pipeline's sign-in role already trusts it. A new repository must first be added to that role's trust policy.

```text
<your repo>/
├── .github/workflows/ops-monitor-deploy.yml     README-ops-monitor.md → Deploy from Git → Workflow
├── pipeline/cfn-changeset.sh                    already there for the WAF pipeline
└── ops-monitor/                                 the folder from 0c, without the zip
```

To do it in the GitHub web UI:

1. Choose **Add file → Create new file**. Type the path with its folders, for example `ops-monitor/lambda/checks/__init__.py`, and paste the content.
2. Repeat for each file.
3. Commit to a new branch, and open a pull request.

### 3b. Check that the parameter files match the console

**`params/ops-monitor.json`** must hold the values you typed in 1e. `NotifyEmail` stays empty and `ScheduleState` stays `DISABLED` until Phases 4 and 5. Don't put `CodeS3Bucket`, `CodeS3Key` or `StateBucket` in this file: the workflow sets all three.

```json
[
  {"ParameterKey": "NotifyEmail", "ParameterValue": ""},
  {"ParameterKey": "ScheduleState", "ParameterValue": "DISABLED"},
  {"ParameterKey": "Regions", "ParameterValue": "ALL"},
  {"ParameterKey": "EnabledChecks", "ParameterValue": "waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention"},
  {"ParameterKey": "ReportAlways", "ParameterValue": "true"},
  {"ParameterKey": "ReportUtcOffset", "ParameterValue": "+05:30"},
  {"ParameterKey": "ScheduleExpression", "ParameterValue": "cron(0 6 * * ? *)"},
  {"ParameterKey": "ScheduleTimezone", "ParameterValue": "Asia/Kolkata"},
  {"ParameterKey": "ExtraScheduleExpression", "ParameterValue": "cron(0 7 ? * MON *)"},
  {"ParameterKey": "ExtraScheduleChecks", "ParameterValue": "iam-unused-policies"}
]
```

**`params/ops-monitor-reader-stackset.json`** must hold your `CallAs` and `TargetOuIds` from 1b. The workflow sets `MemberTemplateUrl` and `CentralAccountId`.

```json
[
  {"ParameterKey": "CallAs", "ParameterValue": "DELEGATED_ADMIN"},
  {"ParameterKey": "TargetOuIds", "ParameterValue": "r-xxxx"},
  {"ParameterKey": "ExtraManagedPolicyArns", "ParameterValue": ""}
]
```

### 3c. Fill in the workflow's env block

At the top of `.github/workflows/ops-monitor-deploy.yml`:

```yaml
  # ---- Set these once (same values as in waf-amr-deploy.yml) ----
  OIDC_ACCOUNT_ID: "000000000000"           # hop 1: account of the role your OIDC trust policy allows
  PIPELINE_ROLE_NAME: "your-pipeline-role"  # same role name in every account (hop 1 and hop 2)
  CENTRAL_ACCOUNT_ID: "111111111111"        # where the Lambda runs (Firewall Manager administrator / security tooling)
  STACKSET_ACCOUNT_ID: "111111111111"       # StackSets delegated administrator, or the management account (CallAs SELF)
  ARTIFACT_BUCKET: "your-artifact-bucket"   # existing S3 bucket in us-east-1, CENTRAL_ACCOUNT_ID; also holds state and reports
  STACKSET_BUCKET: "your-artifact-bucket"   # existing S3 bucket in us-east-1, STACKSET_ACCOUNT_ID
  DIR: ops-monitor                          # folder in this repo that holds the files
```

| Value | Set it to |
|---|---|
| `OIDC_ACCOUNT_ID`, `PIPELINE_ROLE_NAME` | The same values as in `waf-amr-deploy.yml`. The pipeline role must exist in the central account and in the StackSets account. |
| `CENTRAL_ACCOUNT_ID` | Your central account (0a) |
| `STACKSET_ACCOUNT_ID` | Your StackSets account (0a) |
| `ARTIFACT_BUCKET` | Your **code bucket** from 1a. The workflow uploads the zip there and passes it as `CodeS3Bucket` and `StateBucket`. |
| `STACKSET_BUCKET` | Your **template bucket** from 1b |
| `DIR` | `ops-monitor`, the folder name in the repository |

Raise the pull request, have it reviewed, and merge it into the default branch. GitHub shows the **Run workflow** button only for workflow files on the default branch, and only to people with write access to the repository.

### 3d. First Git run: the reader StackSet

1. In GitHub, open **Actions → ops-monitor-deploy → Run workflow**.
2. Choose **action** `reader-stackset`, **deploy** `no`, **revert_drift** `no`. Choose **Run workflow**.
3. Open the run's log. It shows the drift check (no drift) and the change set.

**Expected:** one change, `ReaderStackSet` Modify. The pipeline uploaded the same `ops-monitor-reader.yaml` under its own name (a hash of the content), so `MemberTemplateUrl` changed. If you see other changes, the parameter file differs from what you typed in 1b. Fix the file, not the console.

4. Run it again with **deploy** `yes`. The StackSet deploys the same role again to every account. The role doesn't change.

### 3e. First Git run: the Lambda

1. Run the workflow with **action** `lambda` and **deploy** `no`.
2. **Expected:** one change, `Function` Modify. The code location changes from your `ops-monitor-lambda-v1.zip` to the zip the pipeline built (`ops-monitor/ops-monitor-lambda-<hash>.zip`). The code is the same. If schedules, the topic or other settings change too, `params/ops-monitor.json` differs from what you typed in 1e.
3. Run it again with **deploy** `yes`. Deploying never runs the Lambda.

From now on, change these stacks only through Git:

- A parameter changed in the console is overwritten by the next Git deploy.
- A resource changed in the console shows up in the pipeline's drift check.

### 3f. Test from Git (still no email)

Run the workflow with **action** `run-now`, **checks** `ebs-unattached` (or empty for the daily set), and **email** `no`. The job waits for the run and prints its summary. If the run fails, the job fails and shows the error. The full report is in CloudWatch Logs (search for `Report text`) and in S3 at `report_s3`.

The job log from the offline test:

```text
Action: run-now  deploy: no  revert_drift: no  checks: ebs-unattached  commit: abc1234
Running ops-monitor with {"source":"on-demand","checks":"ebs-unattached","email":false} and waiting for the result (a run can take up to 15 minutes).
{
  "subject": "[Ops Monitor (on-demand)] 2026-12-04: 1 issue(s) need attention",
  "report_sent": false,
  "report_s3": "s3://ops-monitor-111111111111/ops-monitor/reports/2026/12/04/060000-on-demand.txt",
  "accounts": 3,
  "checks": {
    "ebs-unattached": {
      "status": "ATTENTION",
      "issues": 1,
      "new": 0,
      "errors": 0
    }
  },
  "errors": []
}
Full report: CloudWatch > Log groups > /aws/lambda/ops-monitor (search for 'Report text').
It is also in S3 at report_s3 above. report_sent true = the report was emailed to the topic.
```

---

## Phase 4. Turn on email

### 4a. Set NotifyEmail in Git

In `params/ops-monitor.json`, set the team address:

```json
  {"ParameterKey": "NotifyEmail", "ParameterValue": "cloud-ops@example.com"},
```

Raise a pull request and merge it. Then run `lambda` with **deploy** `no`. **Expected:** one change, `Function` Modify (the environment variable `NOTIFY_EMAIL`). Run it again with **deploy** `yes`.

### 4b. Run once: the run subscribes the address

Run `run-now` with **email** `yes` and **checks** empty. This run subscribes the address to `ops-monitor-reports`, and the report says "created now: confirm the AWS Notifications email". The run sends its report too, but nobody receives it yet, because the subscription isn't confirmed.

Which confirmation emails to expect:

- **One, for `ops-monitor-reports`**, with the console-first WAF settings (`auto_subscribe: false`). `waf-amr` then only reports missing WAF subscriptions; it creates none.
- **Also one for the AWS Managed Rules topic, and one per `waf-amr-alerts` Region**, if `waf-amr` has `auto_subscribe: true`.

The emails come from `no-reply@sns.amazonaws.com`, with the subject "AWS Notification - Subscription Confirmation". Ask your mail admin to allow that sender.

### 4c. Confirm with authentication

Confirm in the console, so that nobody can unsubscribe the team with the link in an email. Do it within 48 hours, because SNS deletes unconfirmed subscriptions after that.

1. In the confirmation email, **copy** the **Confirm subscription** link. Don't open it.
2. In the central account and us-east-1, open **Amazon SNS → Subscriptions**. Select the pending subscription, choose **Confirm subscription**, paste the link and confirm.

### 4d. Run again: the email arrives

Run `run-now` with **email** `yes`. The report email arrives, with a subject like `[Ops Monitor (on-demand)] 2026-12-05: ...`.

The run in 4b already saved the state: it sent its email (to nobody yet) and covered every account with no overrides, so its report said "First run with saved state". This report compares with it, so NEW marks only what changed since 4b.

Read each check's section with the team. Adjust `settings.json` or `EnabledChecks` through Git if needed (action `lambda`), and run again until the report is right.

---

## Phase 5. Turn on the schedule

### 5a. Set ScheduleState to ENABLED in Git

1. Check the times in `params/ops-monitor.json`:
   - `ScheduleExpression` `cron(0 6 * * ? *)` with `ScheduleTimezone` `Asia/Kolkata`: every day at 06:00 IST.
   - `ExtraScheduleExpression` `cron(0 7 ? * MON *)` with `ExtraScheduleChecks` `iam-unused-policies`: Mondays at 07:00.
2. Set the switch:

   ```json
     {"ParameterKey": "ScheduleState", "ParameterValue": "ENABLED"},
   ```

3. Raise a pull request and merge it. Run `lambda` with **deploy** `no`. **Expected:** two changes, `DailySchedule` Modify and `ExtraSchedule` Modify (their state). Run it again with **deploy** `yes`.

### 5b. Check

- In **Amazon EventBridge → Scheduler → Schedules**, `ops-monitor-daily` and `ops-monitor-extra` are **Enabled**.
- The next morning, the email arrives soon after 06:00 IST. Its subject has no "(on-demand)", for example `[Ops Monitor] 2026-12-06: ...`.
- In the **Lambda** console, under `ops-monitor` → **Monitor**, the graphs show one invocation and no errors.

---

## Pause, change or remove

| You want to | Do this |
|---|---|
| Pause the daily run | `ScheduleState` `DISABLED` in Git, then `lambda` |
| Stop the emails | Delete the subscription in **Amazon SNS → Subscriptions**, and set `NotifyEmail` back to empty in Git. While `NotifyEmail` is set, the next run subscribes the address again. |
| Change the code or settings | Edit in Git, then `lambda`. The pipeline builds a new zip only when a file changed. |
| Test something without emailing | `run-now` with **email** `no`, or a console test event with `"email": false` |
| Remove ops-monitor | Delete the `ops-monitor` stack (central account). This deletes the Lambda, its role, the topic, the schedules and the log group; the bucket stays. Then delete `ops-monitor-reader-stackset` (StackSets account), which removes the reader role from every account. |

---

## What changed in the code

To make this order work, five things changed today. All of them are in the updated `README-ops-monitor.md`:

1. **`ops-monitor.yaml` takes the code from a zip in S3** (`CodeS3Bucket`, `CodeS3Key`), so the console can deploy it. Before, it needed `aws cloudformation package`, which only a script or the pipeline can run.
2. **Two rollout switches.** `ScheduleState` (default `DISABLED`) applies to both schedules. `NotifyEmail` can be empty (the default), and then nobody is subscribed. The console shows the parameters in groups, with the switches near the top.
3. **The workflow builds the zip itself**, with fixed file dates and a fixed file order. The zip, and so its S3 name, changes only when a file changes. **Deploying no longer runs the Lambda**: runs happen only when you choose `run-now`.
4. **`run-now` waits for the run.** It prints the summary, fails the job when the run fails, and has an **email** choice.
5. **The Lambda returns the report text** in its response, which the console shows, and writes it to CloudWatch Logs. A run that doesn't save the state no longer says "First run with saved state".

`params/ops-monitor.json` now starts with `NotifyEmail` empty and `ScheduleState` `DISABLED`.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- Creating a stack in the console: Create stack → With new resources (standard), Upload a template file, Specify stack details, Configure stack options, the IAM capabilities acknowledgement, then Review and create → Submit.
- Updating a stack's parameter in the console: Update → Use existing template.
- Only the CloudFormation console uses `AWS::CloudFormation::Interface`. It groups and orders the parameters.
- Lambda:
  - A Python `.zip` package has the handler file at its root.
  - `Code` can point to the zip in S3.
  - A console test invokes the function synchronously.
  - The console shows the response and the last 4 KB of the log under **Details**.
  - A test event can be private or shareable.
- Organizations `ListAccounts` works only in the management account or a delegated administrator account. A Firewall Manager default administrator is set as a delegated administrator for Firewall Manager.
- SNS:
  - Emails come from `no-reply@sns.amazonaws.com`; AWS suggests allowing that address.
  - Unconfirmed subscriptions are deleted after 48 hours.
  - Confirming in the console makes unsubscribing need authentication.
- GitHub shows **Run workflow** only for `workflow_dispatch` workflows on the default branch, and running one needs write access.

**My choices (change them freely)**

- The five phases and their order, which follow your plan.
- Deploying the reader StackSet as a stack (not from the StackSets page), so that Git can take it over without an import.
- The code zip in S3, with parameters, instead of `aws cloudformation package`.
- The test events and their order, and `"email": false` in every console test.
- `ScheduleState` starting as `DISABLED`, and `NotifyEmail` starting empty.
- Deploying never runs the Lambda, and `run-now` waits for the result.
- One bucket for code, state and reports. Bucket and file names such as `ops-monitor-lambda-v1.zip`.
- Not using PowerShell 5.1 `Compress-Archive`. This is from community reports, not AWS documentation.

---

## References

**CloudFormation**

- Create a stack from the console: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stack.html>
- Update a stack directly (Use existing template): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-direct.html>
- `AWS::CloudFormation::Interface` (parameter groups in the console): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html>
- `AWS::Lambda::Function` `Code` (zip in S3): <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-lambda-function-code.html>
- StackSets delegated administrator: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-delegated-admin.html>

**Lambda**

- Python `.zip` packages (handler file at the root): <https://docs.aws.amazon.com/lambda/latest/dg/python-package.html>
- Testing in the console (test events, synchronous invoke): <https://docs.aws.amazon.com/lambda/latest/dg/testing-functions.html>
- Python logging (Log output in Details, 4 KB): <https://docs.aws.amazon.com/lambda/latest/dg/python-logging.html>

**Organizations and Firewall Manager**

- `ListAccounts` (who can call it): <https://docs.aws.amazon.com/organizations/latest/APIReference/API_ListAccounts.html>
- Firewall Manager default administrator (set as a delegated administrator): <https://docs.aws.amazon.com/waf/latest/developerguide/enable-integration.html>

**SNS**

- Troubleshoot SNS email notifications (allow `no-reply@sns.amazonaws.com`), **re:Post**: <https://repost.aws/knowledge-center/sns-topic-email-notifications>
- Prevent unintended unsubscribes (confirm in the console), **re:Post**: <https://repost.aws/knowledge-center/prevent-unsubscribe-all-sns-topic>
- Email subscriptions (unconfirmed deleted after 48 hours): <https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html>

**GitHub**

- Manually running a workflow: <https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/manually-running-a-workflow>

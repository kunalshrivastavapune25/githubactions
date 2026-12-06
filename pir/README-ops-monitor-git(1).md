# ops-monitor in Git: your pipeline for the Lambda, a new pipeline for the reader StackSet

This README and `ops-monitor-git.zip` are all you need to move ops-monitor into Git. The zip holds exactly the files that go into your repository. This README says what to do with them: first in GitHub, then after the merge, and for every change after that. For ops-monitor, it replaces the earlier READMEs and runbooks. The WAF steps 1 to 5 of `README-WAF-AMR-ops-monitor.md` stay as they are, for Wednesday.

It is written for your setup:

- **IMS root**, 390403857119: the reader StackSet, in the folder `cloudformation/Managment/`.
- **security_infra**, 119810927880: the Lambda, in the folder `cloudformation/sec-infra/`.
- **Regions:** both stacks are in us-east-1. The Lambda scans us-east-1 and eu-west-1.

Everything here was tested offline: your pipeline, as you sent it, with the one added step, and the two new workflows, against the files in the zip. The samples are real output of that test.

**Three workflows:**

| In Actions | What it does | File |
|---|---|---|
| **CloudFormation Stack using S3 as required**: your pipeline, with one added step | Deploys the Lambda stack `ops-monitor` in security_infra. The added step zips the Lambda's code and uploads it to S3 first | your `latest_cft_deployment.yml` |
| **ops-monitor reader StackSet**: new | Deploys the reader StackSet from Git, and runs it again when you want | `.github/workflows/ops-monitor-reader-stackset.yml` |
| **ops-monitor-run-now**: new | Runs the Lambda once and shows the result. It deploys nothing | `.github/workflows/ops-monitor-run-now.yml` |

**Why your pipeline needs one more step.** Its S3 upload is for templates over 51,200 bytes only (`presign.py`, with `S3_ACCESS_GITHUB_ROLE`). A Lambda's code has to be a zip in an S3 bucket before the change set. The added step runs the folder's `prepare.py`, which zips `lambda/`, uploads the zip to `ops-monitor-119810927880` with the security_infra role that the job already has, and sets `CodeS3Key` for that run. Your other folders have no `prepare.py`, so they run as before. It is Python, not a shell script, because your repository refuses `.sh` files.

**Every change works the same way:**

1. In GitHub, create a branch, edit the file with the pencil icon, and commit.
2. Raise a pull request, and merge it after review.
3. In **Actions**, run the row's workflow so that it only shows what would change: **deploy** `no` in your pipeline, **action** `plan` in the reader pipeline.
4. Read the log. Then run it again to deploy: **deploy** `yes`, or **action** `deploy`. Deploying never runs the Lambda.
5. Check the result, usually with **Actions → ops-monitor-run-now**, **email** `no`.

| Run | Workflow | Inputs |
|---|---|---|
| `ops-monitor` | **CloudFormation Stack using S3 as required** | **folderPath** `sec-infra/us-east-1/ops-monitor` · **stackName** `ops-monitor` · **account** `Infrastructure-PRD-SecurityInfra` · **AWS_REGION** `us-east-1` · **deploy** `no`, then `yes` · **removeManualChanges** `no` |
| `reader` | **ops-monitor reader StackSet** | **action** `plan`, then `deploy` |

In this README, **Run** `ops-monitor` or **Run** `reader` means a run with that row. Pick **AWS_REGION** `us-east-1` every time: your pipeline's default is eu-west-1, and the added step stops a run whose Region differs from the folder's.

## Contents

- [Where everything is](#where-everything-is)
- [Part 1. Prepare the branch (GitHub)](#part-1-prepare-the-branch-github)
- [Part 2. After the merge: deploy](#part-2-after-the-merge-deploy)
- [Part 3. Every change, through Git](#part-3-every-change-through-git)
- [Part 4. The reader StackSet pipeline](#part-4-the-reader-stackset-pipeline)
- [Part 5. The new email](#part-5-the-new-email)
- [Part 6. If something goes wrong](#part-6-if-something-goes-wrong)
- [Part 7. The code of the workflows](#part-7-the-code-of-the-workflows)

## Where everything is

**The ops-monitor folder** is `cloudformation/sec-infra/us-east-1/ops-monitor/`. **The reader folder** is `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/`.

| What | File | Run |
|---|---|---|
| Who gets the email, schedules, Regions, which checks, memory | `params.json` in the ops-monitor folder | `ops-monitor` |
| Thresholds, exceptions, WAF settings, EBS prices | `lambda/settings.json` in the ops-monitor folder, part of the code zip | `ops-monitor` |
| The checks | `lambda/checks/` in the ops-monitor folder | `ops-monitor` |
| The Lambda, its role, the report topic, the schedules | `ops-monitor-template.yaml` | `ops-monitor` |
| Zipping and uploading the code, setting `CodeS3Key` | `prepare.py` in the ops-monitor folder. The added step runs it | |
| The read-only role in every account | `ops-monitor-reader-stackset-template.yaml`: the role's template is inside it, under `TemplateBody` | `reader` |
| Where the StackSet deploys, the role names, extra policies | `params.json` in the reader folder: every parameter of the StackSet's stack | `reader` |
| Running the Lambda now | `.github/workflows/ops-monitor-run-now.yml` | |
| The reader pipeline | `.github/workflows/ops-monitor-reader-stackset.yml` ([Part 4](#part-4-the-reader-stackset-pipeline)) | |
| Your pipeline | `latest_cft_deployment.yml`, with the added step ([1.3](#13-add-the-step-to-your-pipeline), [7.3](#73-your-pipeline-with-the-added-step)) | |
| The sign-in roles | your `AWS-Landing-Zone` repository (`iam-roles-template.yml`) | your landing zone process |

---

## Part 1. Prepare the branch (GitHub)

### 1.1 What goes into the branch

Unzip `ops-monitor-git.zip`. Its folders are laid out as your repository:

```text
ops-monitor-git.zip
├── .github/
│   └── workflows/
│       ├── ops-monitor-reader-stackset.yml                     the reader pipeline (1.4, Part 4)
│       └── ops-monitor-run-now.yml                             runs the Lambda now (1.4)
└── cloudformation/
    ├── Managment/                                              IMS root, 390403857119
    │   └── us-east-1/
    │       └── ops-monitor-reader-stackset/
    │           ├── ops-monitor-reader-stackset-template.yaml   the StackSet, with the role's template inside
    │           └── params.json                                 every parameter of the StackSet's stack
    └── sec-infra/                                              security_infra, 119810927880
        └── us-east-1/
            └── ops-monitor/
                ├── build_lambda_zip.py                         zips lambda/ (prepare.py uses it)
                ├── lambda/                                     the code: opsmon.py, report.py, settings.json, checks/
                ├── ops-monitor-template.yaml
                ├── params.json
                └── prepare.py                                  the step added to your pipeline runs it (1.3)
```

- **One stack, one folder**, named after the stack, inside a Region folder. Each folder has one `*-template.yaml` and a `params.json`, as your pipeline expects.
- **The reader StackSet** carries the role's template inside its own template (`TemplateBody`), so nothing goes to S3 for it.
- **The Lambda** needs its code zipped and uploaded before the change set: `prepare.py` does that, through the step that you add to your pipeline (1.3).
- **Two new workflows:** the reader pipeline, and ops-monitor-run-now.

Which workflow deploys what, from now on:

| What | Workflow |
|---|---|
| `ops-monitor` (security_infra) | your pipeline |
| `ops-monitor-reader-stackset` (IMS root) | the reader pipeline |
| WAF IP sets and rule groups, and your other stacks | your pipeline, as today |
| Firewall Manager policy stacks | your direct deployment pipeline, as today |

If you copied `ops-monitor-deploy.yml`, `stackset-pipeline.yml` or `pipeline/cfn-changeset.sh` from an earlier zip into your repository, delete them in the same branch.

### 1.2 Create the branch and upload the stack folders

1. **Branch:** open the repository in GitHub. In the branch menu, type `ops-monitor` and choose **Create branch ops-monitor from** your default branch.
2. **The stack folders:** in the `ops-monitor` branch, choose **Add file → Upload files**. Drag in the folder `cloudformation` from the unzipped zip. The files go into your existing `Managment` and `sec-infra` folders, and nothing else there changes. Commit to `ops-monitor`.

### 1.3 Add the step to your pipeline

1. **Find your pipeline's file:** in **Actions**, choose **CloudFormation Stack using S3 as required**. Its file name is at the top, under the title: the file you sent me as `latest_cft_deployment_5.yml`.
2. In the `ops-monitor` branch, open that file in `.github/workflows/` and choose the pencil icon.
3. Select all its text (Ctrl+A, or Cmd+A on a Mac) and delete it. Copy all of the code in [7.3](#73-your-pipeline-with-the-added-step), paste it, and commit to `ops-monitor`.

7.3 is the file you sent me, with one step added in the `changeset` job (📝 Change set): after the job's sign-in and its `Hop 2 check`, right above `- name: Create change set`. Replacing the whole file avoids indentation mistakes. This is the step:

```yaml
      - name: Prepare the stack folder (prepare.py, when the folder has one)
        env:
          FOLDER: cloudformation/${{ inputs.folderPath }}
        run: |
          set -euo pipefail
          FOLDER=${FOLDER%/}
          case "/$FOLDER/" in
            */../*) echo "::error::The folder path must not contain '..': $FOLDER"; exit 1 ;;
          esac
          if [ ! -d "$FOLDER" ]; then
            echo "::error::No folder $FOLDER in this commit."
            exit 1
          fi
          run_region=${AWS_REGION:-${AWS_DEFAULT_REGION:-}}
          folder_region=$(tr '/' '\n' <<< "$FOLDER" | grep -E '^[a-z]{2}(-[a-z]+)+-[0-9]$' | tail -n 1 || true)
          if [ -n "$folder_region" ] && [ -n "$run_region" ] && [ "$folder_region" != "$run_region" ]; then
            echo "::error::$FOLDER is for $folder_region, but this run is in $run_region. Run it again with Region $folder_region."
            exit 1
          fi
          if [ -f "$FOLDER/prepare.py" ]; then
            echo "Running $FOLDER/prepare.py"
            python3 "$FOLDER/prepare.py"
          else
            echo "No prepare.py in $FOLDER: nothing to build."
          fi
```

On every run, the step:

- stops the run when the folder names a Region and the run is in another Region, for example the ops-monitor folder with your pipeline's default eu-west-1. Nothing is uploaded and no change set is created;
- runs the folder's `prepare.py`, if there is one. Every other folder gets one line in the log, `No prepare.py in …: nothing to build.`, and runs as before.

It runs signed in to the stack's account, so it uploads as that account's role, and before **Create change set**, which then reads the `params.json` with the real `CodeS3Key`.

**Check it in the pull request** (1.6), under **Files changed**: your pipeline's file shows only these lines, as added (green), and nothing removed (red). Anything red means that your file in GitHub differs from the one you sent me. Then don't merge: send me the file from GitHub.

### 1.4 Add the two new workflows

1. **The reader pipeline:** in the `ops-monitor` branch, choose **Add file → Create new file**. Name it `.github/workflows/ops-monitor-reader-stackset.yml`; typing the slashes makes the folders. Copy all of the code in [7.1](#71-ops-monitor-reader-stacksetyml), paste it, and commit to `ops-monitor`.
2. **ops-monitor-run-now:** the same way, as `.github/workflows/ops-monitor-run-now.yml`, with the code in [7.2](#72-ops-monitor-run-nowyml).

Part 7 holds the same two files as the zip's `.github/workflows/` folder. Copy them from Part 7 because your computer may hide that folder: its name starts with a dot.

Both sign in the way your pipeline does, with the roles from its **Pick the roles** table, already filled in:

- ops-monitor-run-now, as `Infrastructure-PRD-SecurityInfra`: IMS root, then security_infra, as `iamr-secinfra-prd-deploy`:

```yaml
  # ---- Sign-in, the same as your CloudFormation pipeline for Infrastructure-PRD-SecurityInfra ("Pick the roles") ----
  # GitHub signs in to IMS root as ROLE_NAME (hop 1), then to the same-named role in security_infra (hop 2).
  ROLE_NAME: iamr-secinfra-prd-deploy
  IMS_ACCOUNT_ID: "390403857119"
  SEC_INFRA_ACCOUNT_ID: "119810927880"
```

- the reader pipeline, as `Root-IMS`: IMS root itself, in one hop, as `iamr-plat-prd-deploy`:

```yaml
  # ---- The stack, and the sign-in: the Root-IMS row of your CloudFormation pipeline's "Pick the roles" table ----
  STACK: ops-monitor-reader-stackset
  DIR: cloudformation/Managment/us-east-1/ops-monitor-reader-stackset
  REGION: us-east-1
  IMS_ROOT_ACCOUNT: "390403857119"
  ROLE: iamr-plat-prd-deploy   # one hop, in IMS root itself
```

Like your pipeline, they use `actions/checkout@v4`, `aws-actions/configure-aws-credentials@v4` and `runs-on: ubuntu-latest`.

### 1.5 Check the two parameter files

Both stacks exist already, so Git must hold their values. Otherwise the first run changes them.

1. **The Lambda**, `params.json` in the ops-monitor folder. It holds what you set up on 5 December:

```json
[
  {"ParameterKey": "CodeS3Bucket", "ParameterValue": "ops-monitor-119810927880"},
  {"ParameterKey": "CodeS3Key", "ParameterValue": "SET-BY-prepare.py"},
  {"ParameterKey": "StateBucket", "ParameterValue": "ops-monitor-119810927880"},
  {"ParameterKey": "NotifyEmail", "ParameterValue": "kunal.shrivastava@tescoinsurance.com"},
  {"ParameterKey": "EmailSender", "ParameterValue": ""},
  {"ParameterKey": "ScheduleState", "ParameterValue": "DISABLED"},
  {"ParameterKey": "Regions", "ParameterValue": "us-east-1,eu-west-1"},
  {"ParameterKey": "ExcludeAccountIds", "ParameterValue": ""},
  {"ParameterKey": "EnabledChecks", "ParameterValue": "waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention"},
  {"ParameterKey": "ReportAlways", "ParameterValue": "true"},
  {"ParameterKey": "ReportUtcOffset", "ParameterValue": "+05:30"},
  {"ParameterKey": "ScheduleExpression", "ParameterValue": "cron(0 6 * * ? *)"},
  {"ParameterKey": "ScheduleTimezone", "ParameterValue": "Asia/Kolkata"},
  {"ParameterKey": "ExtraScheduleExpression", "ParameterValue": "cron(0 7 ? * MON *)"},
  {"ParameterKey": "ExtraScheduleChecks", "ParameterValue": "iam-unused-policies"},
  {"ParameterKey": "MemorySize", "ParameterValue": "1024"}
]
```

   - `NotifyEmail` matters most: an empty value in Git means no more emails.
   - `ScheduleState` is `DISABLED`. If you turned the schedule on in the console since, set it to `ENABLED`.
   - Leave `CodeS3Key` as `SET-BY-prepare.py`. `prepare.py` sets the real key on every run. Without the step from 1.3, CloudFormation refuses that value, so nothing changes by mistake.
   - Parameters that the file doesn't list keep the stack's current value, as your pipeline always does.

2. **The reader StackSet**, `params.json` in the reader folder. It lists every parameter of the StackSet's stack:

```json
[
  {"ParameterKey": "TargetOuIds", "ParameterValue": "KEEP-CURRENT"},
  {"ParameterKey": "CallAs", "ParameterValue": "SELF"},
  {"ParameterKey": "CentralAccountId", "ParameterValue": "119810927880"},
  {"ParameterKey": "ReaderRoleName", "ParameterValue": "OpsMonitorReader"},
  {"ParameterKey": "LambdaRoleName", "ParameterValue": "ops-monitor-lambda"},
  {"ParameterKey": "ExtraManagedPolicyArns", "ParameterValue": ""}
]
```

   `TargetOuIds` is `KEEP-CURRENT`: the reader pipeline keeps the stack's current value, your root ID, and prints it in the log. You don't need the console to look it up. Later, you can put the printed value in place of `KEEP-CURRENT` ([2.5](#25-later)).

### 1.6 Raise the pull request

1. Choose **Compare & pull request**, or **Pull requests → New pull request** with base your default branch and compare `ops-monitor`.
2. Title: `ops-monitor: account folders, reader StackSet pipeline and run-now workflow`.
3. Description, to paste:

```text
ops-monitor moves into Git, in the account folders.

- cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/: the stack that runs the StackSet
  ops-monitor-reader (the read-only role OpsMonitorReader in every account). The role's template is now
  inside the stack template instead of S3.
- cloudformation/sec-infra/us-east-1/ops-monitor/: the ops-monitor Lambda stack, its code (lambda/), and
  prepare.py, which zips and uploads the code.
- .github/workflows/ops-monitor-reader-stackset.yml: the reader StackSet's pipeline. plan shows what Git
  would change, deploy applies it, run-stackset runs the StackSet again as it is.
- .github/workflows/ops-monitor-run-now.yml: runs the Lambda once and shows the result. It deploys nothing.
- latest_cft_deployment.yml: one added step in the Change set job, before Create change set. It runs the
  folder's prepare.py if there is one, and stops a run whose Region differs from the folder's. Folders
  without prepare.py run as before.

Both stacks exist already (created in the console on 5 December); the parameter files hold their current
values. Nothing deploys on merge: each pipeline is started by hand, showing the changes first.
Tested offline: the first runs change only ReaderStackSet (where its template is kept; the roles stay the
same) and the Lambda's role and code.
```

4. Choose **Create pull request**. Nothing runs and nothing in AWS changes until it is merged and you start a workflow.

---

## Part 2. After the merge: deploy

Run everything from your default branch, after the merge. GitHub shows **Run workflow** only for workflows that are on the default branch, so the two new workflows appear in **Actions** after the merge, and your pipeline gets its step then.

### 2.1 Merge

1. When the pull request is approved, choose **Merge pull request**, then **Confirm merge**.
2. In **Actions**, check that **ops-monitor reader StackSet** and **ops-monitor-run-now** are listed on the left.

### 2.2 The reader StackSet

1. **Actions → ops-monitor reader StackSet → Run workflow.** Use workflow from your default branch, **action** `plan`, **accounts** empty.
2. Read the log. From the offline test, which has `r-ab12` where you have your root ID:

```text
Stack:       ops-monitor-reader-stackset
Account:     IMS root (390403857119), role iamr-plat-prd-deploy
Region:      us-east-1
Template:    cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/ops-monitor-reader-stackset-template.yaml (7634 bytes)
Parameters:  cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/params.json
Action:      plan
Hop 1 (GitHub -> IMS Root): arn:aws:sts::390403857119:assumed-role/iamr-plat-prd-deploy/ims-root-777
Stack ops-monitor-reader-stackset: CREATE_COMPLETE
StackSet ops-monitor-reader (ACTIVE, SERVICE_MANAGED), automatic deployment on
  Targets: r-ab12
  Regions: us-east-1
  Stack instances: 4
    CURRENT: 4
Drift: IN_SYNC (DETECTION_COMPLETE)
Parameters:
  CallAs                  SELF   [params.json]
  TargetOuIds             r-ab12   [KEEP-CURRENT: the stack's value]
  CentralAccountId        119810927880   [params.json]
  ReaderRoleName          OpsMonitorReader   [params.json]
  LambdaRoleName          ops-monitor-lambda   [params.json]
  ExtraManagedPolicyArns  (empty)   [params.json]
Change set stackset-777-1:
  Modify  ReaderStackSet  AWS::CloudFormation::StackSet
    ReaderStackSet TemplateBody: Add
    ReaderStackSet TemplateURL: Remove
      now: https://ops-monitor-templates-390403857119.s3.us-east-1.amazonaws.com/ops-monitor/ops-monitor-reader.yaml
      Git: -
StackSet ops-monitor-reader:
  Targets: the same as now (r-ab12).
  Regions: the same as now (us-east-1).
  Template of the stack instances: 6 line(s) differ:
    --- now
    +++ Git
    @@ -2,7 +2,7 @@
     Description: >-
       OpsMonitorReader: read-only role that the central ops-monitor Lambda assumes in this account (hop 2).
    -  Don't deploy this file yourself: upload it to S3 and give its Object URL to the ops-monitor-reader-stackset
    -  stack, which puts it in every account through the StackSet ops-monitor-reader (us-east-1 only; IAM is
    -  global). Only the Lambda role named below, in the central account, can assume it.
    +  The StackSet ops-monitor-reader puts it in every account (us-east-1 only; IAM is global). Only the Lambda
    +  role named below, in the central account, can assume it. Change it in Git, in
    +  ops-monitor-reader-stackset-template.yaml (this text is inside that file), never in an account.
     
     Parameters:
action = plan: the change set stackset-777-1 is NOT executed. Nothing changed.
To deploy, run again with action = deploy: it makes a new change set from the same files.
Or review and execute this change set in the CloudFormation console:
  https://us-east-1.console.aws.amazon.com/cloudformation/home?region=us-east-1#/stacks/changesets/changes?stackId=arn%3Aaws%3Acloudformation%3Aus-east-1%3A390403857119%3Astack%2Fops-monitor-reader-stackset%2F9f8e7d6c&changeSetId=arn%3Aaws%3Acloudformation%3Aus-east-1%3A390403857119%3AchangeSet%2Fstackset-777-1%2F0a1b2c3d
```

   What it says:
   - `TargetOuIds` keeps the stack's value. That is your root ID: note it down for 2.5.
   - One change: Modify `ReaderStackSet`. Its template moves from S3 (`TemplateURL`) into the stack template (`TemplateBody`).
   - The StackSet keeps the same targets and Region. The role's template differs only in its `Description` text, so the roles stay the same.

   Any other change or difference means that a file differs from what runs today. Stop, and send me the log.
3. Run it again with **action** `deploy`. The StackSet updates every account, 25% of the accounts at a time, in a few minutes. The end of the log, from the offline test:

```text
Executing stackset-777-1. The stack waits until every stack instance is done: minutes, longer with many accounts.
Stack ops-monitor-reader-stackset: UPDATE_COMPLETE
StackSet ReaderStackSet, operation op-2: UPDATE SUCCEEDED
  Accounts and Regions: 4
    SUCCEEDED: 4
Deployed: ops-monitor-reader-stackset
```

   Every account should say `SUCCEEDED`. If an account fails, the log lists it with the reason and the run fails ([Part 6](#part-6-if-something-goes-wrong)).

### 2.3 The Lambda (your pipeline)

1. **Actions → CloudFormation Stack using S3 as required → Run workflow**, from your default branch: **folderPath** `sec-infra/us-east-1/ops-monitor`, **stackName** `ops-monitor`, **account** `Infrastructure-PRD-SecurityInfra`, **AWS_REGION** `us-east-1`, **deploy** `no`, **removeManualChanges** `no`.
2. Read the **📝 Change set** job's log. The added step runs first, then your change set. From the offline test, without the long property lines:

```text
Running cloudformation/sec-infra/us-east-1/ops-monitor/prepare.py
Wrote /home/runner/work/_temp/ops-monitor.k3QxZ1/ops-monitor-lambda.zip: 10 files (checks/__init__.py, checks/backup_jobs.py, checks/ebs_unattached.py, checks/iam_unused_policies.py, checks/log_retention.py, checks/patch_compliance.py, checks/waf_amr.py, opsmon.py, report.py, settings.json)
S3 key the pipeline would use: ops-monitor/ops-monitor-lambda-e1ec6002e42bd3f0.zip
Uploaded the Lambda code to s3://ops-monitor-119810927880/ops-monitor/ops-monitor-lambda-e1ec6002e42bd3f0.zip
CodeS3Key = ops-monitor/ops-monitor-lambda-e1ec6002e42bd3f0.zip (set in params.json for this run only)
🧪 Checking template…
✔ Template OK – 25 parameter(s) declared
📋 Parameters (25)
   CodeS3Bucket = ops-monitor-119810927880
   CodeS3Key = ops-monitor/ops-monitor-lambda-e1ec6002e42bd3f0.zip
   NotifyEmail = kunal.shrivastava@tescoinsurance.com
   …
📝 Creating drift-aware UPDATE change set gha-777-1 (compared with the live resources)…
✅ No manual changes will be removed – nothing changed outside CloudFormation gets overwritten.

📋 Template changes that will be APPLIED if you execute this: 0 to add · 2 to modify · 0 to remove

   🔧 Modify   Function                               AWS::Lambda::Function
        …
   🔧 Modify   LambdaRole                             AWS::IAM::Role
        …

✅ Change set gha-777-1 is ready. Nothing has been deployed.
👉 Review and execute it in the AWS console (account 119810927880 · Infrastructure-PRD-SecurityInfra · us-east-1):
   https://us-east-1.console.aws.amazon.com/cloudformation/home?region=us-east-1#/stacks/changesets/changes?stackId=arn%3Aaws%3Acloudformation%3Aus-east-1%3A119810927880%3Astack%2Fops-monitor%2F9f8e7d6c&changeSetId=arn%3Aaws%3Acloudformation%3Aus-east-1%3A119810927880%3AchangeSet%2Fgha-777-1%2F0a1b2c3d
```

   Two changes, because this is the new version:
   - Modify `Function`: the new code (several addresses, exceptions, the new email, the WAF expiry check) and the new variables `EMAIL_SENDER` and `EXCLUDE_ACCOUNT_IDS`, both empty.
   - Modify `LambdaRole`: it may now unsubscribe an address that you remove from `NotifyEmail` (`sns:Unsubscribe`, on the report topic only), and read which WAF rule group versions are still available (`wafv2:ListAvailableManagedRuleGroupVersions`).

   Any other change, or a manual change to remove, means that `params.json` differs from the stack, or that someone changed it in the console. Stop, and send me the log.
3. Run it again with **deploy** `yes`. Or execute the change set from the console link in the log, as you do today.

### 2.4 Test, and the new email

1. **Actions → ops-monitor-run-now → Run workflow**, with **checks** `ebs-unattached` and **email** `no`. The job waits for the run and prints its summary. From the offline test:

```text
Running ops-monitor with {"source":"on-demand","checks":"ebs-unattached","email":false} and waiting for the result (a run can take up to 15 minutes).
{
  "subject": "[Ops Monitor (on-demand)] 2026-12-04: 1 issue - EBS 1",
  "report_sent": false,
  "sent_with": null,
  "recipients": {},
  "removed_emails": [],
  "accounts": 3,
  "checks": {
    "ebs-unattached": {
      "status": "ATTENTION",
      "issues": 1,
      "new": 0,
      "resolved": 0,
      "accepted": 0,
      "errors": 0
    }
  },
  "errors": [],
  "duration_s": 3,
  "peak_memory_mb": 30,
  "report_s3": "s3://ops-monitor-119810927880/ops-monitor/reports/2026/12/04/060000-on-demand.txt",
  "report_html": "https://us-east-1.console.aws.amazon.com/s3/object/ops-monitor-119810927880?region=us-east-1&bucketType=general&prefix=ops-monitor/reports/2026/12/04/060000-on-demand.html"
}
Full report: CloudWatch > Log groups > /aws/lambda/ops-monitor (search for 'Report text').
It is also in S3: report_s3 (text) and report_html (the page with tables; open it in the S3 console).
```

2. Run it with **checks** empty and **email** `yes`. The new email arrives ([Part 5](#part-5-the-new-email)).

From now on, change both stacks only through Git ([Part 3](#part-3-every-change-through-git)).

### 2.5 Later

- In `params.json` in the reader folder, you can put the root ID from 2.2's log in place of `KEEP-CURRENT`, in a pull request. The next **Run** `reader` then shows no changes.
- The template bucket, `ops-monitor-templates-390403857119`, is no longer used. Empty and delete it in the S3 console, or keep it.
- A new email address is confirmed in the SNS console ([3.1](#31-add-a-recipient)).

---

## Part 3. Every change, through Git

| You want to | Change | Run | How |
|---|---|---|---|
| Add a recipient | `NotifyEmail` | `ops-monitor` | [3.1](#31-add-a-recipient) |
| Remove a recipient | `NotifyEmail` | `ops-monitor` | [3.2](#32-remove-a-recipient) |
| Replace the team mailbox | `NotifyEmail`, twice | `ops-monitor` | [3.3](#33-replace-the-team-mailbox-without-a-gap) |
| Pause or resume the emails | `NotifyEmail` | `ops-monitor` | [3.4](#34-pause-and-resume-the-emails) |
| Email only when something needs attention | `ReportAlways` | `ops-monitor` | [3.5](#35-email-only-when-something-needs-attention) |
| Send the WAF emails to other people | `subscription_emails` in `settings.json` | `ops-monitor` | [3.6](#36-send-the-waf-emails-to-other-addresses) |
| Get an HTML email | `EmailSender`, and SES | `ops-monitor` | [3.7](#37-an-html-email-amazon-ses) |
| Change the time of the daily run | `ScheduleExpression` | `ops-monitor` | [3.8](#38-change-the-time-of-the-daily-run) |
| Pause or resume the scheduled runs | `ScheduleState` | `ops-monitor` | [3.9](#39-pause-or-resume-the-scheduled-runs) |
| A weekly run of other checks | `ExtraScheduleExpression`, `ExtraScheduleChecks` | `ops-monitor` | [3.10](#310-a-weekly-run-of-other-checks) |
| Run a check now | nothing | ops-monitor-run-now | [3.11](#311-run-a-check-now) |
| Turn a check off or on | `EnabledChecks` | `ops-monitor` | [3.12](#312-turn-a-check-off-or-on) |
| Change a threshold | `settings.json` | `ops-monitor` | [3.13](#313-change-a-threshold) |
| Accept an issue on purpose | `exceptions` in `settings.json` | `ops-monitor` | [3.14](#314-accept-an-issue-on-purpose) |
| Leave out an account | `ExcludeAccountIds` | `ops-monitor` | [3.15](#315-leave-out-an-account) |
| Add a Region | `Regions` | `ops-monitor` | [3.16](#316-add-a-region) |
| Use your EBS prices | `monthly_price_per_gib` in `settings.json` | `ops-monitor` | [3.17](#317-use-your-ebs-prices) |
| A new account joins | nothing | | [3.18](#318-a-new-account-joins-the-organization) |
| A new OU | `TargetOuIds`, if you narrowed it | `reader` | [3.19](#319-a-new-ou) |
| Give the reader role a permission | `ops-monitor-reader-stackset-template.yaml` | `reader` | [3.20](#320-give-the-reader-role-a-permission) |
| Give the Lambda's role a permission | `ops-monitor-template.yaml` | `ops-monitor` | [3.21](#321-give-the-lambdas-own-role-a-permission) |
| Rename a role | both `params.json` files | `reader`, then `ops-monitor` | [3.22](#322-rename-a-role) |
| Add a check | a new file in `checks/`, and four small edits | `reader`, then `ops-monitor` | [3.23](#323-add-a-new-check) |
| Change a check's code | its file | `ops-monitor` | [3.24](#324-change-a-checks-code) |
| Take a new version of ops-monitor | the files from the new zip | `reader` if needed, then `ops-monitor` | [3.25](#325-take-a-new-version-of-ops-monitor) |
| Memory, speed, Python version | `MemorySize`, `MaxWorkers`, `Runtime` | `ops-monitor` | [3.26](#326-memory-speed-python-version) |
| Undo a change | revert the pull request | the same stack | [3.27](#327-undo-a-change) |
| A stack was changed in the console | Git, or **Remove manual changes** | that stack | [3.28](#328-someone-changed-a-stack-in-the-console) |
| Bring the buckets into Git | IaC generator | your pipeline | [3.29](#329-bring-the-buckets-into-git) |
| Remove ops-monitor | delete two stacks | | [3.30](#330-remove-ops-monitor) |

In each section below, **Run** `ops-monitor` means: run your pipeline with the `ops-monitor` row's inputs and **deploy** `no`, read the change set, then run it again with **deploy** `yes`. **Run** `reader` means: run the reader pipeline with **action** `plan`, read the plan, then run it with **action** `deploy`. Unless a section names the reader folder, the files are in the ops-monitor folder.

### 3.1 Add a recipient

**Edit** `params.json`. Add the address to `NotifyEmail`, after a comma:

```json
  {"ParameterKey": "NotifyEmail", "ParameterValue": "kunal.shrivastava@tescoinsurance.com,aws-team@example.com"},
```

**Run** `ops-monitor`. Change set: Modify `Function`, for the variable `NOTIFY_EMAIL`.

**Then** run ops-monitor-run-now with **email** `yes`. The run subscribes the new address, and SNS sends it an "AWS Notification - Subscription Confirmation" email. The new person confirms it in a way that protects the subscription:

1. Copy the **Confirm subscription** link in that email, without opening it.
2. In security_infra, us-east-1, open **Amazon SNS → Subscriptions**, select the pending subscription, choose **Confirm subscription**, and paste the link.

Do it within 48 hours. Confirmed this way, unsubscribing needs AWS credentials, so a click on "unsubscribe" in an email can't remove the address.

**Check:** the next email's ABOUT THIS REPORT shows the address with `(confirmed)`.

### 3.2 Remove a recipient

**Edit** `NotifyEmail`: delete the address. **Run** `ops-monitor`: Modify `Function`.

The next run, scheduled or from ops-monitor-run-now, unsubscribes the address. Its email says "Removed from the email list: … (no longer in NotifyEmail)". A subscription that is still waiting for confirmation has no ARN, so the run can't remove it; SNS deletes it after 48 hours unconfirmed.

### 3.3 Replace the team mailbox without a gap

1. Add the new mailbox (3.1), and confirm it.
2. Then remove the old one (3.2).

These are two pull requests, so the team always gets the report.

### 3.4 Pause and resume the emails

**Pause:** set `NotifyEmail` to `""` and run `ops-monitor`. The runs go on, and their reports are in S3 and CloudWatch Logs. Nothing is sent, and no subscription is removed.

**Resume:** put the addresses back and run `ops-monitor`. Nobody has to confirm again.

To stop the runs as well, see 3.9.

### 3.5 Email only when something needs attention

**Edit** `ReportAlways` in `params.json`:

```json
  {"ParameterKey": "ReportAlways", "ParameterValue": "false"},
```

**Run** `ops-monitor`. A day with nothing to report then sends no email.

### 3.6 Send the WAF emails to other addresses

The `waf-amr` check checks that `NotifyEmail` gets the AWS Managed Rules emails and the `waf-amr-alerts` alarm emails. To use other addresses for those, for example an on-call mailbox, **edit** `lambda/settings.json`:

```json
"waf-amr": {
  "subscription_emails": ["waf-oncall@example.com"],
```

**Run** `ops-monitor`. `NotifyEmail` still gets the daily report. With your settings (`auto_subscribe` false), the check reports any missing subscription, and you subscribe the address in the console and confirm it, as in Wednesday's steps.

### 3.7 An HTML email (Amazon SES)

SNS sends the email as plain text. ops-monitor can send the same report as an HTML email, with tables and colours, through Amazon SES instead.

1. **Sender:** in security_infra, us-east-1, open **Amazon SES → Identities → Create identity**. Choose **Email address**, enter the sender (a mailbox you can read, for example the team mailbox), and choose **Create identity**. Open the verification email and choose the link.
2. **Recipients:** check **Amazon SES → Account dashboard**. While the account is in the SES sandbox, SES sends only to verified addresses, at most 200 messages a day. Create an identity for each `NotifyEmail` address as well, or choose **Request production access**.
3. **Edit** `EmailSender` in `params.json`: the sender.

```json
  {"ParameterKey": "EmailSender", "ParameterValue": "aws-team@example.com"},
```

4. **Run** `ops-monitor`. Change set: Modify `LambdaRole` (the policy `ses-email`, which allows `ses:SendEmail` only from that address) and Modify `Function`.
5. Run ops-monitor-run-now with **email** `yes`. The job log shows `"sent_with": "ses"`.

**If the email doesn't arrive, or lands in junk:** the sender's domain may require DKIM signatures (DMARC). Ask your mail team to verify the domain in SES with Easy DKIM, which takes three CNAME records in DNS. Or go back to the text email: set `EmailSender` to `""`.

**If SES refuses a send**, for example because an address isn't verified, that run sends the text email through SNS instead. It starts with "NOTE: Could not send the HTML email with Amazon SES …".

While SES is on, the SNS subscriptions stay, but the topic gets no report except that fallback.

### 3.8 Change the time of the daily run

**Edit** `ScheduleExpression`, an EventBridge Scheduler expression in `ScheduleTimezone` (`Asia/Kolkata`). For 07:30 IST:

```json
  {"ParameterKey": "ScheduleExpression", "ParameterValue": "cron(30 7 * * ? *)"},
```

**Run** `ops-monitor`: Modify `DailySchedule`.

### 3.9 Pause or resume the scheduled runs

**Edit** `ScheduleState`: `DISABLED` or `ENABLED`. **Run** `ops-monitor`: Modify `DailySchedule` and Modify `ExtraSchedule`.

### 3.10 A weekly run of other checks

**Edit** `ExtraScheduleExpression` and `ExtraScheduleChecks`, the check IDs separated by commas:

```json
  {"ParameterKey": "ExtraScheduleExpression", "ParameterValue": "cron(0 7 ? * MON *)"},
  {"ParameterKey": "ExtraScheduleChecks", "ParameterValue": "iam-unused-policies,ebs-old-snapshots"},
```

**Run** `ops-monitor`. `ebs-old-snapshots` is the example check of 3.23: list it only once you've added it. An empty `ExtraScheduleExpression` removes that schedule.

### 3.11 Run a check now

Nothing changes in Git. Open **Actions → ops-monitor-run-now → Run workflow**:

- **checks:** check IDs separated by commas; empty means the daily checks.
- **email:** `no` puts the report only in the job log, CloudWatch Logs and S3; `yes` also emails it.

A run with **email** `no` doesn't save the state, so tomorrow's NEW marks don't change.

### 3.12 Turn a check off or on

**Edit** `EnabledChecks`, the IDs of the daily checks:

```json
  {"ParameterKey": "EnabledChecks", "ParameterValue": "waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention"},
```

**Run** `ops-monitor`.

### 3.13 Change a threshold

**Edit** `lambda/settings.json`. For example, to report unattached volumes only after 14 days:

```json
"ebs-unattached": {
  "min_age_days": 14,
```

**Run** `ops-monitor`: Modify `Function`. The settings are part of the code zip, and `prepare.py` names the zip after its content, so every change gives a new zip name and CloudFormation updates the code. The guide's table "Check settings" lists every setting.

### 3.14 Accept an issue on purpose

Some findings are accepted for a reason, for example an appliance that Systems Manager can't manage. Add an exception, with a reason and an end date, to that check's `exceptions` in `settings.json`. This example is an instance from your 5 December report:

```json
"patch-compliance": {
  "exceptions": [
    {"account": "119810927880", "match": "i-0c01c350eccdafc81", "reason": "<why, with the change or ticket number>", "until": "2027-06-30"}
  ]
}
```

| Field | Meaning |
|---|---|
| `reason` | Required. Shown next to the issue in the email |
| `account`, `region` | Optional. Only issues in this account or Region |
| `match` | Optional. Part of the resource ID or of the issue's text. Leave it out to accept every issue of the check in that account, for example a sandbox account for patching |
| `until` | Optional. A date like `2027-06-30`. After it, the issue comes back as NEW |

**Run** `ops-monitor`.

**Check:** the issue moves to **ACCEPTED** in the email, with its reason, and no longer counts in the subject or the totals. After `until`, the email lists the exception under "EXCEPTIONS THAT ENDED". An exception without a reason, or with an unknown field, is ignored, and the email says so under COULD NOT RUN EVERYTHING.

### 3.15 Leave out an account

**Edit** `ExcludeAccountIds`: account IDs separated by commas. For example, your Sandbox account:

```json
  {"ParameterKey": "ExcludeAccountIds", "ParameterValue": "036943221440"},
```

**Run** `ops-monitor`. Those accounts are never scanned, and ABOUT THIS REPORT names them. To leave out an account for one check only, use an exception without `match` (3.14).

### 3.16 Add a Region

**Edit** `Regions`:

```json
  {"ParameterKey": "Regions", "ParameterValue": "us-east-1,eu-west-1,eu-west-2"},
```

**Run** `ops-monitor`. The reader role is in IAM, which is global, so the StackSet doesn't change.

For WAF in that Region, also add it to `alert_regions` and `fms_regions` in `settings.json`, and create Wednesday's items there: the alerts topic, the alarm and the metric link. Otherwise `waf-amr` reports them missing.

### 3.17 Use your EBS prices

**Edit** `monthly_price_per_gib` under `ebs-unattached` in `settings.json`. These are USD per GiB-month for each volume type, storage only. The zip has the US East (N. Virginia) list prices. Put in the prices of your Regions, or your discounted rates. **Run** `ops-monitor`.

### 3.18 A new account joins the organization

Nothing to do. The StackSet deploys automatically to new accounts in its target (your root), so the new account gets the reader role. The next run lists and scans it.

If a run comes before the role exists, its email lists the account under COULD NOT RUN EVERYTHING ("cannot sign in"). That clears by itself.

### 3.19 A new OU

Nothing to do while `TargetOuIds` is your root, because every OU is under it. If you narrowed `TargetOuIds` to some OUs, add the new OU's ID in `params.json` in the reader folder, then **run** `reader`.

### 3.20 Give the reader role a permission

A new check, or a check that reads more, needs a permission. **Edit** `ops-monitor-reader-stackset-template.yaml` in the reader folder. The role's template is the text under `TemplateBody`, indented by 8 more spaces than usual. Add a statement under `Policies → ops-monitor-read → Statement`, with one `Sid` per check, lined up with the statements above it:

```yaml
                      - Sid: EbsOldSnapshots
                        Effect: Allow
                        Action: ec2:DescribeSnapshots
                        Resource: "*"
```

**Run** `reader`: Modify `ReaderStackSet`. The StackSet updates the role in every account, which takes a few minutes. Add only read actions: the role must stay read-only.

To attach an AWS managed policy instead, set `ExtraManagedPolicyArns` in the reader folder's `params.json`, as ARNs separated by commas.

### 3.21 Give the Lambda's own role a permission

This is for what a check's `finish()` does in security_infra: its `CENTRAL_PERMISSIONS`. **Edit** `LambdaRole` in `ops-monitor-template.yaml`. **Run** `ops-monitor`: Modify `LambdaRole`.

### 3.22 Rename a role

The reader roles trust the Lambda's role by its name, so change both `params.json` files in one pull request. Add the same keys and values to each of them:

```json
  {"ParameterKey": "ReaderRoleName", "ParameterValue": "<new reader role name>"},
  {"ParameterKey": "LambdaRoleName", "ParameterValue": "<new Lambda role name>"},
```

**Run** `reader` and deploy it, then **run** `ops-monitor` and deploy it, one right after the other and not around 06:00. Between the two, the Lambda can't sign in. CloudFormation replaces a role whose name changes, so the old roles are deleted.

### 3.23 Add a new check

The example is `ebs-old-snapshots`: the EBS snapshots that an account owns and that are older than a year. It was tested offline exactly as written here.

1. **Edit** `lambda/checks/`: add a new file, `ebs_old_snapshots.py`:

```python
# lambda/checks/ebs_old_snapshots.py, in the ops-monitor folder
"""ebs-old-snapshots: EBS snapshots this account owns that are older than max_age_days.

Only the account's own snapshots are read (OwnerIds=["self"]). Without it, EC2 also returns every public
snapshot in the Region.
"""
from datetime import timedelta

ID = "ebs-old-snapshots"
TITLE = "Old EBS snapshots"
SHORT = "snapshots"
ADVICE = ("Delete the snapshots nobody needs, or move them to the archive tier. Keep the ones that an AMI or a "
          "backup plan uses.")
SCOPE = "region"
ON_DEMAND = True   # not in the daily run until you add it to EnabledChecks
DEFAULTS = {"max_age_days": 365}
PERMISSIONS = ["ec2:DescribeSnapshots"]


def scan(t, settings, out):
    ec2 = t.client("ec2")
    cutoff = t.now - timedelta(days=settings["max_age_days"])
    for page in ec2.get_paginator("describe_snapshots").paginate(OwnerIds=["self"]):
        for snap in page.get("Snapshots", []):
            if snap["StartTime"] > cutoff:
                continue
            out.count("old")
            out.count("gib", snap.get("VolumeSize", 0))
            out.issue(f"snapshot|{snap['SnapshotId']}",
                      f"{snap['SnapshotId']}: from a {snap.get('VolumeSize', '?')} GiB volume, taken "
                      f"{snap['StartTime']:%Y-%m-%d} ({(t.now - snap['StartTime']).days} days ago). "
                      f"{snap.get('Description', '')}".strip())


def headline(counts, settings):
    return (f"{counts.get('old', 0):,} snapshot(s) older than {settings['max_age_days']} days, from volumes of "
            f"{counts.get('gib', 0):,} GiB in total.")
```

2. **Edit** `lambda/checks/__init__.py`: add the module to the import line and to `ALL`:

```python
# lambda/checks/__init__.py, in the ops-monitor folder
from . import backup_jobs, ebs_old_snapshots, ebs_unattached, iam_unused_policies, log_retention, patch_compliance, waf_amr

ALL = {m.ID: m for m in (waf_amr, backup_jobs, patch_compliance, ebs_unattached, log_retention,
                         iam_unused_policies, ebs_old_snapshots)}
```

3. **Edit** `ops-monitor-reader-stackset-template.yaml`: add the permission, as in 3.20.
4. **Edit** `lambda/settings.json`: add its settings:

```json
"ebs-old-snapshots": {"max_age_days": 365, "exceptions": []},
```

5. **When it runs:** `ON_DEMAND = True` keeps it out of the daily run. Add it to `ExtraScheduleChecks` for the weekly run (3.10), or to `EnabledChecks` for the daily run (3.12), or use only ops-monitor-run-now.
6. Put all of it in one pull request. After the merge:
   - **run** `reader`;
   - then **run** `ops-monitor`;
   - then ops-monitor-run-now with **checks** `ebs-old-snapshots` and **email** `no`.

The rules for a check are at the top of `checks/__init__.py`. The key that you give `out.issue()` must stay the same from run to run, here the snapshot ID: that is how the report tells new issues from old ones.

### 3.24 Change a check's code

**Edit** its file in `lambda/checks/`. **Run** `ops-monitor`: Modify `Function`. Then test it with ops-monitor-run-now, **checks** the check's ID, **email** `no`.

### 3.25 Take a new version of ops-monitor

When you get a new zip from me, update these files in a branch:

- In the ops-monitor folder: `lambda/`, except `settings.json` (copy any new settings into yours), `ops-monitor-template.yaml`, `prepare.py` and `build_lambda_zip.py`.
- In the reader folder: `ops-monitor-reader-stackset-template.yaml`.
- `.github/workflows/ops-monitor-run-now.yml` and `.github/workflows/ops-monitor-reader-stackset.yml`.
- The step in your pipeline, only if 1.3's step changed.

Keep your two `params.json` files. A parameter that isn't in the file gets the template's default, so add new parameters only when you need another value.

**Run** `reader` only if `ops-monitor-reader-stackset-template.yaml` changed. Then **run** `ops-monitor`.

### 3.26 Memory, speed, Python version

**Edit** `MemorySize` (default 1024) or `MaxWorkers` (default 8, the accounts scanned in parallel) in `params.json`. The job log of ops-monitor-run-now shows `peak_memory_mb` and `duration_s`, so you can see the headroom.

The Python version is `Runtime: python3.13` in `ops-monitor-template.yaml`. When AWS announces the end of support for it, change it there, **run** `ops-monitor`, and test with ops-monitor-run-now.

### 3.27 Undo a change

1. Open the merged pull request in GitHub and choose **Revert**.
2. Merge the revert pull request.
3. Run the same row's pipeline again.

The old code zip is still in S3 under its content name, so the change set goes back to it exactly.

### 3.28 Someone changed a stack in the console

The next drift check, in either pipeline, says `DRIFTED` and lists the resources. Your pipeline's change set also lists the manual changes that deploying would remove, and with **removeManualChanges** `no` it doesn't deploy them away. Then either:

- **Keep it:** change Git to match, then run.
- **Undo it**, for `ops-monitor`: run your pipeline with **deploy** `yes` and **removeManualChanges** `yes`. Its drift-aware change set puts the resources back to what Git says, and its log lists each manual change that goes. For `reader`, the reader pipeline has no such switch: put the StackSet back on the StackSets page, or change it in Git so that the next deploy sets it.

A parameter changed in the console with **Update stack** isn't drift. The next Git run sets it back to the file's value.

### 3.29 Bring the buckets into Git

The code and state bucket, `ops-monitor-119810927880` in security_infra, was made in the console. When you have console access, adopt it with IaC generator, in security_infra, us-east-1:

1. **IaC generator → Start a new scan → Scan specific resources**, type `AWS::S3::Bucket`, and wait for the scan.
2. **Create template → Start from a new template**, name `ops-monitor-bucket`, **Deletion policy** and **Update replace policy** `Retain`, then pick the bucket.
3. **Import to stack**, stack name `ops-monitor-bucket`, and wait for `IMPORT_COMPLETE`.
4. Commit the template as `ops-monitor-bucket-template.yaml`, with a `params.json` that holds `[]`, in the folder `sec-infra/us-east-1/ops-monitor-bucket`. Run your pipeline with **folderPath** `sec-infra/us-east-1/ops-monitor-bucket`, **stackName** `ops-monitor-bucket`, **account** `Infrastructure-PRD-SecurityInfra`, **AWS_REGION** `us-east-1`, **deploy** `no`: expect no changes.

The `ops-monitor` stack keeps using the bucket by name, so nothing else changes. The template bucket in IMS root, `ops-monitor-templates-390403857119`, isn't used after 2.2. Delete it rather than adopt it.

### 3.30 Remove ops-monitor

1. Delete the stack `ops-monitor` in security_infra.
2. Delete the stack `ops-monitor-reader-stackset` in IMS. That deletes the StackSet and the reader roles.
3. Remove the two folders and `ops-monitor-run-now.yml` from Git.

The buckets, the saved reports and the WAF topics' subscriptions stay.

---

## Part 4. The reader StackSet pipeline

`.github/workflows/ops-monitor-reader-stackset.yml`, **ops-monitor reader StackSet** in **Actions**, is the pipeline of one stack: `ops-monitor-reader-stackset`, in IMS root, us-east-1. That stack holds the StackSet `ops-monitor-reader` as an `AWS::CloudFormation::StackSet` resource, and the StackSet puts the role `OpsMonitorReader` in every account. The stack, its folder, its account and its Region are fixed in the file, so a run needs no folder, account or Region.

### 4.1 Its three actions

| **action** | What it does | Changes AWS |
|---|---|---|
| `plan` (the default) | Shows the stack and every account's stack instance, checks drift, and creates a change set: every parameter, what changes in the stack, the targets and Regions, and the role's template line by line. The change set waits, with its console link in the log | No |
| `deploy` | The same, then executes the change set. The stack updates the StackSet, and the StackSet updates the accounts. The log shows every account's result | Yes: what Git changed |
| `run-stackset` | Runs the StackSet again, as it is now: its current template and parameters, not Git's. Every account's stack instance, or only those in **accounts**, is updated. The log shows every account's result | Only accounts whose stack instance was out of date |

**accounts** is for `run-stackset` only: 12-digit account IDs, separated by commas. Empty means every account.

### 4.2 What a run does

| Step | `plan`, `deploy` | `run-stackset` |
|---|---|---|
| 1. Prepare | Checks the folder's files: one `*-template.yaml` of at most 51,200 bytes and a `params.json` list. Checks **accounts**. A mistake stops here, before the sign-in | the same |
| Sign-in | IMS root, as `iamr-plat-prd-deploy`, in one hop, like your pipeline's `Root-IMS`. The `Hop 1 check` stops the run under any other role | the same |
| 2. Now | The stack's status. The StackSet's targets, Regions and stack instances, counted by status, with every one that isn't `CURRENT` and why | the same |
| 3. Drift check | The stack's drift. Information only | skipped |
| 4. Change set | Every parameter with where its value comes from, the change set, and for the StackSet: targets, Regions and the role's template | skipped |
| 5. Deploy | `plan`: stops, with the console link. `deploy`: executes, waits, then every account's result | skipped |
| 6. Run StackSet | skipped | Updates the stack instances, with the speed and failure tolerance in the template's `OperationPreferences` (25% of the accounts at a time; at most 10% may fail). Waits, then every account's result |

A `plan` or `deploy` with nothing to change says `No changes: the stack and its StackSet already match Git.`

### 4.3 params.json

- It lists every parameter of the template. A parameter that isn't listed keeps the stack's current value, or takes the template's default for a new stack. The log says which, for each one.
- `KEEP-CURRENT` keeps the stack's current value and shows it in the log. It doesn't work for a new stack, or in your pipeline, where the template refuses it.
- A key that the template doesn't have stops the run.

### 4.4 What to look for in the plan

- **Targets removed:** a warning such as `targets removed: r-ab12. Deploying DELETES the stack instances there, with their resources.` Deploy only if that's what you want.
- **Targets or Regions added:** new stack instances, in the accounts of those OUs or in that Region.
- **The role's template:** `the same as now`, `the same content as now; only comments or layout differ`, or the lines that differ, with `-` for now and `+` for Git.
- **Drift:** `DRIFTED` means that someone changed the stack or its StackSet outside Git, for example on the StackSets page. The change set shows what Git sets; a change that Git doesn't touch stays ([3.28](#328-someone-changed-a-stack-in-the-console)).

### 4.5 Run the StackSet again

Use **action** `run-stackset`:

- **after accounts failed:** a deploy can succeed although a few accounts failed, at most 10% of them. Those accounts keep the old template, their stack instances are `OUTDATED`, and step 2 of every run lists them with the reason. Fix the cause, then run `run-stackset` with those accounts in **accounts**;
- **when you want the current template applied again**, to every account or to some.

What it doesn't do:

- **It doesn't deploy Git's changes.** That is `deploy`.
- **It doesn't add accounts.** A new account gets its stack instance from the StackSet's automatic deployment ([3.18](#318-a-new-account-joins-the-organization)).
- **It doesn't re-create a role that someone deleted by hand.** CloudFormation doesn't notice that: the account's stack instance looks up to date, so the update changes nothing there. The daily email shows such an account under COULD NOT RUN EVERYTHING ("cannot sign in").

From the offline test: an account failed in a deploy, its cause was fixed, and `run-stackset` ran with that account in **accounts**:

```text
Stack ops-monitor-reader-stackset: UPDATE_COMPLETE
StackSet ops-monitor-reader (ACTIVE, SERVICE_MANAGED), automatic deployment on
  Targets: r-ab12
  Regions: us-east-1
  Stack instances: 10
    CURRENT: 9
    OUTDATED: 1
    555555555503 us-east-1: OUTDATED FAILED ResourceLogicalId:ReaderRole, ResourceType:AWS::IAM::Role, ResourceStatusReason:Access denied by a service control policy.
Running the StackSet as it is now: its current template and parameters, not Git's. Changes in Git need action = deploy.
StackSet ReaderStackSet, operation op-3: updating the stack instances in accounts 555555555503, Region(s) us-east-1.
  Operation preferences, from the template: {"MaxConcurrentPercentage":25,"FailureTolerancePercentage":10}
StackSet ReaderStackSet, operation op-3: UPDATE SUCCEEDED
  Accounts and Regions: 1
    SUCCEEDED: 1
Done: the stack instances in accounts 555555555503 have the StackSet's current template.
```

### 4.6 Another StackSet

To run another StackSet the same way, for example Wednesday's metric-link StackSet:

1. Adopt it into a stack in IMS root, in its Region, with IaC generator: scan the type `AWS::CloudFormation::StackSet`, create a template from the StackSet, then **Import to stack**.
2. Commit the template as `<stack name>-template.yaml`, with a `params.json` (`[]` when the template has no parameters), in `cloudformation/Managment/<Region>/<stack name>/`. Check that `StackInstancesGroup` lists every target and Region that the StackSet has today: a target missing from the template is removed at the next deploy.
3. Copy `ops-monitor-reader-stackset.yml` to a new file in `.github/workflows/`. In the copy, change `name:`, `run-name:`, the `concurrency` group, and `STACK`, `DIR` and `REGION` in its `env` block.
4. Run it with **action** `plan`. Expect no changes.

### 4.7 What it doesn't do

- **Other stacks:** a stack without a StackSet, or in another account, goes through your pipeline.
- **A template over 51,200 bytes:** the pipeline sends the template inline, which CloudFormation limits to 51,200 bytes. It stops and says so.
- **Undoing a console change to the StackSet:** the change set doesn't undo what Git doesn't change. Change the StackSet in Git, or put it back on the StackSets page.

---

## Part 5. The new email

The subject now gives the count per check, for example `189 issues (12 new) - patching 106, EBS 68, WAF 7, logs 7, backup 1`. The body, from the top:

- **AT A GLANCE:** one line per check, with its status, its issues (new, resolved, accepted) and its totals. For example: managed nodes and how many are healthy, the GiB and monthly cost of unattached volumes, or the backup jobs of the last 24 hours.
- **MOST ISSUES BY ACCOUNT:** the five accounts with the most issues, by check.
- **FULL REPORT, AS A WEB PAGE WITH TABLES:** a link to the same report as an HTML page in S3. Sign in to security_infra in the console first, then choose **Open**.
- **A section per check:**
  - **How to fix** comes first.
  - Issues are grouped by account and Region. **NEW** marks the ones that weren't in the previous report.
  - Long lists, such as the policies that use a topic, are under the issue, one per line.
  - **RESOLVED SINCE THE LAST REPORT**, **ACCEPTED**, and the rest follow.
- **ABOUT THIS REPORT:** every address with the state of its subscription, and where the full report is.

Three fixes from your 5 December report:

- The WAF section had nothing on expiry. The check did read `DaysToExpiry` in every account and Region, found no value anywhere, and said nothing. Now every report says what `DaysToExpiry` showed, also when it showed nothing. It also checks each pinned version against AWS WAF's list of available versions: a version that is no longer listed is scheduled to expire. That check needs no metric. AWS WAF publishes `DaysToExpiry` only for pinned versions in web ACLs that get traffic, so "no metric" can be normal.

- Systems Manager returns `-1` when it doesn't report the Critical and Security counts. The email no longer prints "-1 Critical, -1 Security". It says the counts weren't reported, and how many patches are missing.
- The WAF subscription line no longer repeats 8 rule groups and 19 policies in one line, twice. It gives the counts in the line, and the names under it.

A sample from the offline test, with your Regions and the WAF setup before Wednesday. Its account IDs are test IDs:

```text
Ops Monitor (on-demand): 7 issues need attention
Run: 2026-12-04 06:00 (UTC+05:30), on-demand run, 3 accounts, 2 Regions (eu-west-1, us-east-1), 11 s.

AT A GLANCE
  ATTENTION  AWS WAF managed rule groups: 7 issues. Web ACLs with managed rule groups: 3. Rule group versions in use: 4. Firewall Manager WAF policies: 2, with 3 managed rule group(s), 2 of them pinned to a version. Pinned versions: 2, none scheduled to expire. DaysToExpiry: nearest 150 days.
  OK         AWS Backup jobs: nothing needs attention. Jobs created in the last 24 hours: 5 (5 completed).
  OK         Patching (Systems Manager Patch Manager): nothing needs attention. 7 managed node(s), 7 without patch problems.
  OK         Unattached EBS volumes: nothing needs attention. No unattached volumes.
  OK         CloudWatch log groups that never expire: nothing needs attention. Every log group has a retention period.

FULL REPORT, AS A WEB PAGE WITH TABLES:
  https://us-east-1.console.aws.amazon.com/s3/object/ops-monitor-111111111111?region=us-east-1&bucketType=general&prefix=ops-monitor/reports/2026/12/04/060000-on-demand.html
  Sign in to the AWS console of account 111111111111 first, then choose Open.

======================================================================
waf-amr: AWS WAF managed rule groups  [ATTENTION]
7 issues. Web ACLs with managed rule groups: 3. Rule group versions in use: 4. Firewall Manager WAF policies: 2, with 3 managed rule group(s), 2 of them pinned to a version. Pinned versions: 2, none scheduled to expire. DaysToExpiry: nearest 150 days.
How to fix: Each line says what to change. Subscriptions: subscribe the address in the SNS console in that Region and confirm with authentication. Alarms, topics and metric links: guide Steps 2 to 4. After a console change, export it with IaC generator.

111111111111 security-infra (central account): 7
  - No email subscription for cloud-ops@example.com to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by 2 rule group(s) in 2 Firewall Manager policies). Subscribe it and confirm the email (auto_subscribe is off).
      Rule groups: AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet
      Firewall Manager policies: shop-cloudfront, shop-regional
  - The alerts topic arn:aws:sns:eu-west-1:111111111111:waf-amr-alerts does not exist. Create it in eu-west-1, or remove eu-west-1 from alert_regions in settings.json.
  - The alerts topic arn:aws:sns:us-east-1:111111111111:waf-amr-alerts does not exist. Create it in us-east-1, or remove us-east-1 from alert_regions in settings.json.
  - The central account isn't a CloudWatch monitoring account in eu-west-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
  - The central account isn't a CloudWatch monitoring account in us-east-1, so its expiry alarm can't see the metrics of 1 account(s) that use versioned rule groups there. Set up cross-account observability.
  - The expiry alarm waf-amr-DaysToExpiry is missing in eu-west-1, where versioned rule groups are in use. Create it in the central account.
  - The expiry alarm waf-amr-DaysToExpiry is missing in us-east-1, where versioned rule groups are in use. Create it in the central account.

SUMMARY
  DaysToExpiry: 1 version(s) with a value, in 1 account(s). The nearest: AWS/AWSManagedRulesCommonRuleSet Version_1.12 (CLOUDFRONT), 150 days.
  Pinned versions in use: 2, all still available: none is scheduled to expire.
  Subscriptions to arn:aws:sns:eu-west-1:111111111111:waf-amr-alerts (alarm emails): cloud-ops@example.com TOPIC MISSING.
  Subscriptions to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts (alarm emails): cloud-ops@example.com TOPIC MISSING.
  Subscriptions to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by 2 rule group(s) in 2 Firewall Manager policies): cloud-ops@example.com MISSING.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK)]

----------------------------------------------------------------------
ABOUT THIS REPORT
  Sent to: cloud-ops@example.com (confirmed)
  Full report: s3://ops-monitor-111111111111/ops-monitor/reports/2026/12/04/060000-on-demand.txt
  Change the recipients, checks, thresholds and exceptions in Git: params.json and lambda/settings.json in cloudformation/sec-infra/us-east-1/ops-monitor. The ops-monitor README has every change, step by step.
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor.
```

---

## Part 6. If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| `… is for us-east-1, but this run is in eu-west-1` | Your pipeline ran with its default **AWS_REGION**, eu-west-1, on a us-east-1 folder | Run again with **AWS_REGION** `us-east-1` |
| `No folder cloudformation/… in this commit` | A typo in **folderPath**, or the branch doesn't have the folder | Type the path under `cloudformation/` exactly: `sec-infra/us-east-1/ops-monitor` |
| `CodeS3Key` refused, with "the prepare step is missing" | Your pipeline ran without the added step, so `CodeS3Key` is still `SET-BY-prepare.py` | Add the step ([1.3](#13-add-the-step-to-your-pipeline)), and run from the default branch after the merge |
| `TargetOuIds` refused, in your pipeline | Your pipeline was run on the reader folder: `KEEP-CURRENT` works only in the reader pipeline | **Run** `reader` with the reader pipeline ([2.2](#22-the-reader-stackset)) |
| `… has no CodeS3Bucket value` | `CodeS3Bucket` is missing from `params.json` | Put it back: `ops-monitor-119810927880` |
| `AccessDenied` from `aws s3 cp` in the added step | The run signed in to another account, or the bucket name is wrong | **account** `Infrastructure-PRD-SecurityInfra`; `CodeS3Bucket` = `ops-monitor-119810927880` |
| More changes than expected in 2.2 or 2.3, or manual changes to remove | A file differs from what runs today, or someone changed the stack in the console | Don't deploy. Send me the log |
| Your pipeline's file shows red lines in the pull request | Your file in GitHub differs from the one you sent me | Don't merge. Send me the file from GitHub ([1.3](#13-add-the-step-to-your-pipeline)) |
| `Parameter 'NotifyEmail' must match pattern` | A mistake in the list | Addresses separated by commas, with no semicolons and no spaces inside an address |
| WAF SUMMARY: "DaysToExpiry: no metric in any of the … account(s) scanned" | AWS WAF published no value in the last 3 days. It publishes the metric only for pinned versions, in web ACLs that get traffic | Nothing, if the next line says that no pinned version is scheduled to expire. To see the metric yourself: in a member account that uses a pinned version, **CloudWatch → All metrics → WAFV2**, search `DaysToExpiry` |
| WAF: "cannot list the available versions of …" | The Lambda's role lacks `wafv2:ListAvailableManagedRuleGroupVersions`: the stack runs an older template | **Run** `ops-monitor` ([2.3](#23-the-lambda-your-pipeline)) |
| The drift check says `DRIFTED` | A change made in the console | [3.28](#328-someone-changed-a-stack-in-the-console) |
| ops-monitor-run-now or the reader pipeline: `AccessDenied` at the sign-in | The role's trust or name differs from your pipeline's | Compare the sign-in steps with your pipeline's **Pick the roles** row: `Infrastructure-PRD-SecurityInfra` for run-now, `Root-IMS` for the reader pipeline |
| Reader pipeline: `Wrong role after hop 1` | AWS gave the job another role than `iamr-plat-prd-deploy` | Check `ROLE` in the file against your pipeline's `Root-IMS` row |
| No **ops-monitor reader StackSet** or **ops-monitor-run-now** in **Actions** | The pull request isn't merged yet: GitHub lists only workflows on the default branch | Merge it ([2.1](#21-merge)) |
| Reader pipeline: `Accounts is only for action = run-stackset` or `Accounts: 12-digit account IDs …` | **accounts** was filled in for `plan` or `deploy`, or isn't a list of account IDs | Leave **accounts** empty, or type IDs such as `111111111111,222222222222` |
| Reader pipeline: `No stack instance of this StackSet in: …` | That account has no reader role from this StackSet, for example the management account | Remove it from **accounts** |
| Reader pipeline: `… is KEEP-CURRENT, but the stack has no value for it yet` | The stack doesn't exist, or the parameter is new | Put the value in `params.json` |
| Reader pipeline: a warning `targets removed: … DELETES the stack instances there` | `TargetOuIds` or the template no longer has a target that the StackSet has | Don't deploy unless you want those roles gone. Fix `params.json` or the template |
| Reader pipeline: an account `FAILED`, then `UPDATE_ROLLBACK_COMPLETE` | More accounts failed than the StackSet allows (10% of the accounts). The reason is next to each account, for example a service control policy | Fix the cause in those accounts, then **Run** `reader` again. CloudFormation put the other accounts back as they were |
| Reader pipeline: `… didn't take the change`, with an account `FAILED`, and the stack `UPDATE_COMPLETE` | At most 10% of the accounts failed, so the StackSet went ahead. Those accounts keep the old template: their stack instances are `OUTDATED`, and step 2 of every run lists them | Fix the cause in those accounts, then run **action** `run-stackset` with them in **accounts** ([4.5](#45-run-the-stackset-again)) |
| Reader pipeline: `The run failed: more accounts failed than the StackSet tolerates` | `run-stackset` stopped: more than 10% of the accounts failed | Fix the cause in the accounts listed, then run it again |
| Reader pipeline or your pipeline: `The stack is busy` | A deployment is still running | Wait, then run again |
| ops-monitor-run-now fails and prints an `errorMessage` | The run failed | Read the message. The log is in CloudWatch Logs, `/aws/lambda/ops-monitor` |
| The email starts with "NOTE: Could not send the HTML email with Amazon SES" | SES refused, for example an address isn't verified | [3.7](#37-an-html-email-amazon-ses) |
| An address gets nothing | Its subscription isn't confirmed. ABOUT THIS REPORT says "waiting for confirmation" | Confirm it within 48 hours (3.1). After that, remove the address and add it again |
| "Removed from the email list" for an address you wanted | It wasn't in `NotifyEmail`: someone had subscribed it in the console | Add it to `NotifyEmail` (3.1) |
| "Removed from the email list: … NOT removed (AuthorizationError)" | The Lambda's role was refused `sns:Unsubscribe` | Delete that subscription in the SNS console, and send me the message |
| "Exception … (ignored)" in the email | No reason, an unknown field, or `until` isn't a date | Fix it in `settings.json` (3.14) |

---

## Part 7. The code of the workflows

7.1 and 7.2 are the same files as the zip's `.github/workflows/` folder; use them in [1.4](#14-add-the-two-new-workflows). 7.3 is your pipeline with the added step; use it in [1.3](#13-add-the-step-to-your-pipeline).

### 7.1 ops-monitor-reader-stackset.yml

```yaml
# ops-monitor reader StackSet: deploys and runs the StackSet that puts the read-only role OpsMonitorReader in every
# account, from Git.
#
# The StackSet lives in the stack ops-monitor-reader-stackset, in IMS root (390403857119), us-east-1, as an
# AWS::CloudFormation::StackSet resource. Its code is in one folder:
#   cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/   one *-template.yaml and params.json
# params.json holds every parameter of the stack. The value KEEP-CURRENT keeps the stack's current value.
#
# Run it from Actions > ops-monitor reader StackSet > Run workflow, with one of three actions:
#   plan          (default) shows what Git would change. Changes nothing; the change set waits for you.
#   deploy        the plan, then executes it: the stack updates the StackSet, and the StackSet updates the accounts.
#   run-stackset  runs the StackSet again, as it is now (not Git): the stack instances in every account, or only in
#                 the accounts you list, get the StackSet's current template again. For example after accounts failed.
#
# The steps:
#   1. Prepare       checks the folder, its files and the inputs
#   2. Now           signs in to IMS root (one hop, the Root-IMS row of your CloudFormation pipeline), then shows the
#                    stack and its StackSet: targets, Regions and the status of every account
#   3. Drift check   (plan, deploy) the stack's drift, information only
#   4. Change set    (plan, deploy) what would change: the stack, its parameters, the targets and Regions, and the
#                    template that the accounts get, line by line
#   5. Deploy        (plan, deploy) plan: stops, with a link to the change set. deploy: executes it, then shows the
#                    result in every account
#   6. Run StackSet  (run-stackset) updates the stack instances, then shows the result in every account
name: ops-monitor reader StackSet
run-name: "${{ inputs.action == 'deploy' && '🚀' || inputs.action == 'run-stackset' && '🔁' || '📝' }} ops-monitor-reader-stackset · ${{ inputs.action }}"

on:
  workflow_dispatch:
    inputs:
      action:
        description: "plan = show what Git would change (changes nothing). deploy = apply the changes in Git. run-stackset = run the StackSet again as it is now."
        type: choice
        options: [plan, deploy, run-stackset]
        default: plan
      accounts:
        description: "Only for run-stackset: account IDs, separated by commas. Empty = every account."
        type: string
        required: false
        default: ""

permissions:
  id-token: write   # the GitHub OIDC token for AWS
  contents: read    # checkout

concurrency:
  group: ops-monitor-reader-stackset   # one run at a time; a second run waits
  cancel-in-progress: false

defaults:
  run:
    shell: bash   # runs as bash -eo pipefail: any failing command fails the step

env:
  # ---- The stack, and the sign-in: the Root-IMS row of your CloudFormation pipeline's "Pick the roles" table ----
  STACK: ops-monitor-reader-stackset
  DIR: cloudformation/Managment/us-east-1/ops-monitor-reader-stackset
  REGION: us-east-1
  IMS_ROOT_ACCOUNT: "390403857119"
  ROLE: iamr-plat-prd-deploy   # one hop, in IMS root itself
  # ---- The run's choices, passed to the scripts as variables ----
  ACTION: ${{ inputs.action }}
  ACCOUNTS: ${{ inputs.accounts }}

jobs:
  stackset:
    name: ${{ inputs.action }}
    runs-on: ubuntu-latest   # GitHub-hosted Ubuntu: AWS CLI v2, jq, and python3 with PyYAML
    timeout-minutes: 90
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: 1. Prepare - folder, files, inputs
        run: |
          stop() { echo "::error::$1"; exit 1; }
          [ -d "$DIR" ] || stop "$DIR is not in this branch."
          shopt -s nullglob
          templates=("$DIR"/*-template.yaml "$DIR"/*-template.yml)
          [ "${#templates[@]}" -eq 1 ] || stop "$DIR must hold exactly one *-template.yaml; it holds ${#templates[@]}."
          template="${templates[0]}"
          [ -f "$DIR/params.json" ] || stop "$DIR has no params.json."
          jq -e 'type == "array" and all(.[]; type == "object" and (keys == ["ParameterKey", "ParameterValue"])
                 and (.ParameterKey | type) == "string" and (.ParameterValue | type) == "string")' "$DIR/params.json" > /dev/null \
            || stop "params.json must be a JSON list of {\"ParameterKey\": \"...\", \"ParameterValue\": \"...\"}."
          size=$(wc -c < "$template")
          [ "$size" -le 51200 ] || stop "$template is $size bytes: over 51,200 bytes, the limit for a template sent inline."
          accounts=$(tr -d ' ' <<< "${ACCOUNTS:-}")
          if [ -n "$accounts" ]; then
            [ "$ACTION" = run-stackset ] || stop "Accounts is only for action = run-stackset. Leave it empty for $ACTION."
            [[ "$accounts" =~ ^[0-9]{12}(,[0-9]{12})*$ ]] \
              || stop "Accounts: 12-digit account IDs separated by commas, such as 111111111111,222222222222. Got: $ACCOUNTS"
          fi
          { echo "TEMPLATE=$template"; echo "ACCOUNT_LIST=$accounts"; } >> "$GITHUB_ENV"
          echo "Stack:       $STACK"
          echo "Account:     IMS root ($IMS_ROOT_ACCOUNT), role $ROLE"
          echo "Region:      $REGION"
          echo "Template:    $template ($size bytes)"
          echo "Parameters:  $DIR/params.json"
          echo "Action:      $ACTION${accounts:+ (accounts $accounts)}"

      - name: Sign in to IMS Root
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::${{ env.IMS_ROOT_ACCOUNT }}:role/${{ env.ROLE }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: "Hop 1 check: role in IMS Root"
        run: |
          # The identity AWS gives this job: the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "Hop 1 (GitHub -> IMS Root): $arn"
          if [[ "$arn" != "arn:aws:sts::$IMS_ROOT_ACCOUNT:assumed-role/$ROLE/"* ]]; then
            echo "::error title=Wrong role after hop 1::Expected $ROLE in account $IMS_ROOT_ACCOUNT, but AWS says $arn"
            exit 1
          fi

      - name: 2. Now - the stack and its StackSet
        run: |
          stop() { echo "::error::$1"; exit 1; }
          if status=$(aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
                       --query "Stacks[0].StackStatus" --output text 2> err.txt); then :
          elif grep -q "does not exist" err.txt; then status=NONE
          else cat err.txt >&2; stop "Can't read the stack $STACK."; fi
          case "$status" in
            NONE|REVIEW_IN_PROGRESS) mode=create ;;
            CREATE_COMPLETE|UPDATE_COMPLETE|UPDATE_ROLLBACK_COMPLETE|IMPORT_COMPLETE|IMPORT_ROLLBACK_COMPLETE) mode=update ;;
            ROLLBACK_COMPLETE) stop "The stack's first create failed (ROLLBACK_COMPLETE). Delete it, then run again." ;;
            *_IN_PROGRESS) stop "The stack is busy ($status). Wait until it finishes, then run again." ;;
            *) stop "The stack is $status. Fix it in the CloudFormation console, then run again." ;;
          esac
          echo "MODE=$mode" >> "$GITHUB_ENV"
          : > stacksets.txt
          if [ "$mode" = create ]; then echo "Stack $STACK: not there yet, so deploy creates it."; exit 0; fi
          echo "Stack $STACK: $status"
          aws cloudformation describe-stack-resources --stack-name "$STACK" --region "$REGION" \
            --query "StackResources[?ResourceType=='AWS::CloudFormation::StackSet'].[LogicalResourceId,PhysicalResourceId]" \
            --output text > stacksets.txt
          [ -s stacksets.txt ] || echo "No StackSet in this stack yet."
          while read -r logical physical <&3; do
            aws cloudformation list-stack-instances --stack-set-name "$physical" --region "$REGION" --call-as SELF --output json \
              --query "Summaries[].{account: Account, region: Region, status: Status, detail: StackInstanceStatus.DetailedStatus, reason: StatusReason}" \
              > "instances-$logical.json"
            # The StackSet, with its Regions taken from its stack instances when DescribeStackSet doesn't list them.
            aws cloudformation describe-stack-set --stack-set-name "$physical" --region "$REGION" --call-as SELF --output json \
              | jq --slurpfile inst "instances-$logical.json" \
                   '.StackSet.Regions = ((.StackSet.Regions // []) | if length > 0 then . else ($inst[0] // [] | map(.region) | unique) end)' \
              > "now-$logical.json"
            jq -r '.StackSet | "StackSet \(.StackSetName) (\(.Status), \(.PermissionModel)), automatic deployment \(if .AutoDeployment.Enabled then "on" else "off" end)",
                   "  Targets: \((.OrganizationalUnitIds // []) | join(", ") | if . == "" then "-" else . end)",
                   "  Regions: \(.Regions | join(", ") | if . == "" then "-" else . end)"' "now-$logical.json"
            jq -r '"  Stack instances: \(length)",
                   (group_by(.status)[] | "    \(.[0].status): \(length)"),
                   ([.[] | select(.status != "CURRENT")][:25][] | "    \(.account) \(.region): \(.status) \(.detail // "") \(.reason // "")")' \
              "instances-$logical.json"
          done 3< stacksets.txt

      - name: 3. Drift check (information only)
        if: env.MODE == 'update' && env.ACTION != 'run-stackset'
        run: |
          id=$(aws cloudformation detect-stack-drift --stack-name "$STACK" --region "$REGION" --query StackDriftDetectionId --output text)
          for _ in $(seq 1 60); do
            got=$(aws cloudformation describe-stack-drift-detection-status --region "$REGION" \
                    --stack-drift-detection-id "$id" --query "[DetectionStatus,StackDriftStatus]" --output text)
            read -r detection drift <<< "$got"
            [ "$detection" = DETECTION_IN_PROGRESS ] || break
            sleep 10
          done
          echo "Drift: $drift ($detection)"
          if [ "$drift" = DRIFTED ]; then
            echo "Changed outside Git. The change set below shows what Git would set:"
            aws cloudformation describe-stack-resource-drifts --stack-name "$STACK" --region "$REGION" \
              --stack-resource-drift-status-filters MODIFIED DELETED \
              --query "StackResourceDrifts[].[LogicalResourceId,ResourceType,StackResourceDriftStatus]" --output table
          fi

      - name: 4. Change set - what would change
        if: env.ACTION != 'run-stackset'
        run: |
          stop() { echo "::error::$1"; exit 1; }
          aws cloudformation get-template-summary --template-body "file://$TEMPLATE" --region "$REGION" --output json > summary.json
          jq -e '(.ResourceTypes // []) | index("AWS::CloudFormation::StackSet")' summary.json > /dev/null \
            || stop "$TEMPLATE has no AWS::CloudFormation::StackSet."
          echo '[]' > current-params.json
          if [ "$MODE" = update ]; then
            aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" \
              --query "Stacks[0].Parameters" --output json > current-params.json
            [ "$(cat current-params.json)" != null ] || echo '[]' > current-params.json
          fi
          # The parameters: params.json; KEEP-CURRENT keeps the stack's value. A template parameter that params.json
          # doesn't list keeps the stack's value too, or takes the template's default for a new stack.
          python3 - <<'PY'
          import json, os, sys
          summary = json.load(open("summary.json"))
          given = {p["ParameterKey"]: p["ParameterValue"] for p in json.load(open(os.environ["DIR"] + "/params.json"))}
          current = {p["ParameterKey"]: p.get("ParameterValue", "") for p in json.load(open("current-params.json"))}
          mode = os.environ["MODE"]
          declared = {p["ParameterKey"]: p for p in summary.get("Parameters", [])}
          errors = [f"params.json has {k}, which the template doesn't declare." for k in given if k not in declared]
          resolved, values, rows = [], {}, []
          for key, spec in declared.items():
              if key in given and given[key] != "KEEP-CURRENT":
                  resolved.append({"ParameterKey": key, "ParameterValue": given[key]})
                  value, source = given[key], "params.json"
              elif key in current and mode == "update":
                  resolved.append({"ParameterKey": key, "UsePreviousValue": True})
                  value = current[key]
                  source = "KEEP-CURRENT: the stack's value" if key in given else "not in params.json: the stack's value"
              elif key in given:
                  errors.append(f"{key} is KEEP-CURRENT, but the stack has no value for it yet. Put the value in params.json.")
                  continue
              elif "DefaultValue" in spec:
                  value, source = spec["DefaultValue"], "the template's default"
              else:
                  errors.append(f"{key} has no value: add it to params.json.")
                  continue
              kind = spec.get("ParameterType", "")
              values[key] = [x for x in value.split(",") if x] if kind == "CommaDelimitedList" or kind.startswith("List<") else value
              rows.append((key, "****" if spec.get("NoEcho") else (value or "(empty)"), source))
          for e in errors:
              print(f"::error::{e}")
          if errors:
              sys.exit(1)
          json.dump(resolved, open("params-resolved.json", "w"), indent=1)
          json.dump(values, open("values.json", "w"))
          width = max((len(k) for k, _, _ in rows), default=0)
          print("Parameters:")
          for key, value, source in rows:
              print(f"  {key.ljust(width)}  {value}   [{source}]")
          PY
          cs="stackset-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT:-1}"
          type=UPDATE; [ "$MODE" = create ] && type=CREATE
          aws cloudformation create-change-set --stack-name "$STACK" --region "$REGION" --change-set-name "$cs" \
            --change-set-type "$type" --template-body "file://$TEMPLATE" --parameters file://params-resolved.json \
            --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM \
            --description "ops-monitor reader StackSet: $GITHUB_REPOSITORY commit ${GITHUB_SHA:0:7} run $GITHUB_RUN_ID" \
            --output json > created.json
          echo "CHANGE_SET=$cs" >> "$GITHUB_ENV"
          if ! aws cloudformation wait change-set-create-complete --stack-name "$STACK" --region "$REGION" --change-set-name "$cs"; then
            reason=$(aws cloudformation describe-change-set --stack-name "$STACK" --region "$REGION" --change-set-name "$cs" \
                       --query StatusReason --output text)
            if [[ "$reason" == *"didn't contain changes"* || "$reason" == *"No updates are to be performed"* ]]; then
              aws cloudformation delete-change-set --stack-name "$STACK" --region "$REGION" --change-set-name "$cs"
              echo "CHANGES=none" >> "$GITHUB_ENV"
              echo "No changes: the stack and its StackSet already match Git."
              exit 0
            fi
            stop "The change set failed: $reason"
          fi
          echo "CHANGES=yes" >> "$GITHUB_ENV"
          # The change set in the CloudFormation console, for review (and, if you prefer, to execute it there)
          enc() { jq -rn --arg v "$1" '$v | @uri'; }
          echo "CONSOLE=https://${REGION}.console.aws.amazon.com/cloudformation/home?region=${REGION}#/stacks/changesets/changes?stackId=$(enc "$(jq -r .StackId created.json)")&changeSetId=$(enc "$(jq -r .Id created.json)")" >> "$GITHUB_ENV"
          aws cloudformation describe-change-set --stack-name "$STACK" --region "$REGION" --change-set-name "$cs" \
            --include-property-values --output json > changeset.json
          echo "Change set $cs:"
          jq -r '(.Changes // [])[] | .ResourceChange
                 | "  \(.Action)  \(.LogicalResourceId)  \(.ResourceType)\(if .Replacement == "True" then "  (REPLACED)" else "" end)"' changeset.json
          jq -e '(.Changes // []) | length > 0' changeset.json > /dev/null || echo "  No resource changes: only the template's text."
          jq -r '(.Changes // [])[] | .ResourceChange | select(.ResourceType == "AWS::CloudFormation::StackSet") | .LogicalResourceId as $id
                 | (.Details // [])[] | .Target | select(.Attribute == "Properties")
                 | "    \($id) \(.Name // .Path): \(.AttributeChangeType // "Modify")"
                   + (if .Name != "TemplateBody" and ((.BeforeValue // "") + (.AfterValue // "") | length) < 400
                      then "\n      now: \(.BeforeValue // "-")\n      Git: \(.AfterValue // "-")" else "" end)' changeset.json | uniq
          # For each StackSet: targets and Regions, and the template that its stack instances get, now and in Git.
          python3 - <<'PY'
          import difflib, json, os, sys
          try:
              import yaml
          except ImportError:
              print("PyYAML isn't on this runner, so the StackSet comparison is skipped. The change set above lists what changes.")
              sys.exit(0)

          class Loader(yaml.SafeLoader):
              pass

          def tagged(loader, suffix, node):
              if isinstance(node, yaml.ScalarNode):
                  value = loader.construct_scalar(node)
              elif isinstance(node, yaml.SequenceNode):
                  value = loader.construct_sequence(node, deep=True)
              else:
                  value = loader.construct_mapping(node, deep=True)
              return {"Ref" if suffix == "Ref" else "Fn::" + suffix: value}

          Loader.add_multi_constructor("!", tagged)
          values = json.load(open("values.json"))
          template = yaml.load(open(os.environ["TEMPLATE"]), Loader=Loader)
          now = dict(line.split() for line in open("stacksets.txt") if line.strip())

          def as_list(v):
              if isinstance(v, dict) and set(v) == {"Ref"}:
                  got = values[v["Ref"]]
                  return got if isinstance(got, list) else [x for x in str(got).split(",") if x]
              if isinstance(v, list):
                  return [x for item in v for x in as_list(item)]
              if isinstance(v, str):
                  return [v]
              raise ValueError(v)

          for logical, res in (template.get("Resources") or {}).items():
              if res.get("Type") != "AWS::CloudFormation::StackSet":
                  continue
              props = res.get("Properties") or {}
              name = props.get("StackSetName", logical)
              current = json.load(open(f"now-{logical}.json"))["StackSet"] if logical in now else None
              print(f"StackSet {name}:")
              try:
                  targets, regions = [], []
                  for group in props.get("StackInstancesGroup") or []:
                      where = group.get("DeploymentTargets") or {}
                      targets += as_list(where.get("OrganizationalUnitIds") or []) + as_list(where.get("Accounts") or [])
                      regions += as_list(group.get("Regions") or [])
              except (KeyError, ValueError):
                  print("  Targets and Regions: set by functions that this check doesn't read. Compare them in Git.")
              else:
                  if current is None:
                      print(f"  New StackSet. Targets: {', '.join(targets) or '-'}. Regions: {', '.join(regions) or '-'}.")
                  for label, new, old in (("Targets", targets, (current or {}).get("OrganizationalUnitIds") or []),
                                          ("Regions", regions, (current or {}).get("Regions") or [])):
                      if current is None:
                          break
                      added, removed = sorted(set(new) - set(old)), sorted(set(old) - set(new))
                      if not added and not removed:
                          print(f"  {label}: the same as now ({', '.join(sorted(set(new))) or '-'}).")
                      if added:
                          print(f"  {label} added: {', '.join(added)}. Deploying creates stack instances there.")
                      if removed:
                          print(f"::warning::{name}: {label.lower()} removed: {', '.join(removed)}. "
                                "Deploying DELETES the stack instances there, with their resources.")
              body = props.get("TemplateBody")
              if not isinstance(body, str):
                  print("  Template of the stack instances: from TemplateURL or a function, not text in this file. Compare it in Git.")
              elif current is None:
                  print(f"  Template of the stack instances: new, {len(body.splitlines())} lines.")
              else:
                  old = current.get("TemplateBody") or ""
                  try:
                      same = old == body or yaml.load(old, Loader=Loader) == yaml.load(body, Loader=Loader)
                  except yaml.YAMLError:
                      same = False
                  if old == body:
                      print("  Template of the stack instances: the same as now.")
                  elif same:
                      print("  Template of the stack instances: the same content as now; only comments or layout differ.")
                  else:
                      diff = list(difflib.unified_diff(old.splitlines(), body.splitlines(), "now", "Git", lineterm="", n=2))
                      changed = sum(1 for d in diff if d[:1] in "+-" and not d.startswith(("+++", "---")))
                      print(f"  Template of the stack instances: {changed} line(s) differ:")
                      for d in diff[:150]:
                          print("    " + d)
                      if len(diff) > 150:
                          print(f"    ... and {len(diff) - 150} more line(s)")
          PY

      - name: 5. Deploy - only with action = deploy
        if: env.ACTION != 'run-stackset'
        run: |
          stop() { echo "::error::$1"; exit 1; }
          if [ "${CHANGES:-none}" != yes ]; then echo "Nothing to deploy."; exit 0; fi
          if [ "$ACTION" != deploy ]; then
            echo "action = plan: the change set $CHANGE_SET is NOT executed. Nothing changed."
            echo "To deploy, run again with action = deploy: it makes a new change set from the same files."
            echo "Or review and execute this change set in the CloudFormation console:"
            echo "  $CONSOLE"
            exit 0
          fi
          since=$(date -u -d "2 minutes ago" +%Y-%m-%dT%H:%M:%S)
          aws cloudformation execute-change-set --stack-name "$STACK" --region "$REGION" --change-set-name "$CHANGE_SET"
          echo "Executing $CHANGE_SET. The stack waits until every stack instance is done: minutes, longer with many accounts."
          waiter=stack-update-complete; [ "$MODE" = create ] && waiter=stack-create-complete
          ok=yes
          aws cloudformation wait "$waiter" --stack-name "$STACK" --region "$REGION" || ok=no
          status=$(aws cloudformation describe-stacks --stack-name "$STACK" --region "$REGION" --query "Stacks[0].StackStatus" --output text)
          echo "Stack $STACK: $status"
          if [ "$ok" = no ] && [[ "$status" == *_IN_PROGRESS ]]; then
            stop "The stack is still $status after an hour of waiting. It carries on in AWS: run action = plan later to see where it ended."
          fi
          if [ "$ok" = no ]; then
            echo "Failed events:"
            aws cloudformation describe-stack-events --stack-name "$STACK" --region "$REGION" \
              --query "StackEvents[?ends_with(ResourceStatus, 'FAILED')].[Timestamp,LogicalResourceId,ResourceStatusReason]" \
              --output table | head -40 || true
          fi
          # What reached the accounts: each StackSet operation since this run started, account by account.
          aws cloudformation describe-stack-resources --stack-name "$STACK" --region "$REGION" \
            --query "StackResources[?ResourceType=='AWS::CloudFormation::StackSet'].[LogicalResourceId,PhysicalResourceId]" \
            --output text > after.txt || true
          missed=0   # accounts and Regions, in this run's operations, that didn't take the change
          while read -r logical physical <&3; do
            aws cloudformation list-stack-set-operations --stack-set-name "$physical" --region "$REGION" --call-as SELF \
              --output json > operations.json
            jq -r --arg since "$since" '[(.Summaries // [])[] | select(.CreationTimestamp >= $since)] | sort_by(.CreationTimestamp)[]
                   | "\(.OperationId) \(.Action) \(.Status)"' operations.json > recent.txt
            [ -s recent.txt ] || echo "StackSet $logical: no StackSet operation in this run (nothing reached the accounts)."
            while read -r op action opstatus <&4; do
              echo "StackSet $logical, operation $op: $action $opstatus"
              aws cloudformation list-stack-set-operation-results --stack-set-name "$physical" --operation-id "$op" \
                --region "$REGION" --call-as SELF --output json \
                --query "Summaries[].{account: Account, region: Region, status: Status, reason: StatusReason}" > results.json
              jq -r '"  Accounts and Regions: \(length)", (group_by(.status)[] | "    \(.[0].status): \(length)"),
                     ([.[] | select(.status != "SUCCEEDED")][:40][] | "    \(.account) \(.region): \(.status) \(.reason // "")")' results.json
              missed=$((missed + $(jq '[.[] | select(.status != "SUCCEEDED")] | length' results.json)))
            done 4< recent.txt
          done 3< after.txt
          [ "$ok" = yes ] || stop "The deployment failed: see the failed events and accounts above. CloudFormation rolled the stack back."
          # Within the StackSet's failure tolerance, the operation succeeds although some accounts failed.
          [ "$missed" -eq 0 ] || stop "The stack and its StackSet are updated, but $missed account(s) didn't take the change (listed above, with the reason). Their stack instances stay OUTDATED: after fixing the cause, run action = run-stackset."
          echo "Deployed: $STACK"

      - name: 6. Run StackSet - only with action = run-stackset
        if: env.ACTION == 'run-stackset'
        run: |
          stop() { echo "::error::$1"; exit 1; }
          [ "$MODE" = update ] || stop "The stack $STACK isn't there yet: run action = deploy first."
          [ -s stacksets.txt ] || stop "The stack $STACK has no StackSet to run."
          echo "Running the StackSet as it is now: its current template and parameters, not Git's. Changes in Git need action = deploy."
          # How fast it goes, and how many failed accounts it tolerates: the StackSet's OperationPreferences in the template.
          python3 - <<'PY'
          import json, os
          prefs = {}
          try:
              import yaml
          except ImportError:
              yaml = None
          if yaml:
              class Loader(yaml.SafeLoader):
                  pass
              Loader.add_multi_constructor("!", lambda loader, suffix, node: None)   # a function: AWS's default
              template = yaml.load(open(os.environ["TEMPLATE"]), Loader=Loader) or {}
              for logical, res in (template.get("Resources") or {}).items():
                  if (res or {}).get("Type") == "AWS::CloudFormation::StackSet":
                      given = (res.get("Properties") or {}).get("OperationPreferences") or {}
                      prefs[logical] = {k: v for k, v in given.items()
                                        if (isinstance(v, (int, str)) and not isinstance(v, bool))
                                        or (isinstance(v, list) and all(isinstance(x, str) for x in v))}
          json.dump(prefs, open("prefs.json", "w"))
          PY
          missed=0; failed=0
          while read -r logical physical <&3; do
            ous=$(jq -c '.StackSet.OrganizationalUnitIds // []' "now-$logical.json")
            regions=$(jq -r '.StackSet.Regions // [] | join(" ")' "now-$logical.json")
            [ "$ous" != "[]" ] && [ -n "$regions" ] || stop "StackSet $logical has no targets or Regions, so there is nothing to run."
            if [ -n "$ACCOUNT_LIST" ]; then
              unknown=$(jq -r --arg a "$ACCOUNT_LIST" '[.[].account] as $have
                        | [$a | split(",")[] | select(. as $x | $have | index($x) | not)] | unique | join(", ")' "instances-$logical.json")
              [ -z "$unknown" ] || stop "No stack instance of this StackSet in: $unknown. Leave Accounts empty for every account."
              targets=$(jq -nc --argjson ous "$ous" --arg a "$ACCOUNT_LIST" \
                          '{OrganizationalUnitIds: $ous, Accounts: ($a | split(",") | unique), AccountFilterType: "INTERSECTION"}')
              which="accounts $ACCOUNT_LIST"
            else
              targets=$(jq -nc --argjson ous "$ous" '{OrganizationalUnitIds: $ous}')
              which="every account"
            fi
            prefs=$(jq -c --arg l "$logical" '.[$l] // {}' prefs.json)
            args=()
            [ "$prefs" = "{}" ] || args=(--operation-preferences "$prefs")
            # shellcheck disable=SC2086   # $regions: one argument per Region
            op=$(aws cloudformation update-stack-instances --stack-set-name "$physical" --region "$REGION" --call-as SELF \
                   --deployment-targets "$targets" --regions $regions "${args[@]}" --query OperationId --output text)
            echo "StackSet $logical, operation $op: updating the stack instances in $which, Region(s) $regions."
            [ "$prefs" = "{}" ] || echo "  Operation preferences, from the template: $prefs"
            status=RUNNING
            for _ in $(seq 1 240); do
              status=$(aws cloudformation describe-stack-set-operation --stack-set-name "$physical" --operation-id "$op" \
                         --region "$REGION" --call-as SELF --query StackSetOperation.Status --output text)
              case "$status" in QUEUED|RUNNING|STOPPING) sleep 15 ;; *) break ;; esac
            done
            echo "StackSet $logical, operation $op: UPDATE $status"
            case "$status" in
              QUEUED|RUNNING|STOPPING) stop "Still $status after an hour. It carries on in AWS: run action = plan later to see every account." ;;
            esac
            aws cloudformation list-stack-set-operation-results --stack-set-name "$physical" --operation-id "$op" \
              --region "$REGION" --call-as SELF --output json \
              --query "Summaries[].{account: Account, region: Region, status: Status, reason: StatusReason}" > results.json
            jq -r '"  Accounts and Regions: \(length)", (group_by(.status)[] | "    \(.[0].status): \(length)"),
                   ([.[] | select(.status != "SUCCEEDED")][:40][] | "    \(.account) \(.region): \(.status) \(.reason // "")")' results.json
            missed=$((missed + $(jq '[.[] | select(.status != "SUCCEEDED")] | length' results.json)))
            [ "$status" = SUCCEEDED ] || failed=$((failed + 1))
          done 3< stacksets.txt
          [ "$failed" -eq 0 ] || stop "The run failed: more accounts failed than the StackSet tolerates (listed above, with the reason)."
          [ "$missed" -eq 0 ] || stop "$missed account(s) didn't take the template (listed above, with the reason). Fix the cause, then run again."
          echo "Done: the stack instances in $which have the StackSet's current template."
```

### 7.2 ops-monitor-run-now.yml

```yaml
# ops-monitor-run-now: runs the ops-monitor Lambda once, waits for it and shows the result. It deploys nothing:
# changes go through your CloudFormation pipeline (folder sec-infra/us-east-1/ops-monitor). Run it from the Actions
# tab (Run workflow) to test a change, or for an on-demand check such as iam-unused-policies.
name: ops-monitor-run-now

on:
  workflow_dispatch:
    inputs:
      checks:
        description: Comma-separated check IDs (empty = the daily checks)
        type: string
        default: ""
      email:
        description: Send the report email? (no = the report is only in CloudWatch Logs and S3)
        type: choice
        options: ["yes", "no"]
        default: "yes"

permissions:
  id-token: write   # lets the job get the GitHub OIDC token for AWS
  contents: read

concurrency:
  group: ops-monitor-run-now   # one run at a time
  cancel-in-progress: false

defaults:
  run:
    shell: bash

env:
  # ---- Sign-in, the same as your CloudFormation pipeline for Infrastructure-PRD-SecurityInfra ("Pick the roles") ----
  # GitHub signs in to IMS root as ROLE_NAME (hop 1), then to the same-named role in security_infra (hop 2).
  ROLE_NAME: iamr-secinfra-prd-deploy
  IMS_ACCOUNT_ID: "390403857119"
  SEC_INFRA_ACCOUNT_ID: "119810927880"
  REGION: us-east-1
  FUNCTION: ops-monitor
  # ---- Run inputs, passed to the script as variables ----
  CHECKS: ${{ inputs.checks }}
  EMAIL: ${{ inputs.email }}

jobs:
  run-now:
    runs-on: ubuntu-latest   # GitHub-hosted Ubuntu runners include the AWS CLI v2 and jq
    steps:
      - name: Sign in to IMS Root (hop 1)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: arn:aws:iam::${{ env.IMS_ACCOUNT_ID }}:role/${{ env.ROLE_NAME }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: Switch to security_infra (hop 2)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-chaining: true
          role-to-assume: arn:aws:iam::${{ env.SEC_INFRA_ACCOUNT_ID }}:role/${{ env.ROLE_NAME }}
          role-session-name: ops-monitor-run-${{ github.run_id }}
          role-duration-seconds: 3600
          role-skip-session-tagging: true   # the iamr roles' trust policies don't allow sts:TagSession
          aws-region: ${{ env.REGION }}

      - name: Run ops-monitor and show the result
        run: |
          account=$(aws sts get-caller-identity --query Account --output text)
          if [ "$account" != "$SEC_INFRA_ACCOUNT_ID" ]; then
            echo "::error::Signed in to $account, not security_infra ($SEC_INFRA_ACCOUNT_ID)."
            exit 1
          fi
          payload=$(jq -cn --arg checks "$CHECKS" --arg email "$EMAIL" \
            '{source: "on-demand"} + (if $checks == "" then {} else {checks: $checks} end)
             + (if $email == "no" then {email: false} else {} end)')
          echo "Running $FUNCTION with $payload and waiting for the result (a run can take up to 15 minutes)."
          # --cli-read-timeout 0: wait as long as the run takes (the CLI's default is 60 seconds)
          aws lambda invoke --region "$REGION" --function-name "$FUNCTION" --cli-read-timeout 0 \
            --cli-binary-format raw-in-base64-out --payload "$payload" result.json > invoke.json
          if jq -e '.FunctionError' invoke.json > /dev/null; then
            echo "::error::The ops-monitor run failed."
            jq . result.json
            exit 1
          fi
          jq '{subject, report_sent, sent_with, recipients, removed_emails, accounts, checks, errors, duration_s,
              peak_memory_mb, report_s3, report_html}' result.json
          echo "Full report: CloudWatch > Log groups > /aws/lambda/ops-monitor (search for 'Report text')."
          echo "It is also in S3: report_s3 (text) and report_html (the page with tables; open it in the S3 console)."
```

### 7.3 Your pipeline, with the added step

```yaml
# ─────────────────────────────────────────────────────────────────────────────
#   🧰 Prepare  →  🔎 Drift check  →  📝 Change set  →  🚀 Deploy (only when Deploy = yes)
#
#   Every stage is its own job, so the run page draws them as connected boxes
#   that turn green (passed), red (failed) or grey (skipped).
#     • Drift check runs only for an existing stack. It reports any drift (changes
#       made outside CloudFormation) for information – it never stops the run.
#     • Change set: for an existing stack it is a DRIFT-AWARE change set, compared with
#       the live resources. It lists the manual changes that executing it would REMOVE
#       (put back to the template), then the template changes it would APPLY, and
#       links to it in the AWS console. A new stack gets a normal CREATE change set.
#     • Deploy = no (default): the pipeline stops there and nothing is deployed –
#       you review the change set and execute it in the AWS console yourself.
#     • Deploy = yes: the Deploy stage executes that same change set and follows the
#       stack events until it finishes. It is skipped when there is nothing to change.
#     • Remove manual changes (only matters with Deploy = yes): if the change set would
#       remove manual changes, the Deploy stage executes it only when this is 'yes'.
#       With 'no' (default) it stops before executing and nothing is deployed.
#   Sign-in (IMS standard): GitHub → iamr-<name> in IMS Root (390403857119) → the
#   same-named role in the target account – the roles the IMS Root IAM stacks create
#   (iam-roles-template.yml for the Workload and network accounts; the Infrastructure,
#   Security and Sandbox stacks for the other platform accounts). Root-IMS is IMS Root
#   itself: one hop, with iamr-plat-prd-deploy. No role ARNs in secrets, and never
#   AWSControlTowerExecution.
#   Every job prints the role AWS gives it after each hop ("🔐 Hop 1 …", "🔐 Hop 2 …") and stops if it
#   isn't the expected role; the Prepare summary shows both role ARNs.
#   Accounts are picked by a friendly name, <OU>-<ENV>-<Account> (e.g. Workload-PRD-COLL,
#   Infrastructure-PRD-SharedServices). To add one, add its name to the account options
#   and a line to the table in "Pick the roles".
#   BUCKET_NAME is as before; the only secret left is S3_ACCESS_GITHUB_ROLE (large templates).
# ─────────────────────────────────────────────────────────────────────────────
name: CloudFormation Stack using S3 as required
run-name: "${{ inputs.deploy == 'yes' && '🚀' || '📝' }} ${{ inputs.stackName }} · ${{ inputs.account }} · ${{ inputs.AWS_REGION == 'other' && inputs.CUSTOM_REGION || inputs.AWS_REGION }}"

on:
  workflow_dispatch:
    inputs:
      folderPath:
        description: "Path under cloudformation/ (e.g. 'vpc' or 'network/peering')"
        required: true
      stackName:
        description: "Name of CloudFormation stack to deploy"
        required: true
      account:
        description: "Account to deploy to: <OU>-<ENV>-<Account> (e.g. Workload-PRD-COLL)"
        required: true
        type: choice
        default: 'Infrastructure-PRD-NetworkServices'
        options:
          - Infrastructure-PRD-BackupServices
          - Infrastructure-PRD-DirectoryServices
          - Infrastructure-PRD-IMSDirectoryServices
          - Infrastructure-PRD-MonitoringServices
          - Infrastructure-PRD-NetworkServices
          - Infrastructure-PRD-RestoreServices
          - Infrastructure-PRD-SecurityInfra
          - Infrastructure-PRD-SharedServices
          - Infrastructure-PPE-DirectoryServices
          - Infrastructure-PPE-MonitoringServices
          - Infrastructure-PPE-NetworkServices
          - Infrastructure-PPE-SharedServices
          - Infrastructure-TST-NetworkServices
          - Infrastructure-DEV-DirectoryServices
          - Infrastructure-DEV-SharedServices
          - Security-PRD-CoreAudit
          - Security-PRD-CoreLogArchive
          - Sandbox
          - Root-IMS
          - Workload-PRD-COLL
          - Workload-PRD-COMM
          - Workload-PRD-CUST
          - Workload-PRD-FIN
          - Workload-PRD-INT
          - Workload-PRD-SEC
          - Workload-PRD-TU
          - Workload-PPE-COLL
          - Workload-PPE-COMM
          - Workload-PPE-CUST
          - Workload-PPE-FIN
          - Workload-PPE-INT
          - Workload-PPE-SEC
          - Workload-PPE-TU
          - Workload-TST-COLL
          - Workload-TST-COMM
          - Workload-TST-CUST
          - Workload-TST-FIN
          - Workload-TST-INT
          - Workload-TST-SEC
          - Workload-TST-TU
          - Workload-DEV-COLL
          - Workload-DEV-COMM
          - Workload-DEV-CUST
          - Workload-DEV-FIN
          - Workload-DEV-INT
          - Workload-DEV-SEC
          - Workload-DEV-TU
      AWS_REGION:
        description: "AWS Region for deployment – pick one, or 'other' and type it under Custom region"
        required: false
        type: choice
        default: 'eu-west-1'
        options:
          - eu-west-1
          - us-east-1
          - other
      CUSTOM_REGION:
        description: "Only used when AWS Region is 'other' (e.g. ap-south-1)"
        required: false
        default: ''
      deploy:
        description: "Deploy the change set once it is created? 'no' = stop at the change set (you execute it in the console)"
        required: false
        type: choice
        default: 'no'
        options:
          - 'no'
          - 'yes'
      removeManualChanges:
        description: "Remove manual changes when deploying? 'no' = Deploy stops if the change set would undo changes made outside CloudFormation"
        required: false
        type: choice
        default: 'no'
        options:
          - 'no'
          - 'yes'

permissions:
  id-token: write
  contents: read

# One run per stack at a time: a second run on the same stack waits instead of colliding.
concurrency:
  group: cfn-${{ inputs.account }}-${{ inputs.AWS_REGION == 'other' && inputs.CUSTOM_REGION || inputs.AWS_REGION }}-${{ inputs.stackName }}
  cancel-in-progress: false

env:
  BUCKET_NAME: ss-cfts3
  IMS_ROOT_ACCOUNT: "390403857119"   # where GitHub signs in; the iamr roles there switch into the target accounts
  # The workflow inputs, handed to the scripts as plain env vars (nothing new to configure).
  STACK_NAME: ${{ inputs.stackName }}
  FOLDER_PATH: ${{ inputs.folderPath }}
  ACCOUNT_NAME: ${{ inputs.account }}
  # Region = the dropdown pick, or the Custom region text when the pick is 'other'
  REGION: ${{ inputs.AWS_REGION == 'other' && inputs.CUSTOM_REGION || inputs.AWS_REGION }}
  DEPLOY: ${{ inputs.deploy }}
  REMOVE_MANUAL: ${{ inputs.removeManualChanges }}

defaults:
  run:
    shell: bash   # runs as bash -eo pipefail: any failing command fails the stage

jobs:
  # ── 1 · Prepare: resolve the role, find the files, check the stack ─────────────
  prepare:
    name: 🧰 Prepare
    runs-on: ubuntu-latest
    outputs:
      broker_role: ${{ steps.setrole.outputs.broker_role }}
      target_role: ${{ steps.setrole.outputs.target_role }}
      account: ${{ steps.setrole.outputs.account }}
      template_file: ${{ steps.find_files.outputs.template_file }}
      params_file: ${{ steps.find_files.outputs.params_file }}
      large: ${{ steps.find_files.outputs.large }}
      mode: ${{ steps.stack.outputs.mode }}
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Pick the roles
        id: setrole
        run: |
          # IMS sign-in: GitHub → iamr-<name> in IMS Root → the same-named role in the target account.
          # Account IDs as in the AWS Organization's account list; role names as in the IMS Root IAM stacks.
          region_re='^[a-z]{2}(-[a-z]+)+-[0-9]+$'
          if [[ ! "$REGION" =~ $region_re ]]; then
            if [ "$REGION" = other ]; then
              msg="Choose a region, or type one under 'Custom region' (e.g. ap-south-1)."
            else
              msg="'$REGION' is not a valid AWS region (e.g. eu-west-1)."
            fi
            echo "::error title=Invalid region::$msg"
            exit 1
          fi

          # One line per account option: friendly name, account ID, deploy role (same name in IMS Root and in the account).
          # Workload-TST-TU works once tsttuaccid in the main IMS Root params is 000617168429 (today it points at TU dev).
          table=$(cat <<'ACCOUNTS'
          Infrastructure-PRD-BackupServices        117837574201  iamr-backup-prd-deploy
          Infrastructure-PRD-DirectoryServices     502818572771  iamr-directory-prd-deploy
          Infrastructure-PRD-IMSDirectoryServices  794035561643  iamr-imsdirectory-prd-deploy
          Infrastructure-PRD-MonitoringServices    116355921084  iamr-monitoring-prd-deploy
          Infrastructure-PRD-NetworkServices       584477831165  iamr-net-prd-deploy
          Infrastructure-PRD-RestoreServices       899867382346  iamr-restore-prd-deploy
          Infrastructure-PRD-SecurityInfra         119810927880  iamr-secinfra-prd-deploy
          Infrastructure-PRD-SharedServices        356666487118  iamr-shared-prd-deploy
          Infrastructure-PPE-DirectoryServices     575210791269  iamr-directory-ppe-deploy
          Infrastructure-PPE-MonitoringServices    277352717275  iamr-monitoring-ppe-deploy
          Infrastructure-PPE-NetworkServices       097357356161  iamr-net-ppe-deploy
          Infrastructure-PPE-SharedServices        050916357979  iamr-shared-ppe-deploy
          Infrastructure-TST-NetworkServices       762649987860  iamr-net-tst-deploy
          Infrastructure-DEV-DirectoryServices     119328599021  iamr-directory-dev-deploy
          Infrastructure-DEV-SharedServices        697858908364  iamr-shared-dev-deploy
          Security-PRD-CoreAudit                   084828582217  iamr-audit-prd-deploy
          Security-PRD-CoreLogArchive              816069122659  iamr-logarchive-prd-deploy
          Sandbox                                  036943221440  iamr-sandbox-sbx-deploy
          Root-IMS                                 390403857119  iamr-plat-prd-deploy
          Workload-PRD-COLL                        360760094668  iamr-coll-prd-deploy
          Workload-PRD-COMM                        743664054145  iamr-comm-prd-deploy
          Workload-PRD-CUST                        625455456159  iamr-cust-prd-deploy
          Workload-PRD-FIN                         269223836033  iamr-fin-prd-deploy
          Workload-PRD-INT                         688393570754  iamr-int-prd-deploy
          Workload-PRD-SEC                         167732745138  iamr-sec-prd-deploy
          Workload-PRD-TU                          102386506938  iamr-tu-prd-deploy
          Workload-PPE-COLL                        510648452158  iamr-coll-ppe-deploy
          Workload-PPE-COMM                        465288594919  iamr-comm-ppe-deploy
          Workload-PPE-CUST                        914293676169  iamr-cust-ppe-deploy
          Workload-PPE-FIN                         690157464386  iamr-fin-ppe-deploy
          Workload-PPE-INT                         582600397500  iamr-int-ppe-deploy
          Workload-PPE-SEC                         008151864097  iamr-sec-ppe-deploy
          Workload-PPE-TU                          149916142642  iamr-tu-ppe-deploy
          Workload-TST-COLL                        802346121725  iamr-coll-tst-deploy
          Workload-TST-COMM                        349070092169  iamr-comm-tst-deploy
          Workload-TST-CUST                        683554909248  iamr-cust-tst-deploy
          Workload-TST-FIN                         600468853064  iamr-fin-tst-deploy
          Workload-TST-INT                         369668971894  iamr-int-tst-deploy
          Workload-TST-SEC                         983537964894  iamr-sec-tst-deploy
          Workload-TST-TU                          000617168429  iamr-tu-tst-deploy
          Workload-DEV-COLL                        723840606274  iamr-coll-dev-deploy
          Workload-DEV-COMM                        603774591545  iamr-comm-dev-deploy
          Workload-DEV-CUST                        424851482642  iamr-cust-dev-deploy
          Workload-DEV-FIN                         533735820510  iamr-fin-dev-deploy
          Workload-DEV-INT                         094840069448  iamr-int-dev-deploy
          Workload-DEV-SEC                         475831670563  iamr-sec-dev-deploy
          Workload-DEV-TU                          158878467712  iamr-tu-dev-deploy
          ACCOUNTS
          )
          line=$(awk -v name="$ACCOUNT_NAME" '$1 == name { print $2, $3 }' <<< "$table")
          if [ -z "$line" ]; then
            echo "::error title=Unknown account::No iamr role for '$ACCOUNT_NAME' – add it to the account options and to the table in 'Pick the roles'"
            exit 1
          fi
          read -r account role <<< "$line"
          if [ "$account" = "$IMS_ROOT_ACCOUNT" ]; then
            target=""                 # IMS Root itself: the first hop already lands there, no switch
            via="one hop, in IMS Root"
            echo "🔑 Target     : $ACCOUNT_NAME → $role in IMS Root $account (one hop)"
          else
            target="arn:aws:iam::$account:role/$role"
            via="via IMS Root"
            echo "🔑 Target     : $ACCOUNT_NAME → $role in account $account (signed in through IMS Root $IMS_ROOT_ACCOUNT)"
          fi
          {
            echo "broker_role=arn:aws:iam::$IMS_ROOT_ACCOUNT:role/$role"
            echo "target_role=$target"
            echo "account=$account"
            echo "via=$via"
          } >> "$GITHUB_OUTPUT"

      - name: Find template and params
        id: find_files
        run: |
          fail() { echo "::error title=Prepare failed::$1"; exit 1; }

          [[ "$STACK_NAME" =~ ^[A-Za-z][A-Za-z0-9-]{0,127}$ ]] ||
            fail "'$STACK_NAME' is not a valid stack name (letters, digits and hyphens, starting with a letter)."

          dir="cloudformation/${FOLDER_PATH}"
          [ -d "$dir" ] || fail "Folder $dir not found."

          # Template directly in the folder first; sub-folders only as a fallback (as before).
          match=( -type f \( -iname "*-template.yaml" -o -iname "*-template.yml" \) )
          mapfile -t found < <(find "$dir" -maxdepth 1 "${match[@]}" | sort)
          [ "${#found[@]}" -gt 0 ] || mapfile -t found < <(find "$dir" "${match[@]}" | sort)
          [ "${#found[@]}" -gt 0 ] || fail "No template matching '*-template.y[a]ml' found in $dir"
          if [ "${#found[@]}" -gt 1 ]; then
            echo "::warning title=More than one template::${#found[@]} templates in $dir – using ${found[0]}"
          fi
          template_file="${found[0]}"

          params_file="$dir/params.json"
          [ -f "$params_file" ] || fail "params.json not found in $dir"
          jq -e 'type == "array"' "$params_file" > /dev/null ||
            fail "$params_file must be a JSON list of ParameterKey/ParameterValue objects."

          size=$(stat --format=%s "$template_file")
          large=false
          if [ "$size" -gt 51200 ]; then large=true; fi

          echo "📄 Template   : $template_file ($size bytes)"
          echo "📄 Parameters : $params_file ($(jq length "$params_file") entries)"
          if [ "$large" = true ]; then echo "📦 Over 51,200 bytes – the template will go through S3."; fi
          {
            echo "template_file=$template_file"
            echo "params_file=$params_file"
            echo "size=$size"
            echo "large=$large"
          } >> "$GITHUB_OUTPUT"

      - name: Sign in to IMS Root
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ steps.setrole.outputs.broker_role }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: "Hop 1 check: role in IMS Root"
        env:
          EXPECTED: ${{ steps.setrole.outputs.broker_role }}
        run: |
          # The identity AWS gives this job after hop 1 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 1 (GitHub → IMS Root): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 1::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP1_ARN=$arn" >> "$GITHUB_ENV"

      - name: Switch to the deploy role in the target account
        if: steps.setrole.outputs.target_role != ''   # not for Root-IMS (one hop)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-chaining: true
          role-to-assume: ${{ steps.setrole.outputs.target_role }}
          role-session-name: cft-${{ github.run_id }}
          role-duration-seconds: 3600
          role-skip-session-tagging: true   # the iamr roles' trust policies don't allow sts:TagSession
          aws-region: ${{ env.REGION }}

      - name: "Hop 2 check: role in the target account"
        if: steps.setrole.outputs.target_role != ''
        env:
          EXPECTED: ${{ steps.setrole.outputs.target_role }}
        run: |
          # The identity AWS gives this job after hop 2 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 2 (IMS Root → target account): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 2::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP2_ARN=$arn" >> "$GITHUB_ENV"

      - name: Check stack status
        id: stack
        env:
          TEMPLATE_FILE: ${{ steps.find_files.outputs.template_file }}
          PARAMS_FILE: ${{ steps.find_files.outputs.params_file }}
          SIZE: ${{ steps.find_files.outputs.size }}
          LARGE: ${{ steps.find_files.outputs.large }}
          EXPECTED_ACCOUNT: ${{ steps.setrole.outputs.account }}
          TARGET_ROLE: ${{ steps.setrole.outputs.target_role || steps.setrole.outputs.broker_role }}
        run: |
          account=$(aws sts get-caller-identity --query Account --output text)
          echo "☁️  Account    : $account ($REGION) as ${TARGET_ROLE##*/}"
          if [ "$account" != "$EXPECTED_ACCOUNT" ]; then
            echo "::error title=Wrong account::Signed in to $account, but $ACCOUNT_NAME is account $EXPECTED_ACCOUNT."
            exit 1
          fi

          if ! status=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
                          --query 'Stacks[0].StackStatus' --output text 2> "$RUNNER_TEMP/err"); then
            grep -q 'does not exist' "$RUNNER_TEMP/err" || { cat "$RUNNER_TEMP/err"; exit 1; }
            status=NOT_FOUND
          fi

          case "$status" in
            NOT_FOUND|REVIEW_IN_PROGRESS)
              mode=create
              plan="🆕 New stack → CREATE change set (drift check not needed)" ;;
            CREATE_COMPLETE|UPDATE_COMPLETE|UPDATE_ROLLBACK_COMPLETE|IMPORT_COMPLETE|IMPORT_ROLLBACK_COMPLETE)
              mode=update
              plan="🔄 Exists ($status) → drift check (information only), then drift-aware UPDATE change set" ;;
            ROLLBACK_COMPLETE)
              echo "::error title=Stack can't be updated::$STACK_NAME is in ROLLBACK_COMPLETE (its first create failed). Delete the stack in the console, then re-run."
              exit 1 ;;
            *_IN_PROGRESS)
              echo "::error title=Stack is busy::$STACK_NAME is $status. Wait for it to finish, then re-run."
              exit 1 ;;
            *)
              echo "::error title=Stack can't be updated::$STACK_NAME is in $status. Fix it in the CloudFormation console, then re-run."
              exit 1 ;;
          esac
          echo "🏗️  Stack      : $STACK_NAME – $plan"
          if [ "$DEPLOY" = yes ]; then
            dep="🚀 yes – the change set is executed right after it is created"
          else
            dep="✋ no – stops at the change set, you execute it in the console"
          fi
          echo "🚀 Deploy     : $dep"
          man=""
          if [ "$DEPLOY" = yes ] && [ "$mode" = update ]; then
            if [ "$REMOVE_MANUAL" = yes ]; then
              man="🧹 yes – manual changes the change set finds are put back to the template"
            else
              man="✋ no – the deploy stops if the change set would remove manual changes"
            fi
            echo "🧹 Manual     : $man"
          fi
          echo "mode=$mode" >> "$GITHUB_OUTPUT"

          how="sent inline"
          if [ "$LARGE" = true ]; then how="uploaded to S3 – over 51,200 bytes"; fi
          {
            echo "### 🧰 Prepare"
            echo "| | |"
            echo "|---|---|"
            printf '| **Stack** | `%s` |\n' "$STACK_NAME"
            printf '| **Account** | %s · `%s` · %s |\n' "$ACCOUNT_NAME" "$account" "$REGION"
            printf '| **Hop 1 – IMS Root** | `%s` |\n' "$HOP1_ARN"
            if [ -n "${HOP2_ARN:-}" ]; then
              printf '| **Hop 2 – target account** | `%s` |\n' "$HOP2_ARN"
            else
              printf '| **Hop 2 – target account** | — (Root-IMS: one hop, IMS Root itself) |\n'
            fi
            printf '| **Template** | `%s` (%s bytes, %s) |\n' "$TEMPLATE_FILE" "$SIZE" "$how"
            printf '| **Parameters** | `%s` |\n' "$PARAMS_FILE"
            printf '| **Plan** | %s |\n' "$plan"
            printf '| **Deploy** | %s |\n' "$dep"
            if [ -n "$man" ]; then printf '| **Manual changes** | %s |\n' "$man"; fi
          } >> "$GITHUB_STEP_SUMMARY"

  # ── 2 · Drift check: existing stacks only – reports drift, never stops the run ─
  drift:
    name: 🔎 Drift check
    needs: prepare
    if: needs.prepare.outputs.mode == 'update'
    runs-on: ubuntu-latest
    steps:
      - name: Sign in to IMS Root
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ needs.prepare.outputs.broker_role }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: "Hop 1 check: role in IMS Root"
        env:
          EXPECTED: ${{ needs.prepare.outputs.broker_role }}
        run: |
          # The identity AWS gives this job after hop 1 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 1 (GitHub → IMS Root): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 1::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP1_ARN=$arn" >> "$GITHUB_ENV"

      - name: Switch to the deploy role in the target account
        if: needs.prepare.outputs.target_role != ''   # not for Root-IMS (one hop)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-chaining: true
          role-to-assume: ${{ needs.prepare.outputs.target_role }}
          role-session-name: cft-${{ github.run_id }}
          role-duration-seconds: 3600
          role-skip-session-tagging: true   # the iamr roles' trust policies don't allow sts:TagSession
          aws-region: ${{ env.REGION }}

      - name: "Hop 2 check: role in the target account"
        if: needs.prepare.outputs.target_role != ''
        env:
          EXPECTED: ${{ needs.prepare.outputs.target_role }}
        run: |
          # The identity AWS gives this job after hop 2 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 2 (IMS Root → target account): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 2::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP2_ARN=$arn" >> "$GITHUB_ENV"

      - name: Detect drift
        run: |
          # Information only: whatever this finds – or fails to check – the run carries on
          # to the change set, which compares the template with the live resources itself.
          skip() {
            echo "⚠️  $1 – continuing to the change set."
            echo "::warning title=Drift check incomplete::$1 – continuing to the change set."
            printf '### 🔎 Drift check\n⚠️ %s – continuing (information only).\n' "$1" >> "$GITHUB_STEP_SUMMARY"
            exit 0
          }

          echo "🔎 Checking $STACK_NAME for drift (changes made outside CloudFormation)…"
          id=$(aws cloudformation detect-stack-drift --stack-name "$STACK_NAME" \
                 --query StackDriftDetectionId --output text) || skip "Could not start drift detection"
          while :; do
            res=$(aws cloudformation describe-stack-drift-detection-status \
                    --stack-drift-detection-id "$id" --output json) || skip "Could not read the drift detection result"
            [ "$(jq -r .DetectionStatus <<< "$res")" = DETECTION_IN_PROGRESS ] || break
            echo "   … still checking"
            sleep 10
          done
          detection=$(jq -r .DetectionStatus <<< "$res")
          drift=$(jq -r '.StackDriftStatus // "UNKNOWN"' <<< "$res")
          count=$(jq -r '.DriftedStackResourceCount // 0' <<< "$res")
          reason=$(jq -r '.DetectionStatusReason // ""' <<< "$res")

          if [ "$drift" = DRIFTED ]; then
            aws cloudformation describe-stack-resource-drifts --stack-name "$STACK_NAME" \
              --stack-resource-drift-status-filters MODIFIED DELETED --output json > "$RUNNER_TEMP/drift.json" ||
              skip "Drift found in $count resource(s), but the details could not be read"

            # Drifted resources as a table, then the property-level differences
            jq -r '
              def pad($n): tostring | if length >= $n then . else . + (" " * ($n - length)) end;
              "   \("DRIFT" | pad(10))\("RESOURCE" | pad(40))\("TYPE" | pad(42))PHYSICAL ID",
              (.StackResourceDrifts[]
               | "   \(.StackResourceDriftStatus | pad(10))\(.LogicalResourceId | pad(40))\(.ResourceType | pad(42))\(.PhysicalResourceId // "-")")
            ' "$RUNNER_TEMP/drift.json" > "$RUNNER_TEMP/drift_table.txt"
            jq -r '
              .StackResourceDrifts[] | select(.StackResourceDriftStatus == "MODIFIED")
              | .LogicalResourceId as $id | .PropertyDifferences[]?
              | "• \($id) → \(.PropertyPath) (\(.DifferenceType))\n    expected: \(.ExpectedValue)\n    actual  : \(.ActualValue)"
            ' "$RUNNER_TEMP/drift.json" > "$RUNNER_TEMP/drift_diff.txt"

            echo
            echo "⚠️  DRIFT FOUND – $count resource(s) no longer match the template:"
            echo
            cat "$RUNNER_TEMP/drift_table.txt"
            if [ -s "$RUNNER_TEMP/drift_diff.txt" ]; then
              echo
              echo "What changed (expected = template, actual = live in AWS):"
              cat "$RUNNER_TEMP/drift_diff.txt"
            fi
            echo
            echo "ℹ️  Information only – the run continues. The drift-aware change set in the next"
            echo "   stage lists which of these manual changes executing it would remove."

            {
              echo "### 🔎 Drift check"
              echo "⚠️ **Drift found in $count resource(s)** – information only, the run continues. The **Change set** stage lists which manual changes executing it would remove."
              echo
              echo "| Drift | Resource | Type | Physical ID |"
              echo "|---|---|---|---|"
              jq -r '.StackResourceDrifts[] | "| \(.StackResourceDriftStatus) | `\(.LogicalResourceId)` | \(.ResourceType) | \(.PhysicalResourceId // "-") |"' "$RUNNER_TEMP/drift.json"
              if [ -s "$RUNNER_TEMP/drift_diff.txt" ]; then
                echo
                echo '```text'
                cat "$RUNNER_TEMP/drift_diff.txt"
                echo '```'
              fi
            } >> "$GITHUB_STEP_SUMMARY"
            echo "::warning title=Drift detected::$count resource(s) in $STACK_NAME drifted from the template – see the Change set stage for what executing it would remove."
            exit 0
          fi

          if [ "$drift" = IN_SYNC ] && [ "$detection" = DETECTION_COMPLETE ]; then
            echo "✅ No drift – every resource matches the template."
            printf '### 🔎 Drift check\n✅ No drift – the stack matches its template.\n' >> "$GITHUB_STEP_SUMMARY"
          else
            msg="Drift check couldn't cover every resource ($detection, $drift)${reason:+: $reason}"
            echo "⚠️  $msg – continuing."
            echo "::warning title=Drift check incomplete::$msg"
            printf '### 🔎 Drift check\n⚠️ %s – continuing.\n' "$msg" >> "$GITHUB_STEP_SUMMARY"
          fi

  # ── 3 · Change set: drift-aware – what executing it would remove and apply ────
  changeset:
    name: 📝 Change set
    needs: [prepare, drift]
    # Waits for the drift report, but the drift check is information only – its result never blocks this.
    if: ${{ !cancelled() && needs.prepare.result == 'success' }}
    runs-on: ubuntu-latest
    outputs:
      has_changes: ${{ steps.cs.outputs.has_changes }}
      change_set: ${{ steps.cs.outputs.change_set }}
      stack_id: ${{ steps.cs.outputs.stack_id }}
      manual_changes: ${{ steps.cs.outputs.manual_changes }}
    env:
      TEMPLATE_FILE: ${{ needs.prepare.outputs.template_file }}
      PARAMS_FILE: ${{ needs.prepare.outputs.params_file }}
      MODE: ${{ needs.prepare.outputs.mode }}
    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Configure AWS credentials for S3 upload
        if: needs.prepare.outputs.large == 'true'
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ secrets.S3_ACCESS_GITHUB_ROLE }}
          role-session-name: s3_upload
          aws-region: ${{ env.REGION }}

      - name: Generate pre-signed PUT/GET URLs and upload template
        if: needs.prepare.outputs.large == 'true'
        id: presign_upload
        run: |
          key="${STACK_NAME}-$(date +%s).yaml"   # unique key per run
          echo "📦 Uploading the large template to S3 as $key"
          pip install --quiet boto3
          urls=$(python cloudformation/production/shared_services/Github_s3/presign.py "$key")
          put_url=$(grep '^put_url=' <<< "$urls" | cut -d'=' -f2- || true)
          get_url=$(grep '^get_url=' <<< "$urls" | cut -d'=' -f2- || true)
          if [ -z "$put_url" ] || [ -z "$get_url" ]; then
            echo "::error title=Upload failed::presign.py did not return put_url and get_url"
            exit 1
          fi
          curl --fail --silent --show-error -X PUT -T "$TEMPLATE_FILE" "$put_url" ||
            { echo "::error title=Upload failed::Could not upload the template to S3"; exit 1; }
          echo "✔ Uploaded"
          echo "get_url=$get_url" >> "$GITHUB_OUTPUT"

      - name: Sign in to IMS Root
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ needs.prepare.outputs.broker_role }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: "Hop 1 check: role in IMS Root"
        env:
          EXPECTED: ${{ needs.prepare.outputs.broker_role }}
        run: |
          # The identity AWS gives this job after hop 1 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 1 (GitHub → IMS Root): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 1::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP1_ARN=$arn" >> "$GITHUB_ENV"

      - name: Switch to the deploy role in the target account
        if: needs.prepare.outputs.target_role != ''   # not for Root-IMS (one hop)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-chaining: true
          role-to-assume: ${{ needs.prepare.outputs.target_role }}
          role-session-name: cft-${{ github.run_id }}
          role-duration-seconds: 3600
          role-skip-session-tagging: true   # the iamr roles' trust policies don't allow sts:TagSession
          aws-region: ${{ env.REGION }}

      - name: "Hop 2 check: role in the target account"
        if: needs.prepare.outputs.target_role != ''
        env:
          EXPECTED: ${{ needs.prepare.outputs.target_role }}
        run: |
          # The identity AWS gives this job after hop 2 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 2 (IMS Root → target account): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 2::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP2_ARN=$arn" >> "$GITHUB_ENV"

      - name: Prepare the stack folder (prepare.py, when the folder has one)
        env:
          FOLDER: cloudformation/${{ inputs.folderPath }}
        run: |
          set -euo pipefail
          FOLDER=${FOLDER%/}
          case "/$FOLDER/" in
            */../*) echo "::error::The folder path must not contain '..': $FOLDER"; exit 1 ;;
          esac
          if [ ! -d "$FOLDER" ]; then
            echo "::error::No folder $FOLDER in this commit."
            exit 1
          fi
          run_region=${AWS_REGION:-${AWS_DEFAULT_REGION:-}}
          folder_region=$(tr '/' '\n' <<< "$FOLDER" | grep -E '^[a-z]{2}(-[a-z]+)+-[0-9]$' | tail -n 1 || true)
          if [ -n "$folder_region" ] && [ -n "$run_region" ] && [ "$folder_region" != "$run_region" ]; then
            echo "::error::$FOLDER is for $folder_region, but this run is in $run_region. Run it again with Region $folder_region."
            exit 1
          fi
          if [ -f "$FOLDER/prepare.py" ]; then
            echo "Running $FOLDER/prepare.py"
            python3 "$FOLDER/prepare.py"
          else
            echo "No prepare.py in $FOLDER: nothing to build."
          fi

      - name: Create change set
        id: cs
        env:
          TEMPLATE_URL: ${{ steps.presign_upload.outputs.get_url }}
        run: |
          if [ -n "$TEMPLATE_URL" ]; then
            tpl=(--template-url "$TEMPLATE_URL")
          else
            tpl=(--template-body "file://$TEMPLATE_FILE")
          fi

          echo "🧪 Checking template…"
          aws cloudformation get-template-summary "${tpl[@]}" --output json > "$RUNNER_TEMP/template.json"
          echo "✔ Template OK – $(jq '.Parameters // [] | length' "$RUNNER_TEMP/template.json") parameter(s) declared"

          # Parameters follow the same rules as `aws cloudformation deploy`:
          #   • value from params.json when it's there
          #   • not in params.json → existing stack keeps its current value, new stack uses the template default
          #   • keys in params.json that the template doesn't declare are ignored (with a warning)
          if [ "$MODE" = update ]; then
            aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
              --query 'Stacks[0].Parameters[].ParameterKey' --output json > "$RUNNER_TEMP/current.json"
          else
            echo '[]' > "$RUNNER_TEMP/current.json"
          fi
          jq --slurpfile tpl "$RUNNER_TEMP/template.json" --slurpfile cur "$RUNNER_TEMP/current.json" '
            . as $given
            | ($cur[0] // []) as $current
            | [ ($tpl[0].Parameters // [])[].ParameterKey as $k
                | ([$given[] | select(.ParameterKey == $k)][0]) as $p
                | if $p != null and ($p | has("ParameterValue")) then
                    {ParameterKey: $k, ParameterValue: ($p.ParameterValue | if type == "array" then join(",") else tostring end)}
                  elif ($current | index($k)) != null then
                    {ParameterKey: $k, UsePreviousValue: true}
                  else empty end ]
          ' "$PARAMS_FILE" > "$RUNNER_TEMP/params.json"

          # NoEcho parameter values are masked everywhere in this log
          jq -r --slurpfile tpl "$RUNNER_TEMP/template.json" '
            [($tpl[0].Parameters // [])[] | select(.NoEcho) | .ParameterKey] as $hidden
            | .[] | select(.ParameterKey as $k | $hidden | index($k) != null)
            | .ParameterValue // empty | select(length > 0)
          ' "$RUNNER_TEMP/params.json" | while IFS= read -r value; do echo "::add-mask::$value"; done

          jq -r --slurpfile tpl "$RUNNER_TEMP/template.json" '
            (($tpl[0].Parameters // []) | map(.ParameterKey)) as $declared
            | .[].ParameterKey | select(. as $k | $declared | index($k) == null)
          ' "$PARAMS_FILE" | while read -r key; do
            echo "::warning title=Unused parameter::'$key' is in params.json but not in the template – ignored"
          done

          echo "::group::📋 Parameters ($(jq length "$RUNNER_TEMP/params.json"))"
          jq -r --slurpfile tpl "$RUNNER_TEMP/template.json" '
            [($tpl[0].Parameters // [])[] | select(.NoEcho) | .ParameterKey] as $hidden
            | .[] | "   \(.ParameterKey) = " + (
                if .UsePreviousValue then "(keeps current value)"
                elif (.ParameterKey as $k | $hidden | index($k)) != null then "****"
                else .ParameterValue end)
          ' "$RUNNER_TEMP/params.json"
          echo "::endgroup::"

          params=()
          if [ "$(jq length "$RUNNER_TEMP/params.json")" -gt 0 ]; then
            params=(--parameters "file://$RUNNER_TEMP/params.json")
          fi

          cs_name="gha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
          if [ "$MODE" = create ]; then
            cs_type=CREATE; kind=""; drift_aware=()
            echo "📝 Creating CREATE change set $cs_name…"
          else
            # Drift-aware: CloudFormation compares the template with the LIVE resources (not just
            # the last template), so changes made outside CloudFormation show up – and executing
            # the change set puts them back to the template.
            cs_type=UPDATE; kind=", drift-aware"; drift_aware=(--deployment-mode REVERT_DRIFT)
            echo "📝 Creating drift-aware UPDATE change set $cs_name (compared with the live resources)…"
          fi
          if ! created=$(aws cloudformation create-change-set \
                           --stack-name "$STACK_NAME" \
                           --change-set-name "$cs_name" \
                           --change-set-type "$cs_type" \
                           "${drift_aware[@]}" \
                           "${tpl[@]}" "${params[@]}" \
                           --capabilities CAPABILITY_NAMED_IAM \
                           --description "GitHub Actions run ${GITHUB_RUN_ID} by ${GITHUB_ACTOR}" \
                           --output json); then
            echo "::error title=Change set failed::CloudFormation rejected the change set – see the error above."
            exit 1
          fi
          cs_id=$(jq -r .Id <<< "$created")
          stack_id=$(jq -r .StackId <<< "$created")

          while :; do
            cs=$(aws cloudformation describe-change-set --stack-name "$STACK_NAME" \
                   --change-set-name "$cs_name" --include-property-values --output json)
            status=$(jq -r .Status <<< "$cs")
            case "$status" in
              CREATE_PENDING|CREATE_IN_PROGRESS) sleep 5 ;;
              *) break ;;
            esac
          done
          reason=$(jq -r '.StatusReason // ""' <<< "$cs")

          # Nothing to change → this stage passes and there is nothing to execute
          if [ "$status" = FAILED ] && grep -qE "didn't contain changes|No updates are to be performed" <<< "$reason"; then
            echo "✅ No changes – the stack already matches this template and these parameters, and nothing needs putting back. Nothing to execute."
            aws cloudformation delete-change-set --stack-name "$STACK_NAME" --change-set-name "$cs_name" || true
            printf '### 📝 Change set\n✅ No changes – the stack is already up to date. Nothing to execute.\n' >> "$GITHUB_STEP_SUMMARY"
            echo "has_changes=false" >> "$GITHUB_OUTPUT"
            exit 0
          fi

          if [ "$status" != CREATE_COMPLETE ]; then
            echo "❌ Change set $status: $reason"
            echo "::error title=Change set failed::$reason"
            printf '### 📝 Change set\n❌ **%s** – %s\n' "$status" "$reason" >> "$GITHUB_STEP_SUMMARY"
            exit 1
          fi

          # ── What executing it would do ──
          # A drift-aware change set (existing stack) compares the template with the LIVE resources,
          # so every property change is one of:
          #   🧹 manual change removed – changed outside CloudFormation; executing puts the template value back
          #   📋 template change       – what this template / these parameters change
          #   ✋ manual change kept    – the template now matches the live value; only the drift record is reset
          jq '
            def drifted: .Drift != null and .Drift.ActualValue != .Drift.PreviousValue;
            [.Changes[]?.ResourceChange // empty
             | ([.Details[]?.Target // empty
                 | {path: (.Path // ("/" + .Attribute + (if .Name then "/" + .Name else "" end))),
                    type: (.AttributeChangeType // ""), before: .BeforeValue, after: .AfterValue,
                    rec: (.RequiresRecreation // "Never"), drifted: drifted,
                    synced: (.AttributeChangeType == "SyncWithActual"),
                    live: .Drift.ActualValue, last: .Drift.PreviousValue}]
                | unique_by([.path, .type, .before, .after])) as $p
             | (.ResourceDriftStatus // "") as $ds
             | . + {drift: $ds,
                    gone: ($ds == "DELETED" and (.Action | IN("Remove", "SyncWithActual") | not)),
                    tmpl: [$p[] | select((.synced | not) and ((.drifted | not) or .after != .last))],
                    undo: [$p[] | select(.drifted and (.synced | not))],
                    kept: [$p[] | select(.synced)],
                    nprops: ($p | length),
                    ignored: (.ResourceDriftIgnoredAttributes // .ResourceDriftIgnoredProperties // [])}
             | . + {is_tmpl: (((.Action | IN("Add", "Remove", "Import", "Dynamic")) and (.gone | not))
                              or (.Action == "Modify" and ((.tmpl | length) > 0
                                  or (.nprops == 0 and (.drift | IN("MODIFIED", "DELETED") | not))))),
                    is_undo: ((.undo | length) > 0 or .gone
                              or (.drift == "MODIFIED" and .Action == "Modify" and .nprops == 0)),
                    is_kept: ((.kept | length) > 0 or .Action == "SyncWithActual")}]
          ' <<< "$cs" > "$RUNNER_TEMP/changes.json"

          read -r n_all n_add n_mod n_del n_rep n_undo n_kept n_unchecked <<< "$(jq -r '
            [length,
             (map(select(.is_tmpl and .Action == "Add")) | length),
             (map(select(.is_tmpl and (.Action | IN("Modify", "Dynamic", "Import")))) | length),
             (map(select(.is_tmpl and .Action == "Remove")) | length),
             (map(select(.Replacement == "True")) | length),
             (map(select(.is_undo)) | length),
             (map(select(.is_kept)) | length),
             (map(select(.drift | IN("UNSUPPORTED", "UNKNOWN"))) | length)] | @tsv' "$RUNNER_TEMP/changes.json")"

          # One text block per list – printed in the log here and reused in the run summary
          jq '
            def pad($n): tostring | if length >= $n then . else . + (" " * ($n - length)) end;
            def clip: if length > 300 then .[:300] + " …" else . end;
            # JSON values print as-is, plain text gets quotes
            def fmt: if . == null then "(none)" else tostring | . as $s
                     | (try ($s | fromjson | type) catch "string") as $t
                     | (if $t == "string" then ($s | tojson) else $s end) | clip end;
            def secretish: test("password|secret|token|passphrase|credential|privatekey"; "i");
            def show($v): if (.path | secretish) and $v != null then "(hidden)" else ($v | fmt) end;
            def mark: if .type == "Add" then "+" elif .type == "Remove" then "-" elif .type == "Modify" then "~" else "•" end;
            def icon: if .Action == "Add" then "➕" elif .Action == "Remove" then "➖"
                      elif .Replacement == "True" then "🔄" elif .Action == "Modify" then "🔧" else "• " end;
            def row($icon; $note): ("   \($icon) \(.LogicalResourceId | pad(38)) \(.ResourceType | pad(42)) " + $note) | sub(" +$"; "");
            {
              manual: [.[] | select(.is_undo)
                | row(if .gone then "➕" else "🔧" end;
                      if .gone then "deleted outside CloudFormation – will be re-created"
                      elif (.undo | length) == 0 then "changed outside CloudFormation – see the change set in the console"
                      else "" end),
                  (.undo[] | "        \(mark) \(.path | pad(42)) live \(show(.live)) → "
                             + (if .type == "Remove" then "(removed)" else show(.after) end)
                             + (if .after != .last then "   (your template changes it too)" else "" end))],
              template: [.[] | select(.is_tmpl)
                | (("   \(icon) \(.Action | pad(8)) \(.LogicalResourceId | pad(38)) \(.ResourceType | pad(42)) "
                    + (if .Replacement == "True" then "⚠ REPLACEMENT"
                       elif .Replacement == "Conditional" then "may be replaced"
                       elif .Action == "Remove" then "(\(.PolicyAction // "Delete"))"
                       else "" end)) | sub(" +$"; "")),
                  (.tmpl[]
                   | (if .drifted then .last else .before end) as $bv
                   | show($bv) as $b | show(.after) as $a
                   | "        \(mark) \(.path | pad(42)) "
                     + (if .type == "Add" then "→ \($a)"
                        elif .type == "Remove" then "\($b) → (removed)"
                        elif $bv == null and .after == null then "(resolved at deploy time)"
                        else "\($b) → \($a)" end)
                     + (if .rec == "Always" then "   ⚠ forces replacement"
                        elif .rec == "Conditionally" then "   (may force replacement)" else "" end)
                     + (if .drifted then "   (also changed by hand – see the manual changes)" else "" end))],
              kept: [.[] | select(.is_kept)
                | row("✋"; ""),
                  (.kept[] | "        = \(.path | pad(42)) keeps the live value \(show(.live // .before))")],
              unchecked: [.[] | select(.drift | IN("UNSUPPORTED", "UNKNOWN"))
                | row("❔"; if .drift == "UNSUPPORTED" then "this type is not compared with the live resource"
                           else "its live settings could not be read" end)],
              ignored: [.[] | select((.ignored | length) > 0)
                | row("ℹ️ "; [.ignored[] | "\(.Path // "?") (\(.Reason // "?"))"] | join(", "))]
            }
          ' "$RUNNER_TEMP/changes.json" > "$RUNNER_TEMP/report.json"
          for part in manual template kept unchecked ignored; do
            jq -r --arg p "$part" '.[$p][]' "$RUNNER_TEMP/report.json" > "$RUNNER_TEMP/$part.txt"
          done

          if [ "$MODE" = update ]; then
            if [ "$n_undo" -gt 0 ]; then
              echo "🧹 Manual changes that will be REMOVED if you execute this: $n_undo resource(s)"
              echo "   Changed outside CloudFormation – executing puts them back to the template (live → after):"
              echo
              cat "$RUNNER_TEMP/manual.txt"
            else
              echo "✅ No manual changes will be removed – nothing changed outside CloudFormation gets overwritten."
            fi
            echo
          fi
          echo "📋 Template changes that will be APPLIED if you execute this: $n_add to add · $n_mod to modify · $n_del to remove"
          echo
          if [ -s "$RUNNER_TEMP/template.txt" ]; then
            cat "$RUNNER_TEMP/template.txt"
          elif [ "$n_all" -eq 0 ]; then
            echo "   (no resource changes – stack-level update only, e.g. outputs or tags)"
          elif [ "$n_undo" -gt 0 ]; then
            echo "   (none – the template itself changes nothing; executing only puts back the manual changes above)"
          else
            echo "   (none)"
          fi
          echo
          if [ -s "$RUNNER_TEMP/kept.txt" ]; then
            echo "✋ Manual changes KEPT – the template now matches the live value, so the resource is not touched: $n_kept resource(s)"
            cat "$RUNNER_TEMP/kept.txt"
            echo
          fi
          if [ -s "$RUNNER_TEMP/unchecked.txt" ]; then
            echo "❔ Not compared with the live resources – a manual change on these would not show above: $n_unchecked resource(s)"
            cat "$RUNNER_TEMP/unchecked.txt"
            echo
          fi
          if [ -s "$RUNNER_TEMP/ignored.txt" ]; then
            echo "ℹ️  Drift left alone on purpose – AWS-managed, write-only or sensitive settings are not put back:"
            cat "$RUNNER_TEMP/ignored.txt"
            echo
          fi
          if [ "$n_undo" -gt 0 ]; then
            echo "::warning title=Manual changes will be removed::$n_undo resource(s) in $STACK_NAME were changed outside CloudFormation – executing this change set puts them back to the template (listed in the Change set log)."
          fi
          if [ "$n_rep" -gt 0 ]; then
            echo "::warning title=Replacement::$n_rep resource(s) will be REPLACED (deleted and re-created) if you execute this change set"
          fi
          if [ "$n_del" -gt 0 ]; then
            echo "::warning title=Removal::$n_del resource(s) will be removed if you execute this change set"
          fi

          # Older pipeline change sets still waiting on this stack could be executed by mistake
          others=$(aws cloudformation list-change-sets --stack-name "$STACK_NAME" --output json 2> /dev/null |
                     jq -r --arg me "$cs_name" '[.Summaries[]? | select(.ChangeSetName != $me and .ExecutionStatus == "AVAILABLE") | .ChangeSetName] | join(", ")' || true)
          if [ -n "$others" ]; then
            echo "::warning title=Older change sets waiting::$STACK_NAME also has older change sets ready: $others. Don't execute them by mistake – delete any you no longer need."
          fi

          # Direct link to this change set in the console
          account=$(cut -d: -f5 <<< "$stack_id")
          enc() { jq -rn --arg v "$1" '$v | @uri'; }
          console="https://${REGION}.console.aws.amazon.com/cloudformation/home?region=${REGION}#/stacks/changesets/changes?stackId=$(enc "$stack_id")&changeSetId=$(enc "$cs_id")"

          {
            echo "has_changes=true"
            echo "change_set=$cs_name"
            echo "stack_id=$stack_id"
            echo "manual_changes=$n_undo"
          } >> "$GITHUB_OUTPUT"

          also=""
          if [ "$n_undo" -gt 0 ]; then also=" Executing it also removes the $n_undo manual change(s) listed above."; fi
          if [ "$DEPLOY" = yes ] && [ "$n_undo" -gt 0 ] && [ "$REMOVE_MANUAL" != yes ]; then
            echo "✋ Change set $cs_name is ready, but it would remove $n_undo manual change(s) and Remove manual changes = no."
            echo "   The Deploy stage stops before executing it – nothing will be deployed. Your options:"
            echo "   • remove them: re-run with Remove manual changes = yes"
            echo "   • keep them: copy the live values into the template, commit, and re-run"
            echo "   • or review this change set and execute it yourself in the AWS console:"
            echo "     $console"
            echo "::warning title=Not deploying – would remove manual changes::$cs_name would remove $n_undo manual change(s). Remove manual changes = no, so the Deploy stage stops before executing it."
            heading="### 📝 Change set ready – not deploying: it would remove manual changes"
            next=$(printf '✋ **Deploy = yes, but Remove manual changes = no** – this change set would remove **%s** manual change(s), so the Deploy stage stops before executing it. Re-run with *Remove manual changes = yes* to deploy it, or [review and execute it in the AWS console](%s).' "$n_undo" "$console")
          elif [ "$DEPLOY" = yes ]; then
            echo "✅ Change set $cs_name is ready. Deploy = yes → the next stage executes it.$also"
            echo "   Follow it in the AWS console too (account $account · $ACCOUNT_NAME · $REGION):"
            echo "   $console"
            echo "::notice title=Change set ready – deploying next::$cs_name is executed by the Deploy stage (account $account, $REGION).$also"
            heading="### 📝 Change set ready – deploying next"
            next=$(printf '🚀 **Deploy = yes** – the next stage executes this change set.%s [Open it in the AWS console](%s)' "$also" "$console")
          else
            echo "✅ Change set $cs_name is ready. Nothing has been deployed.$also"
            echo "👉 Review and execute it in the AWS console (account $account · $ACCOUNT_NAME · $REGION):"
            echo "   $console"
            echo "::notice title=Change set ready – not deployed::Review and execute $cs_name in the AWS console (account $account, $REGION). The link is in the log and the run summary."
            heading="### 📝 Change set ready for review – nothing deployed yet"
            next=$(printf '👉 **[Review and execute it in the AWS console](%s)**' "$console")
          fi

          {
            echo "$heading"
            printf '`%s` (%s%s) on `%s` · account `%s` (%s) · %s\n\n' "$cs_name" "$cs_type" "$kind" "$STACK_NAME" "$account" "$ACCOUNT_NAME" "$REGION"
            if [ "$MODE" = update ]; then printf '🧹 **%s** manual change(s) will be removed · ' "$n_undo"; fi
            printf '📋 **%s** to add · **%s** to modify · **%s** to remove' "$n_add" "$n_mod" "$n_del"
            if [ "$n_rep" -gt 0 ]; then printf ' · ⚠️ **%s** replacement(s)' "$n_rep"; fi
            printf '\n\n%s\n\n' "$next"
            if [ "$n_undo" -gt 0 ]; then
              echo "#### 🧹 Manual changes that will be removed if you execute this"
              echo "Changed outside CloudFormation – executing puts them back to the template (live → after)."
              echo
              echo '```text'
              cat "$RUNNER_TEMP/manual.txt"
              echo '```'
              echo
            fi
            if [ -s "$RUNNER_TEMP/template.txt" ]; then
              echo "#### 📋 Template changes that will be applied if you execute this"
              echo "| Action | Resource | Type | Replacement |"
              echo "|---|---|---|---|"
              jq -r '.[] | select(.is_tmpl) | "| \(.Action) | `\(.LogicalResourceId)` | \(.ResourceType) | \(.Replacement // "-") |"' "$RUNNER_TEMP/changes.json"
              echo
              echo "<details><summary>Property-level changes (before → after)</summary>"
              echo
              echo '```text'
              cat "$RUNNER_TEMP/template.txt"
              echo '```'
              echo "</details>"
              echo
            fi
            for part in kept unchecked ignored; do
              [ -s "$RUNNER_TEMP/$part.txt" ] || continue
              case "$part" in
                kept)      echo "#### ✋ Manual changes kept – the template now matches them" ;;
                unchecked) echo "#### ❔ Not compared with the live resources" ;;
                ignored)   echo "#### ℹ️ Drift left alone on purpose (AWS-managed, write-only or sensitive)" ;;
              esac
              echo '```text'
              cat "$RUNNER_TEMP/$part.txt"
              echo '```'
            done
          } >> "$GITHUB_STEP_SUMMARY"

  # ── 4 · Deploy: only when Deploy = yes – check manual changes, execute, follow ─
  deploy:
    name: 🚀 Deploy
    needs: [prepare, changeset]
    if: ${{ !cancelled() && inputs.deploy == 'yes' && needs.changeset.result == 'success' && needs.changeset.outputs.has_changes == 'true' }}
    runs-on: ubuntu-latest
    env:
      CHANGE_SET: ${{ needs.changeset.outputs.change_set }}
      STACK_ID: ${{ needs.changeset.outputs.stack_id }}
      MANUAL_CHANGES: ${{ needs.changeset.outputs.manual_changes }}
      DEFAULT_BRANCH: ${{ github.event.repository.default_branch }}
    steps:
      - name: Check manual changes
        run: |
          # The change set puts manual changes back to the template – only allowed when
          # Remove manual changes = yes. Otherwise stop here, before anything is executed.
          if [ "${MANUAL_CHANGES:-0}" -eq 0 ]; then
            echo "✅ This change set removes no manual changes."
            exit 0
          fi
          if [ "$REMOVE_MANUAL" = yes ]; then
            echo "🧹 Remove manual changes = yes – going ahead. The $MANUAL_CHANGES manual change(s) listed in the Change set stage go back to the template."
            exit 0
          fi
          echo "✋ Not deployed: change set $CHANGE_SET would remove $MANUAL_CHANGES manual change(s) – they are listed in the Change set stage."
          echo "   • remove them: re-run with Remove manual changes = yes"
          echo "   • keep them: copy the live values into the template, commit, and re-run"
          echo "   • or review the change set and execute it yourself in the AWS console (link in the Change set stage)"
          {
            echo "### 🚀 Deploy"
            echo "✋ **Not deployed** – change set \`$CHANGE_SET\` would remove **$MANUAL_CHANGES** manual change(s) and *Remove manual changes* is **no**."
            echo
            echo "Re-run with *Remove manual changes = yes* to deploy it, copy the live values into the template to keep them, or execute the change set in the AWS console after review."
          } >> "$GITHUB_STEP_SUMMARY"
          echo "::error title=Not deployed – would remove manual changes::$CHANGE_SET would remove $MANUAL_CHANGES manual change(s). Re-run with Remove manual changes = yes, or keep them by copying the live values into the template."
          exit 1

      - name: Sign in to IMS Root
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ needs.prepare.outputs.broker_role }}
          role-session-name: ims-root-${{ github.run_id }}
          aws-region: ${{ env.REGION }}

      - name: "Hop 1 check: role in IMS Root"
        env:
          EXPECTED: ${{ needs.prepare.outputs.broker_role }}
        run: |
          # The identity AWS gives this job after hop 1 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 1 (GitHub → IMS Root): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 1::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP1_ARN=$arn" >> "$GITHUB_ENV"

      - name: Switch to the deploy role in the target account
        if: needs.prepare.outputs.target_role != ''   # not for Root-IMS (one hop)
        uses: aws-actions/configure-aws-credentials@v4
        with:
          role-chaining: true
          role-to-assume: ${{ needs.prepare.outputs.target_role }}
          role-session-name: cft-${{ github.run_id }}
          role-duration-seconds: 3600
          role-skip-session-tagging: true   # the iamr roles' trust policies don't allow sts:TagSession
          aws-region: ${{ env.REGION }}

      - name: "Hop 2 check: role in the target account"
        if: needs.prepare.outputs.target_role != ''
        env:
          EXPECTED: ${{ needs.prepare.outputs.target_role }}
        run: |
          # The identity AWS gives this job after hop 2 – printed here, and the job stops if it isn't the expected role
          arn=$(aws sts get-caller-identity --query Arn --output text)
          echo "🔐 Hop 2 (IMS Root → target account): $arn"
          acct=$(cut -d: -f5 <<< "$EXPECTED")
          if [[ "$arn" != "arn:aws:sts::$acct:assumed-role/${EXPECTED##*/}/"* ]]; then
            echo "::error title=Wrong role after hop 2::Expected ${EXPECTED##*/} in account $acct, but AWS says $arn"
            exit 1
          fi
          echo "HOP2_ARN=$arn" >> "$GITHUB_ENV"

      - name: Execute change set and follow the stack events
        run: |
          fail() { echo "::error title=$1::$2"; exit 1; }
          lost="Could not read the stack from CloudFormation (the sign-in may have expired). The deployment is NOT cancelled – it keeps running in AWS, follow it in the console."

          if [ "$GITHUB_REF_NAME" != "$DEFAULT_BRANCH" ]; then
            echo "::warning title=Deploying from a branch::This run is on '$GITHUB_REF_NAME', not '$DEFAULT_BRANCH' – you are deploying code that is not merged yet."
          fi

          enc() { jq -rn --arg v "$1" '$v | @uri'; }
          console="https://${REGION}.console.aws.amazon.com/cloudformation/home?region=${REGION}#/stacks/stackinfo?stackId=$(enc "$STACK_ID")"

          # Note which events already exist, so only this deployment's events are shown
          events=$(aws cloudformation describe-stack-events --stack-name "$STACK_NAME" --max-items 100 --output json) ||
            fail "Can't read stack events" "Nothing was deployed. The role needs cloudformation:DescribeStackEvents to follow a deployment."
          jq -r '.StackEvents[]?.EventId' <<< "$events" > "$RUNNER_TEMP/seen.txt"
          : > "$RUNNER_TEMP/events.txt"
          : > "$RUNNER_TEMP/failed.txt"

          echo "🚀 Executing change set $CHANGE_SET on $STACK_NAME …"
          if [ "${MANUAL_CHANGES:-0}" -gt 0 ]; then
            echo "🧹 This also removes the $MANUAL_CHANGES manual change(s) listed in the Change set stage – they go back to the template."
          fi
          aws cloudformation execute-change-set --stack-name "$STACK_NAME" --change-set-name "$CHANGE_SET" ||
            fail "Execute failed" "CloudFormation did not start the change set (see the error above) – nothing was deployed. The role needs cloudformation:ExecuteChangeSet."
          echo "▶ Started – following the stack events (checked every 15 s)"
          echo

          deadline=$((SECONDS + 3300))   # the sign-in lasts about an hour, so stop following after 55 minutes
          while :; do
            status=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" \
                       --query 'Stacks[0].StackStatus' --output text) || fail "Lost contact" "$lost"
            cs_state=$(aws cloudformation describe-change-set --stack-name "$STACK_NAME" --change-set-name "$CHANGE_SET" \
                         --query ExecutionStatus --output text 2> /dev/null) || cs_state=UNKNOWN
            events=$(aws cloudformation describe-stack-events --stack-name "$STACK_NAME" --max-items 100 --output json) ||
              fail "Lost contact" "$lost"

            # New events only, oldest first
            jq --rawfile seen "$RUNNER_TEMP/seen.txt" '
              ($seen | split("\n")) as $s
              | [.StackEvents[]? | select((.EventId as $i | $s | index($i)) == null)] | sort_by(.Timestamp)
            ' <<< "$events" > "$RUNNER_TEMP/new.json"
            jq -r '
              def pad($n): tostring | if length >= $n then . else . + (" " * ($n - length)) end;
              .[] | "   \(.Timestamp[11:19])  \(.LogicalResourceId | pad(34)) \(.ResourceStatus)"
                    + (if (.ResourceStatus | test("FAILED")) and .ResourceStatusReason != null
                       then "\n        ↳ \(.ResourceStatusReason)" else "" end)
            ' "$RUNNER_TEMP/new.json" | tee -a "$RUNNER_TEMP/events.txt"
            jq -r '.[] | select(.ResourceStatus | test("FAILED")) | select(.ResourceStatusReason != null)
                   | "\(.LogicalResourceId): \(.ResourceStatusReason)"' "$RUNNER_TEMP/new.json" >> "$RUNNER_TEMP/failed.txt"
            jq -r '.[].EventId' "$RUNNER_TEMP/new.json" >> "$RUNNER_TEMP/seen.txt"

            # Finished = the stack is no longer busy AND the change set has left AVAILABLE / EXECUTE_IN_PROGRESS
            case "$status" in
              *_IN_PROGRESS) ;;
              *) case "$cs_state" in AVAILABLE|EXECUTE_IN_PROGRESS) ;; *) break ;; esac ;;
            esac
            [ "$SECONDS" -lt "$deadline" ] ||
              fail "Still running" "$STACK_NAME is still $status after 55 minutes. The deployment is NOT cancelled – follow it in the AWS console: $console"
            sleep 15
          done

          # ── Verdict ──
          msg=""
          if [ "$cs_state" = OBSOLETE ]; then
            msg="The change set became obsolete – another change reached the stack first, so this one was not deployed. Run the pipeline again."
          else
            case "$status" in
              CREATE_COMPLETE|UPDATE_COMPLETE) ;;
              UPDATE_ROLLBACK_COMPLETE)
                msg="The update failed and CloudFormation rolled the stack back to its previous state." ;;
              ROLLBACK_COMPLETE)
                msg="The create failed and the stack was rolled back. Delete the stack in the CloudFormation console before running again." ;;
              UPDATE_ROLLBACK_FAILED)
                msg="The update failed and so did the rollback. In the console use Stack actions → Continue update rollback." ;;
              ROLLBACK_FAILED)
                msg="The create failed and so did the rollback. Delete the stack in the console (retain the resources that block it)." ;;
              *)
                msg="The stack ended as $status." ;;
            esac
          fi

          {
            echo "### 🚀 Deploy"
            if [ -z "$msg" ]; then echo "✅ **Deployed** – the stack finished as \`$status\`."; else echo "❌ **Deploy failed** – $msg"; fi
            printf '\n`%s` · change set `%s` · [open the stack in the AWS console](%s)\n' "$STACK_NAME" "$CHANGE_SET" "$console"
            if [ -s "$RUNNER_TEMP/failed.txt" ]; then
              printf '\n**What failed**\n\n```text\n'
              cat "$RUNNER_TEMP/failed.txt"
              printf '```\n'
            fi
            printf '\n<details><summary>Stack events</summary>\n\n```text\n'
            cat "$RUNNER_TEMP/events.txt"
            printf '```\n</details>\n'
          } >> "$GITHUB_STEP_SUMMARY"

          echo
          if [ -z "$msg" ]; then
            echo "✅ Deployed – $STACK_NAME is $status."
            echo "::notice title=Deployed::$STACK_NAME finished as $status"
            exit 0
          fi
          echo "❌ $msg"
          if [ -s "$RUNNER_TEMP/failed.txt" ]; then
            echo "What failed:"
            sed 's/^/   • /' "$RUNNER_TEMP/failed.txt"
          fi
          echo "::error title=Deploy failed::$msg"
          exit 1
```

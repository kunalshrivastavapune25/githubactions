# ops-monitor in Git: set it up, then make every change there

This runbook is for everyone who changes ops-monitor. Part 1 puts the ops-monitor files into your account folders and lets your drift-check workflow, new-pipeline, take over the two stacks, once. Part 2 lists every change you are likely to get, and how to make each one in Git.

It is written for your setup:

- **IMS root**, the management account, 390403857119: the reader StackSet, in the folder `cloudformation/Managment/`.
- **security_infra**, 119810927880: the Lambda, in the folder `cloudformation/sec-infra/`.
- **Regions:** both stacks are in us-east-1. The Lambda scans us-east-1 and eu-west-1.

Everything here was tested offline against the files in the zip. The samples are real output of that test. To bring other things you made in the console into Git, see `RUNBOOK-console-to-git.md` in the `cloudformation` folder.

**Every change works the same way:**

1. In GitHub, create a branch, edit the file with the pencil icon, and commit.
2. Raise a pull request, and merge it after review.
3. Open **Actions → new-pipeline → Run workflow** with the stack's values from the table below, and **Deploy** `no`. new-pipeline checks the stack for drift, creates a change set and stops. Read the change set in the job log.
4. Execute the change set in the CloudFormation console, or run new-pipeline again with **Deploy** `yes`. Deploying never runs the Lambda.
5. Check the result, usually with **Actions → ops-monitor-run-now**, **email** `no`.

| Run | Folder | Stack name | Account | Region |
|---|---|---|---|---|
| `reader` | `Managment/us-east-1/ops-monitor-reader-stackset` | `ops-monitor-reader-stackset` | IMS root, 390403857119 | us-east-1 |
| `ops-monitor` | `sec-infra/us-east-1/ops-monitor` | `ops-monitor` | security_infra, 119810927880 | us-east-1 |

**Folder** is what you type in new-pipeline's folder input: the path under `cloudformation/`. In this runbook, **Run** `ops-monitor` or **Run** `reader` means a new-pipeline run with that row.

## Contents

- [Where everything is](#where-everything-is)
- [Part 1. Set it up in your repository (once)](#part-1-set-it-up-in-your-repository-once)
- [Part 2. Every change, through Git](#part-2-every-change-through-git)
- [Part 3. The new email](#part-3-the-new-email)
- [Part 4. If something goes wrong](#part-4-if-something-goes-wrong)

## Where everything is

**The ops-monitor folder** is `cloudformation/sec-infra/us-east-1/ops-monitor/`. **The reader folder** is `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/`.

| What | File | Run |
|---|---|---|
| Who gets the email, schedules, Regions, which checks, memory | `params.json` in the ops-monitor folder | `ops-monitor` |
| Thresholds, exceptions, WAF settings, EBS prices | `lambda/settings.json` in the ops-monitor folder, part of the code zip | `ops-monitor` |
| The checks | `lambda/checks/` in the ops-monitor folder | `ops-monitor` |
| The Lambda, its role, the report topic, the schedules | `ops-monitor-template.yaml` | `ops-monitor` |
| Zipping and uploading the code, setting `CodeS3Key` | `prepare.sh` in the ops-monitor folder. new-pipeline runs it | |
| The read-only role in every account | `ops-monitor-reader-stackset-template.yaml`: the role's template is inside it, under `TemplateBody` | `reader` |
| Where the StackSet deploys, extra policies for the role | `params.json` in the reader folder | `reader` |
| Running the Lambda now | `.github/workflows/ops-monitor-run-now.yml` | |
| The pipeline | new-pipeline, with one added step ([1.2](#12-add-the-prepare-step-to-new-pipeline-once)) | |
| The pipeline's sign-in roles | your `AWS-Landing-Zone` repository (`iam-roles-template.yml`) | your landing zone process |

---

## Part 1. Set it up in your repository (once)

### 1.1 What changes, and what stays the same

ops-monitor moves into your account folders and deploys with new-pipeline, like your other stacks:

```text
your repository/
├── cloudformation/
│   ├── RUNBOOK-console-to-git.md                               adopting other console-made resources
│   ├── Managment/                                              IMS root, 390403857119
│   │   └── us-east-1/
│   │       └── ops-monitor-reader-stackset/
│   │           ├── ops-monitor-reader-stackset-template.yaml   the StackSet, with the role's template inside
│   │           └── params.json
│   └── sec-infra/                                              security_infra, 119810927880
│       └── us-east-1/
│           └── ops-monitor/
│               ├── RUNBOOK.md                                  this runbook
│               ├── build_lambda_zip.py                         zips lambda/ (prepare.sh uses it)
│               ├── lambda/                                     the code: opsmon.py, report.py, settings.json, checks/
│               ├── ops-monitor-template.yaml
│               ├── params.json
│               └── prepare.sh                                  new-pipeline runs it before the change set
└── .github/
    └── workflows/
        └── ops-monitor-run-now.yml
```

- **One stack, one folder**, named after the stack, inside a Region folder. The path says where the stack is. Each folder has one `*-template.yaml` and a `params.json`, as new-pipeline expects.
- **The reader StackSet** carries the role's template inside its own template (`TemplateBody`). Nothing is uploaded to S3 for it, so it needs no extra step.
- **The Lambda** needs its code zipped and uploaded before the change set. `prepare.sh`, in its folder, does that, and new-pipeline runs it through one step that you add once (1.2). Folders without a `prepare.sh` are not affected.
- **ops-monitor-run-now** is a small new workflow that runs the Lambda and shows the result. It deploys nothing.

Everything else stays as it is: new-pipeline's sign-in through IMS root, its drift check, its change set and its **Deploy** switch. No new IAM role.

Which pipeline deploys what:

| What | Pipeline |
|---|---|
| `ops-monitor` (security_infra) and `ops-monitor-reader-stackset` (IMS root) | new-pipeline |
| WAF IP sets and rule groups | new-pipeline, as today |
| Stacks you adopt with IaC generator: the buckets, the metric-link StackSet, other console-made resources | new-pipeline (`RUNBOOK-console-to-git.md`) |
| Firewall Manager policy stacks, including Wednesday's WAF exports | your direct deployment pipeline, because CloudFormation can't drift-check them |
| The pipeline roles and their OIDC trust | the `AWS-Landing-Zone` repository, as today |

If you copied `ops-monitor-deploy.yml` or `pipeline/cfn-changeset.sh` from an earlier zip into your repository, delete them in the same branch. new-pipeline replaces them.

### 1.2 Add the prepare step to new-pipeline (once)

1. **Branch:** in GitHub, open the repository. In the **Branch** menu, type `ops-monitor` and choose **Create branch**.
2. Open new-pipeline's file in `.github/workflows/` and choose the pencil icon.
3. Find the **Change set** job: the job with the step that runs `aws cloudformation create-change-set`. Each stage of new-pipeline is its own job, with its own copy of the repository, so the step must go into this job.
4. Paste this step right after that job's sign-in steps, before any step that reads the template or `params.json`. Keep the indentation of the steps around it. The same text is `new-pipeline-prepare-step.yml` in the zip.

```yaml
      - name: Prepare the stack folder (prepare.sh, when the folder has one)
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
          if [ -f "$FOLDER/prepare.sh" ]; then
            echo "Running $FOLDER/prepare.sh"
            bash "$FOLDER/prepare.sh"
          else
            echo "No prepare.sh in $FOLDER: nothing to build."
          fi
```

5. If new-pipeline's folder input isn't called `folderPath`, change `inputs.folderPath` to its name.
6. Commit to the `ops-monitor` branch.

On every run, the step:

- stops the run when the folder names a Region and the run is in another Region, for example the ops-monitor folder with **Region** eu-west-1. Nothing is uploaded and no change set is created;
- runs the folder's `prepare.sh`, if there is one. Every other folder gets one line in the log: `No prepare.sh in …: nothing to build.`

### 1.3 Put the files in your repository

1. Unzip `waf-amr-ops-monitor.zip`. Its folder `repo` holds what goes into the repository, laid out as above.
2. In the `ops-monitor` branch, choose **Add file → Upload files**. Drag in the folder `cloudformation` from `repo`, and commit. The files go into your existing `Managment` and `sec-infra` folders; nothing else there changes. Don't upload a zip you built.
3. **The run-now workflow:** choose **Add file → Create new file**. Name it `.github/workflows/ops-monitor-run-now.yml`; typing the slashes makes the folders. Paste the content of that file from `repo`, and commit.
4. In that file, check the two role ARNs. They are the roles that new-pipeline uses for security_infra, from its **Pick the roles** table: hop 1 in IMS root, hop 2 in security_infra.

```yaml
  # ---- The same two roles new-pipeline uses for security_infra (its "Pick the roles" table) ----
  HOP1_ROLE_ARN: "arn:aws:iam::390403857119:role/iamr-plat-prd-deploy"   # IMS root: the role GitHub signs in to
  HOP2_ROLE_ARN: "arn:aws:iam::119810927880:role/iamr-plat-prd-deploy"   # security_infra: its iamr role in the table
```

   If your other workflows use another version of `aws-actions/configure-aws-credentials`, use theirs, because your GitHub Enterprise already allows it.

### 1.4 Make the parameter files equal the stacks

Both stacks exist already, so Git must hold their values. Otherwise the first run changes them.

1. **The Lambda:** in security_infra, us-east-1, open **CloudFormation → Stacks → ops-monitor → Parameters**. Compare it with `params.json` in the ops-monitor folder. With what you set up on 5 December, the file is this. If you turned on the schedule, `ScheduleState` is `ENABLED`.

```json
[
  {"ParameterKey": "CodeS3Bucket", "ParameterValue": "ops-monitor-119810927880"},
  {"ParameterKey": "CodeS3Key", "ParameterValue": "SET-BY-prepare.sh"},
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
   - Leave `CodeS3Key` as `SET-BY-prepare.sh`. `prepare.sh` sets the real key on every run. Without the step from 1.2, CloudFormation refuses that value, so nothing changes by mistake.

2. **The reader StackSet:** in IMS root, us-east-1, open **CloudFormation → Stacks → ops-monitor-reader-stackset → Parameters**. Copy the value of `TargetOuIds`, your root ID (`r-…`), into `params.json` in the reader folder, in place of `COPY-FROM-PARAMETERS-TAB`. Until you do, CloudFormation refuses the value and nothing changes.

```json
[
  {"ParameterKey": "TargetOuIds", "ParameterValue": "COPY-FROM-PARAMETERS-TAB"},
  {"ParameterKey": "CallAs", "ParameterValue": "SELF"},
  {"ParameterKey": "CentralAccountId", "ParameterValue": "119810927880"},
  {"ParameterKey": "ExtraManagedPolicyArns", "ParameterValue": ""}
]
```

3. **Pull request:** raise it from `ops-monitor` to the default branch, have it reviewed, and merge it. Run new-pipeline from the default branch, after the merge.

### 1.5 First runs: Git takes over the two stacks

new-pipeline updates the stacks that you created in the console. It creates nothing new.

**a) The reader StackSet (IMS root)**

1. Open **Actions → new-pipeline → Run workflow**: folder `Managment/us-east-1/ops-monitor-reader-stackset`, stack name `ops-monitor-reader-stackset`, account IMS root, Region us-east-1, **Deploy** `no`.
2. Expected in the log:
   - `No prepare.sh in cloudformation/Managment/us-east-1/ops-monitor-reader-stackset: nothing to build.`
   - the drift check: `IN_SYNC`;
   - one change: Modify `ReaderStackSet`. The role's template now comes from inside the stack template instead of from S3, and its description says so. `MemberTemplateUrl` is gone.

   More changes mean that `params.json` differs from the **Parameters** tab. Fix the file, not the stack.
3. Execute the change set, or run again with **Deploy** `yes`. The StackSet sends the template to every account, 25% of the accounts at a time, which takes a few minutes. The roles don't change.
4. The template bucket, `ops-monitor-templates-390403857119`, is no longer used. Empty and delete it in the S3 console, or keep it.

**b) The Lambda (security_infra)**

1. Run new-pipeline: folder `sec-infra/us-east-1/ops-monitor`, stack name `ops-monitor`, account security_infra, Region us-east-1, **Deploy** `no`.
2. Expected: the added step runs `prepare.sh`. From the offline test:

```text
Running cloudformation/sec-infra/us-east-1/ops-monitor/prepare.sh
Wrote /home/runner/work/_temp/ops-monitor.k3QxZ1/ops-monitor-lambda.zip: 10 files (checks/__init__.py, checks/backup_jobs.py, checks/ebs_unattached.py, checks/iam_unused_policies.py, checks/log_retention.py, checks/patch_compliance.py, checks/waf_amr.py, opsmon.py, report.py, settings.json)
S3 key the pipeline would use: ops-monitor/ops-monitor-lambda-23e0afe089dd21ed.zip
Uploaded the Lambda code to s3://ops-monitor-119810927880/ops-monitor/ops-monitor-lambda-23e0afe089dd21ed.zip
CodeS3Key = ops-monitor/ops-monitor-lambda-23e0afe089dd21ed.zip (set in params.json for this run only)
```

   Then two changes, because this is the new version:
   - Modify `Function`: the new code (several addresses, exceptions, the new email, the WAF expiry check) and the new variables `EMAIL_SENDER` and `EXCLUDE_ACCOUNT_IDS`, both empty.
   - Modify `LambdaRole`: it may now unsubscribe an address that you remove from `NotifyEmail` (`sns:Unsubscribe`, on the report topic only), and read which WAF rule group versions are still available (`wafv2:ListAvailableManagedRuleGroupVersions`).

   Other changes mean that `params.json` differs from the stack.
3. Execute the change set, or run again with **Deploy** `yes`.

**c) Test**

1. Open **Actions → ops-monitor-run-now → Run workflow**, with **checks** `ebs-unattached` and **email** `no`. The job waits for the run and prints its summary. From the offline test:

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
  "peak_memory_mb": 25,
  "report_s3": "s3://ops-monitor-119810927880/ops-monitor/reports/2026/12/04/060000-on-demand.txt",
  "report_html": "https://us-east-1.console.aws.amazon.com/s3/object/ops-monitor-119810927880?region=us-east-1&bucketType=general&prefix=ops-monitor/reports/2026/12/04/060000-on-demand.html"
}
Full report: CloudWatch > Log groups > /aws/lambda/ops-monitor (search for 'Report text').
It is also in S3: report_s3 (text) and report_html (the page with tables; open it in the S3 console).
```

2. Run it with **checks** empty and **email** `yes`. The new email arrives ([Part 3](#part-3-the-new-email)).

From now on, change both stacks only through Git. A change made in the console shows up in the next drift check ([2.28](#228-someone-changed-a-stack-in-the-console)).

---

## Part 2. Every change, through Git

| You want to | Change | Run | How |
|---|---|---|---|
| Add a recipient | `NotifyEmail` | `ops-monitor` | [2.1](#21-add-a-recipient) |
| Remove a recipient | `NotifyEmail` | `ops-monitor` | [2.2](#22-remove-a-recipient) |
| Replace the team mailbox | `NotifyEmail`, twice | `ops-monitor` | [2.3](#23-replace-the-team-mailbox-without-a-gap) |
| Pause or resume the emails | `NotifyEmail` | `ops-monitor` | [2.4](#24-pause-and-resume-the-emails) |
| Email only when something needs attention | `ReportAlways` | `ops-monitor` | [2.5](#25-email-only-when-something-needs-attention) |
| Send the WAF emails to other people | `subscription_emails` in `settings.json` | `ops-monitor` | [2.6](#26-send-the-waf-emails-to-other-addresses) |
| Get an HTML email | `EmailSender`, and SES | `ops-monitor` | [2.7](#27-an-html-email-amazon-ses) |
| Change the time of the daily run | `ScheduleExpression` | `ops-monitor` | [2.8](#28-change-the-time-of-the-daily-run) |
| Pause or resume the scheduled runs | `ScheduleState` | `ops-monitor` | [2.9](#29-pause-or-resume-the-scheduled-runs) |
| A weekly run of other checks | `ExtraScheduleExpression`, `ExtraScheduleChecks` | `ops-monitor` | [2.10](#210-a-weekly-run-of-other-checks) |
| Run a check now | nothing | ops-monitor-run-now | [2.11](#211-run-a-check-now) |
| Turn a check off or on | `EnabledChecks` | `ops-monitor` | [2.12](#212-turn-a-check-off-or-on) |
| Change a threshold | `settings.json` | `ops-monitor` | [2.13](#213-change-a-threshold) |
| Accept an issue on purpose | `exceptions` in `settings.json` | `ops-monitor` | [2.14](#214-accept-an-issue-on-purpose) |
| Leave out an account | `ExcludeAccountIds` | `ops-monitor` | [2.15](#215-leave-out-an-account) |
| Add a Region | `Regions` | `ops-monitor` | [2.16](#216-add-a-region) |
| Use your EBS prices | `monthly_price_per_gib` in `settings.json` | `ops-monitor` | [2.17](#217-use-your-ebs-prices) |
| A new account joins | nothing | | [2.18](#218-a-new-account-joins-the-organization) |
| A new OU | `TargetOuIds`, if you narrowed it | `reader` | [2.19](#219-a-new-ou) |
| Give the reader role a permission | `ops-monitor-reader-stackset-template.yaml` | `reader` | [2.20](#220-give-the-reader-role-a-permission) |
| Give the Lambda's role a permission | `ops-monitor-template.yaml` | `ops-monitor` | [2.21](#221-give-the-lambdas-own-role-a-permission) |
| Rename a role | both `params.json` files | `reader`, then `ops-monitor` | [2.22](#222-rename-a-role) |
| Add a check | a new file in `checks/`, and four small edits | `reader`, then `ops-monitor` | [2.23](#223-add-a-new-check) |
| Change a check's code | its file | `ops-monitor` | [2.24](#224-change-a-checks-code) |
| Take a new version of ops-monitor | the files from the new zip | `reader` if needed, then `ops-monitor` | [2.25](#225-take-a-new-version-of-ops-monitor) |
| Memory, speed, Python version | `MemorySize`, `MaxWorkers`, `Runtime` | `ops-monitor` | [2.26](#226-memory-speed-python-version) |
| Undo a change | revert the pull request | the same stack | [2.27](#227-undo-a-change) |
| A stack was changed in the console | Git, or **Remove manual changes** | that stack | [2.28](#228-someone-changed-a-stack-in-the-console) |
| Bring the buckets into Git | IaC generator | new-pipeline | [2.29](#229-bring-the-buckets-into-git) |
| Remove ops-monitor | delete two stacks | | [2.30](#230-remove-ops-monitor) |

In each section below, **Run** means: run new-pipeline for that stack with **Deploy** `no`, read the change set, then execute it, in the console or with **Deploy** `yes`. Unless a section names the reader folder, the files are in the ops-monitor folder.

### 2.1 Add a recipient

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

### 2.2 Remove a recipient

**Edit** `NotifyEmail`: delete the address. **Run** `ops-monitor`: Modify `Function`.

The next run, scheduled or from ops-monitor-run-now, unsubscribes the address. Its email says "Removed from the email list: … (no longer in NotifyEmail)". A subscription that is still waiting for confirmation has no ARN, so the run can't remove it; SNS deletes it after 48 hours unconfirmed.

### 2.3 Replace the team mailbox without a gap

1. Add the new mailbox (2.1), and confirm it.
2. Then remove the old one (2.2).

These are two pull requests, so the team always gets the report.

### 2.4 Pause and resume the emails

**Pause:** set `NotifyEmail` to `""` and run `ops-monitor`. The runs go on, and their reports are in S3 and CloudWatch Logs. Nothing is sent, and no subscription is removed.

**Resume:** put the addresses back and run `ops-monitor`. Nobody has to confirm again.

To stop the runs as well, see 2.9.

### 2.5 Email only when something needs attention

**Edit** `ReportAlways` in `params.json`:

```json
  {"ParameterKey": "ReportAlways", "ParameterValue": "false"},
```

**Run** `ops-monitor`. A day with nothing to report then sends no email.

### 2.6 Send the WAF emails to other addresses

The `waf-amr` check checks that `NotifyEmail` gets the AWS Managed Rules emails and the `waf-amr-alerts` alarm emails. To use other addresses for those, for example an on-call mailbox, **edit** `lambda/settings.json`:

```json
"waf-amr": {
  "subscription_emails": ["waf-oncall@example.com"],
```

**Run** `ops-monitor`. `NotifyEmail` still gets the daily report. With your settings (`auto_subscribe` false), the check reports any missing subscription, and you subscribe the address in the console and confirm it, as in Wednesday's steps.

### 2.7 An HTML email (Amazon SES)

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

### 2.8 Change the time of the daily run

**Edit** `ScheduleExpression`, an EventBridge Scheduler expression in `ScheduleTimezone` (`Asia/Kolkata`). For 07:30 IST:

```json
  {"ParameterKey": "ScheduleExpression", "ParameterValue": "cron(30 7 * * ? *)"},
```

**Run** `ops-monitor`: Modify `DailySchedule`.

### 2.9 Pause or resume the scheduled runs

**Edit** `ScheduleState`: `DISABLED` or `ENABLED`. **Run** `ops-monitor`: Modify `DailySchedule` and Modify `ExtraSchedule`.

### 2.10 A weekly run of other checks

**Edit** `ExtraScheduleExpression` and `ExtraScheduleChecks`, the check IDs separated by commas:

```json
  {"ParameterKey": "ExtraScheduleExpression", "ParameterValue": "cron(0 7 ? * MON *)"},
  {"ParameterKey": "ExtraScheduleChecks", "ParameterValue": "iam-unused-policies,ebs-old-snapshots"},
```

**Run** `ops-monitor`. `ebs-old-snapshots` is the example check of 2.23: list it only once you've added it. An empty `ExtraScheduleExpression` removes that schedule.

### 2.11 Run a check now

Nothing changes in Git. Open **Actions → ops-monitor-run-now → Run workflow**:

- **checks:** check IDs separated by commas; empty means the daily checks.
- **email:** `no` puts the report only in the job log, CloudWatch Logs and S3; `yes` also emails it.

A run with **email** `no` doesn't save the state, so tomorrow's NEW marks don't change.

### 2.12 Turn a check off or on

**Edit** `EnabledChecks`, the IDs of the daily checks:

```json
  {"ParameterKey": "EnabledChecks", "ParameterValue": "waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention"},
```

**Run** `ops-monitor`.

### 2.13 Change a threshold

**Edit** `lambda/settings.json`. For example, to report unattached volumes only after 14 days:

```json
"ebs-unattached": {
  "min_age_days": 14,
```

**Run** `ops-monitor`: Modify `Function`. The settings are part of the code zip, and `prepare.sh` names the zip after its content, so every change gives a new zip name and CloudFormation updates the code. The guide's table "Check settings" lists every setting.

### 2.14 Accept an issue on purpose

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

### 2.15 Leave out an account

**Edit** `ExcludeAccountIds`: account IDs separated by commas. For example, your Sandbox account:

```json
  {"ParameterKey": "ExcludeAccountIds", "ParameterValue": "036943221440"},
```

**Run** `ops-monitor`. Those accounts are never scanned, and ABOUT THIS REPORT names them. To leave out an account for one check only, use an exception without `match` (2.14).

### 2.16 Add a Region

**Edit** `Regions`:

```json
  {"ParameterKey": "Regions", "ParameterValue": "us-east-1,eu-west-1,eu-west-2"},
```

**Run** `ops-monitor`. The reader role is in IAM, which is global, so the StackSet doesn't change.

For WAF in that Region, also add it to `alert_regions` and `fms_regions` in `settings.json`, and create Wednesday's items there: the alerts topic, the alarm and the metric link. Otherwise `waf-amr` reports them missing.

### 2.17 Use your EBS prices

**Edit** `monthly_price_per_gib` under `ebs-unattached` in `settings.json`. These are USD per GiB-month for each volume type, storage only. The zip has the US East (N. Virginia) list prices. Put in the prices of your Regions, or your discounted rates. **Run** `ops-monitor`.

### 2.18 A new account joins the organization

Nothing to do. The StackSet deploys automatically to new accounts in its target (your root), so the new account gets the reader role. The next run lists and scans it.

If a run comes before the role exists, its email lists the account under COULD NOT RUN EVERYTHING ("cannot sign in"). That clears by itself.

### 2.19 A new OU

Nothing to do while `TargetOuIds` is your root, because every OU is under it. If you narrowed `TargetOuIds` to some OUs, add the new OU's ID in `params.json` in the reader folder, then **run** `reader`.

### 2.20 Give the reader role a permission

A new check, or a check that reads more, needs a permission. **Edit** `ops-monitor-reader-stackset-template.yaml` in the reader folder. The role's template is the text under `TemplateBody`, indented by 8 more spaces than usual. Add a statement under `Policies → ops-monitor-read → Statement`, with one `Sid` per check, lined up with the statements above it:

```yaml
                      - Sid: EbsOldSnapshots
                        Effect: Allow
                        Action: ec2:DescribeSnapshots
                        Resource: "*"
```

**Run** `reader`: Modify `ReaderStackSet`. The StackSet updates the role in every account, which takes a few minutes. Add only read actions: the role must stay read-only.

To attach an AWS managed policy instead, set `ExtraManagedPolicyArns` in the reader folder's `params.json`, as ARNs separated by commas.

### 2.21 Give the Lambda's own role a permission

This is for what a check's `finish()` does in security_infra: its `CENTRAL_PERMISSIONS`. **Edit** `LambdaRole` in `ops-monitor-template.yaml`. **Run** `ops-monitor`: Modify `LambdaRole`.

### 2.22 Rename a role

The reader roles trust the Lambda's role by its name, so change both `params.json` files in one pull request. Add the same keys and values to each of them:

```json
  {"ParameterKey": "ReaderRoleName", "ParameterValue": "<new reader role name>"},
  {"ParameterKey": "LambdaRoleName", "ParameterValue": "<new Lambda role name>"},
```

**Run** `reader` and deploy it, then **run** `ops-monitor` and deploy it, one right after the other and not around 06:00. Between the two, the Lambda can't sign in. CloudFormation replaces a role whose name changes, so the old roles are deleted.

### 2.23 Add a new check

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

3. **Edit** `ops-monitor-reader-stackset-template.yaml`: add the permission, as in 2.20.
4. **Edit** `lambda/settings.json`: add its settings:

```json
"ebs-old-snapshots": {"max_age_days": 365, "exceptions": []},
```

5. **When it runs:** `ON_DEMAND = True` keeps it out of the daily run. Add it to `ExtraScheduleChecks` for the weekly run (2.10), or to `EnabledChecks` for the daily run (2.12), or use only ops-monitor-run-now.
6. Put all of it in one pull request. After the merge:
   - **run** `reader`;
   - then **run** `ops-monitor`;
   - then ops-monitor-run-now with **checks** `ebs-old-snapshots` and **email** `no`.

The rules for a check are at the top of `checks/__init__.py`. The key that you give `out.issue()` must stay the same from run to run, here the snapshot ID: that is how the report tells new issues from old ones.

### 2.24 Change a check's code

**Edit** its file in `lambda/checks/`. **Run** `ops-monitor`: Modify `Function`. Then test it with ops-monitor-run-now, **checks** the check's ID, **email** `no`.

### 2.25 Take a new version of ops-monitor

When you get a new zip from me, update these files in a branch:

- In the ops-monitor folder: `lambda/`, except `settings.json` (copy any new settings into yours), `ops-monitor-template.yaml`, `prepare.sh` and `build_lambda_zip.py`.
- In the reader folder: `ops-monitor-reader-stackset-template.yaml`.
- `.github/workflows/ops-monitor-run-now.yml`: keep your two role ARNs.
- The step in new-pipeline, only if `new-pipeline-prepare-step.yml` changed.

Keep your two `params.json` files. A parameter that isn't in the file gets the template's default, so add new parameters only when you need another value.

**Run** `reader` only if `ops-monitor-reader-stackset-template.yaml` changed. Then **run** `ops-monitor`.

### 2.26 Memory, speed, Python version

**Edit** `MemorySize` (default 1024) or `MaxWorkers` (default 8, the accounts scanned in parallel) in `params.json`. The job log of ops-monitor-run-now shows `peak_memory_mb` and `duration_s`, so you can see the headroom.

The Python version is `Runtime: python3.13` in `ops-monitor-template.yaml`. When AWS announces the end of support for it, change it there, **run** `ops-monitor`, and test with ops-monitor-run-now.

### 2.27 Undo a change

1. Open the merged pull request in GitHub and choose **Revert**.
2. Merge the revert pull request.
3. Run new-pipeline for the same stack again.

The old code zip is still in S3 under its content name, so the change set goes back to it exactly.

### 2.28 Someone changed a stack in the console

new-pipeline's next drift check says `DRIFTED` and lists the resources. A normal change set leaves the console change in place. Then either:

- **Keep it:** change Git to match, then run.
- **Undo it:** run with **Remove manual changes** `yes`. Deploying then puts the resources back to what Git says.

A parameter changed in the console with **Update stack** isn't drift. The next Git run sets it back to the file's value.

### 2.29 Bring the buckets into Git

The code and state bucket, `ops-monitor-119810927880` in security_infra, was made in the console. `RUNBOOK-console-to-git.md` adopts it into the stack `ops-monitor-bucket`, folder `sec-infra/us-east-1/ops-monitor-bucket`, as its worked example. The `ops-monitor` stack keeps using the bucket by name, so nothing else changes.

The template bucket in IMS root, `ops-monitor-templates-390403857119`, isn't used after 1.5 a). Delete it rather than adopt it.

### 2.30 Remove ops-monitor

1. Delete the stack `ops-monitor` in security_infra.
2. Delete the stack `ops-monitor-reader-stackset` in IMS. That deletes the StackSet and the reader roles.
3. Remove the two folders and `ops-monitor-run-now.yml` from Git.

The buckets, the saved reports and the WAF topics' subscriptions stay.

---

## Part 3. The new email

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
  Change the recipients, checks, thresholds and exceptions in Git: params.json and lambda/settings.json in the ops-monitor stack folder. Its RUNBOOK.md has every change.
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor.
```

---

## Part 4. If something goes wrong

| What you see | Why | What to do |
|---|---|---|
| `… is for us-east-1, but this run is in eu-west-1` | The run's **Region** isn't the folder's Region | Run again with the Region in the folder path |
| `No folder cloudformation/… in this commit` | A typo in the folder input, or the branch doesn't have it | Type the path under `cloudformation/` exactly, for example `sec-infra/us-east-1/ops-monitor` |
| `CodeS3Key` refused, with "the prepare step is missing" | new-pipeline ran without the added step, or read `params.json` before the step ran, so `CodeS3Key` is still `SET-BY-prepare.sh` | Add the step, in the Change set job, before any step that reads `params.json` ([1.2](#12-add-the-prepare-step-to-new-pipeline-once)) |
| `TargetOuIds` refused | `params.json` in the reader folder still has `COPY-FROM-PARAMETERS-TAB`, or a mistyped ID | Copy the value from the stack's **Parameters** tab ([1.4](#14-make-the-parameter-files-equal-the-stacks)) |
| `… has no CodeS3Bucket value` | `CodeS3Bucket` is missing from `params.json` | Put it back: `ops-monitor-119810927880` |
| `AccessDenied` from `aws s3 cp` in the prepare step | The run signed in to another account, or the bucket name is wrong | Account security_infra; `CodeS3Bucket` = `ops-monitor-119810927880` |
| More changes than expected in 1.5 | `params.json` differs from the stack | Make the file equal the **Parameters** tab |
| `Parameter 'NotifyEmail' must match pattern` | A mistake in the list | Addresses separated by commas, with no semicolons and no spaces inside an address |
| WAF SUMMARY: "DaysToExpiry: no metric in any of the … account(s) scanned" | AWS WAF published no value in the last 3 days. It publishes the metric only for pinned versions, in web ACLs that get traffic | Nothing, if the next line says that no pinned version is scheduled to expire. To see the metric yourself: in a member account that uses a pinned version, **CloudWatch → All metrics → WAFV2**, search `DaysToExpiry` |
| WAF: "cannot list the available versions of …" | The Lambda's role lacks `wafv2:ListAvailableManagedRuleGroupVersions`: the stack runs an older template | Run new-pipeline for the ops-monitor folder |
| The drift check says `DRIFTED` | A change made in the console | [2.28](#228-someone-changed-a-stack-in-the-console) |
| ops-monitor-run-now: `AccessDenied` at **AWS sign-in, hop 1** or **hop 2** | A role ARN in its env block differs from new-pipeline's | Copy both from new-pipeline's **Pick the roles** table ([1.3](#13-put-the-files-in-your-repository)) |
| ops-monitor-run-now fails and prints an `errorMessage` | The run failed | Read the message. The log is in CloudWatch Logs, `/aws/lambda/ops-monitor` |
| The email starts with "NOTE: Could not send the HTML email with Amazon SES" | SES refused, for example an address isn't verified | [2.7](#27-an-html-email-amazon-ses) |
| An address gets nothing | Its subscription isn't confirmed. ABOUT THIS REPORT says "waiting for confirmation" | Confirm it within 48 hours (2.1). After that, remove the address and add it again |
| "Removed from the email list" for an address you wanted | It wasn't in `NotifyEmail`: someone had subscribed it in the console | Add it to `NotifyEmail` (2.1) |
| "Removed from the email list: … NOT removed (AuthorizationError)" | The Lambda's role was refused `sns:Unsubscribe` | Delete that subscription in the SNS console, and send me the message |
| "Exception … (ignored)" in the email | No reason, an unknown field, or `until` isn't a date | Fix it in `settings.json` (2.14) |

# opsscan: daily FinOps and operations scan across every AWS account

opsscan scans every account in the AWS organization each morning and emails the platform team one report.

| Check | What it finds |
|---|---|
| `ebs_unattached` | EBS volumes not attached to any instance, with an estimated monthly cost |
| `log_retention` | CloudWatch log groups with no retention period, largest first |
| `backup_jobs` | AWS Backup jobs that failed, and resources normally backed up daily that missed their backup |
| `patch_compliance` | Instances that Systems Manager can't patch, and instances with missing, failed or stale patches |

The same scanner runs one-off checks on demand from a GitHub form. One example is included: `iam_unattached_policies`, which lists customer managed IAM policies that aren't attached to anything. Any scan can also be given its own schedule.

Everything is code:
- **Infrastructure:** CloudFormation.
- **Scanner:** a Python Lambda package.
- **Deployment:** GitHub Actions, using your existing two-hop sign-in.

The only manual step is verifying the email sender in Amazon SES.

Every run can be scoped to one account, a named group (for example your sandbox), or all accounts, so you can try it on a sandbox first. See [Choosing accounts](#choosing-accounts-one-a-few-or-all).

Pictures, in `docs/`: [how a scan runs](docs/architecture.png), [how a code change is deployed](docs/deploy-flow.png), [a sample daily email](docs/sample-email.png).

## Contents

1. [How it works](#1-how-it-works)
2. [Repository layout](#2-repository-layout)
3. [From Git to S3 to Lambda: how code gets deployed](#3-from-git-to-s3-to-lambda-how-code-gets-deployed)
4. [IAM roles: what each one contains](#4-iam-roles-what-each-one-contains)
5. [The checks](#5-the-checks)
6. [The email](#6-the-email)
7. [Email setup (Amazon SES)](#7-email-setup-amazon-ses)
8. [One-time setup, step by step](#8-one-time-setup-step-by-step)
9. [Running scans](#9-running-scans)
10. [Adding a check](#10-adding-a-check)
11. [Operations](#11-operations)
12. [Troubleshooting](#12-troubleshooting)
13. [Security](#13-security)
14. [Parameter reference](#14-parameter-reference)
15. [FAQ](#15-faq)

---

## 1. How it works

```text
+-- Monitoring account -----------------------------------------------------------------+
|                                                                                       |
|   EventBridge Scheduler                     GitHub form "opsscan run a scan",         |
|   daily at 06:00 IST                        the CLI, or the console                   |
|             |                                           |                             |
|             |                                           |                             |
|             +---------------------+---------------------+                             |
|                                   |  run input: checks, accounts, limit, ...          |
|                                   v                                                   |
|   +-- Step Functions state machine: opsscan --------------------------------------+   |
|   |                                                                               |   |
|   |   1. Prepare  ------------>  2. Scan  ----------------->  3. Report           |   |
|   |   which accounts,            one Lambda per account,      what's new,         |   |
|   |   which checks               10 accounts at a time        email + CSV         |   |
|   |                                                                               |   |
|   |                                                                               |   |
|   +-------+---------------------------+---------------------------+---------------+   |
|           |                           |                           |                   |
|           |                           | findings                  |                   |
|           |                           |----------> S3 bucket <----|                   |
|           |                           |            runs/, lambda/ |                   |
|           |                           |                           v                   |
|           |                           |                      Amazon SES               |
|           |                           |                           |                   |
+-----------|---------------------------|---------------------------|-------------------+
            | list accounts             | AssumeRole                | email
            v                           v                           v
    AWS Organizations          Every account:                 Team mailbox
    (delegation set up         iamr-opsscan-read,
     in IMS Root)              read-only, put there by a
                               StackSet from IMS Root
```

The same as a picture: [docs/architecture.png](docs/architecture.png).

1. **Start.** At 06:00 IST, EventBridge Scheduler starts the `opsscan` state machine, with the four daily checks as its input.
2. **Prepare.** This Lambda checks the input and works out which accounts to scan:
   - `ALL` means every `ACTIVE` account in AWS Organizations, minus `ExcludeAccounts`.
   - A run can instead name a group such as `group:sandbox`, account IDs or names, and a `limit`.
   - The daily schedule scans what `ScheduledAccounts` says.
   - A typo (an unknown check, threshold, region, group or account) stops the run here, before anything is scanned.
3. **Scan.** This Lambda runs once per account, 10 accounts at a time.
   - It assumes `iamr-opsscan-read` in the account, runs each check in each region, and saves the findings to S3.
   - If an account can't be scanned, it is listed in the email and the other accounts carry on.
   - If one check fails in one region, the other checks still run.
4. **Report.** This Lambda reads every account's results and compares them with the previous daily run to mark what's new. It saves the report to S3 and emails it through SES, with every finding in an attached CSV.
5. **Alert.** If a run fails, times out or is stopped, an EventBridge rule starts the alert Lambda, which emails `AlertRecipients`.

**Why Step Functions and not one Lambda?** A Lambda run stops after 15 minutes. Scanning 47 accounts × regions × checks one after another will eventually take longer than that. The state machine:
- scans accounts in parallel (10 at a time: `MaxConcurrency` in the state machine definition);
- retries temporary errors;
- stops one broken account from failing the whole run;
- keeps a visual history of every run;
- lets one-off runs pass their own input.

**Where things run:**
- **Monitoring account.** Everything that runs during a scan lives here: MONITORING for production, MONITORING-PPE for testing.
- **IMS Root (the management account).** It holds only the StackSet that puts the read-only role in every account, and optionally the Organizations delegation.
- **Your GitHub two-hop deploy roles.** They deploy the stacks and start one-off runs. The scan itself never uses them, because a daily job shouldn't run with deploy rights in every account.

## 2. Repository layout

```
.
├── README.md
├── .github/workflows/
│   ├── opsscan-deploy.yml          test → package → upload to S3 → deploy (push to main = PPE; manual = PPE or PRD)
│   └── opsscan-run.yml             form to start a one-off scan
├── config/
│   ├── environments.json           per environment: Monitoring account ID, region, two-hop role ARNs (not secret)
│   ├── account-groups.json         named sets of accounts, e.g. sandbox and pilot (packaged into the Lambda)
│   └── accounts.json               the account list, only when AccountSource = file (packaged into the Lambda)
├── cloudformation/
│   ├── ims-root/                   deploy once in IMS Root with your CloudFormation pipeline
│   │   ├── opsscan-read-role-stackset/   StackSet: iamr-opsscan-read in every member account, new ones too
│   │   ├── opsscan-read-role-mgmt/       the same role in IMS Root itself (optional)
│   │   └── opsscan-org-read-access/      lets the Monitoring accounts list the organization's accounts
│   └── monitoring/                 deployed to the Monitoring account by opsscan-deploy.yml
│       ├── opsscan-base/           S3 bucket for code packages (lambda/) and results (runs/)
│       └── opsscan-app/            hub role, 4 Lambdas, state machine, daily schedule, failure alert, SES identity
├── src/opsscan/                    the Lambda code: one package, four handlers
│   ├── handlers.py                 prepare, scan, report, notify_failure
│   ├── checks/                     one file per check (ebs_unattached, log_retention, backup_jobs,
│   │                               patch_compliance, iam_unattached_policies)
│   ├── report.py, mailer.py        the email, the CSV, "new since last run"
│   ├── accounts.py                 which accounts to scan
│   ├── store.py                    results in S3
│   └── aws.py, model.py, settings.py
├── scripts/
│   ├── package.py                  builds lambda/opsscan-<content hash>.zip (code + the two config files)
│   ├── deploy-stack.sh             change set deploy: create, show, execute, wait
│   ├── start-scan.sh               starts a run and waits for the result
│   └── sync-stackset-body.py       copies the read-role template into the StackSet template
├── tests/                          68 tests; AWS calls are stubbed and checked against the AWS API models
├── requirements-dev.txt            boto3, pytest, cfn-lint, PyYAML (for tests only, not packaged)
└── docs/                           architecture.png, deploy-flow.png (and .svg), sample-email.png
```

Each folder under `cloudformation/` holds one `*-template.yaml` with its parameters in `params.json`, the layout your CloudFormation pipeline expects. The Monitoring stacks have one params file per environment instead: `params-ppe.json` and `params-prd.json`.

## 3. From Git to S3 to Lambda: how code gets deployed

**Lambda does not read your code from S3 each time it runs.** When a function is created or updated, Lambda takes a copy of the zip in S3 and runs that copy until it is told to load another one. So "always run the latest code" works like this:
1. Every code change produces a new zip in S3.
2. The pipeline points the functions at that zip by changing the `CodeS3Key` parameter of the `opsscan-app` stack.

The code that runs is therefore always the code CloudFormation says it is.

```text
 You                       opsscan-deploy workflow                    Monitoring account
 ------------------        ---------------------------------          ----------------------------
 Merge a pull      ----->  1. Test: unit tests, cfn-lint
 request into main         2. Sign in: hop 1 IMS Root, hop 2
                           3. Deploy opsscan-base  -------------->  S3 bucket (first run only)
                           4. Package src/ + config/
                              into opsscan-<hash>.zip
                           5. Upload  --------------------------->  s3://<bucket>/lambda/
                                                                     opsscan-<hash>.zip
                           6. Deploy opsscan-app with
                              CodeS3Key = lambda/opsscan-<hash>.zip
                                                       ---------->  CloudFormation points the four
                                                                     Lambdas at the new zip (only
                                                                     when the code changed)

 PPE deploys on every merge to main. PRD deploys when you run the workflow with target = prd.
 The next run, scheduled or one-off, uses the new code.
```

The same as a picture: [docs/deploy-flow.png](docs/deploy-flow.png).

**How the pieces fit together:**
- **Package names follow the content.** `scripts/package.py` builds the zip with fixed timestamps and names it after the first 16 characters of its SHA-256.
  - Unchanged code gives the same name, so the functions aren't touched.
  - Changed code gives a new name, so CloudFormation updates all four functions, which share one package.
- **You can trace every deploy.** Each package in S3 carries the commit as `git-sha` metadata. The `CodeS3Key` stack output shows which package is running, and the workflow summary shows both.
- **Rollback is a revert.** Old packages stay in S3; only `runs/` expires. To go back, revert the commit and let the pipeline redeploy, or run the deploy workflow on an older commit.
- **Environments:**
  - A push to `main` deploys to **PPE** automatically.
  - **PRD** deploys only when you run the workflow by hand with `target = prd`.
  - `execute = no` creates the change sets and stops, so you can review them in the CloudFormation console first. This is the same review-then-deploy habit as your CloudFormation pipeline.
- **What triggers a deploy:** changes under `src/`, `tests/`, `scripts/`, `cloudformation/monitoring/` or `config/`, to `requirements-dev.txt`, or to the workflow itself. README changes don't.
  - `config/account-groups.json` and `config/accounts.json` are packaged with the code, so editing a group deploys it like a code change.
- **The bucket comes first.** The bucket stack is deployed earlier in the same run, so the bucket always exists before the first upload.
- **Sign-in.** The workflows sign in the way your CloudFormation pipeline does:
  - Hop 1: GitHub OIDC into the IMS Root role.
  - Hop 2: role chaining into the same-named role in the Monitoring account.
  - The role ARNs come from `config/environments.json`, so nothing is kept in GitHub secrets or variables.

**A typical code change:**
1. Branch, edit `src/opsscan/...`, and add or adjust a test in `tests/`.
2. Run the tests locally: `pip install -r requirements-dev.txt && python -m pytest -q`.
3. Open a pull request, get it reviewed and merge it. PPE deploys by itself.
4. Try it in PPE with **Actions → opsscan run a scan → target: ppe**.
5. Deploy to production with **Actions → opsscan deploy → target: prd**.

## 4. IAM roles: what each one contains

| Role | Account | Created by | Who can use it | What it can do |
|---|---|---|---|---|
| `iamr-opsscan-read` | every account | StackSet in IMS Root | only `iamr-opsscan-hub` in the Monitoring accounts | read configuration and metadata; no write permissions |
| `iamr-opsscan-hub` | Monitoring | `opsscan-app` | the four opsscan Lambda functions | assume `iamr-opsscan-read` inside your organization, list accounts, read and write `runs/` in its bucket, send email |
| `iamr-opsscan-states` | Monitoring | `opsscan-app` | Step Functions | invoke the three step functions, write execution logs and traces |
| `iamr-opsscan-scheduler` | Monitoring | `opsscan-app` | EventBridge Scheduler | start the `opsscan` state machine |
| your two-hop deploy roles | IMS Root, then Monitoring | already exist | GitHub (OIDC) | deploy the stacks, start one-off runs; never used by the scan |

### `iamr-opsscan-read` (every account)

Template: [`opsscan-read-role-mgmt-template.yaml`](cloudformation/ims-root/opsscan-read-role-mgmt/opsscan-read-role-mgmt-template.yaml). The StackSet carries an identical copy.

Trust policy (as deployed, with your Monitoring account IDs):

```json
{
  "Effect": "Allow",
  "Principal": { "AWS": ["<PRD monitoring account ID>", "<PPE monitoring account ID>"] },
  "Action": "sts:AssumeRole",
  "Condition": { "ArnLike": { "aws:PrincipalArn": "arn:aws:iam::*:role/iamr-opsscan-hub" } }
}
```

The trust names the accounts and narrows them to the hub role with `aws:PrincipalArn`. Naming the hub role's ARN directly as the principal would cause two problems:
- IAM rejects a role ARN that doesn't exist yet, and the StackSet usually runs before the hub role is created.
- A trust that names a role breaks if that role is ever deleted and recreated.

Permissions:
- **AWS managed `SecurityAudit` and `job-function/ViewOnlyAccess`.** Both read configuration and metadata only. Neither can read S3 objects, secrets, Parameter Store values or table data.
- **An inline policy, `opsscan-checks`, listing every call the checks make:** `ec2:DescribeVolumes`, `ec2:DescribeInstances`, `logs:DescribeLogGroups`, `backup:ListBackupJobs`, `ssm:DescribeInstanceInformation`, `ssm:DescribeInstancePatchStates`, `iam:ListPolicies`. These keep working even if AWS changes the managed policies.
  - When you add a check, add its actions here (see [Adding a check](#10-adding-a-check)).
  - A test fails if a check calls something this list doesn't allow.
- `MaxSessionDuration` is 1 hour, and the scan stays within that.

### `iamr-opsscan-hub` (Monitoring, the Lambda execution role)

Trust: `lambda.amazonaws.com`. Permissions, from [`opsscan-app-template.yaml`](cloudformation/monitoring/opsscan-app/opsscan-app-template.yaml):

```json
[
  { "Sid": "AssumeTheReadRoleInsideTheOrganization",
    "Action": "sts:AssumeRole",
    "Resource": "arn:aws:iam::*:role/iamr-opsscan-read",
    "Condition": { "StringEquals": { "aws:ResourceOrgID": "<your o-xxxx>" } } },
  { "Sid": "ListTheOrganizationsAccounts",
    "Action": ["organizations:ListAccounts", "organizations:DescribeOrganization"], "Resource": "*" },
  { "Sid": "ReadAndWriteScanResults",
    "Action": ["s3:GetObject", "s3:PutObject"], "Resource": "arn:aws:s3:::opsscan-<account>-<region>/runs/*" },
  { "Sid": "SeeWhichResultsExist",
    "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::opsscan-<account>-<region>" },
  { "Sid": "SendTheEmails",
    "Action": ["ses:SendRawEmail", "ses:SendEmail"], "Resource": "arn:aws:ses:<region>:<account>:identity/*" }
]
```

AWS managed policies on the same role:
- `AWSLambdaBasicExecutionRole` (logs);
- `AWSXRayDaemonWriteAccess` (traces);
- `AWSLambdaVPCAccessExecutionRole`, only when `SubnetIds` is set.

The role can't assume any role other than `iamr-opsscan-read`, and only in accounts that belong to your organization. It can't write anywhere except `runs/` in its own bucket.

### Your two-hop GitHub deploy roles

They don't change, as long as these hold:
- **Hop 1 (IMS Root).** Its trust policy must accept this repository: the `repo:<org>/*` patterns on the `sub` claim in `iam-roles-template.yml` in the landing-zone repo. Put this repository in a GitHub organization that's already listed, or add the organization there.
- **Hop 2 (Monitoring account).** It must be able to deploy CloudFormation that creates IAM roles, Lambda functions, a Step Functions state machine, EventBridge schedules and rules, an S3 bucket, log groups and an SES identity. If the role has admin access, nothing needs to change.
- **Session tags.** The workflows switch to hop 2 with `role-skip-session-tagging: true`, so the hop-2 trust doesn't need `sts:TagSession`.

### Organizations read access

[`opsscan-org-read-access`](cloudformation/ims-root/opsscan-org-read-access/opsscan-org-read-access-template.yaml) is an AWS Organizations delegation policy. It gives the Monitoring accounts `DescribeOrganization`, `ListAccounts` and `DescribeAccount`, so every scan picks up new accounts by itself.

**An organization can have only one delegation policy.** Check first:

```bash
aws organizations describe-resource-policy   # in IMS Root
```

If a policy already exists, don't deploy this stack. Add its `OpsScanListAccounts` statement to the existing policy instead. Alternatively, set `AccountSource = file` and list the accounts in `config/accounts.json`.

Runs that name accounts only by ID work without this access, which is handy for a first sandbox test. The email then shows IDs instead of names.

## 5. The checks

Every check:
- runs in each region listed in `Regions` (IAM checks run once per account);
- reads its thresholds from the run's `params` (see [Thresholds](#thresholds));
- gives each finding a severity of `high`, `medium` or `low`.

### `ebs_unattached`: orphaned EBS volumes

| | |
|---|---|
| Finds | Volumes in the `available` state: attached to nothing, still billed |
| Skips | Volumes created less than `ebs_min_age_days` (7) days ago; volumes tagged `opsscan:ignore` |
| Severity | By estimated monthly cost: high ≥ `ebs_high_cost_usd` ($50), medium ≥ `ebs_medium_cost_usd` ($5), low below |
| Cost estimate | Size × price per GB-month for the volume type, plus provisioned IOPS (io1, io2) and gp3 IOPS and throughput above the included 3,000 IOPS and 125 MiB/s |
| Call | `ec2:DescribeVolumes` (filter `status=available`) |

EBS doesn't record when a volume was detached, so the age shown is days since the volume was created.

### `log_retention`: log groups that never expire

| | |
|---|---|
| Finds | Log groups with no retention period ("Never expire") |
| Skips | Names starting with any prefix in `log_exclude_prefixes` |
| Severity | By stored size: high ≥ `log_high_gb` (50 GB), medium ≥ `log_medium_gb` (1 GB), low below |
| Cost estimate | Stored GB × CloudWatch Logs storage price |
| Call | `logs:DescribeLogGroups` |

### `backup_jobs`: did the scheduled backups happen?

| Issue | Severity | Meaning |
|---|---|---|
| `BACKUP_JOB_FAILED`, `BACKUP_JOB_EXPIRED` | high | A backup job in the last `backup_lookback_hours` (26 h) failed or expired. The latest one per resource is shown, with AWS Backup's reason |
| `BACKUP_JOB_ABORTED`, `BACKUP_JOB_PARTIAL` | medium | The same, for aborted or partial jobs |
| `BACKUP_MISSED` | high | The resource is normally backed up daily, but its latest completed backup is older than `backup_lookback_hours` |

**What counts as "normally backed up daily".** The resource has at least 3 completed backups in the last 30 days, and the median gap between them is at most `backup_daily_gap_hours` (30 h). This comes from the job history, so it follows whatever your backup plans do:
- Resources on weekly or monthly plans never show as missed.
- A resource whose backups stopped keeps showing until its history runs out, about 4 weeks later.
- A resource that has a failed job in the window isn't also reported as missed.

Call: `backup:ListBackupJobs`, which returns the last 30 days.

**Limit.** A resource that was never backed up has no history, so this check can't tell whether it should have been. AWS Backup Audit Manager's "resources protected by a backup plan" control covers that if you need it.

### `patch_compliance`: has patching happened?

Looks at every running EC2 instance and every Systems Manager managed node.

| Issue | Severity | Meaning |
|---|---|---|
| `EC2_NOT_MANAGED` | high | Running, but not managed by Systems Manager, so no patch policy can reach it |
| `PATCH_TAG_MISSING` | medium | Only when `patch_tag_key` is set: the instance lacks the tag your patch policies use to choose instances |
| `SSM_AGENT_OFFLINE` | high | Running, but the SSM agent has lost its connection |
| `PATCH_NO_DATA` | high | Managed and online, but has never reported a patch scan |
| `PATCH_STALE` | medium | No patch scan or install for `patch_max_age_days` (7) days |
| `PATCH_MISSING` | high or medium | Missing or failed patches. High if any are critical or security patches, or failed |
| `PATCH_PENDING_REBOOT` | low | Patches installed and waiting for a reboot |

- Instances launched in the last `patch_grace_hours` (24 h) are skipped while their SSM agent registers.
- Stopped instances are skipped.
- Instances tagged `opsscan:ignore` are skipped.
- Hybrid (`mi-`) nodes are included.
- Set `patch_tag_key` to the tag key your Quick Setup patch policies (alpha, beta, fast) use to choose instances. Instances without that tag are then flagged.

Calls: `ec2:DescribeInstances`, `ssm:DescribeInstanceInformation`, and `ssm:DescribeInstancePatchStates` (50 instances per call).

### `iam_unattached_policies`: one-off example

Finds customer managed IAM policies attached to no user, group or role, and not used as a permissions boundary. It runs once per account, not per region, and isn't part of the daily run. Start it from the GitHub form with `checks = iam_unattached_policies`.

Call: `iam:ListPolicies` (`Scope=Local`).

### Thresholds

| Param | Default | Used by |
|---|---|---|
| `ebs_min_age_days` | 7 | ebs_unattached |
| `ebs_high_cost_usd` / `ebs_medium_cost_usd` | 50 / 5 | ebs_unattached |
| `log_high_gb` / `log_medium_gb` | 50 / 1 | log_retention |
| `log_exclude_prefixes` | `[]` (the params files set `["/aws/lambda/opsscan-"]`) | log_retention |
| `backup_lookback_hours` | 26 | backup_jobs |
| `backup_daily_gap_hours` | 30 | backup_jobs |
| `patch_max_age_days` | 7 | patch_compliance |
| `patch_grace_hours` | 24 | patch_compliance |
| `patch_tag_key` | `""` (off) | patch_compliance |
| `ignore_tag_key` | `opsscan:ignore` | ebs_unattached, patch_compliance |

To change one:
- **For every run:** set the `ParamsJson` parameter in `params-<env>.json`, for example `{"ebs_min_age_days": 14, "patch_tag_key": "Patch Group"}`, and merge.
- **For one run:** pass `params` in the run input (see [Running scans](#9-running-scans)).

An unknown name fails the run straight away, so a typo can't be silently ignored.

### Cost estimates

Estimates use AWS list prices for US East (N. Virginia), checked December 2026:
- gp3 $0.08, gp2 $0.10, io1 and io2 $0.125, st1 $0.045, sc1 $0.015 per GB-month;
- provisioned IOPS $0.065 per IOPS-month;
- gp3 extra IOPS $0.005 and extra throughput $0.04 per MiB/s-month;
- CloudWatch Logs storage $0.03 per GB-month.

They are for prioritising, not billing. To use other prices for a region, set `PricesJson`, for example `{"eu-west-1": {"ebs_gb": {"gp3": 0.088, "gp2": 0.11}}}`. The defaults are in `src/opsscan/settings.py`.

### Hiding things you keep on purpose

- **EBS volumes and EC2 instances:** tag them `opsscan:ignore`, with the reason as the tag value.
- **Log groups:** add the name prefix to `log_exclude_prefixes`.
- **Whole accounts:** add the account ID to `ExcludeAccounts`.

## 6. The email

- **Subject:** `[opsscan][PRD] Daily ops scan - 03 Dec 2026 - 14 open, 1 new, 1 account not scanned`.
- **Header:** run time in `DisplayTimezone` (IST), how many accounts were scanned, the regions.
- **Headline numbers:** open findings, new since the last run, high severity, estimated monthly cost.
- **Summary:** one row per check, with open, new, high, estimated cost and notes (for example "3 volumes, 3,100 GiB").
- **New since the last run:** every finding that wasn't there yesterday.
- **One section per check:** the top 25 by severity and cost. The rest are in the attached CSV.
- **Accounts not scanned, and checks that could not run:** each with its reason.
- **Footer:** where the full results are in S3, how to hide a resource, and a link to the run in Step Functions.

**How "new since the last run" works:**
- A finding is identified by its check, issue, account, region and resource.
- After each daily run, `runs/latest/daily.json` points at its findings. The next daily run marks as new anything it didn't see.
- Only accounts, checks and regions that the last run actually covered are compared. An account that couldn't be scanned yesterday therefore doesn't flood today's email with "new" items.
- One-off runs never mark anything new and never move the daily baseline.

**The CSV attachment** has one row per finding, with these columns: `new`, `severity`, `check`, `issue`, `account_id`, `account_name`, `region`, `resource_id`, `name`, `resource_type`, `summary`, `est_monthly_usd`, `details`. The `details` column is JSON. Above 5 MB the CSV is gzipped. If even that is too big for SES, the email points to `findings.csv` in S3 instead.

**Failure alert.** If a run fails, times out or is stopped, `AlertRecipients` (or `Recipients`) get a short email with the error and a link to the run.

## 7. Email setup (Amazon SES)

SES sends the email from the Monitoring account, in the stack's region unless you set `SesRegion`.

1. **Verify who the email comes from.** Choose one:
   - **A domain (recommended).** Any address at that domain can then send, and DKIM signing improves delivery.
     ```bash
     aws sesv2 create-email-identity --email-identity example.com --region eu-west-1
     aws sesv2 get-email-identity --email-identity example.com --region eu-west-1 \
       --query 'DkimAttributes.Tokens'
     ```
     For each of the three tokens, create a CNAME in the domain's Route 53 hosted zone: `<token>._domainkey.example.com` pointing to `<token>.dkim.amazonses.com`. SES shows the identity as verified once DNS has propagated.
   - **One address.** Run `aws sesv2 create-email-identity --email-identity opsscan@example.com`, then click the link SES emails to that address.

   You can let the stack create the identity instead: set `CreateSesIdentity = true`, and set `SesIdentity` to the domain or address. Leave it `false` if the identity already exists, because creating it twice fails.
2. **Leave the SES sandbox, or verify the recipients.** A new SES account is in the sandbox, where it can only send *to* verified addresses.
   - Either verify each team mailbox the same way (`create-email-identity` with the mailbox address).
   - Or request production access: SES console → **Account dashboard → Request production access**.
3. **Fill in the stack parameters.** In `params-<env>.json`, set:
   - `SenderAddress`, for example `opsscan@example.com`;
   - `Recipients`, comma-separated;
   - optionally `AlertRecipients`.
4. **Test it.** Run **Actions → opsscan run a scan**, with `checks = ebs_unattached`, one account ID, `email = yes`.
5. **Ask your mail admins to allow the sender**, so the reports don't land in quarantine.

## 8. One-time setup, step by step

### Before you start

| You need | How to find it |
|---|---|
| Monitoring account IDs for PRD and PPE | Your account list (MONITORING and MONITORING-PPE) |
| IMS Root account ID | The management account |
| Organization ID (`o-...`) | `aws organizations describe-organization --query Organization.Id` |
| Root ID (`r-...`), or the OU IDs to cover | `aws organizations list-roots --query 'Roots[0].Id'` |
| The S3 access-log bucket in each Monitoring account | Your landing zone requires access logging on buckets |
| SES sender and recipients | See [Email setup](#7-email-setup-amazon-ses) |
| The two-hop role ARNs for each Monitoring account | The same roles your CloudFormation pipeline uses |

### Step 1: create the repository and fill in the placeholders

Create the repository in a GitHub organization that the hop-1 roles trust, and copy these files into it. Then replace every `REPLACE_ME`. The workflows refuse to run while any are left.

| File | Fill in |
|---|---|
| `config/environments.json` | For `ppe` and `prd`: `account_id`, `region`, `hop1_role_arn`, `hop2_role_arn` |
| `cloudformation/ims-root/*/params.json` | `HubAccountIds` (PRD and PPE Monitoring IDs); `OrganizationalUnitIds` (the root `r-xxxx`, or OU IDs) |
| `cloudformation/monitoring/opsscan-base/params-*.json` | `AccessLogsBucket` |
| `cloudformation/monitoring/opsscan-app/params-*.json` | `OrgId`, `SenderAddress`, `Recipients`; check `Regions`, `ExcludeAccounts`, `ScheduledAccounts` and `ParamsJson` |
| `config/account-groups.json` | Your sandbox account under `sandbox`, and a handful of accounts under `pilot` (IDs or names) |

`Regions` must list only regions your SCPs allow. Calls into blocked regions fail with AccessDenied and would show in every report.

### Step 2: put the read-only role in every account (IMS Root)

1. Turn on StackSets trusted access in IMS Root, if it isn't on already:
   ```bash
   aws cloudformation activate-organizations-access
   ```
2. Deploy `opsscan-read-role-stackset` to IMS Root with your CloudFormation pipeline (account IMS Root, stack name `opsscan-read-role-stackset`).
   - Your pipeline deploys from its own repository. Copy the three `cloudformation/ims-root/opsscan-*` folders into that repository, next to `cloudformation/ims-root/iam-roles`. Then run the pipeline with folder path `ims-root/opsscan-read-role-stackset`.
   - Each folder already has the `*-template.yaml` and `params.json` layout the pipeline expects.
3. Check that every account got the role:
   ```bash
   aws cloudformation list-stack-instances --stack-set-name opsscan-read-role \
     --query 'Summaries[].[Account,Status,StackInstanceStatus.DetailedStatus]' --output table
   ```

Accounts created later get the role automatically.

To start with the sandbox only, set `OrganizationalUnitIds` to the sandbox OU first. Widen it to the root (`r-xxxx`) when you're ready; the StackSet then adds the role everywhere else.

### Step 3: decide about IMS Root itself

StackSets never deploy to the management account, so IMS Root has no read role yet. Either:
- deploy `cloudformation/ims-root/opsscan-read-role-mgmt` to IMS Root the same way, so it is scanned too; or
- add the IMS Root account ID to `ExcludeAccounts`.

Otherwise it appears under "Accounts not scanned" every day.

### Step 4: let the scanner list the accounts

Check `aws organizations describe-resource-policy` in IMS Root.
- **No policy yet:** deploy `cloudformation/ims-root/opsscan-org-read-access` to IMS Root.
- **A policy already exists:** add the `OpsScanListAccounts` statement to it instead. See [Organizations read access](#organizations-read-access).

To keep a fixed list instead, set `AccountSource = file` and list the accounts in `config/accounts.json`.

For the first sandbox test you can skip this step: runs that name accounts by ID don't need it.

### Step 5: set up SES

Follow [Email setup](#7-email-setup-amazon-ses) in each Monitoring account.

### Step 6: deploy to PPE

Commit and push to `main`, or run **Actions → opsscan deploy → target: ppe, execute: yes**. The first run creates both stacks: the bucket, then the scanner.

The first deploy must use `execute: yes`, because the code upload needs the bucket to exist.

### Step 7: test in PPE

PPE's daily schedule is off (`ScheduleState = DISABLED` in `params-ppe.json`), and if you turn it on it scans only `group:sandbox` (`ScheduledAccounts` in `params-ppe.json`). Run it by hand:
- **Actions → opsscan run a scan**
- target `ppe`, checks: leave the four daily checks
- accounts: leave the default, `group:sandbox` (or type the sandbox account ID)
- email `yes`

Check the email: its header and subject say `group:sandbox`. Then look at the run in **Step Functions → opsscan**. Widen the test one step at a time: `group:pilot`, then `ALL` with `limit` `5`, then `ALL`.

### Step 8: deploy to production

1. Optional, for a cautious start: set `ScheduledAccounts` to `group:pilot` in `params-prd.json`, so the daily email covers only the pilot accounts at first.
2. Run **Actions → opsscan deploy → target: prd, execute: no**.
3. Review the two change sets in the CloudFormation console.
4. Run the workflow again with `execute: yes`.
5. When the pilot looks right, set `ScheduledAccounts` back to `ALL` and merge.

### Step 9: check the schedule

Open **EventBridge → Scheduler → Schedules → opsscan-daily**. The first report arrives at 06:00 IST the next morning. To get one straight away, start a run with the form.

## 9. Running scans

### The daily scan

| Change | Set this in `params-prd.json`, then deploy |
|---|---|
| Time | `ScheduleExpression` (`cron(minutes hours day-of-month month day-of-week year)`) and `ScheduleTimezone`. Weekdays at 07:30: `cron(30 7 ? * MON-FRI *)` |
| Pause it | `ScheduleState = DISABLED` |
| Which accounts | `ScheduledAccounts`: `ALL`, `group:pilot`, or account IDs or names |
| Which checks | `DailyChecks`, comma-separated |
| Who gets it | `Recipients` |

### Choosing accounts: one, a few, or all

Every run says which accounts it scans with `accounts`, plus an optional `limit`. This applies to the GitHub form, the CLI, the run input and the `ScheduledAccounts` parameter of the daily schedule. Selectors are separated by commas and combine:

| Selector | Scans | Example |
|---|---|---|
| `ALL` | every `ACTIVE` account, minus `ExcludeAccounts` | `ALL` |
| `group:<name>` | a named group from `config/account-groups.json` | `group:sandbox`, `group:pilot` |
| an account ID | that account | `111122223333` |
| an account name | that account, by its name in AWS Organizations (any case) | `Network-PRD` |
| a name with `*` | every account whose name matches | `*-PPE*` |

`limit` keeps only the first N of the selected accounts, sorted by name. For example, `ALL` with `limit` `5` scans five accounts.

Examples:
- **One account:** `accounts = 111122223333`.
- **Five named accounts:** `accounts = Sandbox, Network-PPE, Network-PRD, Payments-PPE, Payments-PRD`.
- **Every PPE account:** `accounts = *-PPE*`.
- **A trial on any five accounts:** `accounts = ALL`, `limit = 5`.

The groups live in `config/account-groups.json`:

```json
{
  "groups": {
    "sandbox": ["111122223333"],
    "pilot":   ["Sandbox", "Network-*", "444455556666"]
  }
}
```

Members can be IDs, names or name patterns. Add as many groups as you like. The file is packaged with the code, so merging a change deploys it.

**Safety nets:**
- The GitHub form defaults to `group:sandbox`, so a run touches more than the sandbox only when you type something else.
- A group, name or ID that matches nothing fails the run at Prepare, with the culprit named. A typo never quietly scans zero accounts, or all of them.
- Each email shows the scope in its header ("Accounts: group:sandbox"). For anything other than `ALL`, the subject shows it too.

### A one-off scan from GitHub

**Actions → opsscan run a scan → Run workflow** has these fields:

| Field | Example |
|---|---|
| target | `prd` |
| checks | `iam_unattached_policies` |
| accounts | `group:sandbox` (the default), `group:pilot`, `ALL`, or IDs or names, comma-separated |
| limit | empty, or a number: scan at most this many of those accounts |
| regions | empty = the stack's `Regions` |
| email | `yes` or `no` |
| recipients | empty = the stack's `Recipients` |
| params | `{"ebs_min_age_days": 0}` |
| wait | `yes` shows the result in the run summary |

### From the command line

Sign in to the Monitoring account first. Then either use the script:

```bash
CHECKS=iam_unattached_policies ACCOUNTS=ALL EMAIL=yes scripts/start-scan.sh
ACCOUNTS=group:sandbox scripts/start-scan.sh                  # the four daily checks, sandbox only
ACCOUNTS="ALL" LIMIT=5 EMAIL=no scripts/start-scan.sh          # any five accounts, no email
```

or start the state machine directly:

```bash
aws stepfunctions start-execution \
  --state-machine-arn arn:aws:states:eu-west-1:<monitoring>:stateMachine:opsscan \
  --input '{"checks": ["ebs_unattached"], "accounts": ["111122223333"], "notify": false}'
```

### Run input reference

Every field is optional. An empty input `{}` runs the four daily checks on every account.

| Field | Type | Default | Meaning |
|---|---|---|---|
| `checks` | list or comma-separated string | the four daily checks | Which checks to run |
| `accounts` | string or list of selectors | `"ALL"` | Which accounts: see [Choosing accounts](#choosing-accounts-one-a-few-or-all) |
| `limit` | number | none | Only the first N selected accounts, by name |
| `regions` | list | stack `Regions` | Which regions |
| `params` | object | `{}` | Threshold overrides for this run |
| `notify` | `true`, `false`, or list of addresses | `true` (stack `Recipients`) | Who gets the email |
| `profile` | string | `adhoc` | `daily` for the scheduled run; only runs with a profile other than `adhoc` track "new since last run" |
| `title` | string | "Ops scan" | Email title |

### Schedule a one-off scan for later

This uses a one-time EventBridge schedule that deletes itself after it runs:

```bash
aws scheduler create-schedule --name opsscan-iam-once \
  --schedule-expression "at(2026-12-10T09:00:00)" --schedule-expression-timezone Asia/Kolkata \
  --flexible-time-window '{"Mode": "OFF"}' --action-after-completion DELETE \
  --target '{"Arn": "<StateMachineArn output>", "RoleArn": "arn:aws:iam::<monitoring>:role/iamr-opsscan-scheduler",
             "Input": "{\"checks\": [\"iam_unattached_policies\"], \"title\": \"Unattached IAM policies\"}"}'
```

### A recurring custom scan, as code

To run a custom scan on a schedule, add a second schedule next to `DailySchedule` in `opsscan-app-template.yaml`:

```yaml
  WeeklyIamSchedule:
    Type: AWS::Scheduler::Schedule
    Properties:
      Name: !Sub ${Prefix}-weekly-iam
      ScheduleExpression: cron(0 7 ? * MON *)
      ScheduleExpressionTimezone: !Ref ScheduleTimezone
      FlexibleTimeWindow:
        Mode: "OFF"
      Target:
        Arn: !Ref StateMachine
        RoleArn: !GetAtt SchedulerRole.Arn
        Input: '{"profile": "weekly-iam", "title": "Weekly IAM review", "checks": ["iam_unattached_policies"]}'
```

Give it its own `profile`, so it tracks what's new separately from the daily scan.

## 10. Adding a check

`iam_unattached_policies` is a complete example. To add another:

1. **Write the check** in `src/opsscan/checks/<name>.py`:
   ```python
   from ..model import finding

   NAME = "snapshot_age"            # what the run input calls it
   TITLE = "Old EBS snapshots"      # shown in the email
   SCOPE = "regional"               # or "global" for account-wide services such as IAM
   DESCRIPTION = "EBS snapshots older than a year."

   def run(ctx):
       ec2 = ctx.client("ec2")      # a client in the scanned account and region
       out = []
       for page in ec2.get_paginator("describe_snapshots").paginate(OwnerIds=["self"]):
           for snap in page["Snapshots"]:
               age = (ctx.now - snap["StartTime"]).days
               if age > 365:
                   out.append(finding(NAME, "SNAPSHOT_OLD", ctx, snap["SnapshotId"], "low",
                                      f"Snapshot is {age} days old", resource_type="AWS::EC2::Snapshot"))
       return out
   ```
   If the check needs a threshold, add it to `DEFAULT_PARAMS` in `settings.py` and read it from `ctx.params`.
2. **Register it** in `src/opsscan/checks/__init__.py`.
3. **Allow its calls.** Add the actions, here `ec2:DescribeSnapshots`, to the inline policy in `opsscan-read-role-mgmt-template.yaml`. Run `python3 scripts/sync-stackset-body.py` to copy the change into the StackSet template, then redeploy the StackSet (and the IMS Root stack) through your CloudFormation pipeline.
   - Do this **before** the check first runs. Otherwise it shows under "Checks that could not run" with AccessDenied.
   - The test `test_read_role_allows_every_call_the_checks_make` fails if you forget a paginated call.
4. **Test it** with a stubbed client in `tests/test_checks.py`. Botocore's Stubber rejects wrong parameter names and response shapes.
5. **Merge, then try it.** PPE deploys. Try it with the form (`checks = snapshot_age`), then deploy PRD.
6. **To run it daily**, add it to `DailyChecks`.

## 11. Operations

| To see | Look at |
|---|---|
| Every run, its input and where it failed | Step Functions console, state machine `opsscan` |
| Function logs | CloudWatch Logs: `/aws/lambda/opsscan-prepare`, `-scan`, `-report`, `-alert` (90-day retention) |
| State machine errors | `/aws/vendedlogs/states/opsscan` |
| A run's results | `s3://opsscan-<account>-<region>/runs/YYYY/MM/DD/<run id>/`: `report.html`, `findings.csv`, `findings.jsonl`, `summary.json`, `accounts/<id>.json` |
| What code is running | `opsscan-app` stack output `CodeS3Key`; the S3 object's `git-sha` metadata |

- **Cost.** A daily run is a few minutes of Lambda time, about 150 Step Functions state transitions, a few megabytes in S3 and one email. Expect well under a few dollars a month.
- **Results retention.** Results under `runs/` are kept for `ResultsRetentionDays` (400 in PRD); Lambda packages are kept. `findings.jsonl` has one JSON object per line, so other tools can load it directly.
- **Rollback.** Revert the commit and let the pipeline redeploy. If the pipeline itself is broken, set `CodeS3Key` back to an earlier package with a manual stack update.
- **When the scan itself fails,** the alert email arrives. The run's page in Step Functions shows which step failed and why.

## 12. Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Account listed as "Could not assume iamr-opsscan-read: AccessDenied" | The role isn't in that account: it's IMS Root, or in an OU the StackSet doesn't target, or the StackSet instance failed | Check `list-stack-instances`. Add the OU, deploy `opsscan-read-role-mgmt` for IMS Root, or add the account to `ExcludeAccounts` |
| Every account fails with AccessDenied | `HubAccountIds` or `HubRoleName` on the StackSet doesn't match the hub role, or `OrgId` on `opsscan-app` is wrong | Fix the parameter and redeploy that stack |
| Run fails at Prepare: `organizations:ListAccounts` AccessDenied | No Organizations delegation for the Monitoring account | Step 4 of the setup, or `AccountSource = file` |
| Run fails at Prepare: `Unknown check` or `Unknown param` | A typo in the run input | Fix the input; the alert email shows the exact message |
| Run fails at Prepare: `Account group 'sandbox' is empty` | The group has no members yet | Add account IDs or names to it in `config/account-groups.json` and merge |
| Run fails at Prepare: `No account matches [...]` | A name, pattern or ID that isn't an active account | Check the name as shown in AWS Organizations, or use the ID |
| "Checks that could not run": AccessDenied or UnauthorizedOperation in one region | An SCP blocks that region, or the read role lacks a new action | Remove the region from `Regions`, or add the action (section 10, step 3) |
| No email, and the report step failed with `MessageRejected` | The sender or recipient isn't verified, or SES is in the sandbox | Section 7 |
| No email, and the run succeeded | The mail system quarantined it | Check junk or quarantine; ask mail admins to allow the sender |
| An account shows `States.Timeout` | Its scan took longer than 15 minutes | Remove unused regions, or split the run by `accounts` |
| Deploy: `ROLLBACK_COMPLETE` | The stack's first deployment failed | Fix the cause, delete the stack, run again |
| Deploy: log group "already exists" | A log group is left over from an earlier stack | Delete the old `/aws/lambda/opsscan-*` log group, or import it into the stack |
| Deploy rejected by a hook naming a Control Tower control | A proactive control requires something extra | Set what it names, for example `AccessLogsBucket`, or `SubnetIds` and `SecurityGroupIds` if Lambdas must run in a VPC (the subnets then need a NAT route to the AWS APIs) |
| Workflow: "Not authorized to perform sts:AssumeRoleWithWebIdentity" | The hop-1 trust doesn't accept this repository's GitHub organization | Add the organization to the hop-1 trust (`iam-roles-template.yml`) |
| Workflow: "Settings not filled in" | `REPLACE_ME` left in `config/environments.json` or a params file | Fill it in |

## 13. Security

- **Read-only everywhere.** The role in each account has no write permissions and can't read data: no S3 objects, secrets, parameters or table items. A faulty check can't change anything.
- **One narrow path in.** Only `iamr-opsscan-hub` in your Monitoring accounts can use the read role. The hub can use no other role, and only inside your organization (`aws:ResourceOrgID`).
- **No keys or secrets.** GitHub signs in with OIDC through your two-hop roles. `config/environments.json` holds only account IDs and role ARNs.
- **Results bucket.** It is private, encrypted, versioned, reachable over TLS only, and logs access to your access-log bucket.
- **The email lists resource names and IDs.** Send it only to internal addresses.

## 14. Parameter reference

### `opsscan-app` (Monitoring)

| Parameter | Default | Purpose |
|---|---|---|
| `Prefix` | `opsscan` | Name prefix; must match `opsscan-base` |
| `EnvName` | (required) | `ppe` or `prd`, shown in subjects |
| `CodeS3Key` | (set by the workflow) | Lambda package to run |
| `OrgId` | (required) | Your `o-...`; the hub can only assume roles in this organization |
| `RoleNamePrefix` | `iamr-` | Prefix for the state machine and scheduler role names |
| `HubRoleName` / `ReadRoleName` | `iamr-opsscan-hub` / `iamr-opsscan-read` | Must match the StackSet |
| `Regions` | `eu-west-1,us-east-1` | Regions to scan |
| `AccountSource` | `organizations` | or `file` (`config/accounts.json`) |
| `ExcludeAccounts` | empty | Accounts never to scan |
| `ScheduleExpression` / `ScheduleTimezone` | `cron(0 6 * * ? *)` / `Asia/Kolkata` | When the daily scan runs |
| `ScheduleState` | `ENABLED` | `DISABLED` pauses the daily scan |
| `ScheduledAccounts` | `ALL` (PPE file: `group:sandbox`) | Which accounts the daily scan covers |
| `DailyChecks` | the four checks | What the daily scan runs |
| `SenderAddress` | (required) | From address (must be SES-verified) |
| `Recipients` | (required) | Report recipients, comma-separated |
| `AlertRecipients` | empty (= `Recipients`) | Who hears about failed runs |
| `SesIdentity` / `CreateSesIdentity` / `SesRegion` | empty / `false` / empty | SES identity and where it lives |
| `ParamsJson` | `{}` | Threshold overrides |
| `PricesJson` | `{}` | Price overrides per region |
| `DisplayTimezone` | `Asia/Kolkata` | Times in the email |
| `LogRetentionDays` | `90` | Retention of the scanner's own logs |
| `SubnetIds` / `SecurityGroupIds` | empty | Run the Lambdas in a VPC |

### `opsscan-base` (Monitoring)

| Parameter | Default | Purpose |
|---|---|---|
| `Prefix` | `opsscan` | Bucket name is `<Prefix>-<account>-<region>` |
| `AccessLogsBucket` | empty | Where S3 access logs go (required by your landing zone) |
| `ResultsRetentionDays` | `400` | How long `runs/` is kept |

### `opsscan-read-role-stackset` (IMS Root)

| Parameter | Default | Purpose |
|---|---|---|
| `HubAccountIds` | (required) | PRD and PPE Monitoring account IDs |
| `HubRoleName` / `ReadRoleName` | `iamr-opsscan-hub` / `iamr-opsscan-read` | Role names |
| `OrganizationalUnitIds` | (required) | `r-xxxx` for every account, or OU IDs |
| `StackSetRegion` | `eu-west-1` | One region is enough for IAM |
| `CallAs` | `SELF` | `DELEGATED_ADMIN` if deployed from a StackSets delegated admin |

## 15. FAQ

**Why not use the GitHub two-hop roles as the Lambda's role?**
- **Location.** A Lambda can only use a role in its own account. The function would have to run in IMS Root, the management account, which should hold no workloads.
- **Reach.** Each hop-1 role can switch into only one account. Covering every account means widening a role and changing every hop-2 trust policy.
- **Permissions.** Hop 2 is a deploy role, so a daily scan and every one-off check would run with deploy rights everywhere.

The read-only pair here follows the same two-hop idea without any of that.

**Does the Lambda pick up the latest code from S3 by itself?**
No. Lambda copies the package when the function is created or updated. The pipeline uploads each new package and updates the stack, so the newest merged code is what runs. See [section 3](#3-from-git-to-s3-to-lambda-how-code-gets-deployed).

**Why not just use AWS Config rules?**
AWS Config has managed rules for two of these checks: `ec2-volume-inuse-check` and `cw-loggroup-retention-period-check`. But Config doesn't send one daily summary across all four checks with costs and "what's new", and it doesn't answer one-off questions. If you already run those rules, keep them; the scanner adds the report.

**Can I run it from my laptop?**
Yes.
- **Start a run in AWS.** With credentials for the Monitoring account, run `scripts/start-scan.sh` (it needs the AWS CLI and `jq`).
- **Run the steps on your laptop.** Use credentials for the hub role, and the functions' environment variables (`RESULTS_BUCKET`, `SENDER`, `RECIPIENTS`, `REGIONS`). Then, from `src/`, `python -m opsscan.handlers '{"checks": ["ebs_unattached"]}'` runs all three steps locally.

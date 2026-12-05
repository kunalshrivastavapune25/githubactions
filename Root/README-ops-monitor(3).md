# ops-monitor: one Lambda for all your daily AWS checks

ops-monitor runs a set of checks across every account in your AWS organization once a day, and sends **one email** with the results. Each check is one small Python file. The framework does the shared work: listing accounts, signing in, going through Regions in parallel, comparing with the previous run, and writing the email.

| Check | What it reports | Runs |
|---|---|---|
| `waf-amr` | AWS WAF managed rule group versions close to expiry, missing expiry alarms, missing SNS subscriptions. Also lists rule group versions and `DaysToExpiry` metrics added or removed since the last run, and (optionally) changes to your Firewall Manager WAF policies. | Daily |
| `backup-jobs` | AWS Backup jobs that failed, expired (missed their start or completion window), were aborted, or only partly completed. Each job is listed once, in the first email after it ends; jobs of the last 8 days are read, so a job that fails after the morning email is in the next one. | Daily |
| `patch-compliance` | Managed nodes with Critical or Security patches not installed, failed installs, no patch scan for 7 days, no patch data, or a lost agent connection; running EC2 instances that Systems Manager doesn't manage | Daily |
| `ebs-unattached` | EBS volumes attached to nothing (older than 7 days) | Daily |
| `log-retention` | CloudWatch log groups that never expire and hold 1 GiB or more | Daily |
| `iam-unused-policies` | Customer managed IAM policies that nothing uses (example of an on-demand check) | On demand, or on its own schedule |

**The email arrives every day, also when nothing is wrong.** Its subject gives the result: "all 5 check(s) OK, nothing needs attention", or "7 issue(s) need attention, 2 new". In the body:

- **NEW** marks an issue that wasn't there in the previous run.
- **ADDED / REMOVED SINCE LAST RUN** lists what appeared or disappeared, such as a new rule group version in use or a new `DaysToExpiry` metric.
- **COULD NOT CHECK** lists every account or Region it couldn't read, so a quiet report never hides a check that didn't run.
- **Not repeated** counts events, such as failed backup jobs, that an earlier email already listed. Each event is listed once.

The code, templates and pipeline below were tested offline against simulated AWS responses. None of it has run against a real AWS account yet. For the first deployment, choose deploy = no and review the change sets.

Last checked against AWS documentation: 4 December 2026.

---

## Contents

1. [How a run works](#how-a-run-works)
2. [Sign-in: two hops, read-only](#sign-in-two-hops-read-only)
3. [The daily email](#the-daily-email)
4. [Check settings](#check-settings)
5. [On-demand runs and extra schedules](#on-demand-runs-and-extra-schedules)
6. [Add your own check](#add-your-own-check)
7. [Code](#code)
8. [Templates](#templates)
9. [Deploy from Git](#deploy-from-git)
10. [Deploy with the CLI instead](#deploy-with-the-cli-instead)
11. [If you deployed the WAF-only Lambda before](#if-you-deployed-the-waf-only-lambda-before)
12. [Test after deploying](#test-after-deploying)
13. [Costs and limits](#costs-and-limits)
14. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
15. [References](#references)

---

## How a run works

```text
EventBridge Scheduler (06:00 Asia/Kolkata)          Pipeline "run-now", console test, extra schedule
        │                                                   │
        └──────────────► ops-monitor Lambda (central account, us-east-1) ◄──┘
                          │ hop 1: its own role, ops-monitor-lambda
                          │
                          ├─► every account: assume OpsMonitorReader (hop 2, read-only)
                          │      └─ each check scans each Region (several accounts in parallel)
                          ├─► central account: each check's finish() (e.g. waf-amr keeps SNS subscriptions)
                          ├─► S3: compare with the previous run; save the full report
                          ├─► SNS topic ops-monitor-reports ──► one email to the team
                          └─► S3: save the state for the next run
```

1. **Accounts.** Every active account from AWS Organizations except the management account, or the `AccountIds` you list. The reader StackSet can't reach the management account; to check it too, deploy the reader role there yourself and set `IncludeManagementAccount` to `true`.
2. **Sign-in.** The Lambda's role assumes `OpsMonitorReader` in each account, the central account included.
3. **Scans.** Each check runs once per account and Region (or once per account for global services like IAM). `MaxWorkers` accounts run in parallel. One failing scan never stops the others; it shows under COULD NOT CHECK.
4. **Central work.** Checks that need it run once more in the central account. `waf-amr` uses this step to keep the email subscriptions.
5. **Compare.** Each check's issues and inventory are compared with the previous run's state in S3. Events, such as a failed backup job, are listed only in the first email that finds them.
6. **Report.** One email through SNS; the same text is saved in S3. The Lambda also keeps your address subscribed to the report topic: SNS can remove an email subscription (unsubscribe link, or not confirmed in 48 hours) and CloudFormation can't see that.
7. **State.** Saved in S3 after the email is sent. If sending fails, the retry still shows the day's NEW issues and events.

---

## Sign-in: two hops, read-only

ops-monitor signs in the same two-hop way as your pipelines:

- **Hop 1** is the Lambda's own role, `ops-monitor-lambda`, in the central account.
- **Hop 2** is a role with the same name in every account, `OpsMonitorReader`. A service-managed StackSet puts it there, so new accounts get it automatically. It can only read, and only `ops-monitor-lambda` in the central account can assume it.

**Why not reuse the pipeline's hop roles as the Lambda's roles?** You can (see below), but I recommend this separate read-only pair:

- **Least privilege.** Your pipeline's hop-2 roles have administrator access because they deploy CloudFormation. A daily check only needs to read. AWS's IAM best practice is to grant only the permissions a task needs. With a read-only reader role, a bug in a check, or a bad change to the Lambda code, can't change anything in another account.
- **The management account.** Your hop-1 role is in the management account and trusts GitHub's OIDC provider. To use it, either the Lambda runs in the management account (AWS recommends keeping workloads out of it), or the landing-zone trust policy has to trust the Lambda as well, which changes the sign-in path of every pipeline.
- **A clear audit trail.** CloudTrail then shows `OpsMonitorReader` for monitoring reads and the pipeline role for deployments, so they never mix.
- **Session length is not the issue.** Role chaining limits a session to one hour, and a Lambda run lasts at most 15 minutes.

**If you still want to reuse them,** no code changes are needed:

1. Set `ReaderRoleName` to the name of the pipeline's hop-2 role, and `HubRoleArn` to the ARN of its hop-1 role. The Lambda then signs in as: its own role → hop-1 role → hop-2 role in each account.
2. Change the hop-1 role's trust policy to allow `arn:aws:iam::<CENTRAL_ACCOUNT_ID>:role/ops-monitor-lambda`.
3. Skip the reader StackSet.

---

## The daily email

A sample from the test data: the second day, after a new unattached volume, a new failed backup and a new rule group version appeared, and one web ACL was deleted. The three backup failures of the first day were listed in that day's email, so this one only counts them (`Not repeated`).

```text
Subject: [Ops Monitor] 2026-12-05: 11 issue(s) need attention, 2 new

[Ops Monitor] 2026-12-05: 11 issue(s) need attention, 2 new
===========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 2 issue(s); since last run: 1 added, 2 removed
  ATTENTION   backup-jobs       AWS Backup jobs: 1 issue(s) (1 new)
  ATTENTION   patch-compliance  Patching (Systems Manager Patch Manager): 5 issue(s)
  ATTENTION   ebs-unattached    Unattached EBS volumes: 2 issue(s) (1 new)
  ATTENTION   log-retention     CloudWatch log groups that never expire: 1 issue(s)

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (2)
      222222222222 prod-app eu-west-2: The expiry alarm waf-amr-DaysToExpiry is missing, but versioned rule groups are in use here. Add this account and Region to the waf-amr-member-baseline StackSet.
      222222222222 prod-app us-east-1: AWS/AWSManagedRulesCommonRuleSet Version_1.10 (CLOUDFRONT) expires in 45 days. Pinned by: cf-acl. Move pinned web ACLs to a newer version (Firewall Manager web ACLs: in the Firewall Manager policy).
ADDED SINCE LAST RUN (1)
  + 222222222222 prod-app eu-west-2: rule group AWS/AWSManagedRulesBotControlRuleSet Version_4.0 in use (REGIONAL, 1 web ACL(s))
REMOVED SINCE LAST RUN (2)
  - 222222222222 prod-app eu-west-2: rule group AWS/AWSManagedRulesBotControlRuleSet Version_3.0 in use (REGIONAL, 1 web ACL(s))
  - 333333333333 dev-app eu-west-2: rule group AWS/AWSManagedRulesAmazonIpReputationList Default in use (REGIONAL, 1 web ACL(s))
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 2. Rule group versions in use: 3.

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [ATTENTION]
NEEDS ATTENTION (1)
  NEW 222222222222 prod-app eu-west-2: FAILED: EBS vol-c, created 2026-12-04 23:30 UTC.
Not repeated: 3 item(s) already listed in an earlier email.
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 1 failed

----------------------------------------------------------------------
patch-compliance: Patching (Systems Manager Patch Manager)  [ATTENTION]
NEEDS ATTENTION (5)
      222222222222 prod-app us-east-1: i-2 (web2, Linux): not installed: 2 Critical, 1 Security patch(es).
      222222222222 prod-app us-east-1: i-3 (web3, Linux): last patch scan was on 2026-11-14 (21 days ago).
      222222222222 prod-app us-east-1: i-4 (web4, Linux): no patch data (never scanned or patched).
      222222222222 prod-app us-east-1: i-5 (web5, Linux): Systems Manager agent connection lost; 1 patch(es) failed to install.
      222222222222 prod-app us-east-1: i-9 (legacy): running, but not managed by Systems Manager, so no patch policy can patch it.
SUMMARY
  222222222222 us-east-1: 5 managed node(s), 1 without patch problems.

----------------------------------------------------------------------
ebs-unattached: Unattached EBS volumes  [ATTENTION]
NEEDS ATTENTION (2)
  NEW 333333333333 dev-app us-east-1: vol-old2: 50 GiB gp2, not attached, created 2026-10-25 (41 days ago).
      333333333333 dev-app us-east-1: vol-old (old-data): 100 GiB gp3, not attached, created 2026-11-04 (31 days ago).
SUMMARY
  333333333333 us-east-1: 2 unattached volume(s), 150 GiB in total.

----------------------------------------------------------------------
log-retention: CloudWatch log groups that never expire  [ATTENTION]
NEEDS ATTENTION (1)
      111111111111 security-infra us-east-1: /big: never expires, 5.0 GiB stored.
SUMMARY
  111111111111 us-east-1: 2 log group(s) never expire; 1 of them hold 1 GiB or more (5.0 GiB together).

----------------------------------------------------------------------
ABOUT THIS REPORT
  Email: team@example.com - subscription confirmed
  Full report: s3://state-bucket/ops-monitor/reports/2026/12/05/060000-daily.txt
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.
```

| Status | Meaning |
|---|---|
| `OK` | Everything was checked and nothing needs attention |
| `ATTENTION` | At least one issue |
| `INCOMPLETE` | No issues found, but some accounts or Regions couldn't be checked (see COULD NOT CHECK) |

- **The first run** with a state bucket records what it saw. From the second run, the email marks NEW issues and lists what was added or removed.
- **An account it can't sign in to** is listed at the top, and under COULD NOT CHECK in every check, which then shows `INCOMPLETE`. Its items are kept from the previous run, so they don't show as "removed", and they don't show as NEW when the account comes back.
- **Events are listed once.** A failed, expired, aborted or partial backup job is listed in the first email after it ends; after that the check only counts it (`Not repeated`). Other issues are listed every day until they're fixed.
- **The saved state is updated after the email is sent.** If sending fails, the retry still shows the day's NEW issues and events.
- **A very long report** is cut to fit the 256 KB email limit. The full text is always in S3, under `ops-monitor/reports/YYYY/MM/DD/`.

---

## Check settings

The settings live in `lambda/settings.json`, in Git. A change goes through a PR and the pipeline like any other code change. Every check also accepts `regions`, a list that narrows the Regions it scans.

| Check | Setting | Default | Meaning |
|---|---|---|---|
| `waf-amr` | `expiry_warn_days` | `60` | Report versions with this many days or fewer left |
| | `expiry_alarm_name` | `waf-amr-DaysToExpiry` | The alarm the WAF StackSet creates in every account |
| | `alerts_topic_name` | `waf-amr-alerts` | The central topic for alarm emails |
| | `alert_regions` | `["us-east-1"]` | Regions where that topic exists; the check keeps the email subscribed in each |
| | `filter_mode` | `none` | `in-use` keeps the AWS Managed Rules filter equal to the rule groups in use |
| | `auto_subscribe` | `true` | `false` only reports missing subscriptions (and filters); it creates and changes nothing |
| | `alarm_mode` | `member` | Where the expiry alarm must be: `member` (every account and Region that uses versioned rule groups, as the WAF StackSet deploys it), `central` (one per Region in the central account, with CloudWatch cross-account observability), or `off` |
| | `fms_regions` | `[]` | Regions of your Firewall Manager WAF policies. The check then reads them (the central account must be the Firewall Manager administrator): their rule group versions and a fingerprint of their settings, so a console change shows in the next email, and it names the policy that pins a version close to expiry |
| `backup-jobs` | `lookback_days` | `8` | Read the jobs created in this many days. Each bad job is listed once, in the first email after it ends. 8 days covers the AWS Backup console defaults (start within 8 hours, complete within 7 days); raise it if your plans use a longer completion window. |
| | `states` | `FAILED`, `EXPIRED`, `ABORTED`, `PARTIAL` | Job states that count as a problem |
| | `report_no_jobs` | `false` | `true` also reports a Region that has backup plans but no backup job created in the last 24 hours. Leave it off if some plans run weekly. |
| `patch-compliance` | `max_report_age_days` | `7` | No patch scan or install for longer than this counts as missed |
| | `report_missing` | `critical-security` | `critical-security`, `all` (every missing patch) or `none` |
| | `report_failed` | `true` | Patches that failed to install |
| | `report_pending_reboot` | `false` | Installed patches waiting for a reboot |
| | `report_unmanaged` | `true` | Running EC2 instances that Systems Manager doesn't manage (no patch policy can reach them) |
| | `report_connection_lost` | `true` | Nodes whose agent lost its connection |
| `ebs-unattached` | `min_age_days` | `7` | Skip volumes created more recently (EC2 doesn't record when a volume was detached) |
| `log-retention` | `min_stored_gib` | `1` | Report log groups that never expire one by one from this size; the summary counts all of them |
| `iam-unused-policies` | `min_age_days` | `30` | Skip policies created more recently |

`README-WAF-AMR-console-first.md` uses `auto_subscribe: false`, `alarm_mode: central` and `fms_regions` for teams that change Firewall Manager policies in the console and export them with IaC generator.

`patch-compliance` reports what Patch Manager knows. Your patch policies install patches on their own schedules, so a node can be missing a patch for a while before its install window. That is why the default reports Critical and Security patches only, plus nodes whose patch data is older than 7 days, meaning the policy isn't running on them.

---

## On-demand runs and extra schedules

Any check can run on demand, alone or with others, without waiting for the daily run. A run takes an event like this (every field is optional):

```json
{"checks": ["iam-unused-policies"], "accounts": ["111111111111"],
 "settings": {"iam-unused-policies": {"min_age_days": 90}}, "email": true, "source": "on-demand"}
```

| Field | Meaning |
|---|---|
| `checks` | Check IDs, as a list or a comma-separated string. Empty = the daily checks (`EnabledChecks`). |
| `accounts` | Only these accounts |
| `settings` | Override settings for this run only |
| `email` | `false` = no email (the report is still saved in S3, and the saved state isn't updated) |
| `source` | Shown in the subject, for example `on-demand` |

A run with `accounts`, `settings` or `"email": false` doesn't update the saved state, so the next daily run still compares with the last full run, and still lists the events it found.

Three ways to start one:

- **Pipeline.** Run `ops-monitor-deploy` with action `run-now`, and put the check IDs in `checks`.
- **Console.** Lambda → `ops-monitor` → **Test**, with the event as the test event.
- **CLI.**

```bash
aws lambda invoke --region us-east-1 --function-name ops-monitor --invocation-type Event \
  --cli-binary-format raw-in-base64-out \
  --payload '{"checks": ["iam-unused-policies"], "source": "on-demand"}' /dev/null
```

**On its own schedule.** The `ExtraScheduleExpression` and `ExtraScheduleChecks` parameters add a second EventBridge Scheduler schedule. The sample parameter file runs `iam-unused-policies` every Monday at 07:00. For a third schedule, copy the `ExtraSchedule` resource in `ops-monitor.yaml` with a new name.

---

## Add your own check

1. **Write the check.** Copy a check, for example `checks/ebs_unattached.py`, to `checks/<your_check>.py`. Set `ID`, `TITLE`, `SCOPE`, `DEFAULTS` and `PERMISSIONS`, and write `scan()`. The rules are at the top of `checks/__init__.py`.
2. **Register it.** Add the module to `ALL` in `checks/__init__.py`.
3. **Allow its reads.** Add its read-only actions to `ops-monitor-reader.yaml`, as a new `Sid`.
4. **Choose when it runs.** Add its ID to `EnabledChecks` for the daily run, or set `ON_DEMAND = True` to run it only on demand or on its own schedule.
5. **Add settings** to `settings.json` if it has any.
6. **Deploy.** Raise a PR. After the merge, run `reader-stackset` if you changed the reader role, then `lambda`. Then try it with `run-now`.

A complete example, unencrypted EBS volumes. It needs no new permissions, because the reader role already allows `ec2:DescribeVolumes`:

```python
"""ebs-unencrypted: EBS volumes that aren't encrypted."""
ID = "ebs-unencrypted"
TITLE = "Unencrypted EBS volumes"
SCOPE = "region"
DEFAULTS = {}
PERMISSIONS = ["ec2:DescribeVolumes"]


def scan(t, settings, out):
    ec2 = t.client("ec2")
    for page in ec2.get_paginator("describe_volumes").paginate(
            Filters=[{"Name": "encrypted", "Values": ["false"]}]):
        for vol in page.get("Volumes", []):
            out.issue(f"volume|{vol['VolumeId']}", f"{vol['VolumeId']}: not encrypted ({vol['Size']} GiB).")
```

The key you give `out.issue()` must stay the same from run to run, for example a resource ID. That key is how the report tells a new issue from an old one.

An issue is listed in every email until it's gone. For an event, such as a failed job, use `out.issue(key, text, once=True)`: it's listed in the first email that finds it, then only counted. `backup_jobs.py` does this.

---

## Code

The Lambda code folder:

```text
lambda/
├── opsmon.py              the framework (handler: opsmon.handler)
├── settings.json          check settings
└── checks/
    ├── __init__.py        list of checks and the rules for writing one
    ├── waf_amr.py
    ├── backup_jobs.py
    ├── patch_compliance.py
    ├── ebs_unattached.py
    ├── log_retention.py
    └── iam_unused_policies.py
```

`lambda/opsmon.py`:

```python
"""ops-monitor: one Lambda that runs daily checks across every account in an AWS organization.

The framework does the shared work; each check (a file in checks/) only says what to look at.

  1. Accounts: AWS Organizations ListAccounts, or the ACCOUNT_IDS variable.
  2. Sign-in, two hops: this Lambda's role (hop 1) assumes READER_ROLE_NAME, a read-only role, in each
     account (hop 2). HUB_ROLE_ARN, if set, adds one role in between (role chaining).
  3. Scans: each check's scan() runs once per account and Region ("region" checks) or once per account
     ("account" checks), with several accounts in parallel. finish() then runs once, in this account.
  4. Compare: issues and inventory are compared with the previous run (S3), so the report marks what is new.
     Events, such as a failed backup job, are listed in one report only (out.issue(..., once=True)).
  5. Report: one email per run (SNS), also when nothing is wrong. The full report is also saved in S3.
  6. State: saved in S3 after the email is sent, so a run that fails to send is reported again by the retry.

Run event (every field optional), for on-demand runs:
  {"checks": ["iam-unused-policies"], "accounts": ["111111111111"],
   "settings": {"iam-unused-policies": {"min_age_days": 90}}, "email": true, "source": "on-demand"}
A run that limits the accounts, overrides settings or sends no email ("email": false) doesn't update the saved state.
"""
import json
import logging
import os
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError

import checks

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

HOME_REGION = "us-east-1"   # global services (IAM, Organizations) and the list of enabled Regions
MAX_MESSAGE = 250_000        # SNS email messages are limited to 256 KB
TIME_RESERVE = 90            # seconds kept free at the end of a run for finish(), the report and S3
SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


# --------------------------------------------------------------------------- helpers
def env_list(name, default=""):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


def as_list(value):
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return list(value or [])


def err_text(err):
    """Short error text for the report: the AWS error code, or the exception type and message."""
    if isinstance(err, ClientError):
        return err.response.get("Error", {}).get("Code", "Error")
    return f"{type(err).__name__}: {err}"


def parse_offset(text):
    sign = -1 if text.strip().startswith("-") else 1
    hours, _, minutes = text.strip().lstrip("+-").partition(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes or 0)))


# --------------------------------------------------------------------------- configuration
def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def load_config():
    return {
        "report_topic": os.environ["REPORT_TOPIC_ARN"],
        "email": os.environ.get("NOTIFY_EMAIL", ""),
        "auto_subscribe": os.environ.get("AUTO_SUBSCRIBE", "true").lower() == "true",
        "reader_role": os.environ.get("READER_ROLE_NAME", "OpsMonitorReader"),
        "hub_role_arn": os.environ.get("HUB_ROLE_ARN", ""),
        "account_ids": env_list("ACCOUNT_IDS"),
        "include_management": os.environ.get("INCLUDE_MANAGEMENT_ACCOUNT", "false").lower() == "true",
        "regions": env_list("REGIONS", "ALL"),
        "enabled_checks": env_list("ENABLED_CHECKS"),
        "state_bucket": os.environ.get("STATE_BUCKET", ""),
        "state_prefix": os.environ.get("STATE_PREFIX", "ops-monitor/"),
        "report_always": os.environ.get("REPORT_ALWAYS", "true").lower() == "true",
        "report_name": os.environ.get("REPORT_NAME", "Ops Monitor"),
        "utc_offset": os.environ.get("REPORT_UTC_OFFSET", "+00:00"),
        "max_workers": int(os.environ.get("MAX_WORKERS", "8")),
        "settings": load_settings(),
    }


def select_checks(cfg, event, errors):
    """(check module, effective settings) for every check this run should do."""
    wanted = as_list(event.get("checks")) or cfg["enabled_checks"] or [
        cid for cid, mod in checks.ALL.items() if not getattr(mod, "ON_DEMAND", False)]
    selected = []
    for cid in wanted:
        mod = checks.ALL.get(cid)
        if not mod:
            errors.append(f"Unknown check '{cid}'. Known checks: {', '.join(sorted(checks.ALL))}.")
            continue
        settings = dict(mod.DEFAULTS)
        for source in (cfg["settings"].get(cid, {}), (event.get("settings") or {}).get(cid, {})):
            for key, value in source.items():
                if key not in mod.DEFAULTS and key != "regions":
                    errors.append(f"Unknown setting '{key}' for check {cid} (ignored).")
                    continue
                settings[key] = value
        selected.append((mod, settings))
    return selected


# --------------------------------------------------------------------------- results
@dataclass
class Issue:
    key: str
    text: str
    account: str = ""
    region: str = ""
    new: bool = False
    once: bool = False   # an event, such as a failed job: listed in one report only


class Collector:
    """What one scan (one account and Region) or one finish() of a check found.

    Keys are stored as "account|region|key", so the same resource in two places stays two items.
    """

    def __init__(self, account="", region=""):
        self.account, self.region = account, region
        self.issues, self.inventory = [], {}
        self.actions, self.errors, self.notes = [], [], []
        self.data = {}
        self.ok = True

    def _full(self, key, account, region):
        account = self.account if account is None else account
        region = self.region if region is None else region
        return f"{account}|{region}|{key}", account, region

    def issue(self, key, text, account=None, region=None, once=False):
        """Something that needs attention. Use a key that stays the same from run to run.

        An issue is listed in every report until it's gone. once=True is for events, such as a failed job:
        listed in the first report that finds it, then only counted ("Not repeated").
        """
        full, account, region = self._full(key, account, region)
        self.issues.append(Issue(full, text, account, region, once=once))

    def seen(self, key, label, account=None, region=None):
        """Something that exists (not a problem). The report lists what was added or removed since the last run."""
        full, _, _ = self._full(key, account, region)
        self.inventory[full] = label

    def action(self, text):
        """A change the check made."""
        self.actions.append(text)

    def error(self, text):
        """Something the check could not look at. The scan then counts as incomplete."""
        where = " ".join(p for p in (self.account, self.region) if p)
        self.errors.append(f"{where}: {text}" if where else text)
        self.ok = False

    def note(self, text):
        """A summary line for the report."""
        self.notes.append(text)


def target_of(key):
    account, region, _ = key.split("|", 2)
    return account, region


@dataclass
class CheckRun:
    module: object
    settings: dict
    collectors: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    inventory: dict = field(default_factory=dict)
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    reported: list = field(default_factory=list)   # events already listed in an earlier report
    first_run: bool = False
    skipped: int = 0

    @property
    def id(self):
        return self.module.ID

    @property
    def errors(self):
        return [e for c in self.collectors for e in c.errors]

    @property
    def status(self):
        if self.issues:
            return "ATTENTION"
        return "INCOMPLETE" if self.errors or self.skipped else "OK"

    def compare(self, previous):
        """Mark new issues, hold back events already reported, and work out what was added or removed."""
        found = sorted((i for c in self.collectors for i in c.issues), key=lambda i: i.key)
        self.inventory = {k: v for c in self.collectors for k, v in c.inventory.items()}
        if previous is None:   # nothing to compare with: list everything
            self.first_run, self.issues = True, found
            return
        ok = {(c.account, c.region) for c in self.collectors if c.ok}
        for issue in found:
            issue.new = issue.key not in previous.get("issues", {})
        self.issues = [i for i in found if i.new or not i.once]
        self.reported = [i for i in found if not i.new and i.once]
        old = previous.get("inventory", {})
        self.added = sorted((k, v) for k, v in self.inventory.items() if k not in old)
        # Only call something removed if the place it was in was scanned without errors this time.
        self.removed = sorted((k, v) for k, v in old.items() if k not in self.inventory and target_of(k) in ok)

    def snapshot(self, previous, now):
        """State to save. Items from places that couldn't be scanned this time are kept from the previous run."""
        ok = {(c.account, c.region) for c in self.collectors if c.ok}
        previous = previous or {}
        keep = lambda items: {k: v for k, v in items.items() if target_of(k) not in ok}  # noqa: E731
        return {"check": self.id, "run": now.isoformat(),
                "issues": {**keep(previous.get("issues", {})), **{i.key: i.text for i in self.issues + self.reported}},
                "inventory": {**keep(previous.get("inventory", {})), **self.inventory}}


@dataclass
class Target:
    """One place a check scans: an account, a Region, and a session signed in with the reader role."""
    account: str
    account_name: str
    region: str
    session: object
    partition: str
    now: datetime

    def client(self, service, region=None):
        return self.session.client(service, region_name=region or self.region)


@dataclass
class Context:
    """What finish() gets: this account's own session (for changes here) and a way to read other accounts."""
    central: object
    account: str
    partition: str
    now: datetime
    cfg: dict
    accounts: list
    reader_session: object   # function: account ID -> session signed in with the reader role


# --------------------------------------------------------------------------- accounts and sign-in
def list_accounts(base, cfg, event):
    wanted = as_list(event.get("accounts")) or cfg["account_ids"]
    names, management = {}, None
    try:   # also used for account names when the accounts are given explicitly
        org = base.client("organizations", region_name=HOME_REGION)
        for page in org.get_paginator("list_accounts").paginate():
            for acct in page["Accounts"]:
                if (acct.get("State") or acct.get("Status")) == "ACTIVE":
                    names[acct["Id"]] = acct.get("Name", acct["Id"])
        if not cfg.get("include_management"):
            # Service-managed StackSets can't put the reader role in the management account, so skip it
            try:
                management = org.describe_organization()["Organization"].get("MasterAccountId")
            except (ClientError, BotoCoreError):
                management = None
    except (ClientError, BotoCoreError):
        if not wanted:
            raise
    ids = wanted or [a for a in sorted(names) if a != management]
    return [{"Id": a, "Name": names.get(a, a)} for a in ids]


class SignIn:
    """Hop 1 is this Lambda's role. Hop 2 is the reader role in each account. HUB_ROLE_ARN adds a hop in between."""

    def __init__(self, base, partition, cfg):
        self.partition, self.role = partition, cfg["reader_role"]
        if cfg["hub_role_arn"]:   # role chaining: sessions are limited to one hour, enough for a 15-minute run
            creds = base.client("sts").assume_role(RoleArn=cfg["hub_role_arn"],
                                                   RoleSessionName="ops-monitor")["Credentials"]
            self.sts = _session(creds).client("sts")
        else:
            self.sts = base.client("sts")   # clients are thread-safe; sessions are not, so each account gets its own

    def session(self, account_id):
        creds = self.sts.assume_role(RoleArn=f"arn:{self.partition}:iam::{account_id}:role/{self.role}",
                                     RoleSessionName="ops-monitor")["Credentials"]
        return _session(creds)


def _session(creds):
    return boto3.Session(aws_access_key_id=creds["AccessKeyId"],
                         aws_secret_access_key=creds["SecretAccessKey"],
                         aws_session_token=creds["SessionToken"])


def enabled_regions(session, cfg):
    if [r.upper() for r in cfg["regions"]] != ["ALL"]:
        return list(cfg["regions"])
    regions = session.client("ec2", region_name=HOME_REGION).describe_regions()["Regions"]
    return sorted(r["RegionName"] for r in regions)


def regions_for(module, settings, regions):
    if module.SCOPE == "account":
        return [HOME_REGION]
    chosen = [r for r in regions if not settings.get("regions") or r in settings["regions"]]
    return chosen + [r for r in getattr(module, "ALWAYS_REGIONS", []) if r not in chosen]


# --------------------------------------------------------------------------- scanning
def scan_account(account, signin, selected, cfg, partition, now, deadline):
    """Runs in a worker thread: every scan of every selected check for one account."""
    result = {"account": account, "session": None, "error": None, "collectors": {}, "skipped": {},
              "regions": []}
    try:
        session = signin.session(account["Id"])
        regions = enabled_regions(session, cfg)
    except (ClientError, BotoCoreError) as err:
        result["error"] = f"cannot sign in with {cfg['reader_role']} or list its Regions ({err_text(err)})"
        return result
    result["session"], result["regions"] = session, regions
    for module, settings in selected:
        if module.SCOPE == "central":
            continue
        for region in regions_for(module, settings, regions):
            if deadline and time.monotonic() > deadline:
                result["skipped"][module.ID] = result["skipped"].get(module.ID, 0) + 1
                continue
            out = Collector(account["Id"], "global" if module.SCOPE == "account" else region)
            target = Target(account["Id"], account["Name"], region, session, partition, now)
            try:
                module.scan(target, settings, out)
            except Exception as err:  # noqa: BLE001 - one failing scan must not stop the run
                LOG.error("%s %s %s: %s", module.ID, account["Id"], region, traceback.format_exc())
                out.error(f"scan failed ({err_text(err)})")
            result["collectors"].setdefault(module.ID, []).append(out)
    return result


# --------------------------------------------------------------------------- state (S3)
class StateStore:
    def __init__(self, base, cfg):
        self.s3 = base.client("s3")
        self.bucket, self.prefix = cfg["state_bucket"], cfg["state_prefix"]

    def load(self, check_id):
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=f"{self.prefix}state/{check_id}.json")["Body"]
            return json.loads(body.read())
        except ClientError as err:
            if err_text(err) in ("NoSuchKey", "404"):
                return None
            raise

    def save(self, check_id, data):
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.prefix}state/{check_id}.json",
                           Body=json.dumps(data, indent=1).encode(), ContentType="application/json")

    def save_report(self, key, text):
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.prefix}{key}", Body=text.encode(),
                           ContentType="text/plain; charset=utf-8")
        return f"s3://{self.bucket}/{self.prefix}{key}"


# --------------------------------------------------------------------------- email
def ensure_report_subscription(base, cfg):
    """Keep NOTIFY_EMAIL subscribed to the report topic (SNS can remove it; CloudFormation can't see that)."""
    if not cfg["email"]:
        return "no NOTIFY_EMAIL set"
    sns = base.client("sns", region_name=cfg["report_topic"].split(":")[3])
    for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=cfg["report_topic"]):
        for sub in page.get("Subscriptions", []):
            if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == cfg["email"].lower():
                if sub["SubscriptionArn"] == "PendingConfirmation":
                    return "waiting for confirmation"
                if sub["SubscriptionArn"] != "Deleted":
                    return "confirmed"
    if not cfg["auto_subscribe"]:
        return "MISSING (AUTO_SUBSCRIBE is off)"
    sns.subscribe(TopicArn=cfg["report_topic"], Protocol="email", Endpoint=cfg["email"], ReturnSubscriptionArn=True)
    return "created now: confirm the AWS Notifications email, then reports arrive"


def where(account, region, names):
    if not account:
        return "(central)"
    name = names.get(account)
    label = f"{account} {name}" if name and name != account else account
    return f"{label} {region}".strip()


def build_report(cfg, runs, meta):
    tz = parse_offset(cfg["utc_offset"])
    local = meta["now"].astimezone(tz)
    names = meta["names"]
    total = sum(len(r.issues) for r in runs)
    new = sum(1 for r in runs for i in r.issues if i.new)
    incomplete = any(r.status == "INCOMPLETE" for r in runs) or bool(meta["errors"])
    name = cfg["report_name"] + ("" if meta["source"] == "daily" else f" ({meta['source']})")
    if total:
        subject = f"[{name}] {local:%Y-%m-%d}: {total} issue(s) need attention" + (f", {new} new" if new else "")
    elif incomplete:
        subject = f"[{name}] {local:%Y-%m-%d}: no issues found, but not everything could be checked"
    else:
        subject = f"[{name}] {local:%Y-%m-%d}: all {len(runs)} check(s) OK, nothing needs attention"

    lines = [subject, "=" * min(len(subject), 70), ""]
    offset = cfg["utc_offset"] if cfg["utc_offset"].startswith(("+", "-")) else "+" + cfg["utc_offset"]
    lines.append(f"Run: {local:%Y-%m-%d %H:%M} (UTC{offset}), {meta['source']} run, "
                 f"{meta['accounts']} account(s), {meta['regions']} Region(s), {meta['duration']:.0f} s.")
    lines.append("")
    lines.append("CHECKS")
    width = max([len(r.id) for r in runs] + [5])
    for r in runs:
        fresh = sum(i.new for i in r.issues)
        parts = [f"{len(r.issues)} issue(s)" + (f" ({fresh} new)" if fresh else "") if r.issues else "no issues"]
        if not r.first_run and (r.added or r.removed):
            parts.append(f"since last run: {len(r.added)} added, {len(r.removed)} removed")
        if r.errors:
            parts.append(f"{len(r.errors)} place(s) could not be checked")
        if r.skipped:
            parts.append(f"{r.skipped} scan(s) skipped (time limit)")
        lines.append(f"  {r.status:<10}  {r.id:<{width}}  {r.module.TITLE}: {'; '.join(parts)}")
    if meta["errors"]:
        lines.append("")
        lines.append("COULD NOT RUN EVERYTHING")
        lines.extend(f"  - {e}" for e in meta["errors"])

    for r in runs:
        lines.append("")
        lines.append("-" * 70)
        lines.append(f"{r.id}: {r.module.TITLE}  [{r.status}]")
        if r.issues:
            lines.append(f"NEEDS ATTENTION ({len(r.issues)})")
            for i in sorted(r.issues, key=lambda i: (not i.new, i.account, i.region, i.text)):
                lines.append(f"  {'NEW ' if i.new else '    '}{where(i.account, i.region, names)}: {i.text}")
        else:
            lines.append("Nothing needs attention.")
        if r.reported:
            lines.append(f"Not repeated: {len(r.reported)} item(s) already listed in an earlier email.")
        if r.first_run and r.inventory:
            lines.append(f"First run with saved state: {len(r.inventory)} item(s) recorded. From the next run, "
                         f"this report marks NEW issues and lists what was added or removed.")
        elif r.first_run:
            lines.append("First run with saved state. From the next run, this report marks NEW issues.")
        for title, items, mark in (("ADDED SINCE LAST RUN", r.added, "+"),
                                   ("REMOVED SINCE LAST RUN", r.removed, "-")):
            if items:
                lines.append(f"{title} ({len(items)})")
                for key, label in items:
                    account, region = target_of(key)
                    lines.append(f"  {mark} {where(account, region, names)}: {label}")
        actions = [a for c in r.collectors for a in c.actions]
        if actions:
            lines.append(f"CHANGES MADE ({len(actions)})")
            lines.extend(f"  - {a}" for a in actions)
        if r.errors:
            lines.append(f"COULD NOT CHECK ({len(r.errors)})")
            lines.extend(f"  - {e}" for e in r.errors)
        notes = [n for c in r.collectors for n in c.notes]
        if notes:
            lines.append("SUMMARY")
            lines.extend(f"  {n}" for n in notes)

    lines.append("")
    lines.append("-" * 70)
    lines.append("ABOUT THIS REPORT")
    lines.append(f"  Email: {cfg['email'] or '(none)'} - subscription {meta['subscription']}")
    if meta.get("report_s3"):
        lines.append(f"  Full report: {meta['report_s3']}")
    if not cfg["state_bucket"]:
        lines.append("  No STATE_BUCKET set, so the report can't say what is new since the last run.")
    elif not meta["save_state"]:
        lines.append("  This run limited accounts, changed settings or sent no email, so it didn't update the "
                     "saved state.")
    lines.append("  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.")
    return subject[:99], "\n".join(lines) + "\n"   # SNS: subjects must be under 100 characters


def fit(message, report_s3):
    if len(message.encode()) <= MAX_MESSAGE:
        return message
    cut = message.encode()[:MAX_MESSAGE - 300].decode(errors="ignore")
    return cut + f"\n\n... (cut to fit an email; full report: {report_s3 or 'CloudWatch Logs'})\n"


# --------------------------------------------------------------------------- the run
def run(cfg, base, event=None, now=None, deadline=None):
    event = event or {}
    now = now or datetime.now(timezone.utc)
    started = time.monotonic()
    identity = base.client("sts").get_caller_identity()
    own_account, partition = identity["Account"], identity["Arn"].split(":")[1]
    errors = []
    selected = select_checks(cfg, event, errors)
    save_state = (bool(cfg["state_bucket"]) and not event.get("accounts") and not event.get("settings")
                  and bool(event.get("email", True)))
    runs = [CheckRun(module, settings) for module, settings in selected]

    accounts, sessions, region_set = [], {}, set()
    try:
        accounts = list_accounts(base, cfg, event)
        signin = SignIn(base, partition, cfg)
    except (ClientError, BotoCoreError) as err:
        errors.append(f"Could not list accounts or sign in to the hub role: {err_text(err)}")
        signin = None
    if signin and any(m.SCOPE != "central" for m, _ in selected):
        with ThreadPoolExecutor(max_workers=max(1, cfg["max_workers"])) as pool:
            results = list(pool.map(lambda a: scan_account(a, signin, selected, cfg, partition, now, deadline),
                                    accounts))
        for res in results:
            if res["error"]:
                errors.append(f"{res['account']['Id']} ({res['account']['Name']}): {res['error']}")
                for r in runs:   # no check could look at this account, so none of them may say OK
                    if r.module.SCOPE != "central":
                        missed = Collector(res["account"]["Id"])
                        missed.error("not checked, because the run could not sign in to this account")
                        r.collectors.append(missed)
                continue
            sessions[res["account"]["Id"]] = res["session"]
            region_set.update(res["regions"])
            for r in runs:
                r.collectors.extend(res["collectors"].get(r.id, []))
                r.skipped += res["skipped"].get(r.id, 0)
    if any(r.skipped for r in runs):
        errors.append("The run reached the Lambda time limit and skipped some scans. Narrow REGIONS, raise "
                      "MAX_WORKERS, or give some checks their own schedule.")

    def reader_session(account_id):
        if account_id not in sessions:
            sessions[account_id] = signin.session(account_id)
        return sessions[account_id]

    ctx = Context(base, own_account, partition, now, cfg, accounts, reader_session)
    for r in runs:
        if hasattr(r.module, "finish"):
            out = Collector()
            try:
                r.module.finish(ctx, r.settings, out, [c for c in r.collectors if c.ok])
            except Exception as err:  # noqa: BLE001
                LOG.error("%s finish: %s", r.id, traceback.format_exc())
                out.error(f"finish failed ({err_text(err)})")
            r.collectors.append(out)

    store = StateStore(base, cfg) if cfg["state_bucket"] else None
    snapshots = {}
    for r in runs:
        previous, loaded = None, False
        if store:
            try:
                previous, loaded = store.load(r.id), True
            except (ClientError, BotoCoreError) as err:
                errors.append(f"Could not read the saved state of {r.id}: {err_text(err)}")
        r.compare(previous)
        if not loaded:
            r.first_run = False   # nothing to compare with, and no "first run" message either
        if loaded and save_state:   # never overwrite state that couldn't be read
            snapshots[r.id] = r.snapshot(previous, now)

    try:
        subscription = ensure_report_subscription(base, cfg)
    except (ClientError, BotoCoreError) as err:
        subscription = f"could not be checked ({err_text(err)})"
    source = event.get("source") or ("daily" if not event else "on-demand")
    meta = {"now": now, "names": {a["Id"]: a["Name"] for a in accounts}, "errors": errors,
            "accounts": len(accounts), "regions": len(region_set), "duration": time.monotonic() - started,
            "source": source, "subscription": subscription, "save_state": save_state}
    subject, message = build_report(cfg, runs, meta)
    report_s3 = None
    if store:
        local = now.astimezone(parse_offset(cfg["utc_offset"]))
        try:
            report_s3 = store.save_report(f"reports/{local:%Y/%m/%d}/{local:%H%M%S}-{source}.txt", message)
            subject, message = build_report(cfg, runs, {**meta, "report_s3": report_s3})
        except (ClientError, BotoCoreError) as err:
            LOG.error("could not save the report: %s", err_text(err))
    message = fit(message, report_s3)

    attention = any(r.issues or r.errors or r.skipped for r in runs) or bool(errors)
    send = bool(event.get("email", True)) and (cfg["report_always"] or attention)
    if send:
        base.client("sns", region_name=cfg["report_topic"].split(":")[3]).publish(
            TopicArn=cfg["report_topic"], Subject=subject, Message=message)
    # Save the state only now: if sending failed, the retry still shows today's NEW issues and events.
    state_errors = []
    for check_id, data in snapshots.items():
        try:
            store.save(check_id, data)
        except (ClientError, BotoCoreError) as err:
            state_errors.append(f"Could not save the state of {check_id}: {err_text(err)}")
            LOG.error(state_errors[-1])
    summary = {"subject": subject, "report_sent": send, "report_s3": report_s3, "accounts": len(accounts),
               "checks": {r.id: {"status": r.status, "issues": len(r.issues),
                                 "new": sum(i.new for i in r.issues), "errors": len(r.errors)} for r in runs},
               "errors": errors + state_errors}
    LOG.info(json.dumps(summary))
    return summary


def handler(event, context):
    deadline = None
    if context is not None and hasattr(context, "get_remaining_time_in_millis"):
        deadline = time.monotonic() + context.get_remaining_time_in_millis() / 1000 - TIME_RESERVE
    return run(load_config(), boto3.Session(), event if isinstance(event, dict) else {}, deadline=deadline)
```

`lambda/checks/__init__.py`:

```python
"""Every check ops-monitor can run. To add one, write checks/<name>.py and list it in ALL below.

A check module defines:
  ID           short name, used in settings.json, ENABLED_CHECKS, the run event and the email
  TITLE        one line for the email
  SCOPE        "region":  scan() runs once per account and Region
               "account": scan() runs once per account (global services such as IAM), in us-east-1
               "central": no scans, only finish()
  DEFAULTS     default settings. settings.json and the run event can override them. Every check also
               accepts "regions": a list that narrows the Regions it scans.
  PERMISSIONS  read-only IAM actions the reader role needs (add them to ops-monitor-reader.yaml)
  ON_DEMAND    optional, True = not part of the daily run unless listed in ENABLED_CHECKS
  ALWAYS_REGIONS        optional, Regions to scan even if REGIONS leaves them out
  CENTRAL_PERMISSIONS   optional, actions finish() needs on the Lambda's own role (ops-monitor.yaml)

  scan(target, settings, out)          target.account, target.region, target.now, target.client("ec2")
  finish(ctx, settings, out, scans)    optional; once, in the central account, after all scans

"out" records the results: out.issue(key, text), out.seen(key, label), out.action(text),
out.error(text), out.note(text), and out.data (a dict that finish() can read from each scan).
Keys must stay the same from run to run (for example a resource ID): that is how the report tells new
issues from old ones, and what was added or removed since the last run.
An issue is listed in every report until it's gone. For an event, such as a failed job, use
out.issue(key, text, once=True): it's listed in the first report that finds it, then only counted.
"""
from . import backup_jobs, ebs_unattached, iam_unused_policies, log_retention, patch_compliance, waf_amr

ALL = {m.ID: m for m in (waf_amr, backup_jobs, patch_compliance, ebs_unattached, log_retention,
                         iam_unused_policies)}
```

`lambda/checks/waf_amr.py`:

```python
"""waf-amr: AWS WAF managed rule groups.

In each account and Region: reads every web ACL (Firewall Manager first and last rule groups too) and
records each managed rule group version in use; reads the DaysToExpiry metrics and reports versions close
to expiry; with alarm_mode "member", checks that the expiry alarm exists there.

Then once, in the central account:
  - With fms_regions, reads the Firewall Manager WAF policies (the central account must be the Firewall
    Manager administrator): their managed rule groups and versions, and a fingerprint of each policy's
    settings, so a change made in the console shows in the next report. CloudFormation drift detection
    doesn't cover Firewall Manager policies.
  - Looks up each rule group's SNS topic and checks that NOTIFY_EMAIL is subscribed to every topic in use
    and to the waf-amr-alerts topic in each alert Region. With auto_subscribe it creates what's missing
    (SNS can remove email subscriptions; CloudFormation can't see that); without, it only reports it.
  - With alarm_mode "central", checks that this account has the expiry alarm in each Region where versioned
    rule groups are used, and that the accounts using them share their metrics with it (CloudWatch
    cross-account observability).
"""
import hashlib
import json
from datetime import timedelta

from botocore.exceptions import ClientError

ID = "waf-amr"
TITLE = "AWS WAF managed rule groups"
SCOPE = "region"
ALWAYS_REGIONS = ["us-east-1"]   # CloudFront web ACLs and their metrics are in us-east-1
DEFAULTS = {
    "expiry_warn_days": 60,
    "expiry_alarm_name": "waf-amr-DaysToExpiry",
    "alerts_topic_name": "waf-amr-alerts",
    "alert_regions": ["us-east-1"],
    "filter_mode": "none",       # "in-use": keep the AWS Managed Rules filter equal to the groups in use
    "auto_subscribe": True,      # False: report missing subscriptions, don't create them
    "alarm_mode": "member",      # "member": an expiry alarm in each account and Region that uses versioned groups
                                 # "central": one per Region in the central account; "off": don't check alarms
    "fms_regions": [],           # Regions of your Firewall Manager WAF policies; [] = don't read the policies
}
PERMISSIONS = ["wafv2:ListWebACLs", "wafv2:GetWebACL", "wafv2:DescribeManagedRuleGroup",
               "cloudwatch:ListMetrics", "cloudwatch:GetMetricData", "cloudwatch:DescribeAlarms"]
CENTRAL_PERMISSIONS = ["sns:ListSubscriptions", "sns:Subscribe", "sns:GetSubscriptionAttributes",
                       "sns:SetSubscriptionAttributes", "sns:GetTopicAttributes", "fms:ListPolicies",
                       "fms:GetPolicy", "cloudwatch:DescribeAlarms", "oam:ListSinks", "oam:ListAttachedLinks"]
CLOUDFRONT_REGION = "us-east-1"
METRIC_LINK_TYPE = "AWS::CloudWatch::Metric"


def code(err):
    return err.response.get("Error", {}).get("Code", "Error")


def list_all(call, key):
    """Every item of a NextToken-paginated call."""
    items, token = [], None
    while True:
        page = call(**({"NextToken": token} if token else {}))
        items.extend(page.get(key) or [])
        token = page.get("NextToken")
        if not token:
            return items


def extract_managed_groups(web_acl):
    """Managed rule groups used by one web ACL: its own rules plus Firewall Manager first/last groups.

    A ManagedRuleGroupStatement can only be a top-level rule statement, so this list is complete.
    """
    found = []
    for rule in web_acl.get("Rules") or []:
        stmt = (rule.get("Statement") or {}).get("ManagedRuleGroupStatement")
        if stmt:
            found.append(("rule", stmt))
    for key, placement in (("PreProcessFirewallManagerRuleGroups", "fms-first"),
                           ("PostProcessFirewallManagerRuleGroups", "fms-last")):
        for group in web_acl.get(key) or []:
            stmt = (group.get("FirewallManagerStatement") or {}).get("ManagedRuleGroupStatement")
            if stmt:
                found.append((placement, stmt))
    return [{"placement": placement, "vendor": stmt.get("VendorName"), "name": stmt.get("Name"),
             "version": stmt.get("Version") or "Default"} for placement, stmt in found]


def desired_filter(group_names):
    return {"managed_rule_group": sorted(set(group_names))}


def normalize_policy(text):
    """Parse a FilterPolicy string so two policies can be compared regardless of order."""
    if not text:
        return None
    try:
        obj = json.loads(text)
    except ValueError:
        return text
    if not isinstance(obj, dict):
        return obj
    return {k: sorted(v) if isinstance(v, list) else v for k, v in obj.items()}


def read_web_acls(waf, scope):
    usages, marker = [], None
    while True:
        kwargs = {"Scope": scope, "Limit": 100}
        if marker:
            kwargs["NextMarker"] = marker
        page = waf.list_web_acls(**kwargs)
        for summary in page.get("WebACLs", []):
            acl = waf.get_web_acl(Name=summary["Name"], Scope=scope, Id=summary["Id"])["WebACL"]
            for usage in extract_managed_groups(acl):
                usage.update(scope=scope, web_acl=acl["Name"], fms=bool(acl.get("ManagedByFirewallManager")))
                usages.append(usage)
        new_marker = page.get("NextMarker")
        if not new_marker or new_marker == marker or not page.get("WebACLs"):
            return usages
        marker = new_marker


def latest_values(cloudwatch, metrics, now):
    """Yield (dimensions, newest value or None) for each metric, using GetMetricData."""
    for start in range(0, len(metrics), 500):
        chunk = metrics[start:start + 500]
        queries = [{"Id": f"m{i}", "ReturnData": True,
                    "MetricStat": {"Metric": m, "Period": 3600, "Stat": "Minimum"}} for i, m in enumerate(chunk)]
        values, token = {}, None
        while True:
            kwargs = {"MetricDataQueries": queries, "StartTime": now - timedelta(hours=24), "EndTime": now}
            if token:
                kwargs["NextToken"] = token
            resp = cloudwatch.get_metric_data(**kwargs)
            for result in resp.get("MetricDataResults", []):
                if result.get("Values") and result["Id"] not in values:
                    values[result["Id"]] = result["Values"][0]   # newest first by default
            token = resp.get("NextToken")
            if not token:
                break
        for i, m in enumerate(chunk):
            yield {d["Name"]: d["Value"] for d in m.get("Dimensions", [])}, values.get(f"m{i}")


def scan(t, settings, out):
    usages = []
    waf = t.client("wafv2")
    for scope in ["REGIONAL"] + (["CLOUDFRONT"] if t.region == CLOUDFRONT_REGION else []):
        try:
            usages.extend(read_web_acls(waf, scope))
        except ClientError as err:
            out.error(f"cannot read {scope} web ACLs ({code(err)})")
    in_use = {}
    for u in usages:
        in_use.setdefault((u["scope"], u["vendor"], u["name"], u["version"]), set()).add(u["web_acl"])
    for (scope, vendor, name, version), acls in sorted(in_use.items()):
        out.seen(f"rg|{scope}|{vendor}|{name}|{version}",
                 f"rule group {vendor}/{name} {version} in use ({scope}, {len(acls)} web ACL(s))")

    alarm, lowest = None, {}
    cloudwatch = t.client("cloudwatch")
    try:
        if settings["alarm_mode"] == "member":
            alarm = bool(cloudwatch.describe_alarms(AlarmNames=[settings["expiry_alarm_name"]]).get("MetricAlarms"))
        metrics = []
        for page in cloudwatch.get_paginator("list_metrics").paginate(Namespace="AWS/WAFV2", MetricName="DaysToExpiry"):
            metrics.extend(page.get("Metrics", []))
        for dims, value in latest_values(cloudwatch, metrics, t.now):
            scope = "REGIONAL" if "Region" in dims else "CLOUDFRONT"
            group = (scope, dims.get("Vendor"), dims.get("ManagedRuleGroup"), dims.get("Version"))
            out.seen("metric|" + "|".join(map(str, group)),
                     f"DaysToExpiry metric for {group[1]}/{group[2]} {group[3]} ({scope})")
            if value is not None and value <= settings["expiry_warn_days"]:
                lowest[group] = min(value, lowest.get(group, value))
        for (scope, vendor, name, version), days in sorted(lowest.items()):
            pinned = sorted(in_use.get((scope, vendor, name, version), []))
            used = (f"Pinned by: {', '.join(pinned)}. Move pinned web ACLs to a newer version (Firewall Manager "
                    f"web ACLs: in the Firewall Manager policy)." if pinned
                    else "Not pinned by any web ACL here (likely the default version, which AWS moves for you).")
            out.issue(f"expiring|{scope}|{vendor}|{name}|{version}",
                      f"{vendor}/{name} {version} ({scope}) expires in {days:g} days. {used}")
    except ClientError as err:
        out.error(f"cannot check DaysToExpiry or the expiry alarm ({code(err)})")
    out.data.update(usages=usages, alarm=alarm, expiring=lowest)


def finish(ctx, settings, out, scans):
    usages = [{**u, "account": s.account, "region": s.region} for s in scans for u in s.data.get("usages", [])]
    policies = read_fms_policies(ctx, settings, out)

    # SNS topic of each rule group in use (web ACLs and Firewall Manager policies). No topic = not versioned.
    topics = {}
    lookups = [(u["vendor"], u["name"], u["scope"], u["account"], u["region"]) for u in usages]
    lookups += [(g["vendor"], g["name"], p["scope"], ctx.account, p["region"])
                for p in policies for g in p["groups"]]
    for vendor, name, scope, account, region in lookups:
        if (vendor, name) in topics:
            continue
        try:
            waf = ctx.reader_session(account).client("wafv2", region_name=region)
            topics[(vendor, name)] = waf.describe_managed_rule_group(VendorName=vendor, Name=name,
                                                                     Scope=scope).get("SnsTopicArn")
        except ClientError as err:
            topics[(vendor, name)] = None
            out.error(f"cannot look up the SNS topic of {vendor}/{name} in {account} ({code(err)})")

    # The expiry alarm must cover every account and Region where versioned rule groups are used.
    versioned = sorted({(s.account, s.region) for s in scans
                        if any(topics.get((u["vendor"], u["name"])) for u in s.data.get("usages", []))})
    if settings["alarm_mode"] == "member":
        for s in scans:
            if (s.account, s.region) in versioned and s.data.get("alarm") is False:
                out.issue("missing-alarm", f"The expiry alarm {settings['expiry_alarm_name']} is missing, but "
                          f"versioned rule groups are in use here. Add this account and Region to the "
                          f"waf-amr-member-baseline StackSet.", account=s.account, region=s.region)
    elif settings["alarm_mode"] == "central":
        check_central_alarm(ctx, settings, out, versioned)

    # A Firewall Manager policy that pins a version close to expiry: name the policy to change.
    expiring = {}
    for s in scans:
        for group, days in s.data.get("expiring", {}).items():
            expiring[group] = min(days, expiring.get(group, days))
    for p in policies:
        for g in p["groups"]:
            days = expiring.get((p["scope"], g["vendor"], g["name"], g["version"]))
            if g["version"] != "Default" and days is not None:
                out.issue(f"fms-expiring|{p['region']}|{p['id']}|{g['vendor']}|{g['name']}|{g['version']}",
                          f"Firewall Manager policy {p['name']} ({p['region']}) pins {g['vendor']}/{g['name']} "
                          f"{g['version']}, which expires in {days:g} days. Change the version in the policy, "
                          f"then update its IaC.")

    if ctx.cfg["email"]:
        reconcile_subscriptions(ctx, settings, out, topics, policies)
    else:
        out.error("NOTIFY_EMAIL is not set, so the SNS subscriptions were not checked")

    web_acls = {(u["account"], u["region"], u["web_acl"]) for u in usages}
    versions = {(u["vendor"], u["name"], u["version"]) for u in usages}
    out.note(f"Web ACLs with managed rule groups: {len(web_acls)}. Rule group versions in use: {len(versions)}.")
    if settings["fms_regions"]:
        pinned = sum(g["version"] != "Default" for p in policies for g in p["groups"])
        out.note(f"Firewall Manager WAF policies: {len(policies)}, with {sum(len(p['groups']) for p in policies)} "
                 f"managed rule group(s), {pinned} of them pinned to a version.")
    no_topic = sorted(f"{v}/{n}" for (v, n), arn in topics.items() if not arn)
    if no_topic:
        out.note(f"No SNS topic (not versioned, nothing to subscribe to): {', '.join(no_topic)}")


def read_fms_policies(ctx, settings, out):
    """The Firewall Manager WAF policies in fms_regions, with their managed rule groups.

    Records each policy's rule group versions and a fingerprint of all its settings, so that a change made in
    the console shows as added/removed in the next report.
    """
    found = []
    for region in dict.fromkeys(settings["fms_regions"]):
        fms = ctx.central.client("fms", region_name=region)
        try:
            summaries = list_all(lambda **kw: fms.list_policies(MaxResults=100, **kw), "PolicyList")
        except ClientError as err:
            out.error(f"cannot read the Firewall Manager policies in {region} ({code(err)}). The central account "
                      f"must be the Firewall Manager administrator.")
            continue
        for summary in summaries:
            if summary.get("SecurityServiceType") != "WAFV2":
                continue
            try:
                policy = fms.get_policy(PolicyId=summary["PolicyId"])["Policy"]
                data = json.loads(policy["SecurityServicePolicyData"].get("ManagedServiceData") or "{}")
            except ClientError as err:
                out.error(f"cannot read Firewall Manager policy {summary.get('PolicyName')} in {region} ({code(err)})")
                continue
            except ValueError:
                out.error(f"cannot parse Firewall Manager policy {summary.get('PolicyName')} in {region}")
                continue
            types = [policy.get("ResourceType")] + list(policy.get("ResourceTypeList") or [])
            entry = {"region": region, "id": summary["PolicyId"], "name": policy.get("PolicyName", summary["PolicyId"]),
                     "scope": "CLOUDFRONT" if "AWS::CloudFront::Distribution" in types else "REGIONAL", "groups": []}
            for key, placement in (("preProcessRuleGroups", "first"), ("postProcessRuleGroups", "last")):
                for group in data.get(key) or []:
                    ident = group.get("managedRuleGroupIdentifier")
                    if group.get("ruleGroupType") == "ManagedRuleGroup" and ident:
                        # A version applies only with versionEnabled; otherwise the policy uses the default version.
                        version = ident.get("version") if ident.get("versionEnabled") else None
                        entry["groups"].append({"vendor": ident.get("vendorName"),
                                                "name": ident.get("managedRuleGroupName"),
                                                "version": version or "Default", "placement": placement})
            found.append(entry)
            settings_only = {k: v for k, v in policy.items()
                             if k not in ("PolicyId", "PolicyArn", "PolicyUpdateToken", "PolicyStatus")}
            settings_only["SecurityServicePolicyData"] = {**policy["SecurityServicePolicyData"],
                                                          "ManagedServiceData": data}
            text = json.dumps(settings_only, sort_keys=True, default=str)
            fingerprint = hashlib.sha256(text.encode()).hexdigest()[:12]
            out.seen(f"fms-settings|{region}|{entry['id']}|{fingerprint}",
                     f"Firewall Manager policy {entry['name']} ({region}): settings fingerprint {fingerprint}")
            for g in entry["groups"]:
                out.seen(f"fms|{region}|{entry['id']}|{g['vendor']}|{g['name']}|{g['version']}",
                         f"Firewall Manager policy {entry['name']} ({region}): {g['vendor']}/{g['name']} "
                         f"{g['version']} ({g['placement']} rule group)")
    return found


def check_central_alarm(ctx, settings, out, versioned):
    """alarm_mode "central": one expiry alarm per Region in this account. It sees the other accounts' metrics
    through CloudWatch cross-account observability, so each of them must be linked to this account's sink."""
    name = settings["expiry_alarm_name"]
    for region in sorted({r for _, r in versioned}):
        try:
            cloudwatch = ctx.central.client("cloudwatch", region_name=region)
            if not cloudwatch.describe_alarms(AlarmNames=[name]).get("MetricAlarms"):
                out.issue(f"central-alarm|{region}", f"The expiry alarm {name} is missing in {region}, where "
                          f"versioned rule groups are in use. Create it in the central account.")
        except ClientError as err:
            out.error(f"cannot check the expiry alarm in {region} ({code(err)})")
        sources = sorted(a for a, r in versioned if r == region and a != ctx.account)
        if not sources:
            continue
        try:
            oam = ctx.central.client("oam", region_name=region)
            sinks = list_all(lambda **kw: oam.list_sinks(**kw), "Items")
            if not sinks:
                out.issue(f"oam-sink|{region}", f"The central account isn't a CloudWatch monitoring account in "
                          f"{region}, so its expiry alarm can't see the metrics of {len(sources)} account(s) that "
                          f"use versioned rule groups there. Set up cross-account observability.")
                continue
            links = list_all(lambda **kw: oam.list_attached_links(SinkIdentifier=sinks[0]["Arn"], **kw), "Items")
            # A link belongs to the source account, so its ARN holds that account's ID.
            linked = {link["LinkArn"].split(":")[4] for link in links
                      if METRIC_LINK_TYPE in (link.get("ResourceTypes") or [])
                      and link.get("LinkArn", "").count(":") >= 5}
        except ClientError as err:
            out.error(f"cannot check CloudWatch cross-account observability in {region} ({code(err)})")
            continue
        for account in sources:
            if account not in linked:
                out.issue("oam-link", "Versioned rule groups are in use here, but this account doesn't share its "
                          "CloudWatch metrics with the central account, so the central expiry alarm can't see "
                          "them. Link it to the central account's monitoring sink.", account=account, region=region)


def reconcile_subscriptions(ctx, settings, out, topics, policies=()):
    """Check (and with auto_subscribe, keep) the email subscribed to every rule group topic and alerts topic."""
    email = ctx.cfg["email"]
    used_by_policy = {}
    for p in policies:
        for g in p["groups"]:
            used_by_policy.setdefault((g["vendor"], g["name"]), set()).add(p["name"])
    by_topic = {}
    for (vendor, name), arn in topics.items():
        if arn:
            entry = by_topic.setdefault(arn, {"vendors": set(), "groups": set(), "policies": set(), "alerts": False})
            entry["vendors"].add(vendor)
            entry["groups"].add(name)
            entry["policies"].update(used_by_policy.get((vendor, name), ()))
    for region in dict.fromkeys(settings["alert_regions"]):
        arn = f"arn:{ctx.partition}:sns:{region}:{ctx.account}:{settings['alerts_topic_name']}"
        by_topic.setdefault(arn, {"vendors": set(), "groups": set(), "policies": set(), "alerts": True})

    # SNS is regional: list this account's email subscriptions in every Region that has a topic to check.
    clients, existing, unreadable = {}, {}, set()
    for region in sorted({arn.split(":")[3] for arn in by_topic}):
        clients[region] = ctx.central.client("sns", region_name=region)
        try:
            for page in clients[region].get_paginator("list_subscriptions").paginate():
                for sub in page.get("Subscriptions", []):
                    if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == email.lower():
                        existing[sub["TopicArn"]] = sub["SubscriptionArn"]
        except ClientError as err:
            unreadable.add(region)
            out.error(f"cannot list SNS subscriptions in {region} ({code(err)})")

    for arn, info in sorted(by_topic.items()):
        region = arn.split(":")[3]
        if region in unreadable:
            continue
        sns = clients[region]
        what = "alarm emails" if info["alerts"] else f"used by {', '.join(sorted(info['groups']))}"
        if info["policies"]:
            what += f"; Firewall Manager policies: {', '.join(sorted(info['policies']))}"
        want = None
        if settings["filter_mode"] == "in-use" and not info["alerts"] and info["vendors"] == {"AWS"}:
            want = desired_filter(info["groups"])
        sub = existing.get(arn)
        try:
            if sub is None or sub == "Deleted":
                if settings["auto_subscribe"]:
                    kwargs = {"TopicArn": arn, "Protocol": "email", "Endpoint": email, "ReturnSubscriptionArn": True}
                    if want:
                        kwargs["Attributes"] = {"FilterPolicy": json.dumps(want)}
                    sns.subscribe(**kwargs)
                    out.action(f"Created the email subscription to {arn} ({what}).")
                    out.issue(f"sub|{arn}", f"Confirm the AWS Notifications email sent to {email} for {arn} "
                              f"({what}) within 48 hours.")
                    status = "created, waiting for confirmation"
                elif info["alerts"] and not topic_exists(sns, arn):
                    out.issue(f"alerts-topic|{arn}", f"The alerts topic {arn} does not exist. Create it in {region}, "
                              f"or remove {region} from alert_regions in settings.json.")
                    status = "TOPIC MISSING"
                else:
                    out.issue(f"sub|{arn}", f"No email subscription for {email} to {arn} ({what}). Subscribe it and "
                              f"confirm the email (auto_subscribe is off).")
                    status = "MISSING"
            elif sub == "PendingConfirmation":
                out.issue(f"sub|{arn}", f"The email subscription to {arn} ({what}) is not confirmed yet. Check {email}.")
                status = "waiting for confirmation"
            else:
                status = "confirmed"
                current = normalize_policy(
                    sns.get_subscription_attributes(SubscriptionArn=sub)["Attributes"].get("FilterPolicy"))
                if want is not None and current != want and settings["auto_subscribe"]:
                    sns.set_subscription_attributes(SubscriptionArn=sub, AttributeName="FilterPolicy",
                                                    AttributeValue=json.dumps(want))
                    out.action(f"Updated the subscription filter to: {', '.join(want['managed_rule_group'])}.")
                elif want is not None and current != want:
                    out.issue(f"filter|{arn}", f"The subscription filter on {arn} doesn't match the rule groups in "
                              f"use. Set it to: {json.dumps(want)}")
                elif want is None and not info["alerts"] and isinstance(current, dict) and current:
                    missing = sorted(info["groups"] - set(current.get("managed_rule_group", [])))
                    if missing:
                        out.issue(f"filter|{arn}", f"The subscription to {arn} has a filter that leaves out rule "
                                  f"groups in use: {', '.join(missing)}. Remove the filter or set filter_mode to in-use.")
        except ClientError as err:
            if info["alerts"] and code(err) == "NotFound":
                out.issue(f"alerts-topic|{arn}", f"The alerts topic {arn} does not exist. Deploy waf-amr-central-alerts "
                          f"in {region}, or remove {region} from alert_regions in settings.json.")
                status = "TOPIC MISSING"
            else:
                out.error(f"could not check or create the subscription to {arn} ({code(err)})")
                status = "ERROR"
        out.note(f"Subscription to {arn}: {status} ({what}).")


def topic_exists(sns, arn):
    try:
        sns.get_topic_attributes(TopicArn=arn)
        return True
    except ClientError as err:
        if code(err) == "NotFound":
            return False
        raise
```

`lambda/checks/backup_jobs.py`:

```python
"""backup-jobs: AWS Backup jobs that failed, expired, were aborted or only partly completed.

Each such job is an event: it's listed in the first report after it ends, then only counted (out.issue with
once=True). The check reads the jobs created in the last lookback_days, so a job that was still waiting or
running at one report and ends badly later is in the next report. The default, 8 days, covers the AWS Backup
console defaults for a backup window: start within 8 hours, complete within 7 days. Raise it if your plans
use a longer completion window.

EXPIRED means the job didn't start within its start window or didn't finish within its completion window, so it
covers missed scheduled backups too. With report_no_jobs, a Region that has backup plans but no backup job
created in the last 24 hours is reported as well (leave it off if some plans run weekly).
"""
from datetime import timedelta

ID = "backup-jobs"
TITLE = "AWS Backup jobs"
SCOPE = "region"
DEFAULTS = {
    "lookback_days": 8,
    "states": ["FAILED", "EXPIRED", "ABORTED", "PARTIAL"],
    "report_no_jobs": False,
}
PERMISSIONS = ["backup:ListBackupJobs", "backup:ListBackupPlans"]
RECENT_HOURS = 24   # the window for report_no_jobs and for the summary counts


def scan(t, settings, out):
    backup = t.client("backup")
    recent = t.now - timedelta(hours=RECENT_HOURS)
    counts = {}
    for page in backup.get_paginator("list_backup_jobs").paginate(
            ByCreatedAfter=t.now - timedelta(days=settings["lookback_days"])):
        for job in page.get("BackupJobs", []):
            state = job.get("State", "UNKNOWN")
            created = job.get("CreationDate")
            if created and created >= recent:
                counts[state] = counts.get(state, 0) + 1
            if state not in settings["states"]:
                continue
            resource = job.get("ResourceName") or job.get("ResourceArn", "unknown resource")
            when = f", created {created:%Y-%m-%d %H:%M} UTC" if created else ""
            message = f" {job['StatusMessage']}" if job.get("StatusMessage") else ""
            out.issue(f"job|{job['BackupJobId']}",
                      f"{state}: {job.get('ResourceType', '?')} {resource}{when}.{message}", once=True)
    if settings["report_no_jobs"] and not counts:
        plans = sum(len(p.get("BackupPlansList", [])) for p in backup.get_paginator("list_backup_plans").paginate())
        if plans:
            out.issue("no-jobs", f"No backup jobs in the last {RECENT_HOURS} hours, "
                                 f"but {plans} backup plan(s) exist here.")
    if counts:
        out.note(f"{t.account} {t.region}, jobs created in the last {RECENT_HOURS} hours: "
                 + ", ".join(f"{n} {s.lower()}" for s, n in sorted(counts.items())))
```

`lambda/checks/patch_compliance.py`:

```python
"""patch-compliance: EC2 and other managed nodes that Systems Manager Patch Manager isn't keeping patched.

Reported per node: no patch data at all; no patch scan or install for max_report_age_days (the patch
policy isn't running on it); patches that failed to install; Critical or Security patches not installed
(or every missing patch, with report_missing = "all"); agent connection lost. Running EC2 instances that
Systems Manager doesn't manage are reported too, because no patch policy can reach them.
"""
from datetime import timedelta

ID = "patch-compliance"
TITLE = "Patching (Systems Manager Patch Manager)"
SCOPE = "region"
DEFAULTS = {
    "max_report_age_days": 7,
    "report_missing": "critical-security",   # "critical-security", "all" or "none"
    "report_failed": True,
    "report_pending_reboot": False,
    "report_unmanaged": True,
    "report_connection_lost": True,
}
PERMISSIONS = ["ssm:DescribeInstanceInformation", "ssm:DescribeInstancePatchStates", "ec2:DescribeInstances"]


def scan(t, settings, out):
    ssm = t.client("ssm")
    nodes = {}
    for page in ssm.get_paginator("describe_instance_information").paginate():
        for info in page.get("InstanceInformationList", []):
            nodes[info["InstanceId"]] = info
    states, ids = {}, sorted(nodes)
    for start in range(0, len(ids), 50):   # the API takes at most 50 node IDs per call
        for page in ssm.get_paginator("describe_instance_patch_states").paginate(InstanceIds=ids[start:start + 50]):
            for state in page.get("InstancePatchStates", []):
                states[state["InstanceId"]] = state

    oldest = t.now - timedelta(days=settings["max_report_age_days"])
    healthy = 0
    for node_id, info in sorted(nodes.items()):
        label = f"{node_id} ({info.get('ComputerName') or 'no name'}, {info.get('PlatformType', '?')})"
        problems = []
        if settings["report_connection_lost"] and info.get("PingStatus") == "ConnectionLost":
            problems.append("Systems Manager agent connection lost")
        state = states.get(node_id)
        if not state:
            problems.append("no patch data (never scanned or patched)")
        else:
            ended = state.get("OperationEndTime")
            if ended and ended < oldest:
                problems.append(f"last patch {str(state.get('Operation', 'operation')).lower()} was on "
                                f"{ended:%Y-%m-%d} ({(t.now - ended).days} days ago)")
            if settings["report_failed"] and state.get("FailedCount"):
                problems.append(f"{state['FailedCount']} patch(es) failed to install")
            if settings["report_missing"] == "all" and state.get("MissingCount"):
                problems.append(f"{state['MissingCount']} patch(es) missing")
            elif settings["report_missing"] == "critical-security":
                critical, security = state.get("CriticalNonCompliantCount", 0), state.get("SecurityNonCompliantCount", 0)
                if critical or security:
                    problems.append(f"not installed: {critical} Critical, {security} Security patch(es)")
            if settings["report_pending_reboot"] and state.get("InstalledPendingRebootCount"):
                problems.append(f"{state['InstalledPendingRebootCount']} patch(es) wait for a reboot")
        if problems:
            out.issue(f"node|{node_id}", f"{label}: {'; '.join(problems)}.")
        else:
            healthy += 1

    if settings["report_unmanaged"]:
        ec2 = t.client("ec2")
        for page in ec2.get_paginator("describe_instances").paginate(
                Filters=[{"Name": "instance-state-name", "Values": ["running"]}]):
            for reservation in page.get("Reservations", []):
                for inst in reservation.get("Instances", []):
                    if inst["InstanceId"] in nodes:
                        continue
                    name = next((tag["Value"] for tag in inst.get("Tags", []) if tag["Key"] == "Name"), "no name")
                    out.issue(f"unmanaged|{inst['InstanceId']}",
                              f"{inst['InstanceId']} ({name}): running, but not managed by Systems Manager, "
                              f"so no patch policy can patch it.")
    if nodes:
        out.note(f"{t.account} {t.region}: {len(nodes)} managed node(s), {healthy} without patch problems.")
```

`lambda/checks/ebs_unattached.py`:

```python
"""ebs-unattached: EBS volumes that aren't attached to any instance (status "available").

EC2 doesn't record when a volume was detached, so min_age_days only skips volumes created recently.
"""
from datetime import timedelta

ID = "ebs-unattached"
TITLE = "Unattached EBS volumes"
SCOPE = "region"
DEFAULTS = {"min_age_days": 7}
PERMISSIONS = ["ec2:DescribeVolumes"]


def scan(t, settings, out):
    ec2 = t.client("ec2")
    cutoff = t.now - timedelta(days=settings["min_age_days"])
    count = total_gib = 0
    for page in ec2.get_paginator("describe_volumes").paginate(Filters=[{"Name": "status", "Values": ["available"]}]):
        for vol in page.get("Volumes", []):
            if vol["CreateTime"] > cutoff:
                continue
            count += 1
            total_gib += vol.get("Size", 0)
            name = next((tag["Value"] for tag in vol.get("Tags", []) if tag["Key"] == "Name"), "")
            out.issue(f"volume|{vol['VolumeId']}",
                      f"{vol['VolumeId']}{f' ({name})' if name else ''}: {vol.get('Size', '?')} GiB "
                      f"{vol.get('VolumeType', '')}, not attached, created {vol['CreateTime']:%Y-%m-%d} "
                      f"({(t.now - vol['CreateTime']).days} days ago).")
    if count:
        out.note(f"{t.account} {t.region}: {count} unattached volume(s), {total_gib} GiB in total.")
```

`lambda/checks/log_retention.py`:

```python
"""log-retention: CloudWatch log groups whose events never expire and that already hold a lot of data.

A log group without a retention period keeps its events forever (CloudWatch doesn't return
retentionInDays for it). Only groups holding min_stored_gib or more are reported one by one; the summary
counts all of them.
"""
ID = "log-retention"
TITLE = "CloudWatch log groups that never expire"
SCOPE = "region"
DEFAULTS = {"min_stored_gib": 1}
PERMISSIONS = ["logs:DescribeLogGroups"]
GIB = 1024 ** 3


def scan(t, settings, out):
    logs = t.client("logs")
    never = large = 0
    large_bytes = 0
    for page in logs.get_paginator("describe_log_groups").paginate():
        for group in page.get("logGroups", []):
            if group.get("retentionInDays"):
                continue
            never += 1
            stored = group.get("storedBytes", 0)
            if stored >= settings["min_stored_gib"] * GIB:
                large += 1
                large_bytes += stored
                out.issue(f"log-group|{group['logGroupName']}",
                          f"{group['logGroupName']}: never expires, {stored / GIB:.1f} GiB stored.")
    if never:
        out.note(f"{t.account} {t.region}: {never} log group(s) never expire; {large} of them hold "
                 f"{settings['min_stored_gib']:g} GiB or more ({large_bytes / GIB:.1f} GiB together).")
```

`lambda/checks/iam_unused_policies.py`:

```python
"""iam-unused-policies: customer managed IAM policies that nothing uses. An example of an on-demand check.

Not part of the daily run (ON_DEMAND). Run it from the pipeline (run-now, checks = iam-unused-policies), from
the Lambda console with {"checks": ["iam-unused-policies"]}, or on its own schedule (ExtraSchedule* parameters).
A policy used only as a permissions boundary has no attachments, so it isn't reported.
"""
from datetime import timedelta

ID = "iam-unused-policies"
TITLE = "Customer managed IAM policies that nothing uses"
SCOPE = "account"
ON_DEMAND = True
DEFAULTS = {"min_age_days": 30}
PERMISSIONS = ["iam:ListPolicies"]


def scan(t, settings, out):
    iam = t.client("iam")
    cutoff = t.now - timedelta(days=settings["min_age_days"])
    total = unused = 0
    for page in iam.get_paginator("list_policies").paginate(Scope="Local"):
        for policy in page.get("Policies", []):
            total += 1
            if policy.get("AttachmentCount", 0) or policy.get("PermissionsBoundaryUsageCount", 0):
                continue
            if policy["CreateDate"] > cutoff:
                continue
            unused += 1
            out.issue(f"policy|{policy['Arn']}",
                      f"{policy['PolicyName']}: attached to nothing and not used as a permissions boundary "
                      f"(created {policy['CreateDate']:%Y-%m-%d}).")
    out.note(f"{t.account}: {total} customer managed policies, {unused} unused.")
```

`lambda/settings.json`:

```json
{
  "waf-amr": {
    "expiry_warn_days": 60,
    "expiry_alarm_name": "waf-amr-DaysToExpiry",
    "alerts_topic_name": "waf-amr-alerts",
    "alert_regions": ["us-east-1", "eu-west-2"],
    "filter_mode": "none",
    "auto_subscribe": true
  },
  "backup-jobs": {
    "lookback_days": 8,
    "states": ["FAILED", "EXPIRED", "ABORTED", "PARTIAL"],
    "report_no_jobs": false
  },
  "patch-compliance": {
    "max_report_age_days": 7,
    "report_missing": "critical-security",
    "report_failed": true,
    "report_pending_reboot": false,
    "report_unmanaged": true,
    "report_connection_lost": true
  },
  "ebs-unattached": {
    "min_age_days": 7
  },
  "log-retention": {
    "min_stored_gib": 1
  },
  "iam-unused-policies": {
    "min_age_days": 30
  }
}
```

---

## Templates

### `ops-monitor.yaml`: the Lambda, its role, schedules and report topic

Deploy in us-east-1 in the central account (the Firewall Manager administrator or security tooling account). It creates:

- the `ops-monitor` Lambda;
- its role `ops-monitor-lambda` (hop 1);
- the report topic `ops-monitor-reports`;
- the daily EventBridge Scheduler schedule (06:00 Asia/Kolkata by default), and an optional second one.

The topic has no email subscription in the template; the Lambda creates it on its first run and keeps it.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  ops-monitor: one Lambda that runs daily checks across every account in the organization (AWS WAF
  managed rule groups, AWS Backup jobs, patching, unattached EBS volumes, log retention, and any check
  you add) and emails one report. Deploy in us-east-1 in the central account (Firewall Manager
  administrator or security tooling account), not in the management account.

Parameters:
  NotifyEmail:
    Type: String
    Description: Team mailbox for the report. The Lambda subscribes it to the report topic and keeps it subscribed.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
  ReaderRoleName:
    Type: String
    Default: OpsMonitorReader
    Description: Read-only role the Lambda assumes in every account (hop 2). Created by the ops-monitor-reader StackSet.
  LambdaRoleName:
    Type: String
    Default: ops-monitor-lambda
    Description: Name of this Lambda's own role (hop 1). The reader roles trust this name.
  HubRoleArn:
    Type: String
    Default: ""
    Description: Optional. A role to assume first (role chaining). Leave empty for the normal two hops.
    AllowedPattern: "^$|^arn:aws[a-z-]*:iam::[0-9]{12}:role/.+$"
  AccountIds:
    Type: String
    Default: ""
    Description: Optional comma-separated account IDs. Empty = every active account in the organization.
  IncludeManagementAccount:
    Type: String
    AllowedValues: ["true", "false"]
    Default: "false"
    Description: >-
      false = skip the organization's management account (the reader StackSet can't reach it). Set true
      only if you deployed ops-monitor-reader.yaml there yourself.
  Regions:
    Type: String
    Default: ALL
    Description: ALL (every Region enabled in each account) or a comma-separated list such as us-east-1,eu-west-2.
  EnabledChecks:
    Type: String
    Default: waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention
    Description: Checks in the daily run (IDs from checks/__init__.py).
  StateBucket:
    Type: String
    Default: ""
    Description: >-
      Existing S3 bucket (same Region) for the state that lets the report show what is new, and for a copy of
      every report. Empty = no comparison with the previous run.
  StatePrefix:
    Type: String
    Default: ops-monitor/
    AllowedPattern: "^[A-Za-z0-9!_.*'()/-]*$"
  ReportAlways:
    Type: String
    AllowedValues: ["true", "false"]
    Default: "true"
    Description: true = email every run, also when nothing needs attention.
  ReportName:
    Type: String
    Default: Ops Monitor
    Description: Shown at the start of the email subject.
  ReportUtcOffset:
    Type: String
    Default: "+05:30"
    AllowedPattern: "^[+-][0-9]{2}:[0-9]{2}$"
    Description: Time zone offset for the times in the report.
  ScheduleExpression:
    Type: String
    Default: cron(0 6 * * ? *)
    Description: When the daily run starts (EventBridge Scheduler expression, in ScheduleTimezone).
  ScheduleTimezone:
    Type: String
    Default: Asia/Kolkata
  ExtraScheduleExpression:
    Type: String
    Default: ""
    Description: Optional second schedule, for example cron(0 7 ? * MON *) for a weekly scan. Empty = none.
  ExtraScheduleChecks:
    Type: String
    Default: ""
    Description: Comma-separated checks for the second schedule, for example iam-unused-policies.
  MaxWorkers:
    Type: Number
    Default: 8
    MinValue: 1
    MaxValue: 32
    Description: Accounts scanned in parallel.
  AutoSubscribe:
    Type: String
    AllowedValues: ["true", "false"]
    Default: "true"
    Description: true = the Lambda re-creates missing email subscriptions; false = it only reports them.

Conditions:
  HasHub: !Not [!Equals [!Ref HubRoleArn, ""]]
  HasState: !Not [!Equals [!Ref StateBucket, ""]]
  HasExtraSchedule: !Not [!Equals [!Ref ExtraScheduleExpression, ""]]

Resources:
  ReportTopic:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: ops-monitor-reports
      DisplayName: Ops Monitor

  LambdaRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: !Ref LambdaRoleName
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal: {Service: lambda.amazonaws.com}
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - !Sub "arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
      Policies:
        - PolicyName: ops-monitor
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Sid: SignInToReaderRoles
                Effect: Allow
                Action: sts:AssumeRole
                Resource: !Sub "arn:${AWS::Partition}:iam::*:role/${ReaderRoleName}"
              - Sid: ListAccounts
                Effect: Allow
                Action: [organizations:ListAccounts, organizations:DescribeOrganization]
                Resource: "*"
              - Sid: Report
                Effect: Allow
                Action: [sns:Publish, sns:ListSubscriptionsByTopic]
                Resource: !Ref ReportTopic
              - Sid: KeepEmailSubscribed
                Effect: Allow
                Action: [sns:ListSubscriptions, sns:GetSubscriptionAttributes, sns:SetSubscriptionAttributes]
                Resource: "*"
              - Sid: SubscribeEmail
                Effect: Allow
                Action: sns:Subscribe
                Resource:
                  - !Sub "arn:${AWS::Partition}:sns:*:${AWS::AccountId}:*"   # this account's topics (report, waf-amr-alerts)
                  - !Sub "arn:${AWS::Partition}:sns:us-east-1:*:*"           # AWS Managed Rules topic (AWS-owned)
              - Sid: WafAmrCentralReads   # waf-amr: Firewall Manager policies, the central expiry alarm and its links
                Effect: Allow
                Action:
                  - sns:GetTopicAttributes
                  - fms:ListPolicies
                  - fms:GetPolicy
                  - cloudwatch:DescribeAlarms
                  - oam:ListSinks
                  - oam:ListAttachedLinks
                Resource: "*"
        - !If
          - HasHub
          - PolicyName: hub-role
            PolicyDocument:
              Version: "2012-10-17"
              Statement:
                - Effect: Allow
                  Action: sts:AssumeRole
                  Resource: !Ref HubRoleArn
          - !Ref AWS::NoValue
        - !If
          - HasState
          - PolicyName: state
            PolicyDocument:
              Version: "2012-10-17"
              Statement:
                - Effect: Allow
                  Action: [s3:GetObject, s3:PutObject]
                  Resource: !Sub "arn:${AWS::Partition}:s3:::${StateBucket}/${StatePrefix}*"
                - Effect: Allow
                  Action: s3:ListBucket   # lets a missing state file show as "not found", not "access denied"
                  Resource: !Sub "arn:${AWS::Partition}:s3:::${StateBucket}"
                  Condition:
                    StringLike:
                      s3:prefix: !Sub "${StatePrefix}*"
          - !Ref AWS::NoValue

  FunctionLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: /aws/lambda/ops-monitor
      RetentionInDays: 90

  Function:
    Type: AWS::Lambda::Function
    DependsOn: FunctionLogGroup
    Properties:
      FunctionName: ops-monitor
      Description: Daily checks across the organization; emails one report
      Runtime: python3.13
      Handler: opsmon.handler
      Role: !GetAtt LambdaRole.Arn
      Timeout: 900
      MemorySize: 512
      Code: lambda/        # local folder; "aws cloudformation package" uploads it and rewrites this
      Environment:
        Variables:
          REPORT_TOPIC_ARN: !Ref ReportTopic
          NOTIFY_EMAIL: !Ref NotifyEmail
          AUTO_SUBSCRIBE: !Ref AutoSubscribe
          READER_ROLE_NAME: !Ref ReaderRoleName
          HUB_ROLE_ARN: !Ref HubRoleArn
          ACCOUNT_IDS: !Ref AccountIds
          INCLUDE_MANAGEMENT_ACCOUNT: !Ref IncludeManagementAccount
          REGIONS: !Ref Regions
          ENABLED_CHECKS: !Ref EnabledChecks
          STATE_BUCKET: !Ref StateBucket
          STATE_PREFIX: !Ref StatePrefix
          REPORT_ALWAYS: !Ref ReportAlways
          REPORT_NAME: !Ref ReportName
          REPORT_UTC_OFFSET: !Ref ReportUtcOffset
          MAX_WORKERS: !Ref MaxWorkers

  SchedulerRole:
    Type: AWS::IAM::Role
    Properties:
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal: {Service: scheduler.amazonaws.com}
            Action: sts:AssumeRole
            Condition:
              StringEquals:
                aws:SourceAccount: !Ref AWS::AccountId
      Policies:
        - PolicyName: invoke-ops-monitor
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Effect: Allow
                Action: lambda:InvokeFunction
                Resource: !GetAtt Function.Arn

  DailySchedule:
    Type: AWS::Scheduler::Schedule
    Properties:
      Name: ops-monitor-daily
      Description: Daily ops-monitor run
      ScheduleExpression: !Ref ScheduleExpression
      ScheduleExpressionTimezone: !Ref ScheduleTimezone
      FlexibleTimeWindow:
        Mode: "OFF"
      State: ENABLED
      Target:
        Arn: !GetAtt Function.Arn
        RoleArn: !GetAtt SchedulerRole.Arn
        Input: '{"source": "daily"}'

  ExtraSchedule:
    Type: AWS::Scheduler::Schedule
    Condition: HasExtraSchedule
    Properties:
      Name: ops-monitor-extra
      Description: Extra ops-monitor run for the checks in ExtraScheduleChecks
      ScheduleExpression: !Ref ExtraScheduleExpression
      ScheduleExpressionTimezone: !Ref ScheduleTimezone
      FlexibleTimeWindow:
        Mode: "OFF"
      State: ENABLED
      Target:
        Arn: !GetAtt Function.Arn
        RoleArn: !GetAtt SchedulerRole.Arn
        Input: !Sub '{"source": "scheduled", "checks": "${ExtraScheduleChecks}"}'

Outputs:
  FunctionName:
    Value: !Ref Function
  ReportTopicArn:
    Value: !Ref ReportTopic
  LambdaRoleArn:
    Value: !GetAtt LambdaRole.Arn
```

### `ops-monitor-reader.yaml`: the read-only role in every account

The StackSet deploys this to every account, in us-east-1 only, because IAM is global. Each check's reads have their own `Sid`. `ExtraManagedPolicyArns` can add an AWS managed read-only policy, such as `SecurityAudit`, for wider ad-hoc scans.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  OpsMonitorReader: read-only role that the central ops-monitor Lambda assumes in this account (hop 2).
  Deployed to every account by the ops-monitor-reader StackSet (us-east-1 only; IAM is global).
  Only the Lambda role named below, in the central account, can assume it.

Parameters:
  CentralAccountId:
    Type: String
    AllowedPattern: "^[0-9]{12}$"
  ReaderRoleName:
    Type: String
    Default: OpsMonitorReader
  LambdaRoleName:
    Type: String
    Default: ops-monitor-lambda
  ExtraManagedPolicyArns:
    Type: CommaDelimitedList
    Default: ""
    Description: >-
      Optional AWS managed read-only policies for ad-hoc checks, for example
      arn:aws:iam::aws:policy/SecurityAudit. Empty = only the permissions below.

Conditions:
  HasExtraPolicies: !Not [!Equals [!Join ["", !Ref ExtraManagedPolicyArns], ""]]

Resources:
  ReaderRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: !Ref ReaderRoleName
      Description: Read-only role for the ops-monitor Lambda in the central account
      MaxSessionDuration: 3600
      AssumeRolePolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Effect: Allow
            Principal:
              AWS: !Sub "arn:${AWS::Partition}:iam::${CentralAccountId}:root"
            Action: sts:AssumeRole
            Condition:
              ArnEquals:
                aws:PrincipalArn: !Sub "arn:${AWS::Partition}:iam::${CentralAccountId}:role/${LambdaRoleName}"
      ManagedPolicyArns: !If [HasExtraPolicies, !Ref ExtraManagedPolicyArns, !Ref AWS::NoValue]
      Policies:
        - PolicyName: ops-monitor-read
          PolicyDocument:
            Version: "2012-10-17"
            Statement:
              - Sid: Framework
                Effect: Allow
                Action: ec2:DescribeRegions
                Resource: "*"
              - Sid: WafAmr
                Effect: Allow
                Action:
                  - wafv2:ListWebACLs
                  - wafv2:GetWebACL
                  - wafv2:DescribeManagedRuleGroup
                  - cloudwatch:ListMetrics
                  - cloudwatch:GetMetricData
                  - cloudwatch:DescribeAlarms
                Resource: "*"
              - Sid: BackupJobs
                Effect: Allow
                Action: [backup:ListBackupJobs, backup:ListBackupPlans]
                Resource: "*"
              - Sid: PatchCompliance
                Effect: Allow
                Action: [ssm:DescribeInstanceInformation, ssm:DescribeInstancePatchStates, ec2:DescribeInstances]
                Resource: "*"
              - Sid: EbsUnattached
                Effect: Allow
                Action: ec2:DescribeVolumes
                Resource: "*"
              - Sid: LogRetention
                Effect: Allow
                Action: logs:DescribeLogGroups
                Resource: "*"
              - Sid: IamUnusedPolicies
                Effect: Allow
                Action: iam:ListPolicies
                Resource: "*"

Outputs:
  ReaderRoleArn:
    Value: !GetAtt ReaderRole.Arn
```

### `ops-monitor-reader-stackset.yaml`: the StackSet as a stack resource

This works like the WAF member StackSet: the pipeline uploads the member template and creates a change set for the StackSet. Service-managed StackSets don't deploy to the management account, so ops-monitor skips it by default. To check that account too, deploy `ops-monitor-reader.yaml` there as a normal stack and set `IncludeManagementAccount` to `true`.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  The ops-monitor-reader StackSet as a CloudFormation resource, so the Git pipeline manages it with change
  sets. Puts the OpsMonitorReader role in every account of the target OUs, now and as accounts are added.
  Deploy in us-east-1, in the StackSets delegated administrator account (CallAs DELEGATED_ADMIN) or in
  the management account (CallAs SELF).

Parameters:
  MemberTemplateUrl:
    Type: String
    Description: https:// S3 URL of ops-monitor-reader.yaml. The pipeline uploads the file and sets this.
    AllowedPattern: "^https://.+"
  CallAs:
    Type: String
    AllowedValues: [DELEGATED_ADMIN, SELF]
    Default: DELEGATED_ADMIN
  TargetOuIds:
    Type: CommaDelimitedList
    Description: The organization root ID (r-...) for every account, or OU IDs (ou-...).
  CentralAccountId:
    Type: String
    AllowedPattern: "^[0-9]{12}$"
  ReaderRoleName:
    Type: String
    Default: OpsMonitorReader
  LambdaRoleName:
    Type: String
    Default: ops-monitor-lambda
  ExtraManagedPolicyArns:
    Type: String
    Default: ""
    Description: Passed to the member template (comma-separated policy ARNs, or empty).

Resources:
  ReaderStackSet:
    Type: AWS::CloudFormation::StackSet
    Properties:
      StackSetName: ops-monitor-reader
      Description: OpsMonitorReader role in every account (managed from Git).
      PermissionModel: SERVICE_MANAGED
      CallAs: !Ref CallAs
      AutoDeployment:
        Enabled: true
        RetainStacksOnAccountRemoval: false
      ManagedExecution:
        Active: true
      Capabilities:
        - CAPABILITY_NAMED_IAM
      OperationPreferences:
        MaxConcurrentPercentage: 25
        FailureTolerancePercentage: 10
      TemplateURL: !Ref MemberTemplateUrl
      Parameters:
        - ParameterKey: CentralAccountId
          ParameterValue: !Ref CentralAccountId
        - ParameterKey: ReaderRoleName
          ParameterValue: !Ref ReaderRoleName
        - ParameterKey: LambdaRoleName
          ParameterValue: !Ref LambdaRoleName
        - ParameterKey: ExtraManagedPolicyArns
          ParameterValue: !Ref ExtraManagedPolicyArns
      StackInstancesGroup:
        - DeploymentTargets:
            OrganizationalUnitIds: !Ref TargetOuIds
          Regions:
            - us-east-1   # IAM is global: one stack instance per account is enough

Outputs:
  StackSetId:
    Value: !Ref ReaderStackSet
```

---

## Deploy from Git

### Repository layout

ops-monitor sits next to the WAF files and uses the same change set script:

```text
<your repo>/
├── .github/workflows/
│   ├── waf-amr-deploy.yml
│   └── ops-monitor-deploy.yml
├── pipeline/cfn-changeset.sh             shared by both workflows
├── waf-amr/                              (README-WAF-AMR-automation.md)
└── ops-monitor/
    ├── ops-monitor.yaml
    ├── ops-monitor-reader.yaml
    ├── ops-monitor-reader-stackset.yaml
    ├── lambda/                           (see Code)
    └── params/
        ├── ops-monitor.json
        └── ops-monitor-reader-stackset.json
```

### Parameter files

`params/ops-monitor.json`. The workflow adds `StateBucket` (the artifact bucket), so state and reports are kept under `ops-monitor/` in that bucket:

```json
[
  {"ParameterKey": "NotifyEmail", "ParameterValue": "team@example.com"},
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

`params/ops-monitor-reader-stackset.json`. The workflow adds `MemberTemplateUrl` and `CentralAccountId`:

```json
[
  {"ParameterKey": "CallAs", "ParameterValue": "DELEGATED_ADMIN"},
  {"ParameterKey": "TargetOuIds", "ParameterValue": "r-xxxx"},
  {"ParameterKey": "ExtraManagedPolicyArns", "ParameterValue": ""}
]
```

### Workflow: `.github/workflows/ops-monitor-deploy.yml`

| Input | Choices | What it does |
|---|---|---|
| `action` | `reader-stackset`, `lambda`, `run-now` | Deploy the reader StackSet or the Lambda stack, or start a run |
| `deploy` | `no` (default), `yes` | `no` stops after the change set; execute it in the console or run again with `yes` |
| `revert_drift` | `no` (default), `yes` | Drift-aware change set: also undoes changes made outside CloudFormation |
| `checks` | text | For `run-now`: comma-separated check IDs; empty = the daily checks |

- **Same sign-in and change set flow** as `waf-amr-deploy.yml`: two hops with `role-chaining: true`, then template check → drift check → change set → execute only with deploy = yes.
- **`reader-stackset`** signs in to `STACKSET_ACCOUNT_ID`; `lambda` and `run-now` sign in to `CENTRAL_ACCOUNT_ID`.
- **Packaging.** `lambda` gives the code files a fixed date before `aws cloudformation package`. The zip records file dates and each checkout sets new ones; without this, every change set would show the Lambda as changed.
- **First run.** After `lambda` with deploy = yes, the workflow starts one run asynchronously. That run creates the email subscriptions.

```yaml
# ops-monitor-deploy: deploys ops-monitor from Git.
# Each stack: template check -> drift check -> change set -> executed only when deploy = yes.
# Run it from the Actions tab (Run workflow). First time, in this order: reader-stackset -> lambda
name: ops-monitor-deploy

on:
  workflow_dispatch:
    inputs:
      action:
        description: What to run
        type: choice
        options:
          - reader-stackset   # StackSet: OpsMonitorReader role in every account
          - lambda            # the ops-monitor Lambda, its schedules and its report topic
          - run-now           # start the Lambda once (no change set)
      deploy:
        description: Execute the change set? (no = create it and stop; review it in the console)
        type: choice
        options: ["no", "yes"]
        default: "no"
      revert_drift:
        description: Also undo changes made outside CloudFormation? (drift-aware change set)
        type: choice
        options: ["no", "yes"]
        default: "no"
      checks:
        description: run-now only. Comma-separated check IDs (empty = the daily checks)
        type: string
        default: ""

permissions:
  id-token: write   # lets the job get the GitHub OIDC token for AWS
  contents: read

concurrency:
  group: ops-monitor-deploy   # one run at a time
  cancel-in-progress: false

defaults:
  run:
    shell: bash

env:
  # ---- Set these once (same values as in waf-amr-deploy.yml) ----
  OIDC_ACCOUNT_ID: "000000000000"           # hop 1: account of the role your OIDC trust policy allows
  PIPELINE_ROLE_NAME: "your-pipeline-role"  # same role name in every account (hop 1 and hop 2)
  CENTRAL_ACCOUNT_ID: "111111111111"        # where the Lambda runs (Firewall Manager administrator / security tooling)
  STACKSET_ACCOUNT_ID: "111111111111"       # StackSets delegated administrator, or the management account (CallAs SELF)
  ARTIFACT_BUCKET: "your-artifact-bucket"   # existing S3 bucket in us-east-1, CENTRAL_ACCOUNT_ID; also holds state and reports
  STACKSET_BUCKET: "your-artifact-bucket"   # existing S3 bucket in us-east-1, STACKSET_ACCOUNT_ID
  DIR: ops-monitor                          # folder in this repo that holds the files
  # ---- Run inputs, passed to the scripts as variables ----
  ACTION: ${{ inputs.action }}
  DEPLOY: ${{ inputs.deploy }}
  REVERT: ${{ inputs.revert_drift }}
  CHECKS: ${{ inputs.checks }}

jobs:
  ops-monitor:
    runs-on: ubuntu-latest   # GitHub-hosted Ubuntu runners include the AWS CLI v2 and jq
    steps:
      - uses: actions/checkout@v7

      - name: Choose the target account
        id: target
        run: |
          if [ "$ACTION" = reader-stackset ]; then
            echo "account=$STACKSET_ACCOUNT_ID" >> "$GITHUB_OUTPUT"
          else
            echo "account=$CENTRAL_ACCOUNT_ID" >> "$GITHUB_OUTPUT"
          fi
          echo "Action: $ACTION  deploy: $DEPLOY  revert_drift: $REVERT  checks: ${CHECKS:-daily}  commit: $GITHUB_SHA"

      - name: AWS sign-in, hop 1 (OIDC)
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::${{ env.OIDC_ACCOUNT_ID }}:role/${{ env.PIPELINE_ROLE_NAME }}
          role-session-name: ops-monitor-${{ github.run_id }}
          aws-region: us-east-1

      - name: AWS sign-in, hop 2 (target account)
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::${{ steps.target.outputs.account }}:role/${{ env.PIPELINE_ROLE_NAME }}
          role-chaining: true
          role-session-name: ops-monitor-${{ github.run_id }}
          aws-region: us-east-1

      - name: Reader role StackSet (OpsMonitorReader in every account)
        if: inputs.action == 'reader-stackset'
        run: |
          # "aws cloudformation package" doesn't upload StackSet templates, so upload it here, under a name
          # that changes only when the file changes.
          file="$DIR/ops-monitor-reader.yaml"
          key="ops-monitor/ops-monitor-reader-$(sha256sum "$file" | cut -c1-16).yaml"
          aws s3 cp "$file" "s3://$STACKSET_BUCKET/$key" --region us-east-1 --only-show-errors
          bash pipeline/cfn-changeset.sh -s ops-monitor-reader-stackset -r us-east-1 \
            -t "$DIR/ops-monitor-reader-stackset.yaml" -p "$DIR/params/ops-monitor-reader-stackset.json" \
            -o "MemberTemplateUrl=https://$STACKSET_BUCKET.s3.us-east-1.amazonaws.com/$key" \
            -o "CentralAccountId=$CENTRAL_ACCOUNT_ID" \
            -x "$DEPLOY" -d "$REVERT"

      - name: Lambda (code, schedules, report topic)
        if: inputs.action == 'lambda'
        run: |
          # Fixed file times, so the zip (and its S3 name) changes only when the code changes.
          find "$DIR/lambda" -exec touch -t 202001010000 {} +
          aws cloudformation package --region us-east-1 --template-file "$DIR/ops-monitor.yaml" \
            --s3-bucket "$ARTIFACT_BUCKET" --s3-prefix ops-monitor --output-template-file packaged.yaml
          bash pipeline/cfn-changeset.sh -s ops-monitor -r us-east-1 -t packaged.yaml \
            -p "$DIR/params/ops-monitor.json" -o "StateBucket=$ARTIFACT_BUCKET" \
            -x "$DEPLOY" -d "$REVERT"
          if [ "$DEPLOY" = yes ]; then
            aws lambda invoke --region us-east-1 --function-name ops-monitor --invocation-type Event \
              --cli-binary-format raw-in-base64-out --payload '{"source": "pipeline"}' /dev/null > /dev/null
            echo "Started one run of ops-monitor. It creates any missing email subscriptions and emails a report."
          fi

      - name: Run now
        if: inputs.action == 'run-now'
        run: |
          payload=$(jq -cn --arg checks "$CHECKS" \
            '{source: "on-demand"} + (if $checks == "" then {} else {checks: $checks} end)')
          aws lambda invoke --region us-east-1 --function-name ops-monitor --invocation-type Event \
            --cli-binary-format raw-in-base64-out --payload "$payload" /dev/null > /dev/null
          echo "Started ops-monitor with $payload. The report arrives by email in a few minutes."
          echo "Logs: CloudWatch > Log groups > /aws/lambda/ops-monitor"
```

### Change set script: `pipeline/cfn-changeset.sh`

The same script as in the WAF README (C5), at the repository root.

```bash
#!/usr/bin/env bash
# cfn-changeset.sh: one stack in one Region. Template check -> drift check -> change set -> execute
# only with -x yes. Without -x yes it stops after creating the change set, so you can review it and
# execute it in the CloudFormation console.
#
# Usage:
#   cfn-changeset.sh -s STACK -t TEMPLATE -r REGION [-p PARAMS.json] [-o Key=Value]... [-x yes|no] [-d yes|no]
#     -p  parameter file in CloudFormation format: [{"ParameterKey": "...", "ParameterValue": "..."}]
#     -o  add or replace one parameter (repeatable)
#     -x  yes = execute the change set and wait for the stack (default: no)
#     -d  yes = drift-aware change set (--deployment-mode REVERT_DRIFT): also undoes changes made
#         outside CloudFormation. Existing stacks only (default: no)
set -euo pipefail

STACK="" TEMPLATE="" REGION="" PARAMS="" EXECUTE=no REVERT=no
OVERRIDES=()
usage() { sed -n '6,12p' "$0" >&2; exit 2; }
while getopts "s:t:r:p:o:x:d:h" opt; do
  case $opt in
    s) STACK=$OPTARG ;;
    t) TEMPLATE=$OPTARG ;;
    r) REGION=$OPTARG ;;
    p) PARAMS=$OPTARG ;;
    o) OVERRIDES+=("$OPTARG") ;;
    x) EXECUTE=$OPTARG ;;
    d) REVERT=$OPTARG ;;
    *) usage ;;
  esac
done
[[ -n $STACK && -n $TEMPLATE && -n $REGION ]] || usage
[[ $EXECUTE == yes || $EXECUTE == no ]] || usage
[[ $REVERT == yes || $REVERT == no ]] || usage

cfn() { aws cloudformation "$@" --region "$REGION"; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

echo "=================== $STACK ($REGION)"

# 1) Template check
cfn validate-template --template-body "file://$TEMPLATE" >/dev/null
echo "Template OK: $TEMPLATE"

# 2) Parameters: the file first, then each -o Key=Value (replaces the same key)
if [[ -n $PARAMS ]]; then jq . "$PARAMS" > "$work/params.json"; else echo '[]' > "$work/params.json"; fi
for kv in ${OVERRIDES[@]+"${OVERRIDES[@]}"}; do
  jq --arg k "${kv%%=*}" --arg v "${kv#*=}" \
     'map(select(.ParameterKey != $k)) + [{ParameterKey: $k, ParameterValue: $v}]' \
     "$work/params.json" > "$work/next.json"
  mv "$work/next.json" "$work/params.json"
done
echo "Parameters:"
jq -r '.[] | "  \(.ParameterKey) = \(.ParameterValue)"' "$work/params.json"

# 3) New stack or existing stack?
if status=$(cfn describe-stacks --stack-name "$STACK" --query 'Stacks[0].StackStatus' --output text 2>"$work/err"); then
  :
elif grep -q 'does not exist' "$work/err"; then
  status=NONE
else
  cat "$work/err" >&2
  exit 1
fi
case $status in
  NONE | REVIEW_IN_PROGRESS) type=CREATE ;;
  *_IN_PROGRESS)
    echo "ERROR: $STACK is busy ($status). Run again when it has finished." >&2
    exit 1 ;;
  ROLLBACK_COMPLETE | ROLLBACK_FAILED | CREATE_FAILED | DELETE_FAILED | UPDATE_ROLLBACK_FAILED | IMPORT_ROLLBACK_FAILED)
    echo "ERROR: $STACK is in $status and can't be updated. Fix it in the CloudFormation console first" >&2
    echo "(ROLLBACK_COMPLETE: delete the stack; UPDATE_ROLLBACK_FAILED: Stack actions > Continue update rollback)." >&2
    exit 1 ;;
  *) type=UPDATE ;;
esac
echo "Stack status: $status (change set type $type)"

# 4) Drift check on existing stacks: shows changes made outside CloudFormation
drift_check() {
  local id result detection drift
  id=$(cfn detect-stack-drift --stack-name "$STACK" --query StackDriftDetectionId --output text) || return 1
  for _ in $(seq 1 60); do
    result=$(cfn describe-stack-drift-detection-status --stack-drift-detection-id "$id" \
               --query '[DetectionStatus,StackDriftStatus]' --output text) || return 1
    read -r detection drift <<<"$result"
    [[ $detection != DETECTION_IN_PROGRESS ]] && break
    sleep 5
  done
  echo "Drift check: $drift ($detection)"
  if [[ $drift == DRIFTED ]]; then
    cfn describe-stack-resource-drifts --stack-name "$STACK" \
      --stack-resource-drift-status-filters MODIFIED DELETED \
      --query 'StackResourceDrifts[].[LogicalResourceId,ResourceType,StackResourceDriftStatus]' --output table || return 1
    if [[ $REVERT == yes ]]; then
      echo "The drift-aware change set below puts these resources back to what Git says."
    else
      echo "A normal change set compares Git with the last deployment only, so it may leave this drift in place."
      echo "To undo it, run again with revert_drift = yes. To keep it, change Git to match."
    fi
  fi
}
if [[ $type == UPDATE ]]; then
  drift_check || echo "WARNING: the drift check could not run. Continuing."
fi

# 5) Create the change set
name="waf-amr-$(date -u +%Y%m%d-%H%M%S)"
args=(--stack-name "$STACK" --change-set-name "$name" --change-set-type "$type"
      --template-body "file://$TEMPLATE" --parameters "file://$work/params.json"
      --capabilities CAPABILITY_NAMED_IAM
      --description "${GITHUB_REPOSITORY:-local} commit ${GITHUB_SHA:-unknown} run ${GITHUB_RUN_ID:-manual}")
if [[ $type == UPDATE && $REVERT == yes ]]; then
  args+=(--deployment-mode REVERT_DRIFT)
fi
cfn create-change-set "${args[@]}" >/dev/null
echo "Creating change set $name ..."
if ! cfn wait change-set-create-complete --stack-name "$STACK" --change-set-name "$name" 2>/dev/null; then
  reason=$(cfn describe-change-set --stack-name "$STACK" --change-set-name "$name" --query StatusReason --output text)
  if [[ $reason == *"didn't contain changes"* || $reason == *"No updates are to be performed"* ]]; then
    echo "No changes: the stack already matches Git."
    cfn delete-change-set --stack-name "$STACK" --change-set-name "$name"
    exit 0
  fi
  echo "ERROR: the change set failed: $reason" >&2
  exit 1
fi

# 6) Show what will change
echo "Changes:"
cfn describe-change-set --stack-name "$STACK" --change-set-name "$name" \
  --query 'Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType,Replacement]' --output table

# 7) Execute, or stop for review
if [[ $EXECUTE != yes ]]; then
  echo "NOT executed (deploy = no). To apply it: CloudFormation console ($REGION) > Stacks > $STACK >"
  echo "Change sets > $name > Execute change set. Or run the pipeline again with deploy = yes."
  exit 0
fi
cfn execute-change-set --stack-name "$STACK" --change-set-name "$name"
echo "Executing $name ..."
if [[ $type == CREATE ]]; then waiter=stack-create-complete; else waiter=stack-update-complete; fi
if ! cfn wait "$waiter" --stack-name "$STACK"; then
  echo "ERROR: $STACK did not finish. Failed events:" >&2
  cfn describe-stack-events --stack-name "$STACK" --max-items 50 \
    --query "StackEvents[?ends_with(ResourceStatus, 'FAILED')].[Timestamp,LogicalResourceId,ResourceStatusReason]" \
    --output table >&2 || true
  exit 1
fi
echo "Deployed: $STACK ($REGION)"
cfn describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
```

### First deployment

1. **Prerequisites (once).** StackSets trusted access, and the central account registered as a StackSets delegated administrator. If you did this for the WAF StackSet, it's done.
2. **Add the files** in the layout above, fill in the `env` values and the parameter files, raise a PR and merge.
3. **Run `reader-stackset`** with deploy = no, review the change set, then execute it. The stack finishes when every account in the target OUs has the role. The central account is scanned too, so its OU must be targeted.
4. **Run `lambda`** the same way. With deploy = yes, the workflow starts the first run.
5. **Confirm the emails** within 48 hours: one for the report topic, and for `waf-amr`, one for the AWS Managed Rules topic plus one per `waf-amr-alerts` Region.
6. **Run `run-now`** to get the first full report now. The first run with state records everything it sees; NEW markers start from the next run.

### Day-to-day changes through Git

| You want to | Change in Git | Then run |
|---|---|---|
| Add a check | `checks/`, `__init__.py`, reader role, `EnabledChecks` ([Add your own check](#add-your-own-check)) | `reader-stackset` (if permissions changed), then `lambda` |
| Change a threshold | `lambda/settings.json` | `lambda` |
| Move a check off the daily run | `EnabledChecks` in `params/ops-monitor.json` | `lambda` |
| Change the time or the extra schedule | `ScheduleExpression`, `ExtraScheduleExpression`, `ExtraScheduleChecks` | `lambda` |
| Change the email address | `NotifyEmail` | `lambda`. Confirm the new emails, then unsubscribe the old address yourself: ops-monitor never removes other addresses. |
| Scan fewer Regions (faster) | `Regions` | `lambda` |
| A new account joins | Nothing. The StackSet adds the reader role, and the next run includes the account. | Nothing |

---

## Deploy with the CLI instead

From the `ops-monitor` folder, in CloudShell:

```bash
CALL_AS=DELEGATED_ADMIN        # SELF in the management account

# Reader role in every account (us-east-1 only)
aws cloudformation create-stack-set --region us-east-1 --call-as "$CALL_AS" \
  --stack-set-name ops-monitor-reader \
  --template-body file://ops-monitor-reader.yaml \
  --permission-model SERVICE_MANAGED \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameters ParameterKey=CentralAccountId,ParameterValue=<CENTRAL_ACCOUNT_ID>
aws cloudformation create-stack-instances --region us-east-1 --call-as "$CALL_AS" \
  --stack-set-name ops-monitor-reader \
  --deployment-targets OrganizationalUnitIds=r-xxxx --regions us-east-1 \
  --operation-preferences MaxConcurrentPercentage=25,FailureTolerancePercentage=10

# Lambda (in the central account)
aws cloudformation package --region us-east-1 --template-file ops-monitor.yaml \
  --s3-bucket <ARTIFACT_BUCKET> --s3-prefix ops-monitor --output-template-file ops-monitor.packaged.yaml
aws cloudformation deploy --region us-east-1 --stack-name ops-monitor \
  --template-file ops-monitor.packaged.yaml --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides NotifyEmail=team@example.com StateBucket=<ARTIFACT_BUCKET>
```

---

## If you deployed the WAF-only Lambda before

The `waf-amr-bau` Lambda from the earlier WAF README is replaced by the `waf-amr` check here. If you deployed it:

1. Deploy ops-monitor first: the reader StackSet, then the Lambda.
2. Delete the `waf-amr-bau` stack. Its email subscriptions stay and ops-monitor reuses them, because they're for the same address.
3. Update the WAF member StackSet with the current `waf-amr-member-baseline.yaml`. It no longer has the `WafAmrReader` role, so the update deletes that role in every account.

---

## Test after deploying

```bash
# The report subscription (PendingConfirmation = confirm the email)
aws sns list-subscriptions-by-topic --region us-east-1 \
  --topic-arn arn:aws:sns:us-east-1:<CENTRAL_ACCOUNT_ID>:ops-monitor-reports \
  --query "Subscriptions[].[Protocol,Endpoint,SubscriptionArn]" --output table

# A full run now, waiting for the summary (a run can take minutes; 900 s matches the Lambda timeout)
aws lambda invoke --region us-east-1 --function-name ops-monitor --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out --payload '{"source": "test"}' out.json && cat out.json

# Saved reports
aws s3 ls s3://<ARTIFACT_BUCKET>/ops-monitor/reports/ --recursive | tail -5

# Can the Lambda read a member account? (run in that account)
aws iam get-role --role-name OpsMonitorReader --query Role.Arn
```

---

## Costs and limits

- **Run time.** A Lambda run lasts at most 15 minutes. `MaxWorkers` accounts are scanned in parallel (default 8). If a run gets within 90 seconds of the limit, it stops scanning, sends the report and lists the skipped scans. To speed it up: narrow `Regions` to the Regions you use, raise `MaxWorkers`, or move a slow check to its own schedule.
- **API calls.** One run makes roughly accounts × Regions × checks small read calls. The `waf-amr` check also calls `GetMetricData`, which CloudWatch charges per metric requested.
- **Email.** SNS limits an email to 256 KB and the subject to under 100 characters. Longer reports are cut, and the full text is in S3.
- **S3.** One small state file per check, plus one text file per run under `reports/`. Add a lifecycle rule to the bucket if you want to expire old reports.
- **Other costs** (Lambda, EventBridge Scheduler, SNS email, S3) are small at one run a day.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- Role chaining limits a role session to one hour.
- IAM best practices:
  - Grant only the permissions required to perform a task.
  - Workloads should use IAM roles with temporary credentials.
- Keep workloads out of the management account (Organizations best practices).
- Service-managed StackSets deploy automatically to new accounts and don't deploy to the management account.
- EventBridge Scheduler:
  - cron expressions in a time zone (`ScheduleExpressionTimezone`);
  - `FlexibleTimeWindow` `Mode` `"OFF"`;
  - a target needs `Arn` and `RoleArn`;
  - the execution role is trusted by `scheduler.amazonaws.com`, with `aws:SourceAccount` against the confused deputy problem;
  - it needs `lambda:InvokeFunction`.
- boto3: clients are generally thread-safe, sessions are not (so each account gets its own session).
- AWS Backup:
  - `ListBackupJobs` filters by `ByCreatedAfter`; these are its job states.
  - The console's default backup window: start within 8 hours, complete within 7 days.
  - A job moves from CREATED to EXPIRED when it can't start within the start window. (An AWS re:Post article adds: or doesn't finish within the completion window.)
  - From the management account, `ByAccountId` `*` lists jobs across the organization.
- Systems Manager:
  - `DescribeInstancePatchStates` takes at most 50 node IDs.
  - What `MissingCount`, `FailedCount`, `CriticalNonCompliantCount` and `SecurityNonCompliantCount` mean, and that `Operation` is `Scan` or `Install`.
- CloudWatch Logs: `retentionInDays` isn't returned when log events never expire.
- IAM: `ListPolicies` with `Scope=Local` lists customer managed policies, with `AttachmentCount` and `PermissionsBoundaryUsageCount`.
- CloudFormation drift detection doesn't support `AWS::SNS::Subscription`, so the Lambda keeps the subscriptions.
- The AWS CLI waits 60 seconds for a response by default (`--cli-read-timeout`).

**My choices (change them freely)**

- The framework design: plugin checks, keys for NEW, inventory for added and removed, the report format, the S3 layout.
- A separate read-only reader role instead of the pipeline's admin roles. Reusing the pipeline roles is supported, as described above.
- An email every day by default (`ReportAlways`).
- 06:00 Asia/Kolkata, and the weekly IAM scan in the sample parameters.
- Every threshold and default in `settings.json`.
- What each check counts as a problem. For example, `patch-compliance` reports Critical and Security patches only by default, and it reports unmanaged running instances.
- 8 accounts in parallel, and a 90-second reserve at the end of a run.
- Listing events (failed backup jobs) once, the 8-day look back, and saving the state after the email is sent.

---

## References

**Sign-in and roles**

- Roles terms and concepts (role chaining, one-hour limit): <https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles.html>
- Security best practices in IAM (least privilege, temporary credentials): <https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html>
- Best practices for the management account: <https://docs.aws.amazon.com/organizations/latest/userguide/orgs_best-practices_mgmt-acct.html>
- Register a StackSets delegated administrator: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-delegated-admin.html>
- AWS::CloudFormation::StackSet: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudformation-stackset.html>

**Scheduling and the Lambda**

- AWS::Scheduler::Schedule: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-scheduler-schedule.html>
- Schedule Target (Arn, RoleArn, Input): <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-scheduler-schedule-target.html>
- FlexibleTimeWindow: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-scheduler-schedule-flexibletimewindow.html>
- Scheduler execution role: <https://docs.aws.amazon.com/scheduler/latest/UserGuide/setting-up.html>
- Scheduler confused deputy prevention: <https://docs.aws.amazon.com/scheduler/latest/UserGuide/cross-service-confused-deputy-prevention.html>
- boto3 clients and threads: <https://docs.aws.amazon.com/boto3/latest/guide/clients.html>
- `aws lambda invoke` (`--cli-read-timeout`): <https://docs.aws.amazon.com/cli/latest/reference/lambda/invoke.html>

**The checks**

- AWS Backup `ListBackupJobs`: <https://docs.aws.amazon.com/aws-backup/latest/devguide/API_ListBackupJobs.html>
- AWS Backup metrics (EXPIRED: job couldn't start within the start window): <https://docs.aws.amazon.com/aws-backup/latest/devguide/cloudwatch.html>
- re:Post: why is my backup job EXPIRED: <https://repost.aws/knowledge-center/backup-jobs-in-expired-status>
- AWS Backup plan options and configuration (default start and completion windows): <https://docs.aws.amazon.com/aws-backup/latest/devguide/plan-options-and-configuration.html>
- Systems Manager `DescribeInstancePatchStates`: <https://docs.aws.amazon.com/systems-manager/latest/APIReference/API_DescribeInstancePatchStates.html>
- Systems Manager `InstancePatchState`: <https://docs.aws.amazon.com/systems-manager/latest/APIReference/API_InstancePatchState.html>
- Systems Manager `DescribeInstanceInformation`: <https://docs.aws.amazon.com/systems-manager/latest/APIReference/API_DescribeInstanceInformation.html>
- CloudWatch Logs `LogGroup`: <https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_LogGroup.html>
- CloudWatch Logs `DescribeLogGroups`: <https://docs.aws.amazon.com/AmazonCloudWatchLogs/latest/APIReference/API_DescribeLogGroups.html>
- IAM `ListPolicies`: <https://docs.aws.amazon.com/IAM/latest/APIReference/API_ListPolicies.html>
- IAM `Policy` (AttachmentCount, PermissionsBoundaryUsageCount): <https://docs.aws.amazon.com/IAM/latest/APIReference/API_Policy.html>
- The `waf-amr` check's AWS sources: the References section of `README-WAF-AMR-automation.md`.

**Drift**

- Resource type support (drift detection, import): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>
- Drift-aware change sets: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/drift-aware-change-sets.html>

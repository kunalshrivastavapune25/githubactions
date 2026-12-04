# ops-monitor: sample emails

What the ops-monitor email looks like in each situation, from a quiet day to a run that couldn't check everything, and what to do about each one. This file goes with `README-ops-monitor.md` and changes nothing in it.

**How the samples were made.** Each sample is the real output of the ops-monitor code (`lambda/opsmon.py` and `lambda/checks/`, as in `README-ops-monitor.md`), run offline against simulated AWS responses. The data is made up:

- three accounts: `111111111111` security-infra (the central account, where the Lambda runs), `222222222222` prod-app and `333333333333` dev-app
- two Regions, us-east-1 and eu-west-2, and the address `cloud-ops@example.com`
- resource names, reasons, dates and run times

For each sample the code ran on a healthy day, then again the next morning after the change described. So NEW, ADDED and REMOVED show what changed overnight, as they would in your inbox.

**Shortened samples.** Sample 1 is a whole email. The others show the subject, the top of the email and the sections that matter. A line such as `[left out of this sample: backup-jobs (OK), ABOUT THIS REPORT]` marks what was cut; those parts look like the ones in sample 1.

Last checked against AWS documentation: 4 December 2026.

---

## Contents

1. [How to read the email](#how-to-read-the-email)
2. [Which sample is which](#which-sample-is-which)
3. [Normal days](#normal-days)
4. [WAF managed rule groups (`waf-amr`)](#waf-managed-rule-groups-waf-amr)
5. [Backups (`backup-jobs`)](#backups-backup-jobs)
6. [Patching (`patch-compliance`)](#patching-patch-compliance)
7. [Cost and housekeeping](#cost-and-housekeeping)
8. [When ops-monitor can't check everything](#when-ops-monitor-cant-check-everything)
9. [Emails AWS sends you](#emails-aws-sends-you)
10. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
11. [References](#references)

---

## How to read the email

**The subject** gives the result before you open the email. It starts with `[Ops Monitor]` and the date of the run, and ends in one of three ways:

| The subject ends with | Meaning |
|---|---|
| `all 5 check(s) OK, nothing needs attention` | Every check ran and found nothing |
| `3 issue(s) need attention, 2 new` | Something to look at. "new" counts the issues that weren't in the previous report |
| `no issues found, but not everything could be checked` | Nothing found, but an account, a Region or a check couldn't be read. Not an all-clear |

A run that didn't come from the daily schedule says how it started, for example `[Ops Monitor (on-demand)]`:

| Label | Started by |
|---|---|
| none | The daily schedule (06:00 Asia/Kolkata) |
| `(on-demand)` | `run-now` in the pipeline |
| `(pipeline)` | The `lambda` pipeline action, after each deployment |
| `(scheduled)` | The extra schedule (the weekly IAM check) |
| `(test)` | The test command in `README-ops-monitor.md` ("Test after deploying") |

**The body**, top to bottom:

| Part | What it tells you |
|---|---|
| `Run:` | When the run started (in `ReportUtcOffset` time), how it started, how many accounts and Regions it covered, how long it took |
| `CHECKS` | One line per check: status, number of issues and how many are new, changes since the last run |
| `COULD NOT RUN EVERYTHING` | Only when the run itself had a problem: an account it couldn't sign in to, the time limit, a mistake in the settings |
| One section per check | See below |
| `ABOUT THIS REPORT` | Whether your address is subscribed to the reports, where the full report is in S3, where the logs are |

Each check's section can have:

- **NEEDS ATTENTION**: the issues. `NEW` in front means it wasn't in the previous report; NEW lines come first. Each line starts with where it is: account ID, account name and Region. `global` means a global service (IAM); `(central)` means something in the central account's own setup, such as its email subscriptions.
- **ADDED / REMOVED SINCE LAST RUN**: things that appeared or went away since the previous run. Not problems in themselves.
- **CHANGES MADE**: what the check changed. Only `waf-amr` changes anything: it re-creates missing email subscriptions.
- **Not repeated**: events, such as failed backup jobs, are listed in one email only. After that they're only counted here.
- **COULD NOT CHECK**: accounts and Regions this check couldn't read.
- **SUMMARY**: counts, also on a good day.

| Status | Meaning |
|---|---|
| `OK` | No issues in the places it checked |
| `ATTENTION` | At least one issue |
| `INCOMPLETE` | No issues, but some of its scans failed or were skipped, or the run couldn't sign in to an account |

---

## Which sample is which

| # | What happened | The subject ends with |
|---|---|---|
| [1](#1-nothing-needs-attention) | Nothing wrong | `all 5 check(s) OK, nothing needs attention` |
| [2](#2-the-first-run-after-deployment) | First run after deployment (saved in S3, not emailed) | `3 issue(s) need attention` (pipeline run) |
| [3](#3-a-rule-group-version-is-close-to-expiry) | A pinned rule group version reached 60 days before expiry | `1 issue(s) need attention, 1 new` |
| [4](#4-the-expiry-alarm-is-missing-in-an-account-and-region) | A versioned rule group is used where the expiry alarm isn't deployed | `1 issue(s) need attention, 1 new` |
| [5](#5-rule-group-versions-changed-nothing-to-fix) | A web ACL moved to a new version; AWS set an expiry date for another | `all 5 check(s) OK, nothing needs attention` |
| [6](#6-the-aws-managed-rules-subscription-was-removed) | Someone unsubscribed from the AWS Managed Rules topic | `1 issue(s) need attention, 1 new` |
| [7](#7-the-alerts-topic-is-missing-in-a-region) | The `waf-amr-alerts` topic in one Region was deleted | `1 issue(s) need attention, 1 new` |
| [8](#8-backup-jobs-failed-expired-or-were-stopped) | Backup jobs failed, expired or were stopped | `3 issue(s) need attention, 3 new` |
| [9](#9-backup-plans-exist-but-no-job-ran) | Backup plans exist, but no job ran (optional setting) | `1 issue(s) need attention, 1 new` |
| [10](#10-patches-missing-or-failed-to-install) | Critical or Security patches missing; an install failed | `2 issue(s) need attention, 2 new` |
| [11](#11-nodes-the-patch-policies-dont-reach) | Nodes not scanned, not connected, or not managed | `4 issue(s) need attention, 4 new` |
| [12](#12-unattached-ebs-volumes) | Unattached EBS volumes | `2 issue(s) need attention, 1 new` |
| [13](#13-log-groups-that-never-expire) | Log groups that never expire | `2 issue(s) need attention, 1 new` |
| [14](#14-the-weekly-iam-check) | Unused IAM policies (weekly) | `3 issue(s) need attention, 1 new` (scheduled run) |
| [15](#15-an-account-it-cant-sign-in-to) | The run couldn't sign in to an account | `no issues found, but not everything could be checked` |
| [16](#16-one-check-is-denied-in-one-account) | One check was denied in one account | `no issues found, but not everything could be checked` |
| [17](#17-the-run-hit-the-time-limit) | The run hit the Lambda time limit | `no issues found, but not everything could be checked` |
| [18](#18-a-mistake-in-the-settings) | A typo in the settings | `no issues found, but not everything could be checked` |

---

## Normal days

### 1. Nothing needs attention

**When you get it:** most days. With `ReportAlways` = `true` (the default) this email comes every day, so a day without it is a warning in itself: look at the Lambda's logs (CloudWatch Logs, `/aws/lambda/ops-monitor`). With `ReportAlways` = `false`, a day like this sends nothing.

```text
From:    Ops Monitor <no-reply@sns.amazonaws.com>
To:      cloud-ops@example.com
Subject: [Ops Monitor] 2026-12-05: all 5 check(s) OK, nothing needs attention

[Ops Monitor] 2026-12-05: all 5 check(s) OK, nothing needs attention
====================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [OK]
Nothing needs attention.
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [OK]
Nothing needs attention.
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 4 completed
  333333333333 us-east-1, jobs created in the last 24 hours: 1 completed

----------------------------------------------------------------------
patch-compliance: Patching (Systems Manager Patch Manager)  [OK]
Nothing needs attention.
SUMMARY
  222222222222 eu-west-2: 2 managed node(s), 2 without patch problems.
  222222222222 us-east-1: 4 managed node(s), 4 without patch problems.
  333333333333 us-east-1: 1 managed node(s), 1 without patch problems.

----------------------------------------------------------------------
ebs-unattached: Unattached EBS volumes  [OK]
Nothing needs attention.

----------------------------------------------------------------------
log-retention: CloudWatch log groups that never expire  [OK]
Nothing needs attention.

----------------------------------------------------------------------
ABOUT THIS REPORT
  Email: cloud-ops@example.com - subscription confirmed
  Full report: s3://ops-artifacts-111111111111/ops-monitor/reports/2026/12/05/060000-daily.txt
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.

--
[SNS adds its own footer here, with a link to unsubscribe]
```

- **From:** the report topic's display name, `Ops Monitor`. The address is usually `no-reply@sns.amazonaws.com`; AWS suggests adding it to your mail allow list.
- **Footer:** SNS adds an unsubscribe link to every email. See [Emails AWS sends you](#emails-aws-sends-you) before anyone clicks it.
- **SUMMARY lines** show what was looked at: which SNS subscriptions are confirmed, how many backup jobs ran, how many nodes have no patch problems.
- `(on-demand)`, `(pipeline)` and `(scheduled)` runs look the same, apart from the subject and the `Run:` line.

**What to do:** nothing.

### 2. The first run after deployment

**When you get it:** you don't, by email. The first time the pipeline deploys the `lambda` stack, it starts one run (`(pipeline)`). Nobody is subscribed yet, so the run creates the subscriptions, and its report reaches no inbox: a new subscription gets nothing until it's confirmed. The report is saved in S3, and this is what it says:

```text
Subject: [Ops Monitor (pipeline)] 2026-12-03: 3 issue(s) need attention

[Ops Monitor (pipeline)] 2026-12-03: 3 issue(s) need attention
==============================================================

Run: 2026-12-03 15:42 (UTC+05:30), pipeline run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 3 issue(s)
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (3)
      (central): Confirm the AWS Notifications email sent to cloud-ops@example.com for arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts (alarm emails) within 48 hours.
      (central): Confirm the AWS Notifications email sent to cloud-ops@example.com for arn:aws:sns:us-east-1:111111111111:waf-amr-alerts (alarm emails) within 48 hours.
      (central): Confirm the AWS Notifications email sent to cloud-ops@example.com for arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet) within 48 hours.
First run with saved state: 5 item(s) recorded. From the next run, this report marks NEW issues and lists what was added or removed.
CHANGES MADE (3)
  - Created the email subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts (alarm emails).
  - Created the email subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts (alarm emails).
  - Created the email subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: created, waiting for confirmation (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: created, waiting for confirmation (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: created, waiting for confirmation (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [OK]
Nothing needs attention.
First run with saved state. From the next run, this report marks NEW issues.
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 4 completed
  333333333333 us-east-1, jobs created in the last 24 hours: 1 completed

----------------------------------------------------------------------
patch-compliance: Patching (Systems Manager Patch Manager)  [OK]
Nothing needs attention.
First run with saved state. From the next run, this report marks NEW issues.
SUMMARY
  222222222222 eu-west-2: 2 managed node(s), 2 without patch problems.
  222222222222 us-east-1: 4 managed node(s), 4 without patch problems.
  333333333333 us-east-1: 1 managed node(s), 1 without patch problems.

----------------------------------------------------------------------
ebs-unattached: Unattached EBS volumes  [OK]
Nothing needs attention.
First run with saved state. From the next run, this report marks NEW issues.

----------------------------------------------------------------------
log-retention: CloudWatch log groups that never expire  [OK]
Nothing needs attention.
First run with saved state. From the next run, this report marks NEW issues.

----------------------------------------------------------------------
ABOUT THIS REPORT
  Email: cloud-ops@example.com - subscription created now: confirm the AWS Notifications email, then reports arrive
  Full report: s3://ops-artifacts-111111111111/ops-monitor/reports/2026/12/03/154200-pipeline.txt
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.
```

- `waf-amr` created three email subscriptions (CHANGES MADE) and lists each one as an issue until it's confirmed.
- "First run with saved state" means the run recorded what it saw. From the next run, the email marks NEW issues, and for `waf-amr` also lists what was added or removed.

**What to do:** confirm the emails from AWS Notifications within 48 hours: one for the report topic, one for the AWS Managed Rules topic, and one for `waf-amr-alerts` in each Region of `alert_regions`. Then run `run-now`: that report is the first one you receive. You see the "First run" note again only when a check you added runs for the first time.

---

## WAF managed rule groups (`waf-amr`)

### 3. A rule group version is close to expiry

**When you get it:** in the first daily report after a `DaysToExpiry` metric reaches 60 days or fewer (`expiry_warn_days`). Here, `AWSManagedRulesCommonRuleSet` `Version_1.12` is pinned by the CloudFront web ACL `cf-shop-web`.

```text
Subject: [Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 1 issue(s) (1 new)
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (1)
  NEW 222222222222 prod-app us-east-1: AWS/AWSManagedRulesCommonRuleSet Version_1.12 (CLOUDFRONT) expires in 60 days. Pinned by: cf-shop-web. Move pinned web ACLs to a newer version (Firewall Manager web ACLs: in the Firewall Manager policy).
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:**

- Move each web ACL named after `Pinned by:` to a newer version before the date. For a Firewall Manager web ACL (`FMManagedWebACLV2-…`), change the version in the Firewall Manager policy, not in the web ACL.
- If the line says `Not pinned by any web ACL here` instead, no web ACL in that account and Region names the version. It's most likely in use as the rule group's default version, so there is nothing to change in your web ACLs.
- If nothing is done: once the version expires, AWS WAF evaluates the web ACL with the rule group's default version, and blocks updates to the web ACL that don't move it off the expired version.
- The issue comes back every morning while the metric shows 60 days or fewer. It's NEW only the first time.
- The expiry alarm sends its own email for the same version ([Expiry alarm emails](#expiry-alarm-emails)).

### 4. The expiry alarm is missing in an account and Region

**When you get it:** a web ACL starts using a versioned rule group in an account or Region where the `waf-amr-member-baseline` StackSet hasn't put the alarm: the Region isn't in `WAF_REGIONS`, the account's OU isn't in `TargetOuIds`, or the stack instance failed. Here, dev-app added `AWSManagedRulesCommonRuleSet` `Version_1.14` to a web ACL in eu-west-2. The ADDED line shows that change.

```text
Subject: [Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 1 issue(s) (1 new); since last run: 1 added, 0 removed
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (1)
  NEW 333333333333 dev-app eu-west-2: The expiry alarm waf-amr-DaysToExpiry is missing, but versioned rule groups are in use here. Add this account and Region to the waf-amr-member-baseline StackSet.
ADDED SINCE LAST RUN (1)
  + 333333333333 dev-app eu-west-2: rule group AWS/AWSManagedRulesCommonRuleSet Version_1.14 in use (REGIONAL, 1 web ACL(s))
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 5.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** add the Region to `WAF_REGIONS` (and to `alert_regions`), or the account's OU to `TargetOuIds`, then run `central-alerts`, `member-stackset` and ops-monitor's `lambda` (`README-WAF-AMR-automation.md`, C8). If both are already there, look at the StackSet's stack instance for that account and Region. Until the alarm exists, nothing alarms there when a version gets close to expiry; this daily check still reports it, at 60 days.

### 5. Rule group versions changed, nothing to fix

**When you get it:** a web ACL moved to another version, or AWS scheduled the expiry of a version you use: AWS WAF then starts a `DaysToExpiry` countdown metric for it. The status stays OK and the subject says nothing needs attention, but the section lists the changes. Here, `cf-shop-web` moved from `Version_1.12` to `Version_1.14`, and AWS scheduled the expiry of Bot Control `Version_3.0`.

```text
Subject: [Ops Monitor] 2026-12-05: all 5 check(s) OK, nothing needs attention

[Ops Monitor] 2026-12-05: all 5 check(s) OK, nothing needs attention
====================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues; since last run: 2 added, 1 removed
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [OK]
Nothing needs attention.
ADDED SINCE LAST RUN (2)
  + 222222222222 prod-app eu-west-2: DaysToExpiry metric for AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (REGIONAL)
  + 222222222222 prod-app us-east-1: rule group AWS/AWSManagedRulesCommonRuleSet Version_1.14 in use (CLOUDFRONT, 1 web ACL(s))
REMOVED SINCE LAST RUN (1)
  - 222222222222 prod-app us-east-1: rule group AWS/AWSManagedRulesCommonRuleSet Version_1.12 in use (CLOUDFRONT, 1 web ACL(s))
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** nothing now. A new `DaysToExpiry` metric is an early warning: that version now has an expiry date, and sample 3 follows when 60 days are left. If a version change wasn't planned, ask the web ACL's owner.

### 6. The AWS Managed Rules subscription was removed

**When you get it:** the address is no longer subscribed to the AWS Managed Rules topic. Usually someone clicked the unsubscribe link in one of its emails, or an earlier subscription was never confirmed and SNS deleted it after 48 hours. The run subscribes the address again:

```text
Subject: [Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 1 issue(s) (1 new)
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (1)
  NEW (central): Confirm the AWS Notifications email sent to cloud-ops@example.com for arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet) within 48 hours.
CHANGES MADE (1)
  - Created the email subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: created, waiting for confirmation (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** confirm the email from AWS Notifications within 48 hours. Until then, each report lists the subscription as `not confirmed yet`. After 48 hours SNS deletes it, and the next run creates it again with a new confirmation email. For a team mailing list, confirm it in a way that needs an AWS sign-in to unsubscribe ([Subscription confirmations](#subscription-confirmations)).

### 7. The alerts topic is missing in a Region

**When you get it:** the `waf-amr-alerts` topic doesn't exist in one of the `alert_regions` in `settings.json`. It was deleted, or the Region was added to the settings before the topic was deployed there.

```text
Subject: [Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 1 issue(s) (1 new)
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (1)
  NEW (central): The alerts topic arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts does not exist. Deploy waf-amr-central-alerts in eu-west-2, or remove eu-west-2 from alert_regions in settings.json.
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: TOPIC MISSING (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: confirmed (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 4.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** run the `central-alerts` action of the WAF pipeline, which puts the topic in every Region of `WAF_REGIONS` (add the Region there if it's missing), or remove the Region from `alert_regions` (`README-WAF-AMR-automation.md`, C8). Until the topic is back, the expiry alarms in that Region have nowhere to send their emails.

---

## Backups (`backup-jobs`)

### 8. Backup jobs failed, expired or were stopped

**When you get it:** an AWS Backup job ended as FAILED, EXPIRED, ABORTED or PARTIAL since the last email. The check reads the jobs of the last 8 days (`lookback_days`), so a job that was still running at one email and failed later is in the next one. Each job is listed once. Here:

- the RDS job created the night before last was still running at yesterday's email and failed later, so it's in today's email;
- last night, the EFS backup expired and one EBS backup was stopped;
- a dev-app job that failed the night before last was in yesterday's email, so today it's only counted under `Not repeated`.

```text
Subject: [Ops Monitor] 2026-12-05: 3 issue(s) need attention, 3 new

[Ops Monitor] 2026-12-05: 3 issue(s) need attention, 3 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  ATTENTION   backup-jobs       AWS Backup jobs: 3 issue(s) (3 new)
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK)]

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [ATTENTION]
NEEDS ATTENTION (3)
  NEW 222222222222 prod-app eu-west-2: ABORTED: EBS shop-02-data, created 2026-12-04 19:30 UTC.
  NEW 222222222222 prod-app eu-west-2: EXPIRED: EFS shop-media, created 2026-12-04 19:30 UTC.
  NEW 222222222222 prod-app eu-west-2: FAILED: RDS orders-db, created 2026-12-03 19:30 UTC. The DB instance was not in the available state.
Not repeated: 1 item(s) already listed in an earlier email.
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 1 aborted, 2 completed, 1 expired
  333333333333 us-east-1, jobs created in the last 24 hours: 1 completed

----------------------------------------------------------------------
[left out of this sample: patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:**

- **FAILED:** the text after the date is the reason AWS Backup gave. Fix it, then start an on-demand backup if the next window is too far away.
- **EXPIRED:** the job didn't start within its start window, or didn't finish within its completion window. Check what else runs in that window, or widen it in the backup plan.
- **ABORTED:** someone or something stopped the job.
- Job times are in UTC; the `Run:` line is in your time zone.
- The SUMMARY counts the jobs created in the last 24 hours, completed ones too.

### 9. Backup plans exist, but no job ran

**When you get it:** only with `report_no_jobs` = `true` in `settings.json` (off by default). A Region has backup plans, but no backup jobs at all in the last 24 hours. For example, the resources lost the tag the plan selects them by. Leave the setting off if some plans run only weekly.

```text
Subject: [Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 1 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 12 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  ATTENTION   backup-jobs       AWS Backup jobs: 1 issue(s) (1 new)
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK)]

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [ATTENTION]
NEEDS ATTENTION (1)
  NEW 333333333333 dev-app us-east-1: No backup jobs in the last 24 hours, but 1 backup plan(s) exist here.
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 4 completed

----------------------------------------------------------------------
[left out of this sample: patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** check the backup plan's rules and resource assignments in that account and Region.

---

## Patching (`patch-compliance`)

### 10. Patches missing or failed to install

**When you get it:** Patch Manager reports Critical or Security patches not installed on a node (`report_missing` = `critical-security`), or patches that failed to install (`report_failed`).

```text
Subject: [Ops Monitor] 2026-12-05: 2 issue(s) need attention, 2 new

[Ops Monitor] 2026-12-05: 2 issue(s) need attention, 2 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          backup-jobs       AWS Backup jobs: no issues
  ATTENTION   patch-compliance  Patching (Systems Manager Patch Manager): 2 issue(s) (2 new)
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK), backup-jobs (OK)]

----------------------------------------------------------------------
patch-compliance: Patching (Systems Manager Patch Manager)  [ATTENTION]
NEEDS ATTENTION (2)
  NEW 222222222222 prod-app us-east-1: i-0c4e7a1b2d3f40522 (web-02, Linux): not installed: 2 Critical, 1 Security patch(es).
  NEW 222222222222 prod-app us-east-1: i-0f19d3b6a8c2e7031 (batch-01, Linux): 1 patch(es) failed to install.
SUMMARY
  222222222222 eu-west-2: 2 managed node(s), 2 without patch problems.
  222222222222 us-east-1: 4 managed node(s), 2 without patch problems.
  333333333333 us-east-1: 1 managed node(s), 1 without patch problems.

----------------------------------------------------------------------
[left out of this sample: ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:**

- **not installed:** your patch policies install on their own schedule, so this is expected until the node's next install window. If that window has passed, check the policy's last run in Systems Manager.
- **failed to install:** look at the node's last patch operation in Patch Manager for the reason.
- The line comes back every morning until the node is compliant. It's NEW only the first time.

### 11. Nodes the patch policies don't reach

**When you get it:** a node had no patch scan or install for 7 days (`max_report_age_days`), has no patch data at all, or its SSM Agent lost its connection; or a running EC2 instance isn't managed by Systems Manager.

```text
Subject: [Ops Monitor] 2026-12-05: 4 issue(s) need attention, 4 new

[Ops Monitor] 2026-12-05: 4 issue(s) need attention, 4 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          backup-jobs       AWS Backup jobs: no issues
  ATTENTION   patch-compliance  Patching (Systems Manager Patch Manager): 4 issue(s) (4 new)
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK), backup-jobs (OK)]

----------------------------------------------------------------------
patch-compliance: Patching (Systems Manager Patch Manager)  [ATTENTION]
NEEDS ATTENTION (4)
  NEW 222222222222 prod-app eu-west-2: i-0d6a9c3e1f5b72856 (shop-02, Linux): Systems Manager agent connection lost.
  NEW 222222222222 prod-app us-east-1: i-03c5e7a9b1d2f4608 (reporting-01): running, but not managed by Systems Manager, so no patch policy can patch it.
  NEW 222222222222 prod-app us-east-1: i-07b2e5c8d1a4f6093 (win-app-01, Windows): last patch scan was on 2026-11-26 (9 days ago).
  NEW 333333333333 dev-app us-east-1: i-0a9b8c7d6e5f40312 (dev-web-02, Linux): no patch data (never scanned or patched).
SUMMARY
  222222222222 eu-west-2: 2 managed node(s), 1 without patch problems.
  222222222222 us-east-1: 4 managed node(s), 3 without patch problems.
  333333333333 us-east-1: 2 managed node(s), 1 without patch problems.

----------------------------------------------------------------------
[left out of this sample: ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:**

- **last patch scan was on …:** the patch policy isn't running on the node. Check the node's tags against the policy's targets.
- **no patch data:** the node was never scanned. A node launched in the last day may simply not have had its first scan yet.
- **agent connection lost:** the SSM Agent can't reach Systems Manager. Check that the instance is healthy, the agent is running, and it has a network path to Systems Manager.
- **not managed by Systems Manager:** the instance isn't registered with Systems Manager, so no patch policy can reach it. Check the SSM Agent and the instance's IAM permissions for Systems Manager.

---

## Cost and housekeeping

### 12. Unattached EBS volumes

**When you get it:** an EBS volume older than 7 days (`min_age_days`) isn't attached to any instance. Here, a 200 GiB volume stayed behind in prod-app after its instance was terminated, next to one that has been unattached for a while. A new 8 GiB volume, 2 days old, isn't listed yet.

```text
Subject: [Ops Monitor] 2026-12-05: 2 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 2 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  ATTENTION   ebs-unattached    Unattached EBS volumes: 2 issue(s) (1 new)
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK), backup-jobs (OK), patch-compliance (OK)]

----------------------------------------------------------------------
ebs-unattached: Unattached EBS volumes  [ATTENTION]
NEEDS ATTENTION (2)
  NEW 222222222222 prod-app eu-west-2: vol-0b9c8d7e6f5a41234 (shop-01-data): 200 GiB gp3, not attached, created 2026-06-15 (172 days ago).
      333333333333 dev-app us-east-1: vol-0a1b2c3d4e5f60789 (old-data): 100 GiB gp3, not attached, created 2026-10-21 (44 days ago).
SUMMARY
  222222222222 eu-west-2: 1 unattached volume(s), 200 GiB in total.
  333333333333 us-east-1: 1 unattached volume(s), 100 GiB in total.

----------------------------------------------------------------------
[left out of this sample: log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** find the owner, take a snapshot if the data matters, and delete the volume. The date is when the volume was created: EC2 doesn't record when a volume was detached, so an old volume detached yesterday is NEW with an old date.

### 13. Log groups that never expire

**When you get it:** a CloudWatch log group has no retention period, so it keeps its events forever, and it holds 1 GiB or more (`min_stored_gib`). Here, `/ecs/payments-worker` grew past 1 GiB overnight. The SUMMARY counts all log groups that never expire, small ones too.

```text
Subject: [Ops Monitor] 2026-12-05: 2 issue(s) need attention, 1 new

[Ops Monitor] 2026-12-05: 2 issue(s) need attention, 1 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  ATTENTION   log-retention     CloudWatch log groups that never expire: 2 issue(s) (1 new)

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK), backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK)]

----------------------------------------------------------------------
log-retention: CloudWatch log groups that never expire  [ATTENTION]
NEEDS ATTENTION (2)
  NEW 222222222222 prod-app eu-west-2: /ecs/payments-worker: never expires, 1.3 GiB stored.
      111111111111 security-infra us-east-1: /aws/lambda/legacy-export: never expires, 2.4 GiB stored.
SUMMARY
  111111111111 us-east-1: 2 log group(s) never expire; 1 of them hold 1 GiB or more (2.4 GiB together).
  222222222222 eu-west-2: 1 log group(s) never expire; 1 of them hold 1 GiB or more (1.3 GiB together).

----------------------------------------------------------------------
[left out of this sample: ABOUT THIS REPORT]
```

**What to do:** set a retention period that fits your logging policy, on the log group or in the template that creates it.

### 14. The weekly IAM check

**When you get it:** Mondays at 07:00, from the extra schedule in `params/ops-monitor.json`, which runs only `iam-unused-policies`. It lists customer managed policies older than 30 days (`min_age_days`) that are attached to nothing and aren't used as a permissions boundary. NEW means the policy wasn't on last week's list.

```text
Subject: [Ops Monitor (scheduled)] 2026-12-07: 3 issue(s) need attention, 1 new

[Ops Monitor (scheduled)] 2026-12-07: 3 issue(s) need attention, 1 new
======================================================================

Run: 2026-12-07 07:00 (UTC+05:30), scheduled run, 3 account(s), 2 Region(s), 2 s.

CHECKS
  ATTENTION   iam-unused-policies  Customer managed IAM policies that nothing uses: 3 issue(s) (1 new)

----------------------------------------------------------------------
iam-unused-policies: Customer managed IAM policies that nothing uses  [ATTENTION]
NEEDS ATTENTION (3)
  NEW 222222222222 prod-app global: ci-deploy-old: attached to nothing and not used as a permissions boundary (created 2026-09-10).
      222222222222 prod-app global: legacy-s3-read: attached to nothing and not used as a permissions boundary (created 2025-03-02).
      333333333333 dev-app global: test-policy-1: attached to nothing and not used as a permissions boundary (created 2026-05-20).
SUMMARY
  111111111111: 1 customer managed policies, 0 unused.
  222222222222: 4 customer managed policies, 2 unused.
  333333333333: 3 customer managed policies, 1 unused.

----------------------------------------------------------------------
ABOUT THIS REPORT
  Email: cloud-ops@example.com - subscription confirmed
  Full report: s3://ops-artifacts-111111111111/ops-monitor/reports/2026/12/07/070000-scheduled.txt
  Logs: CloudWatch Logs > /aws/lambda/ops-monitor. Settings: lambda/settings.json in Git.
```

**What to do:** check with the owner, then delete the policy or leave it. IAM is global, so the Region shows as `global`.

---

## When ops-monitor can't check everything

### 15. An account it can't sign in to

**When you get it:** the `OpsMonitorReader` role can't be assumed in an account, or can't list its Regions. The account may be new and the reader StackSet hasn't reached it yet, the role was deleted or changed, or an organization policy blocks it.

```text
Subject: [Ops Monitor] 2026-12-05: no issues found, but not everything could be checked

[Ops Monitor] 2026-12-05: no issues found, but not everything could be checked
======================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 8 s.

CHECKS
  INCOMPLETE  waf-amr           AWS WAF managed rule groups: no issues; 1 place(s) could not be checked
  INCOMPLETE  backup-jobs       AWS Backup jobs: no issues; 1 place(s) could not be checked
  INCOMPLETE  patch-compliance  Patching (Systems Manager Patch Manager): no issues; 1 place(s) could not be checked
  INCOMPLETE  ebs-unattached    Unattached EBS volumes: no issues; 1 place(s) could not be checked
  INCOMPLETE  log-retention     CloudWatch log groups that never expire: no issues; 1 place(s) could not be checked

COULD NOT RUN EVERYTHING
  - 333333333333 (dev-app): cannot sign in with OpsMonitorReader or list its Regions (AccessDenied)

----------------------------------------------------------------------
[left out of this sample: waf-amr (INCOMPLETE)]

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [INCOMPLETE]
Nothing needs attention.
COULD NOT CHECK (1)
  - 333333333333: not checked, because the run could not sign in to this account
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 4 completed

----------------------------------------------------------------------
[left out of this sample: patch-compliance (INCOMPLETE), ebs-unattached (INCOMPLETE), log-retention (INCOMPLETE), ABOUT THIS REPORT]
```

**What to do:** check the `ops-monitor-reader` StackSet instance for that account. Every check shows INCOMPLETE and lists the account under COULD NOT CHECK; this sample shows the `backup-jobs` section only, and the others look the same. What the run knew about that account is kept, so nothing shows as REMOVED today, or as NEW when the account is back.

### 16. One check is denied in one account

**When you get it:** the reader role signs in, but one call is refused. An SCP may deny it, or the role in that account is older than the check (its StackSet instance didn't update).

```text
Subject: [Ops Monitor] 2026-12-05: no issues found, but not everything could be checked

[Ops Monitor] 2026-12-05: no issues found, but not everything could be checked
======================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 11 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  INCOMPLETE  backup-jobs       AWS Backup jobs: no issues; 2 place(s) could not be checked
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK)]

----------------------------------------------------------------------
backup-jobs: AWS Backup jobs  [INCOMPLETE]
Nothing needs attention.
COULD NOT CHECK (2)
  - 333333333333 eu-west-2: scan failed (AccessDeniedException)
  - 333333333333 us-east-1: scan failed (AccessDeniedException)
SUMMARY
  222222222222 eu-west-2, jobs created in the last 24 hours: 4 completed

----------------------------------------------------------------------
[left out of this sample: patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** check the `ops-monitor-reader` StackSet instance for that account, compare its role with `ops-monitor-reader.yaml`, and look for an SCP on the account's OU that denies the action.

### 17. The run hit the time limit

**When you get it:** a run got within 90 seconds of the Lambda's 15-minute limit, so it stopped scanning and sent what it had. In real life this comes with many accounts and Regions; this sample forces it with slow scans and one account at a time (`MaxWorkers` = 1). The check sections are left out here: none of them has issues.

```text
Subject: [Ops Monitor] 2026-12-05: no issues found, but not everything could be checked

[Ops Monitor] 2026-12-05: no issues found, but not everything could be checked
======================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 849 s.

CHECKS
  INCOMPLETE  waf-amr           AWS WAF managed rule groups: no issues; 2 scan(s) skipped (time limit)
  INCOMPLETE  backup-jobs       AWS Backup jobs: no issues; 4 scan(s) skipped (time limit)
  INCOMPLETE  patch-compliance  Patching (Systems Manager Patch Manager): no issues; 4 scan(s) skipped (time limit)
  INCOMPLETE  ebs-unattached    Unattached EBS volumes: no issues; 4 scan(s) skipped (time limit)
  INCOMPLETE  log-retention     CloudWatch log groups that never expire: no issues; 4 scan(s) skipped (time limit)

COULD NOT RUN EVERYTHING
  - The run reached the Lambda time limit and skipped some scans. Narrow REGIONS, raise MAX_WORKERS, or give some checks their own schedule.

----------------------------------------------------------------------
[left out of this sample: waf-amr (INCOMPLETE), backup-jobs (INCOMPLETE), patch-compliance (INCOMPLETE), ebs-unattached (INCOMPLETE), log-retention (INCOMPLETE), ABOUT THIS REPORT]
```

**What to do:** set `Regions` to the Regions you use, raise `MaxWorkers`, or move a slow check to its own schedule. Skipped scans don't make anything show as REMOVED, and what the run knew from them is kept for the next run.

### 18. A mistake in the settings

**When you get it:** `settings.json` has a setting that a check doesn't know (here `min_age_day` instead of `min_age_days`), or `EnabledChecks` names a check that doesn't exist (here `backup-job`). The run goes on: a wrong setting is ignored and the default applies; an unknown check doesn't run, so `backup-jobs` is missing from CHECKS.

```text
Subject: [Ops Monitor] 2026-12-05: no issues found, but not everything could be checked

[Ops Monitor] 2026-12-05: no issues found, but not everything could be checked
======================================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 10 s.

CHECKS
  OK          waf-amr           AWS WAF managed rule groups: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

COULD NOT RUN EVERYTHING
  - Unknown check 'backup-job'. Known checks: backup-jobs, ebs-unattached, iam-unused-policies, log-retention, patch-compliance, waf-amr.
  - Unknown setting 'min_age_day' for check ebs-unattached (ignored).

----------------------------------------------------------------------
[left out of this sample: waf-amr (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

**What to do:** fix the name in Git and run the `lambda` action. The message lists the checks that exist.

---

## Emails AWS sends you

These come from AWS itself, so they have no samples here.

### Subscription confirmations

- **From:** sender name "AWS Notifications", always, whatever the topic's display name. The address is usually `no-reply@sns.amazonaws.com`.
- **When:** one for each subscription ops-monitor creates. That's one per topic after the first deployment (sample 2), then one each time a removed subscription is created again (sample 6).
- **Deadline:** SNS deletes a subscription that isn't confirmed within 48 hours. ops-monitor then creates it again on its next run, which sends a new confirmation email.
- **Team mailing lists:** every SNS email has an unsubscribe link, and one click removes the list's address for everyone on the list. Spam filters that open links can do the same. AWS's fix is to confirm the subscription so that unsubscribing needs an AWS sign-in: don't click the confirmation link; copy it, and confirm in the SNS console (Subscriptions, select the pending one, **Confirm subscription**, paste the link). The CLI way is `aws sns confirm-subscription` with the token from the link and `--authenticate-on-unsubscribe true`. Only the topic owner and the subscription owner can then unsubscribe it.

### When someone unsubscribes from the reports

1. The unsubscribe link removes the address at once. Everyone on that address gets an unsubscribe confirmation from AWS Notifications.
2. The next morning, ops-monitor subscribes the address again and sends that morning's report, but the report doesn't reach you: the new subscription is waiting for confirmation. You get a confirmation email instead.
3. Once you confirm, the next report arrives as usual. The report you missed is in S3 under `ops-monitor/reports/`.

### AWS Managed Rules notifications

- **From:** the AWS-owned topic `aws-managed-waf-rule-notifications` in us-east-1. ops-monitor keeps your address subscribed to it (sample 6).
- **Content:** AWS documents that each notification has a subject, a message and message attributes. Its example announces a new version: the subject reads "New version available for rule group AWSManagedRulesCommonRuleSet", and the attributes are `managed_rule_group` and `major_version`. `filter_mode: in-use` in `settings.json` filters on `managed_rule_group`.
- **Deployments that affect your protections,** such as a change of the default version: one notice ahead of the deployment and another when it starts.
- **Release candidates and new static versions:** the notice may come only after the deployment has started, or even after it has finished.
- **Urgent (exception) deployments:** a notice as far ahead as AWS can, and another at the start.

### Expiry alarm emails

- **From:** the `waf-amr-alerts` topic in the alarm's Region. The sender name is its display name, "WAF AMR alerts".
- **When:** the alarm `waf-amr-DaysToExpiry` in each account and Region watches every rule group version there. Each version is a separate contributor, and CloudWatch sends a separate notification for each contributor that reaches 60 days or fewer. So one email per version, per account and Region.
- **Content:** the alarm's name and new state, a short reason, and the contributor's attributes (for this alarm: `Vendor`, `ManagedRuleGroup` and `Version`). AWS documents these fields for the notification, not the exact email layout.
- No email arrives when a version goes back to OK: the alarm has no OK action.
- It can arrive before or after the ops-monitor report that shows the same version (sample 3). Only the report names the web ACLs that pin it.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- **SNS emails:** the topic's display name is the sender name; confirmation and unsubscribe confirmation emails always use "AWS Notifications"; the sender address is usually `no-reply@sns.amazonaws.com`, which AWS suggests allow-listing.
- **SNS subscriptions:** every email has an unsubscribe link, which on a mailing list removes the whole list; confirming with authentication (console, or `--authenticate-on-unsubscribe true`) prevents that; unconfirmed subscriptions are deleted after 48 hours.
- **AWS Managed Rules notifications:** contents, the example subject and attributes, and when they are sent.
- **DaysToExpiry:** AWS WAF starts the countdown metric once a version's expiry is scheduled, and only for rule groups you use. After expiry, AWS WAF uses the default version and blocks web ACL updates that don't move off the expired version.
- **Metrics Insights alarms with GROUP BY:** SNS notifications are sent per contributor, with a short reason and the contributor's attributes.
- **AWS Backup:** the console's default backup window is start within 8 hours and complete within 7 days, which is why `backup-jobs` reads 8 days of jobs.
- **Checks:** the AWS Backup job states, Patch Manager fields, and the EBS, CloudWatch Logs and IAM fields the checks read (sources in `README-ops-monitor.md`).

**My choices**

- Everything in the report: its layout and wording, the subject lines, the statuses, NEW / ADDED / REMOVED, what counts as an issue, and the default thresholds (as in `README-ops-monitor.md`).
- Listing each backup failure once, the 8-day look back, and saving the state after the email is sent.
- The 18 situations, the made-up data, and shortening the samples.
- The "What to do" notes are my suggestions, except where they repeat AWS behaviour listed above.

---

## References

- Amazon SNS, SetTopicAttributes (`DisplayName` is the email sender name; confirmations use "AWS Notifications"): https://docs.aws.amazon.com/sns/latest/api/API_SetTopicAttributes.html
- Amazon SNS, email subscription setup and management (unconfirmed subscriptions deleted after 48 hours): https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html
- What's New, May 2023: unconfirmed SNS subscriptions deleted after 48 hours: https://aws.amazon.com/about-aws/whats-new/2023/05/amazon-sns-automatic-deletion-unconfirmed-subscriptions
- AWS Knowledge Center, keep mailing list recipients from unsubscribing everyone (authenticated unsubscribe): https://aws.amazon.com/premiumsupport/knowledge-center/prevent-unsubscribe-all-sns-topic/
- AWS Knowledge Center, not receiving SNS email notifications (allow-list `no-reply@sns.amazonaws.com`): https://aws.amazon.com/premiumsupport/knowledge-center/sns-topic-email-notifications/
- AWS WAF, notifications for AWS Managed Rules deployments: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-notifications.html
- AWS WAF, exception deployments for AWS Managed Rules: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-exceptions.html
- AWS WAF, getting notified of new versions and updates: https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html
- AWS WAF, version life cycle for managed rule groups (countdown metric, what happens at expiry): https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-lifecycle.html
- AWS WAF, version expiration for managed rule groups: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html
- AWS WAF, tracking a rule group's version expiration (`DaysToExpiry` only for rule groups in use): https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html
- AWS Backup, backup plan options and configuration (default start and completion windows): https://docs.aws.amazon.com/aws-backup/latest/devguide/plan-options-and-configuration.html
- Amazon CloudWatch, alarm actions (contributor-level SNS notifications for Metrics Insights alarms): https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-actions.html
- AWS Cloud Operations Blog, getting per-resource alarm notifications with Amazon CloudWatch: https://aws.amazon.com/blogs/mt/getting-per-resource-alarm-notifications-with-amazon-cloudwatch/

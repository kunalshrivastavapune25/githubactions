# AWS WAF managed rules and ops-monitor: the complete guide

This is the one README for everything:

- **AWS WAF managed rule groups (AMR)** in your Firewall Manager policies: who is told about new versions, who is warned before a version expires, and how the setup gets into CloudFormation. You change things in the console first, then export them with IaC generator, as agreed with the client. AWS doesn't support drift detection on Firewall Manager policies.
- **ops-monitor**: one Lambda that runs daily checks across every account and emails one report. The checks are AWS WAF managed rules, AWS Backup jobs, patching, unattached EBS volumes and log retention.
- **The StackSets** that put a read-only role and the metric links in every account.
- **The Git pipeline** that deploys ops-monitor.

**Two files.** This README has the steps, in the order to follow. `waf-amr-ops-monitor.zip` has all the code in your repository's folder layout: Lambda code, templates, parameter files, scripts and the workflow. The zip also holds this README as `README.md`. It replaces every earlier README: `README-WAF-AMR-automation.md`, `README-WAF-AMR-console-first.md`, `README-ops-monitor.md` and `README-ops-monitor-deployment.md`.

Everything was tested offline against simulated AWS responses, and every sample below is real output of those tests. None of it has run against a real AWS account yet. The samples come from a made-up test organization that uses us-east-1 and eu-west-2. Your Regions are us-east-1 and eu-west-1, and the files are set for those.

Last checked against AWS documentation: 5 December 2026.

---

## The order

| Step | What | Where | Email | Schedule |
|---|---|---|---|---|
| [0](#step-0-prepare) | Prepare: your values, unzip, edit three values | Laptop | | |
| [1](#step-1-find-every-aws-managed-rule-group) | Find every AWS managed rule group in your Firewall Manager policies | Central account | | |
| [2](#step-2-subscribe-the-team-email) | Subscribe the team email to new-version and alarm notifications | Central account | | |
| [3](#step-3-share-every-accounts-metrics-with-the-central-account) | Share every account's metrics with the central account (a StackSet) | Central and StackSets accounts | | |
| [4](#step-4-create-the-expiry-alarm) | Create the expiry alarm | Central account | | |
| [5](#step-5-export-the-waf-setup-with-iac-generator) | Export the WAF setup with IaC generator, put it in Git, import it into stacks | Central account, GitHub | | |
| [6](#step-6-deploy-ops-monitor-from-the-console) | Deploy ops-monitor from the console (the reader-role StackSet, then the Lambda) | StackSets and central accounts | Off | Off |
| [7](#step-7-test-ops-monitor-in-the-console) | Test ops-monitor in the console, one check at a time | Central account | Off | Off |
| [8](#step-8-move-ops-monitor-to-git) | Move ops-monitor to Git: the pipeline takes over the same stacks | GitHub | Off | Off |
| [9](#step-9-turn-on-the-email) | Turn on the ops-monitor email | GitHub, SNS console | **On** | Off |
| [10](#step-10-turn-on-the-schedule) | Turn on the daily schedule | GitHub | On | **On** |
| [Day to day](#day-to-day) | After every console change, sync the IaC; read the daily email | | | |

Steps 1 to 5 set up the WAF side, and Steps 6 to 10 deploy ops-monitor. Do them in this order. ops-monitor's WAF check then finds a complete WAF setup to check.

---

## Contents

1. [How it all fits together](#how-it-all-fits-together)
2. [Step 0. Prepare](#step-0-prepare)
3. [Step 1. Find every AWS managed rule group](#step-1-find-every-aws-managed-rule-group)
4. [Step 2. Subscribe the team email](#step-2-subscribe-the-team-email)
5. [Step 3. Share every account's metrics with the central account](#step-3-share-every-accounts-metrics-with-the-central-account)
6. [Step 4. Create the expiry alarm](#step-4-create-the-expiry-alarm)
7. [Step 5. Export the WAF setup with IaC generator](#step-5-export-the-waf-setup-with-iac-generator)
8. [Step 6. Deploy ops-monitor from the console](#step-6-deploy-ops-monitor-from-the-console)
9. [Step 7. Test ops-monitor in the console](#step-7-test-ops-monitor-in-the-console)
10. [Step 8. Move ops-monitor to Git](#step-8-move-ops-monitor-to-git)
11. [Step 9. Turn on the email](#step-9-turn-on-the-email)
12. [Step 10. Turn on the schedule](#step-10-turn-on-the-schedule)
13. [Day to day](#day-to-day)
14. [Reference](#reference)

---

## How it all fits together

```text
 MEMBER ACCOUNTS                               CENTRAL ACCOUNT (security_infra, Firewall Manager administrator)
 ───────────────                               ──────────────────────────────────────────────────────────────
 FMManagedWebACLV2-... web ACLs  ◄── created ── Firewall Manager WAF policies (you change them in the console)
   use AWS managed rule groups                    │ exported by IaC generator (Step 5) to Git
   publish DaysToExpiry metrics ── links ───────► monitoring sink (Step 3) ──► waf-amr-DaysToExpiry alarm (Step 4)
   (links: a StackSet, Step 3)                                                     │
                                                 waf-amr-alerts topic (Step 2) ◄───┘ ──► team email (expiry)
                                                 AWS Managed Rules topic (AWS-owned, us-east-1) ──► team email
                                                                                       (new versions, Step 2)
 OpsMonitorReader role ◄── signs in, read-only ── ops-monitor Lambda (Steps 6-10), daily at 06:00 IST
   (a StackSet, Step 6)                             └──► ops-monitor-reports topic ──► team email (daily report)
```

### What lives where

**Central account** = the Firewall Manager administrator account (`security_infra`), us-east-1 for ops-monitor. **Alarm Regions** = us-east-1 (CloudFront) plus every Region with a Firewall Manager WAF policy for Regional resources. Step 1 gives you the list.

| Resource | Account | Region | Created in | In IaC as |
|---|---|---|---|---|
| Firewall Manager WAF policies | Central | Each policy's Region (CloudFront: us-east-1, "Global" in the console) | Already exist; changed in the console | `AWS::FMS::Policy`, exported in Step 5 |
| `FMManagedWebACLV2-...` web ACLs | Members | As the policy | Firewall Manager | Not exported; the policy is their IaC |
| Email subscription to the AWS Managed Rules topic | Central | us-east-1 only | Step 2a | `AWS::SNS::Subscription`, exported in Step 5 |
| `waf-amr-alerts` topic and its email subscription | Central | Each alarm Region | Step 2b | Exported in Step 5 |
| Monitoring sink | Central | Each alarm Region | Step 3a | `AWS::Oam::Sink`, exported in Step 5 |
| Links that share metrics with the sink | Members | Each alarm Region | Step 3b, a StackSet | The StackSet's stacks (already IaC) |
| `waf-amr-DaysToExpiry` alarm | Central | Each alarm Region | Step 4 | `AWS::CloudWatch::Alarm`, exported in Step 5 |
| `OpsMonitorReader` role | Every account | Global (IAM) | Step 6b: the `ops-monitor-reader-stackset` stack creates a StackSet | `ops-monitor/ops-monitor-reader*.yaml` |
| `ops-monitor` Lambda, its role, the report topic, the schedules | Central | us-east-1 | Step 6e: the `ops-monitor` stack | `ops-monitor/ops-monitor.yaml` |

### Six facts that shape the design

1. **One subscription covers every AWS managed rule group.** Every versioned AWS Managed Rules group publishes to the same AWS-owned SNS topic, `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`, and AWS says to subscribe in us-east-1. One confirmed email subscription with no filter covers every policy, including rule groups added later. AWS Marketplace rule groups have their own topics.
2. **The version lives in the Firewall Manager policy.** Firewall Manager puts the policy's rule groups into each account's `FMManagedWebACLV2-...` web ACL as "first" and "last" rule groups. Change a version in the policy ("Enable versioning", then the version), not in the web ACL. With versioning off, the policy uses the default version, which AWS updates. A pinned version stays until you change it. When it expires, AWS moves it to the default version.
3. **`DaysToExpiry` is in the accounts that use the version**, the member accounts, not the Firewall Manager administrator account. To have one alarm per Region in the central account, the member accounts share their metrics with it through **CloudWatch cross-account observability** (Step 3). In a monitoring account, Metrics Insights alarms also watch the source accounts' metrics.
4. **IaC generator exports only resources that no stack manages.** You export each resource once and import it into a stack. After a console change, you sync it with the re-import procedure in [Day to day](#after-every-console-change-keep-the-iac-in-sync).
5. **CloudFormation can't detect drift on Firewall Manager policies or SNS subscriptions.** Both support import, but not drift detection. That is why changes are made in the console and exported, and why ops-monitor's WAF check records each policy's versions and a fingerprint of its settings every day. Any change shows in the next email.
6. **No SNS topic policy is needed.** The alarm and its topic are in the same account, and a new topic's default access policy lets the owner publish. That matters because IaC generator can't export topic policies.

### How an ops-monitor run works

1. **Accounts.** It lists every active account from AWS Organizations, except the management account.
2. **Sign-in, two hops.** The Lambda's own role, `ops-monitor-lambda`, assumes `OpsMonitorReader` in each account, the central account included. That role can only read, and only `ops-monitor-lambda` in the central account can assume it. So a bug in a check can't change anything in another account.
3. **Scans.** Each check runs per account and Region, with 8 accounts in parallel. All accounts share one boto3 Session, so the memory a run needs (about 100 MB) doesn't grow with the number of accounts. A failing scan shows under COULD NOT CHECK; it never stops the others.
4. **Compare.** It compares the results with the previous run's state in S3, so the email marks what is NEW and lists what was added or removed.
5. **Report.** It sends one email through SNS, every day, also when nothing is wrong. The same text goes to S3 and CloudWatch Logs, and the Lambda returns it.

---

## Step 0. Prepare

### 0a. Fill in your values

| What | Example | Used in |
|---|---|---|
| **Central account**: the Firewall Manager administrator (`security_infra`) | `111111111111` | everywhere |
| **Alarm Regions**: us-east-1, plus every Region with a Regional Firewall Manager WAF policy | `us-east-1`, `eu-west-1` | 0d, 2b, 3, 4, 5 |
| **StackSets account**: the management account (IMS), or a StackSets delegated administrator | `390403857119` | 3b, 6b, 8 |
| **CallAs**: `SELF` in the management account, `DELEGATED_ADMIN` in a delegated administrator account | `SELF` | 0d, 6b |
| **Target OUs**: the root ID (`r-...`) for every account, or OU IDs (`ou-...`). Include the central account's OU. | `r-ab12` | 0d, 3b, 6b |
| **Code bucket**: a new S3 bucket in the central account, us-east-1, for the Lambda code, its saved state and the reports | `ops-monitor-111111111111` | 6, 8 |
| **Template bucket**: any S3 bucket in the StackSets account, us-east-1 | `stackset-templates-999999999999` | 6b, 8 |
| **Team email**: a distribution list, not a person | `cloud-ops@example.com` | 2, 9 |
| **Pipeline values**: the OIDC account and role name your other GitHub pipelines use | | 8c |

### 0b. Check the prerequisites (once)

- **StackSets with AWS Organizations.** Trusted access is on, and the StackSets account is registered as a delegated administrator (or you use the management account). If your other StackSets work, this is done.
- **Listing the accounts.** ops-monitor calls Organizations `ListAccounts`. AWS allows that only in the management account or in a delegated administrator account. A Firewall Manager default administrator is registered as a delegated administrator for Firewall Manager automatically, so `security_infra` qualifies.
- **Your access.** Administrator access in the central account, the StackSets account, and, for Step 3b, the account that creates the link StackSet.
- **Python 3 on your laptop** for Step 6c. If you don't have it, use AWS CloudShell; it has Python 3 and boto3.

### 0c. Unzip the package

Unzip `waf-amr-ops-monitor.zip`. You get the folder `waf-amr-ops-monitor/`, laid out as your repository will be:

```text
waf-amr-ops-monitor/
├── .github/
│   └── workflows/
│       └── ops-monitor-deploy.yml
├── ops-monitor/
│   ├── lambda/
│   │   ├── checks/
│   │   │   ├── __init__.py
│   │   │   ├── backup_jobs.py
│   │   │   ├── ebs_unattached.py
│   │   │   ├── iam_unused_policies.py
│   │   │   ├── log_retention.py
│   │   │   ├── patch_compliance.py
│   │   │   └── waf_amr.py
│   │   ├── opsmon.py
│   │   └── settings.json
│   ├── params/
│   │   ├── ops-monitor-reader-stackset.json
│   │   └── ops-monitor.json
│   ├── build_lambda_zip.py
│   ├── ops-monitor-reader-stackset.yaml
│   ├── ops-monitor-reader.yaml
│   └── ops-monitor.yaml
├── pipeline/
│   └── cfn-changeset.sh
├── waf-amr/
│   ├── cfn/
│   │   └── waf-amr-console-reference.yaml
│   ├── iac-generator/        (empty: your exports go here)
│   └── scripts/
│       ├── amr-inventory.py
│       └── iac-export.py
└── README.md
```

### 0d. Edit three values before you start

1. **`ops-monitor/lambda/settings.json`**: the WAF check's Regions. `alert_regions` (where you create `waf-amr-alerts` in Step 2b) and `fms_regions` (where your Firewall Manager WAF policies are) are set to us-east-1 and eu-west-1. Change them only if you have policies in other Regions. The rest is ready for this approach: report only (`auto_subscribe` false), one central alarm per Region (`alarm_mode` central), and the Firewall Manager policies read every day.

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

2. **`ops-monitor/params/ops-monitor-reader-stackset.json`**: set `TargetOuIds` to your root ID or OUs; it has the placeholder `r-xxxx`. `CallAs` is `SELF`, for the management account. Use `DELEGATED_ADMIN` only from a StackSets delegated administrator account.
3. **`ops-monitor/params/ops-monitor.json`**: nothing to change now. `Regions` is `us-east-1,eu-west-1`; add any other Region you use. `NotifyEmail` stays empty and `ScheduleState` stays `DISABLED` until Steps 9 and 10.

---

## Step 1. Find every AWS managed rule group

**Console**, in the central account:

1. Open **AWS WAF & Shield → AWS Firewall Manager → Security policies**, and choose the Region (**Global** for CloudFront policies).
2. Open each AWS WAF policy. In its rules, under **First rule groups** and **Last rule groups**, note each AWS managed rule group and its version. A rule group without "Enable versioning" uses the default version.
3. Repeat for every Region.

**Script**: the same in all Regions at once. It only reads. Upload the zip to **AWS CloudShell** in the central account (**Actions → Upload file**), then:

```bash
unzip -q waf-amr-ops-monitor.zip && cd waf-amr-ops-monitor
python3 waf-amr/scripts/amr-inventory.py --regions us-east-1 eu-west-1 --email cloud-ops@example.com --csv amr-inventory.csv
```

Sample output, with two policies and the team address already subscribed:

```text
$ python3 waf-amr/scripts/amr-inventory.py --regions us-east-1 eu-west-2 --email cloud-ops@example.com
REGION     WHERE       NAME             PLACE  RULE GROUP                            VERSION       TOPIC
eu-west-2  FMS policy  shop-regional    first  AWS/AWSManagedRulesCommonRuleSet      Default       T1
eu-west-2  FMS policy  shop-regional    last   AWS/AWSManagedRulesBotControlRuleSet  Version_3.0   T1
us-east-1  FMS policy  shop-cloudfront  first  AWS/AWSManagedRulesCommonRuleSet      Version_1.12  T1

TOPICS
  T1  arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications
      cloud-ops@example.com: confirmed
      used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet

2 Firewall Manager policy(ies), 3 managed rule group use(s), 1 topic(s), 0 without a confirmed subscription for cloud-ops@example.com.

```

How to read it:

- There is one row per managed rule group in each policy. **PLACE** is first or last rule group. **VERSION** `Default` means versioning is off.
- **TOPIC** groups the rule groups by SNS topic. All AWS Managed Rules groups share one topic (T1). `none (not versioned)` means there is nothing to subscribe to.
- Under each topic is the email's subscription: **confirmed**, **pending confirmation** or **missing**. Anything not confirmed is Step 2.
- `--web-acls` also lists the central account's own web ACLs. Web ACLs in member accounts that Firewall Manager doesn't manage appear in ops-monitor's first report.

---

## Step 2. Subscribe the team email

### 2a. The AWS Managed Rules topic (us-east-1, once)

This email tells you about new versions and upcoming expiries of every AWS managed rule group.

1. In the central account, switch to **US East (N. Virginia)**. Open **Amazon SNS → Subscriptions → Create subscription**.
2. **Topic ARN**: type `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`. It is AWS's topic, so it isn't in your list.
3. **Protocol**: Email. **Endpoint**: the team address. Leave **Subscription filter policy** off.
4. Choose **Create subscription**, then [confirm it with authentication](#confirm-every-subscription-with-authentication).

### 2b. The alerts topic (each alarm Region)

The expiry alarm (Step 4) emails through this topic.

1. In the central account and the alarm Region, open **Amazon SNS → Topics → Create topic**.
2. **Type**: Standard. **Name**: `waf-amr-alerts`. **Display name**: `WAF AMR alerts`.
3. Leave **Access policy** at the default (Basic: only the topic owner can publish). The alarm is in the same account, so that is enough.
4. Choose **Create topic**, then **Create subscription**: protocol Email, endpoint the team address. Confirm it with authentication.
5. Repeat in every alarm Region.

### Confirm every subscription with authentication

Every SNS email has an unsubscribe link. Anyone who clicks it, or a mail scanner that opens links, removes the subscription for the whole team. Confirm it this way, so that unsubscribing needs AWS credentials:

1. In the **AWS Notification - Subscription Confirmation** email (from `no-reply@sns.amazonaws.com`), **copy** the **Confirm subscription** link. Don't open it.
2. In the SNS console, in the subscription's Region, choose **Subscriptions**, select the pending subscription and choose **Confirm subscription**. Paste the link and confirm.

SNS deletes unconfirmed subscriptions after 48 hours. If the email doesn't arrive, select the subscription and choose **Request confirmation**, and ask your mail admin to allow `no-reply@sns.amazonaws.com`.

**Check:** run the Step 1 script again. Every topic shows **confirmed**.

---

## Step 3. Share every account's metrics with the central account

### 3a. Make the central account a monitoring account (each alarm Region)

1. In the central account and Region, open **CloudWatch → Settings**. Under **Monitoring account configuration**, choose **Configure**.
2. **Select data**: at least **Metrics**.
3. **List source accounts**: your organization ID (`o-...`), or OU paths in the format `o-a1b2c3d4e5/r-f6g7h8i9j0example/ou-def0-awsbbbb/` (it must end with `/`). Choose **Configure**. This creates the sink and its policy.
4. Still in **Settings**, choose **Resources to link accounts → AWS organization → Download CloudFormation template**. Do it now: once the first account is linked, the template can't be downloaded any more. Save it in your repository as `waf-amr/cfn/oam-link-<region>.yaml`, for example `oam-link-us-east-1.yaml`.

### 3b. Link the member accounts (a StackSet, each alarm Region)

1. Sign in to the organization's management account, or your StackSets delegated administrator account. In the alarm Region, open **CloudFormation → StackSets → Create StackSet**.
2. Choose **Template is ready → Upload a template file**, and upload the template from 3a. Name the StackSet `oam-link-<region>`.
3. **Deploy new stacks** to your target OUs. If the central account is in one of them, leave it out (**Account filter type**: Difference, with its account ID): it's the monitoring account.
4. **Specify regions**: only this template's Region.
5. Submit, and wait until every stack instance is **CREATE_COMPLETE**.

With automatic deployment on (the console's default for service-managed StackSets), new accounts in those OUs are linked too. A member account can share with up to five monitoring accounts, so an existing observability account doesn't stop this one.

---

## Step 4. Create the expiry alarm

In each alarm Region:

1. In the central account, open **CloudWatch → Alarms → All alarms → Create alarm → Select metric**.
2. Choose **Multi source query**, switch to **Editor**, paste this query, choose **Run**, then **Select metric**:

   ```sql
   SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC
   ```

3. **Period**: 5 minutes. **Conditions**: Static, **Lower/Equal**, than **60**.
4. **Additional configuration**: **Datapoints to alarm** 1 out of 1. **Missing data treatment**: Treat missing data as good (not breaching threshold).
5. Choose **Next**. Under **Notification**, for **In alarm**, select the existing SNS topic `waf-amr-alerts`. Choose **Next**.
6. **Name**: `waf-amr-DaysToExpiry`. **Description**, for example: "An AWS WAF managed rule group version used in this organization expires in 60 days or less. Change the version in the Firewall Manager policy, then sync its IaC." Choose **Next**, then **Create alarm**.

Each rule group version, across every linked account, is a separate contributor. The alarm goes into ALARM as soon as one version has 60 days or fewer left. New versions are picked up automatically.

**If you can't use cross-account observability** (Step 3), skip Steps 3 and 4 and set `alarm_mode` to `off` in `settings.json`. ops-monitor's daily email then warns at 60 days on its own.

---

## Step 5. Export the WAF setup with IaC generator

Export in each alarm Region. us-east-1 also has the CloudFront policies and the AWS Managed Rules subscription. Confirm every subscription (Step 2) before you export.

### 5a. Console

1. In the central account and Region, open **CloudFormation → IaC generator**.
2. Choose **Start a new scan → Scan specific resources**. Select these types, then **Start scan**: `AWS::FMS::Policy`, `AWS::SNS::Topic`, `AWS::SNS::Subscription`, `AWS::CloudWatch::Alarm`, `AWS::Oam::Sink`.
3. When the scan is complete, choose **Templates → Create template → Start from a new template**. **Template name**: `waf-amr-<region>`. **Deletion policy**: Retain. **Update replace policy**: Retain. Choose **Next**.
4. **Add scanned resources**: select the Firewall Manager WAF policies, the `waf-amr-alerts` topic and its subscription, the AWS Managed Rules subscription (us-east-1 only), the `waf-amr-DaysToExpiry` alarm and the sink. Choose **Next**.
5. **Add related resources**: add nothing else. Choose **Next**, then **Create template**.
6. On the **Template definition** tab, switch to YAML, and download it.

### 5b. Script (the same, one command per Region)

In CloudShell, in the `waf-amr-ops-monitor` folder. The script changes none of your resources.

```text
$ python3 waf-amr/scripts/iac-export.py --region us-east-1 --out waf-amr-us-east-1.yaml
Started partial scan arn:aws:cloudformation:us-east-1:111111111111:resourceScan/0a699f15-489c-43ca-a3ef-3e6ecfa5da01
Exporting FmsPolicyShopCloudfront: AWS::FMS::Policy Id=6f1e2d3c-4b5a-4968-8776-a5b4c3d2e1f0
Exporting AlertsTopic: AWS::SNS::Topic TopicArn=arn:aws:sns:us-east-1:111111111111:waf-amr-alerts
Exporting AlertsSubscription: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:111111111111:waf-amr-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e02
Exporting AmrSubscription: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e01
Exporting ExpiryAlarm: AWS::CloudWatch::Alarm AlarmName=waf-amr-DaysToExpiry
Exporting MonitoringSink: AWS::Oam::Sink Arn=arn:aws:oam:us-east-1:111111111111:sink/5d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b10
Wrote waf-amr-us-east-1.yaml (6 resource(s)) and waf-amr-us-east-1.import.json (--resources-to-import).
Review the template, put it in Git, then import it into a stack.

```

It also writes `waf-amr-us-east-1.import.json`, which you need only for an import with the AWS CLI:

```json
[
  {
    "ResourceType": "AWS::FMS::Policy",
    "LogicalResourceId": "FmsPolicyShopCloudfront",
    "ResourceIdentifier": {
      "Id": "6f1e2d3c-4b5a-4968-8776-a5b4c3d2e1f0"
    }
  },
  {
    "ResourceType": "AWS::SNS::Topic",
    "LogicalResourceId": "AlertsTopic",
    "ResourceIdentifier": {
      "TopicArn": "arn:aws:sns:us-east-1:111111111111:waf-amr-alerts"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AlertsSubscription",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:111111111111:waf-amr-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e02"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AmrSubscription",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e01"
    }
  },
  {
    "ResourceType": "AWS::CloudWatch::Alarm",
    "LogicalResourceId": "ExpiryAlarm",
    "ResourceIdentifier": {
      "AlarmName": "waf-amr-DaysToExpiry"
    }
  },
  {
    "ResourceType": "AWS::Oam::Sink",
    "LogicalResourceId": "MonitoringSink",
    "ResourceIdentifier": {
      "Arn": "arn:aws:oam:us-east-1:111111111111:sink/5d4c3b2a-1f0e-4d9c-8b7a-6f5e4d3c2b10"
    }
  }
]

```

Options:

- `--scan-id` reuses a finished scan. Scans count against a daily quota.
- `--replace` overwrites an earlier generated template of the same name.
- `--no-policies` leaves the policies out.
- `--topic-name` and `--alarm-name` are for names other than the ones above.

### 5c. Review, commit and import

Review before the pull request:

- Every resource has `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`.
- Each policy's `ManagedServiceData` shows the versions from Step 1.
- Any **Warning** line, from the script or in the console, is a write-only property that IaC generator can't read. Fill it in from the console or `aws fms get-policy`.
- If the scan didn't list a resource, for example the subscription to AWS's topic, copy its definition from `waf-amr/cfn/waf-amr-console-reference.yaml` and add it with its identifier. `aws sns list-subscriptions` gives the ARN.

Commit the exports as `waf-amr/iac-generator/waf-amr-<region>.yaml`, with their `.import.json` files, and the link templates from 3a as `waf-amr/cfn/oam-link-<region>.yaml`. Raise a pull request and merge it.

**Import into a stack**, once per Region, after the merge:

- **Console:** IaC generator → **Templates** → `waf-amr-<region>` → **Template definition** → **Import to stack**. Stack name: `waf-amr-<region>`. Review, then **Import resources**.
- **CLI:**

  ```bash
  aws cloudformation create-change-set --region us-east-1 --stack-name waf-amr-us-east-1 \
    --change-set-name import-1 --change-set-type IMPORT \
    --template-body file://waf-amr-us-east-1.yaml --resources-to-import file://waf-amr-us-east-1.import.json
  aws cloudformation wait change-set-create-complete --region us-east-1 \
    --stack-name waf-amr-us-east-1 --change-set-name import-1
  aws cloudformation execute-change-set --region us-east-1 --stack-name waf-amr-us-east-1 --change-set-name import-1
  ```

An import only adopts resources: it creates, deletes and changes nothing, and it doesn't check that the template matches them. Run **Stack actions → Detect drift** afterwards. That covers the topic, alarm and sink; ops-monitor watches the policies and subscriptions (fact 5). A resource can be in only one stack per Region.

### Your own web ACLs

Web ACLs that you manage yourself (not `FMManagedWebACLV2-...`) export the same way in their own account: follow 5a with the type `AWS::WAFv2::WebACL`. Don't export Firewall Manager's web ACLs: Firewall Manager creates and updates them from the policy.

---

## Step 6. Deploy ops-monitor from the console

The order: the code bucket, the reader role in every account, the Lambda zip, then the Lambda stack.

**Use CloudFormation → Stacks for both templates. Never create a StackSet by hand.**

- `ops-monitor-reader-stackset.yaml` is a stack in the StackSets account, and that stack creates the StackSet for you.
- `ops-monitor.yaml`, the Lambda, is a stack in the central account only. Deploying it to other accounts, as a StackSet, fails with "Parameter 'CodeS3Bucket' must match pattern".
- `ops-monitor-reader.yaml` is only uploaded to S3.

### 6a. Create the code bucket (central account)

1. In the central account, choose **US East (N. Virginia)** and open **Amazon S3 → Buckets → Create bucket**.
2. **Bucket type**: General purpose. **Bucket name**: your code bucket, for example `ops-monitor-111111111111`.
3. Keep the defaults: **ACLs disabled**, **Block all public access** on, encryption **SSE-S3**. Choose **Create bucket**.

### 6b. Put the reader role in every account (StackSets account)

You create a **stack**, and the stack creates the StackSet `ops-monitor-reader`. Don't create the StackSet on the StackSets page, because Git takes over this stack in Step 8.

1. Sign in to the StackSets account (IMS, the management account), us-east-1.
2. **Upload the member template.** In **Amazon S3**, open your template bucket and create the folder `ops-monitor`. Upload `ops-monitor/ops-monitor-reader.yaml` into it, open the uploaded file and copy its **Object URL**.
3. Open **CloudFormation**, choose **Stacks** in the left menu (not StackSets), then **Create stack → With new resources (standard)**. Choose **Choose an existing template → Upload a template file**, choose `ops-monitor/ops-monitor-reader-stackset.yaml`, then **Next**. The description shown starts with "Creates the StackSet ops-monitor-reader"; if it doesn't, you picked the wrong file.
4. **Stack name**: `ops-monitor-reader-stackset`. Type it exactly: the pipeline uses this name.
5. **Parameters**, in three groups:

| Parameter | Enter | Notes |
|---|---|---|
| **Where the reader role goes** | | |
| `TargetOuIds` | your OUs, the same as in the params file (0d) | Include the central account's OU. |
| `CallAs` | `SELF` | `DELEGATED_ADMIN` only from a StackSets delegated administrator account. |
| **Who may use it** | | |
| `CentralAccountId` | your central account ID | From Step 8 the workflow sets it. |
| `LambdaRoleName` | keep the default `ops-monitor-lambda` | Must match `LambdaRoleName` in the ops-monitor stack. |
| `ReaderRoleName` | keep the default `OpsMonitorReader` |  |
| **Member template and extra policies** | | |
| `MemberTemplateUrl` | the Object URL from step 2 | From Step 8 the workflow uploads the file and sets it. |
| `ExtraManagedPolicyArns` | (leave empty) | Optional extra read-only policies, such as `SecurityAudit`. |

6. Choose **Next**. Keep the defaults on **Configure stack options**, and choose **Next**. On **Review and create**, choose **Submit**. If the console asks you to acknowledge **Capabilities**, tick the box.
7. Wait for **CREATE_COMPLETE**. The stack waits until the role is in every account, 25% of the accounts at a time, so this takes minutes to an hour.

**Check:**

- In **CloudFormation → StackSets → ops-monitor-reader → Stack instances**, every account shows **CURRENT**: one row per account, in us-east-1 only.
- In one member account, **IAM → Roles** lists `OpsMonitorReader`.
- The central account has the role too.

### 6c. Build the Lambda zip

The zip must have `opsmon.py`, `settings.json` and `checks/` at its top. The script builds exactly that. It is the same script the pipeline runs. Run it on your laptop (Python 3), or in CloudShell, from the `waf-amr-ops-monitor` folder, **after** you edited `settings.json` (0d):

```bash
python3 ops-monitor/build_lambda_zip.py
```

```text
Wrote ops-monitor-lambda.zip: 9 files (checks/__init__.py, checks/backup_jobs.py, checks/ebs_unattached.py, checks/iam_unused_policies.py, checks/log_retention.py, checks/patch_compliance.py, checks/waf_amr.py, opsmon.py, settings.json)
S3 key the pipeline would use: ops-monitor/ops-monitor-lambda-abeb3f660fed7e8a.zip
```

The second line is the S3 key the pipeline would use for these exact files. Use it in 6d. If the files in Git are the same, the first Git deploy then finds no code change.

**Without Python:** open `ops-monitor/lambda`, select `opsmon.py`, `settings.json` and the `checks` folder, and right-click:

- **Windows:** **Send to → Compressed (zipped) folder**. Don't use `Compress-Archive` in Windows PowerShell 5.1: it writes backslashes in folder names, and Lambda then can't find `checks/`.
- **Mac:** **Compress 3 Items**.

Name the zip `ops-monitor-lambda-v1.zip`.

### 6d. Upload the zip (central account)

In **Amazon S3**, open your code bucket, create the folder `ops-monitor`, and upload the zip into it. If you used the script, rename the file to the name it printed before you upload, for example `ops-monitor-lambda-` followed by the 16 characters, `.zip`. In CloudShell, one command does it: `aws s3 cp ops-monitor-lambda.zip s3://<code bucket>/<the printed key>`.

### 6e. Create the ops-monitor stack (central account)

1. In the central account, us-east-1, open **CloudFormation**, choose **Stacks** in the left menu (not StackSets), then **Create stack → With new resources (standard)**. Upload `ops-monitor/ops-monitor.yaml`, then choose **Next**. The description shown starts with "ops-monitor Lambda".
2. **Stack name**: `ops-monitor`. Type it exactly.
3. **Parameters**, in groups. These values match `ops-monitor/params/ops-monitor.json`, so Git finds nothing to change in Step 8. Two of them differ from the console's defaults; the table says so.

| Parameter | Enter | Notes |
|---|---|---|
| **Lambda code (the zip in S3)** | | |
| `CodeS3Bucket` | your code bucket, for example `ops-monitor-111111111111` | From Step 8 the workflow sets it (`ARTIFACT_BUCKET`). |
| `CodeS3Key` | the key you uploaded in 6d | For example the key the script printed. From Step 8 the workflow sets it. |
| **Rollout switches: change these step by step** | | |
| `NotifyEmail` | (leave empty) | Empty until Step 9: nobody is subscribed and nothing is emailed. |
| `ScheduleState` | `DISABLED` | No automatic runs until Step 10. |
| **What to check** | | |
| `EnabledChecks` | `waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention` |  |
| `Regions` | `us-east-1,eu-west-1` | The Regions every check scans. Add any other Region you use, here and in the params file. Type this: the console's default is `ALL`. |
| `AccountIds` | (leave empty) | Empty = every active account. |
| `IncludeManagementAccount` | keep the default `false` |  |
| **Report** | | |
| `StateBucket` | the same code bucket, for example `ops-monitor-111111111111` | State and reports go under `ops-monitor/`. From Step 8 the workflow sets it. |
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
| `MemorySize` | `1024` |  |

4. Choose **Next**. Under **Capabilities**, tick the box that acknowledges IAM resources with custom names (the role `ops-monitor-lambda`). Choose **Next**, then **Submit**. It takes a minute or two.

**Check:**

| Where | What you should see |
|---|---|
| **Lambda** console, function `ops-monitor` | Runtime Python 3.13, handler `opsmon.handler`, timeout 15 min. In **Configuration → Environment variables**, `NOTIFY_EMAIL` is empty. |
| **Amazon EventBridge → Scheduler → Schedules** | `ops-monitor-daily` and `ops-monitor-extra`, both **Disabled** |
| **Amazon SNS → Topics → ops-monitor-reports** | No subscriptions |

---

## Step 7. Test ops-monitor in the console

Nothing runs on a schedule and nothing is emailed yet. Every test is a **test event** in the Lambda console. The console runs the Lambda synchronously and shows its response: a summary, plus the whole report as `"report"`, one item per line.

### How to run a test event

1. Open the **Lambda** console and the function `ops-monitor`.
2. Open the **Test** tab and choose **Create new event**. Enter an **Event name**, keep **Event sharing settings** at Private, and paste the JSON into **Event JSON**.
3. Choose **Save**, then **Test**.
4. Read **Executing function: succeeded → Details**. The response is first, then the last 4 KB of the **Log output**. For the whole log, open **Monitor → View CloudWatch logs** and search for `Report text`.

Every event below has `"email": false`, so nothing is ever sent and the saved state isn't changed. Replace `333333333333` with a member account ID, and `111111111111` with your central account ID.

**Tests that cover every account (3 to 5) take longer than a browser waits.** The console then shows "Calling the invoke API action failed with this message: Failed to fetch", while the run itself goes on. Run them in **CloudShell** instead (central account, us-east-1). Paste this once:

```bash
run() {
  aws lambda invoke --region us-east-1 --function-name ops-monitor --cli-read-timeout 0 \
    --cli-binary-format raw-in-base64-out --payload "$1" out.json || return 1
  if jq -e '.errorMessage' out.json > /dev/null; then jq . out.json; return 1; fi
  jq '{subject, report_sent, accounts, checks, errors, duration_s, peak_memory_mb}' out.json
  jq -r '.report[]' out.json
}
```

Then use one line per event, for example `run '{"source": "console-test", "checks": ["ebs-unattached"], "email": false}'`. It waits for the run and prints the summary and the whole report. In the console, you can instead choose **Invocation type: Asynchronous**, and read the result with **CloudWatch Logs Live Tail** or in the newest log stream (`Report text:`).

### The test events, in order

**1. `one-account-ebs`**: one simple check, one member account. This proves that the zip, the Lambda role and the sign-in work.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["333333333333"], "email": false}
```

**2. `central-account`**: the same check in the central account, which needs its own reader role.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "accounts": ["111111111111"], "email": false}
```

**3. `all-accounts-ebs`**: every account. This proves that the Lambda can list the accounts and that every account has the role.

```json
{"source": "console-test", "checks": ["ebs-unattached"], "email": false}
```

**4. One event per check**, every account:

```json
{"source": "console-test", "checks": ["waf-amr"], "email": false}
```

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
{"source": "console-test", "checks": ["iam-unused-policies"], "email": false}
```

**5. `daily-set`**: all the daily checks, as the schedule will run them. This shows how long a real run takes.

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
  "duration_s": 1,
  "peak_memory_mb": 22,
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
- The report has no **COULD NOT CHECK** section. Until Step 9, `waf-amr` lists one expected item: "NOTIFY_EMAIL is not set, so the SNS subscriptions were not checked".
- For test 5, the **Duration** (`duration_s` in CloudShell) is well below 900,000 ms (15 minutes). If it's over 10 minutes, set `Regions` to the Regions you use, or raise `MaxWorkers`.
- `peak_memory_mb` is far below `MemorySize` (1024). More accounts don't raise it; the log line "Scanned … peak memory so far …" after each account shows that.

### If a test fails

| What you see | Why | Fix |
|---|---|---|
| Console: "Calling the invoke API action failed with this message: Failed to fetch" | The browser stopped waiting for a long run; the run goes on | Read the run's log (**Monitor → View CloudWatch logs**, `Report text:`), and run long tests in CloudShell |
| `Unable to import module 'opsmon'`, or `No module named 'checks'` | The zip has a folder at the top, or backslashes in folder names | Build it with the script (6c), upload it under a new name, change `CodeS3Key` (below) |
| `Could not list accounts or sign in to the hub role: AccessDeniedException` | The central account isn't the management account or a delegated administrator | Run ops-monitor in the Firewall Manager administrator account, or set `AccountIds` |
| An account in `"errors"`: "cannot sign in with OpsMonitorReader or list its Regions (AccessDenied)" | That account has no reader role, or the role trusts another account or role name | Check its stack instance (6b). Is its OU in `TargetOuIds`? Is `LambdaRoleName` the same in both stacks? |
| `Task timed out after 900.00 seconds` | Too many accounts × Regions for one run | Narrow `Regions`, raise `MaxWorkers` to 16, or move a check to the extra schedule |
| `Runtime.OutOfMemory`, or the log's `REPORT` line shows **Max Memory Used** equal to **Memory Size** | Code from before 5 December 2026 kept one boto3 Session per account (about 25 MB each), so 512 MB ran out after about 16 accounts | Build this zip's code, upload it under a new name, and update the stack with this template: new `CodeS3Key`, `MemorySize` 1024 ([earlier READMEs](#if-you-deployed-something-from-the-earlier-readmes)) |
| `Could not read the saved state ...` | `StateBucket` is wrong, or a bucket policy or KMS key blocks the role | Use the code bucket from 6a, with SSE-S3 |
| `waf-amr`: "cannot read the Firewall Manager policies in ..." | The central account isn't the Firewall Manager administrator | Run ops-monitor there, or set `fms_regions` to `[]` |

### To change the code or settings during Step 7

1. Build the zip again (6c) and upload it under its new name (6d).
2. In **CloudFormation → Stacks → ops-monitor**, choose **Update → Use existing template**, then **Next**.
3. Change only `CodeS3Key`. Choose **Next**, tick the IAM acknowledgement, and choose **Update stack**.

Don't edit the code in the Lambda console's editor. The next stack update replaces it.

---

## Step 8. Move ops-monitor to Git

From here on, the pipeline deploys both ops-monitor stacks. It updates the stacks that the console created, and creates nothing new.

### 8a. Put the files in your repository

Copy the whole `waf-amr-ops-monitor` folder into your repository: the repository that already holds your other GitHub pipelines, so that its sign-in role already trusts it. Leave out any zip you built. In the GitHub web UI, use **Add file → Upload files**: drag the folders in, commit to a new branch, and open a pull request. The workflow must be at `.github/workflows/ops-monitor-deploy.yml`.

### 8b. Check the parameter files

`ops-monitor/params/ops-monitor.json` must hold the values you entered in 6e. Don't add `CodeS3Bucket`, `CodeS3Key` or `StateBucket`: the workflow sets them.

```json
[
  {"ParameterKey": "NotifyEmail", "ParameterValue": ""},
  {"ParameterKey": "ScheduleState", "ParameterValue": "DISABLED"},
  {"ParameterKey": "Regions", "ParameterValue": "us-east-1,eu-west-1"},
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

`ops-monitor/params/ops-monitor-reader-stackset.json` must hold your `CallAs` and `TargetOuIds` from 6b. The workflow sets `MemberTemplateUrl` and `CentralAccountId`.

### 8c. Fill in the workflow's env block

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
| `OIDC_ACCOUNT_ID`, `PIPELINE_ROLE_NAME` | The values your other GitHub pipelines use. The pipeline role must exist in the central account and the StackSets account. |
| `CENTRAL_ACCOUNT_ID` | Your central account |
| `STACKSET_ACCOUNT_ID` | Your StackSets account |
| `ARTIFACT_BUCKET` | Your **code bucket** from 6a. The workflow passes it as `CodeS3Bucket` and `StateBucket`. |
| `STACKSET_BUCKET` | Your **template bucket** from 6b |
| `DIR` | `ops-monitor`, the folder name |

Raise the pull request, have it reviewed, and merge it into the default branch. GitHub shows **Run workflow** only for workflow files on the default branch, and only to people with write access.

### 8d. First Git run: the reader StackSet

1. In GitHub, open **Actions → ops-monitor-deploy → Run workflow**. Choose **action** `reader-stackset`, **deploy** `no`, then **Run workflow**.
2. **Expected in the log:** no drift, and one change, `ReaderStackSet` Modify. The pipeline uploaded the same template under its own name, so `MemberTemplateUrl` changed. If you see other changes, the parameter file differs from what you entered in 6b. Fix the file, not the console.
3. Run it again with **deploy** `yes`. The StackSet deploys the same role again; nothing changes in the accounts.

### 8e. First Git run: the Lambda

1. Run the workflow with **action** `lambda` and **deploy** `no`.
2. **Expected:** "No changes", if you uploaded the zip under the key the script printed and the files in Git are the same. Otherwise one change, `Function` Modify, because the code location changes. If schedules, the topic or other settings change, `ops-monitor.json` differs from 6e.
3. If there was a change set, run it again with **deploy** `yes`. Deploying never runs the Lambda.

From now on, change both ops-monitor stacks only through Git. The next Git deploy overwrites a parameter changed in the console, and the pipeline's drift check shows a resource changed in the console.

### 8f. Test from Git (still no email)

Run the workflow with **action** `run-now`, **checks** `ebs-unattached` (or empty for all the daily checks), and **email** `no`. The job waits for the run, prints the summary, and fails if the run fails. The whole report is in CloudWatch Logs (search for `Report text`) and in S3 at `report_s3`. The job log from the offline test:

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
  "errors": [],
  "duration_s": 2,
  "peak_memory_mb": 23
}
Full report: CloudWatch > Log groups > /aws/lambda/ops-monitor (search for 'Report text').
It is also in S3 at report_s3 above. report_sent true = the report was emailed to the topic.
```

---

## Step 9. Turn on the email

### 9a. Set NotifyEmail in Git

In `ops-monitor/params/ops-monitor.json`:

```json
  {"ParameterKey": "NotifyEmail", "ParameterValue": "cloud-ops@example.com"},
```

Merge it. Run `lambda` with **deploy** `no`: one change, `Function` Modify (the variable `NOTIFY_EMAIL`). Then run it again with **deploy** `yes`.

### 9b. Run once: the run subscribes the address

Run `run-now` with **email** `yes` and **checks** empty. The run subscribes the address to `ops-monitor-reports`; its report says "created now: confirm the AWS Notifications email". It sends its report too, but nobody gets it until the subscription is confirmed.

This run also saves the state for the first time, because it sent its email and covered every account. From now on, NEW marks what changed since the last full run.

With these settings, `waf-amr` creates no other subscriptions (`auto_subscribe` false): it reports any that are missing from Step 2.

### 9c. Confirm with authentication

Within 48 hours. Copy the **Confirm subscription** link from the email, without opening it. In the central account, us-east-1, open **Amazon SNS → Subscriptions**, select the pending subscription, choose **Confirm subscription**, and paste the link.

### 9d. Run again: the email arrives

Run `run-now` with **email** `yes`. The report arrives, with a subject like `[Ops Monitor (on-demand)] 2026-12-05: ...`. Read it with the team; [Reading the daily email](#reading-the-daily-email) explains each item. Change `settings.json` or `EnabledChecks` through Git if needed (action `lambda`), and run again until the report is right.

---

## Step 10. Turn on the schedule

1. Check the times in `ops-monitor/params/ops-monitor.json`:
   - `ScheduleExpression` `cron(0 6 * * ? *)` with `ScheduleTimezone` `Asia/Kolkata`: every day at 06:00 IST.
   - `ExtraScheduleExpression` `cron(0 7 ? * MON *)` with `ExtraScheduleChecks` `iam-unused-policies`: Mondays at 07:00.
2. Set the switch:

   ```json
     {"ParameterKey": "ScheduleState", "ParameterValue": "ENABLED"},
   ```

3. Merge it. Run `lambda` with **deploy** `no`: two changes, `DailySchedule` Modify and `ExtraSchedule` Modify. Then run it again with **deploy** `yes`.

**Check:**

- In **Amazon EventBridge → Scheduler → Schedules**, both schedules are **Enabled**.
- The next morning, the email arrives soon after 06:00 IST. Its subject has no "(on-demand)".
- In the **Lambda** console, under `ops-monitor` → **Monitor**, the graphs show one invocation and no errors.

---

## Day to day

### After every console change: keep the IaC in sync

For every approved change to a Firewall Manager policy, subscription, alarm or sink:

1. Make the change in the console.
2. The same day, sync the IaC (below) and raise a pull request. The diff is the change; link it in the change request.
3. The next morning, check that the daily email's **Added / Removed since last run** matches.

**If the resource isn't in a stack yet:** run Step 5 again with `--replace`. Or, in the console, open the generated template's **Template resources** tab, select the resource and choose **Resync**. Commit the new YAML.

**If it's already in a stack: take it out and import it again.** This is AWS's "resolve drift with an import operation" procedure. It never writes to the resource. Example: you changed `shop-cloudfront`, which is `FmsPolicyShopCloudfront` in the stack `waf-amr-us-east-1`.

1. **Take it out of the stack.** Remove `FmsPolicyShopCloudfront` from the stack's template, and update the stack (**Update → Replace current template**). The events show `DELETE_SKIPPED`: because of `DeletionPolicy: Retain`, the policy is untouched.
2. **Export it again:** `python3 waf-amr/scripts/iac-export.py --region us-east-1 --out sync.yaml --replace`. Only the policy is exported now; the rest is "Already in a stack, left out".
3. **Put it back.** Paste the policy from `sync.yaml` into the stack's template. Import it with **Stack actions → Import resources into stack**, or with `create-change-set --change-set-type IMPORT`, the full template and `--resources-to-import file://sync.import.json`.
4. **Commit** the stack's template. The diff shows exactly what changed in the console.

**Subscriptions are replaced, not changed.** If someone unsubscribes and you subscribe again, the new subscription has a new ARN. Take the old one out of the stack (step 1), then export and import the new one (steps 2 to 4).

These commands show a policy's live values:

```bash
aws fms list-policies --region us-east-1 \
  --query "PolicyList[?SecurityServiceType=='WAFV2'].[PolicyName,PolicyId]" --output table
aws fms get-policy --region us-east-1 --policy-id <PolicyId> \
  --query Policy.SecurityServicePolicyData.ManagedServiceData --output text | python3 -m json.tool
```

### Reading the daily email

The subject gives the result, for example "all 5 check(s) OK, nothing needs attention" or "4 issue(s) need attention, 4 new". In the body:

- **NEW** marks an issue that wasn't there in the previous run.
- **ADDED / REMOVED SINCE LAST RUN** lists what appeared or disappeared.
- **COULD NOT CHECK** lists every account or Region that couldn't be read, so a quiet report never hides a check that didn't run.
- **Not repeated** counts events, such as failed backup jobs, that an earlier email already listed.

A sample of the WAF part, from the offline test. Overnight, four things changed:

1. The Core rule set version pinned in `shop-cloudfront` reached 60 days.
2. Someone moved Bot Control to Version_4.0 in `shop-regional`, in the console.
3. Someone clicked "unsubscribe" in an AWS Managed Rules email.
4. `dev-app` started using a versioned rule group in eu-west-2, but its link there shares logs, not metrics.

```text
Subject: [Ops Monitor] 2026-12-05: 4 issue(s) need attention, 4 new

[Ops Monitor] 2026-12-05: 4 issue(s) need attention, 4 new
==========================================================

Run: 2026-12-05 06:00 (UTC+05:30), daily run, 3 account(s), 2 Region(s), 12 s.

CHECKS
  ATTENTION   waf-amr           AWS WAF managed rule groups: 4 issue(s) (4 new); since last run: 4 added, 3 removed
  OK          backup-jobs       AWS Backup jobs: no issues
  OK          patch-compliance  Patching (Systems Manager Patch Manager): no issues
  OK          ebs-unattached    Unattached EBS volumes: no issues
  OK          log-retention     CloudWatch log groups that never expire: no issues

----------------------------------------------------------------------
waf-amr: AWS WAF managed rule groups  [ATTENTION]
NEEDS ATTENTION (4)
  NEW (central): Firewall Manager policy shop-cloudfront (us-east-1) pins AWS/AWSManagedRulesCommonRuleSet Version_1.12, which expires in 60 days. Change the version in the policy, then update its IaC.
  NEW (central): No email subscription for cloud-ops@example.com to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet; Firewall Manager policies: shop-cloudfront, shop-regional). Subscribe it and confirm the email (auto_subscribe is off).
  NEW 222222222222 prod-app us-east-1: AWS/AWSManagedRulesCommonRuleSet Version_1.12 (CLOUDFRONT) expires in 60 days. Pinned by: FMManagedWebACLV2-shop-cloudfront-1733212345678. Move pinned web ACLs to a newer version (Firewall Manager web ACLs: in the Firewall Manager policy).
  NEW 333333333333 dev-app eu-west-2: Versioned rule groups are in use here, but this account doesn't share its CloudWatch metrics with the central account, so the central expiry alarm can't see them. Link it to the central account's monitoring sink.
ADDED SINCE LAST RUN (4)
  + 222222222222 prod-app eu-west-2: rule group AWS/AWSManagedRulesBotControlRuleSet Version_4.0 in use (REGIONAL, 1 web ACL(s))
  + 333333333333 dev-app eu-west-2: rule group AWS/AWSManagedRulesCommonRuleSet Version_1.14 in use (REGIONAL, 1 web ACL(s))
  + (central): Firewall Manager policy shop-regional (eu-west-2): settings fingerprint 35fdf24ddcd3
  + (central): Firewall Manager policy shop-regional (eu-west-2): AWS/AWSManagedRulesBotControlRuleSet Version_4.0 (last rule group)
REMOVED SINCE LAST RUN (3)
  - 222222222222 prod-app eu-west-2: rule group AWS/AWSManagedRulesBotControlRuleSet Version_3.0 in use (REGIONAL, 1 web ACL(s))
  - (central): Firewall Manager policy shop-regional (eu-west-2): settings fingerprint 826781cab4d5
  - (central): Firewall Manager policy shop-regional (eu-west-2): AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (last rule group)
SUMMARY
  Subscription to arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:111111111111:waf-amr-alerts: confirmed (alarm emails).
  Subscription to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications: MISSING (used by AWSManagedRulesBotControlRuleSet, AWSManagedRulesCommonRuleSet; Firewall Manager policies: shop-cloudfront, shop-regional).
  Web ACLs with managed rule groups: 3. Rule group versions in use: 5.
  Firewall Manager WAF policies: 2, with 3 managed rule group(s), 2 of them pinned to a version.
  No SNS topic (not versioned, nothing to subscribe to): AWS/AWSManagedRulesAmazonIpReputationList

----------------------------------------------------------------------
[left out of this sample: backup-jobs (OK), patch-compliance (OK), ebs-unattached (OK), log-retention (OK), ABOUT THIS REPORT]
```

What the WAF check reports, and what to do:

| Finding | What to do |
|---|---|
| "No email subscription for … (used by …; Firewall Manager policies: …)", or "… is not confirmed yet" | Step 2, then sync |
| "The alerts topic … does not exist" | Step 2b, or remove the Region from `alert_regions` |
| "Firewall Manager policy … pins … which expires in N days" | Change the version in the policy, then sync |
| "… expires in N days. Pinned by: …" (a web ACL) | The same, or change the web ACL if Firewall Manager doesn't manage it |
| "The expiry alarm … is missing in …" | Step 4 |
| "The central account isn't a CloudWatch monitoring account in …" | Step 3a |
| "… doesn't share its CloudWatch metrics with the central account …" | Step 3b: the account's OU and Region in the link StackSet, with Metrics |
| Added / Removed lines for a policy (its versions and "settings fingerprint") | Check that the change was approved, then sync |

What the other checks report:

| Check | Reports |
|---|---|
| `backup-jobs` | AWS Backup jobs that failed, expired, were aborted or only partly completed. Each job is listed once, in the first email after it ends. |
| `patch-compliance` | Managed nodes with Critical or Security patches not installed, failed installs, no patch scan for 7 days, no patch data, or a lost agent connection; running EC2 instances that Systems Manager doesn't manage |
| `ebs-unattached` | EBS volumes attached to nothing, older than 7 days |
| `log-retention` | CloudWatch log groups that never expire and hold 1 GiB or more |
| `iam-unused-policies` | Customer managed IAM policies that nothing uses. Weekly, on the extra schedule. |

### What happens when something changes

| Event | What you see | What to do |
|---|---|---|
| AWS releases a new rule group version | An email from the AWS Managed Rules topic | Decide when to move; change the version in the policy, then sync |
| A pinned version reaches 60 days | An alarm email, and the daily email | Change the version in the policy, then sync |
| Someone changes a policy in the console | The daily email's Added / Removed lines | Check that it was approved, then sync |
| A new Firewall Manager WAF policy | Its lines in the daily email; its AWS managed rule groups are already covered by the subscription | Export it (Step 5) and import it |
| Someone unsubscribes | "No email subscription for …" in the daily email | Step 2 again, then sync (new ARN) |
| A new account joins a targeted OU | The StackSets add the reader role and the metric link; Firewall Manager applies the policies | Nothing |
| Policies in a new Region | "missing" or "isn't a CloudWatch monitoring account" in that Region | Steps 2b, 3 and 4 there; add the Region to `alert_regions` and `fms_regions`; Step 5 |

### Changing ops-monitor

| You want to | Change in Git | Then run |
|---|---|---|
| Change a threshold | `ops-monitor/lambda/settings.json` | `lambda` |
| Move a check off the daily run | `EnabledChecks` in `ops-monitor.json` | `lambda` |
| Change the time or the extra schedule | `ScheduleExpression`, `ExtraScheduleExpression`, `ExtraScheduleChecks` | `lambda` |
| Pause or resume the scheduled runs | `ScheduleState` (`DISABLED` or `ENABLED`) | `lambda` |
| Change the email address | `NotifyEmail`. Confirm the new address, then delete the old subscription in the SNS console; ops-monitor never removes one. | `lambda` |
| Stop the emails | Delete the subscription in the SNS console and set `NotifyEmail` back to empty. While it's set, the next run subscribes it again. | `lambda` |
| Scan fewer Regions (faster) | `Regions` | `lambda` |
| Run a check now | Nothing | `run-now` with **checks**; **email** `no` to only test |
| Add a check | See [Add your own check](#add-your-own-check) | `reader-stackset` if the reader role changed, then `lambda` |
| Remove ops-monitor | Delete the `ops-monitor` stack, then `ops-monitor-reader-stackset`. The bucket stays. | |

---

## Reference

### What is in the zip

| File | What it is | Used in |
|---|---|---|
| `README.md` | This guide | |
| `waf-amr/scripts/amr-inventory.py` | Lists the managed rule groups in your Firewall Manager policies, their topics and subscriptions. Read-only. | Steps 1, 2 |
| `waf-amr/scripts/iac-export.py` | Runs IaC generator for this setup: partial scan, Retain, YAML plus a CLI import file | Step 5, day to day |
| `waf-amr/cfn/waf-amr-console-reference.yaml` | What Steps 2 and 4 create, as CloudFormation: to check the export, or to add a resource the scan missed. Not for deploying. | Step 5 |
| `waf-amr/iac-generator/` | Empty: your reviewed exports go here | Step 5 |
| `ops-monitor/ops-monitor.yaml` | The Lambda, its role, the report topic and the schedules | Steps 6e, 8 |
| `ops-monitor/ops-monitor-reader.yaml` | The read-only role in every account (the StackSet's template) | Step 6b |
| `ops-monitor/ops-monitor-reader-stackset.yaml` | The stack that creates that StackSet | Steps 6b, 8 |
| `ops-monitor/params/*.json` | The parameter values the pipeline deploys | Steps 0d, 8, 9, 10 |
| `ops-monitor/build_lambda_zip.py` | Builds the Lambda zip; the pipeline runs it too | Step 6c |
| `ops-monitor/lambda/opsmon.py` | The framework: accounts, sign-in, Regions, compare, report | |
| `ops-monitor/lambda/checks/*.py` | One file per check; `__init__.py` lists them and explains how to write one | |
| `ops-monitor/lambda/settings.json` | Every check's settings | Step 0d |
| `.github/workflows/ops-monitor-deploy.yml` | The pipeline: `reader-stackset`, `lambda`, `run-now` | Steps 8 to 10 |
| `pipeline/cfn-changeset.sh` | Template check → drift check → change set → execute only with deploy = yes | Step 8 |

### ops-monitor stack parameters

| Parameter | Default | Meaning |
|---|---|---|
| `CodeS3Bucket` | required | S3 bucket in this account and Region that holds the Lambda code zip. |
| `CodeS3Key` | required | Key of the zip, for example ops-monitor/ops-monitor-lambda-v2.zip. opsmon.py, settings.json and checks/ must be at the top of the zip. To change the code, upload a zip under a new key and update this value. |
| `NotifyEmail` | empty | Team mailbox for the report. Empty = no email subscriptions (use this while you test). When set, the next run subscribes it to the report topic and keeps it subscribed. |
| `ScheduleState` | `DISABLED` | DISABLED = no automatic runs (deploy and test first). ENABLED = the schedules below run the Lambda. |
| `EnabledChecks` | `waf-amr,backup-jobs,patch-compliance,ebs-unattached,log-retention` | Checks in the daily run (IDs from checks/__init__.py). |
| `Regions` | `ALL` | ALL (every Region enabled in each account) or a comma-separated list such as us-east-1,eu-west-2. |
| `AccountIds` | empty | Optional comma-separated account IDs. Empty = every active account in the organization. |
| `IncludeManagementAccount` | `false` | false = skip the organization's management account (the reader StackSet can't reach it). Set true only if you deployed ops-monitor-reader.yaml there yourself. |
| `StateBucket` | empty | Existing S3 bucket (same Region) for the state that lets the report show what is new, and for a copy of every report. Empty = no comparison with the previous run. |
| `StatePrefix` | `ops-monitor/` | Folder in StateBucket for the state and the reports. |
| `ReportAlways` | `true` | true = email every run, also when nothing needs attention. |
| `ReportName` | `Ops Monitor` | Shown at the start of the email subject. |
| `ReportUtcOffset` | `+05:30` | Time zone offset for the times in the report. |
| `AutoSubscribe` | `true` | true = the Lambda re-creates missing email subscriptions; false = it only reports them. |
| `ScheduleExpression` | `cron(0 6 * * ? *)` | When the daily run starts (EventBridge Scheduler expression, in ScheduleTimezone). |
| `ScheduleTimezone` | `Asia/Kolkata` | Time zone of the schedule expressions. |
| `ExtraScheduleExpression` | empty | Optional second schedule, for example cron(0 7 ? * MON *) for a weekly scan. Empty = none. |
| `ExtraScheduleChecks` | empty | Comma-separated checks for the second schedule, for example iam-unused-policies. |
| `ReaderRoleName` | `OpsMonitorReader` | Read-only role the Lambda assumes in every account (hop 2). Created by the ops-monitor-reader StackSet. |
| `LambdaRoleName` | `ops-monitor-lambda` | Name of this Lambda's own role (hop 1). The reader roles trust this name. |
| `HubRoleArn` | empty | Optional. A role to assume first (role chaining). Leave empty for the normal two hops. |
| `MaxWorkers` | `8` | Accounts scanned in parallel. |
| `MemorySize` | `1024` | Lambda memory in MB; Lambda also gives more CPU with more memory. A run of about 50 accounts needs about 100 MB; 1024 leaves room for growth. The log shows "peak memory" after each account. |

### Check settings

In `ops-monitor/lambda/settings.json`. A change goes through a pull request and the `lambda` action. Every check also accepts `regions`, a list that narrows the Regions it scans.

| Check | Setting | In the zip | Meaning |
|---|---|---|---|
| `waf-amr` | `expiry_warn_days` | `60` | Report versions with this many days or fewer left |
| | `expiry_alarm_name` | `waf-amr-DaysToExpiry` | The alarm from Step 4 |
| | `alerts_topic_name` | `waf-amr-alerts` | The topic from Step 2b |
| | `alert_regions` | your Regions | Regions where that topic exists |
| | `filter_mode` | `none` | `in-use` keeps the AWS Managed Rules filter equal to the rule groups in use |
| | `auto_subscribe` | `false` | `false` only reports missing subscriptions; `true` creates them |
| | `alarm_mode` | `central` | `central` (Step 4), `member` (an alarm in every account, not used in this guide), or `off` |
| | `fms_regions` | your Regions | Regions of your Firewall Manager WAF policies. Read every day: versions, a settings fingerprint, and the policy that pins a version close to expiry. |
| `backup-jobs` | `lookback_days` | `8` | Read jobs created in this many days; each bad job is listed once |
| | `states` | `FAILED`, `EXPIRED`, `ABORTED`, `PARTIAL` | Job states that count as a problem |
| | `report_no_jobs` | `false` | Also report a Region with backup plans but no job in 24 hours |
| `patch-compliance` | `max_report_age_days` | `7` | No patch scan or install for longer than this counts as missed |
| | `report_missing` | `critical-security` | `critical-security`, `all` or `none` |
| | `report_failed` | `true` | Patches that failed to install |
| | `report_pending_reboot` | `false` | Installed patches waiting for a reboot |
| | `report_unmanaged` | `true` | Running EC2 instances that Systems Manager doesn't manage |
| | `report_connection_lost` | `true` | Nodes whose agent lost its connection |
| `ebs-unattached` | `min_age_days` | `7` | Skip newer volumes |
| `log-retention` | `min_stored_gib` | `1` | List log groups that never expire one by one from this size |
| `iam-unused-policies` | `min_age_days` | `30` | Skip newer policies |

### On-demand runs

A run takes an event like this; every field is optional:

```json
{"checks": ["iam-unused-policies"], "accounts": ["111111111111"],
 "settings": {"iam-unused-policies": {"min_age_days": 90}}, "email": true, "source": "on-demand"}
```

`checks`: check IDs, as a list or comma-separated (empty = the daily checks). `accounts`: only these accounts. `settings`: overrides for this run. `email`: `false` sends nothing. `source`: shown in the subject. A run with `accounts`, `settings` or `"email": false` doesn't update the saved state.

### Add your own check

1. Copy a check, for example `checks/ebs_unattached.py`, to `checks/<your_check>.py`. Set `ID`, `TITLE`, `SCOPE`, `DEFAULTS` and `PERMISSIONS`, and write `scan()`. The rules are at the top of `checks/__init__.py`.
2. Add the module to `ALL` in `checks/__init__.py`.
3. Add its read-only actions to `ops-monitor-reader.yaml`, as a new `Sid`.
4. Add its ID to `EnabledChecks` for the daily run, or set `ON_DEMAND = True` to run it only on demand or on the extra schedule.
5. Add its settings to `settings.json`.
6. Raise a pull request. After the merge, run `reader-stackset` if the reader role changed, then `lambda`, then try it with `run-now`.

The key you give `out.issue()` must stay the same from run to run, for example a resource ID: that is how the report tells a new issue from an old one. For an event, such as a failed job, use `out.issue(key, text, once=True)`.

### Costs and limits

- **Alarm:** a Metrics Insights alarm costs $0.10 a month (AWS blog), one per alarm Region. A query returns at most 500 time series, and alarms read the last 3 hours.
- **Cross-account observability:** no extra cost for metrics. One sink per Region per account; a member account can share with up to five monitoring accounts.
- **IaC generator:** 10 scans a day (accounts under 10,000 resources). A partial scan takes up to 100 resource types and expires after 30 days. Up to 500 resources per template.
- **ops-monitor run time:** at most 15 minutes. 8 accounts are scanned in parallel (`MaxWorkers`). Within 90 seconds of the limit, it stops scanning, sends the report and lists what it skipped.
- **ops-monitor memory:** `MemorySize` 1024 MB. A run of 46 accounts, all daily checks, peaked at 89 MB in an offline test with real boto3 clients; the code from before 5 December 2026 needed 1,185 MB for the same run. Lambda gives more CPU with more memory, so 1024 also makes runs faster. Cost: a 2-minute daily run at 1 GB is about 3,600 GB-seconds a month, a few cents at Lambda's per-GB-second price.
- **ops-monitor API calls:** roughly accounts × Regions × checks small reads. The WAF check also calls `GetMetricData`, which CloudWatch charges per metric.
- **Email:** at most 256 KB, and a subject under 100 characters. A longer report is cut; the whole text is in S3.
- **Other costs** (Lambda, EventBridge Scheduler, SNS email, S3) are small at one run a day.

### If you deployed something from the earlier READMEs

- **The `waf-amr-bau` Lambda:** delete its stack after Step 10. Its email subscriptions stay, and ops-monitor reports on them.
- **The `waf-amr-central-alerts` stacks or the `waf-amr-member-stackset` StackSet** (alarms in every account): this guide uses one central alarm per Region instead. Delete them once Step 4 is done, or keep them and set `alarm_mode` to `member`.
- **A stack created from the older `ops-monitor.yaml`** (code through `aws cloudformation package`): update it with the new template. Use the new parameters `CodeS3Bucket` and `CodeS3Key`, and `ScheduleState` `ENABLED` if it should keep running.
- **An `ops-monitor` stack created with a zip from before 5 December 2026** (memory 512 MB, `Runtime.OutOfMemory` with many accounts): build the Lambda zip from this package (6c) and upload it under a **new** key, for example `ops-monitor/ops-monitor-lambda-v2.zip`. A new key matters: with the same key, CloudFormation sees no change and keeps the old code. Then **Stacks → ops-monitor → Update → Replace existing template**, upload this `ops-monitor/ops-monitor.yaml`, change only `CodeS3Key`, and keep `MemorySize` at 1024. Leave every other value as it is.

### What is from AWS docs and what is my choice

**From AWS documentation**

- One shared SNS topic for versioned AWS Managed Rules groups, subscribed in us-east-1. Track `DaysToExpiry` and alarm on it; the AWS WAF guide gives no number of days. An expired version moves to the default version.
- Firewall Manager first and last rule groups and versioning in the policy; `ManagedServiceData` holds them.
- Cross-account observability:
  - One sink per Region per account, and links managed by the source account.
  - A source account can share with up to five monitoring accounts.
  - No extra cost for metrics.
  - Organizations onboards new accounts.
  - The organization template must be downloaded before the first account is linked, and AWS's steps deploy it as a StackSet from the management account.
- In a monitoring account, Metrics Insights alarms also watch source accounts. A multi-time-series alarm goes into ALARM as soon as one contributor does.
- IaC generator:
  - It works on resources that CloudFormation doesn't manage.
  - Partial scans take up to 100 types, and scans expire after 30 days.
  - It has deletion and update replace policies, Import to stack, and resync.
  - You fill in write-only properties by hand.
- Import:
  - It needs a DeletionPolicy.
  - It creates, deletes and changes nothing, and doesn't check the template against the resource.
  - A resource can be in only one stack per Region. Run drift detection afterwards.
  - Resolving drift with an import: Retain, take the resource out of the stack, then import it again.
- `AWS::FMS::Policy` and `AWS::SNS::Subscription` support import but not drift detection. `AWS::SNS::TopicInlinePolicy` isn't supported by IaC generator.
- SNS:
  - Emails come from `no-reply@sns.amazonaws.com`.
  - Unconfirmed subscriptions are deleted after 48 hours.
  - Confirming in the console makes unsubscribing need authentication.
- CloudFormation console steps for creating a stack and updating a parameter (Use existing template). Only the console uses `AWS::CloudFormation::Interface`.
- Lambda:
  - A Python zip has the handler at its root, and `Code` can point to a zip in S3.
  - A console test is synchronous and shows the response and the last 4 KB of the log.
- Organizations `ListAccounts` runs only in the management account or a delegated administrator account. A Firewall Manager default administrator is a delegated administrator.
- Service-managed StackSets deploy to new accounts automatically, and not to the management account.
- EventBridge Scheduler: time zones, a `State` of `ENABLED` or `DISABLED`, and an execution role trusted by `scheduler.amazonaws.com`.
- Role chaining limits a session to one hour. Grant only the permissions a task needs, and keep workloads out of the management account.
- GitHub shows **Run workflow** only for workflows on the default branch, to people with write access.

**My choices (change them freely)**

- The order of the steps, one central alarm per Region, and grouping the alarm by version only (a version expires on the same day everywhere).
- The alarm settings: Minimum, 5-minute period, 60 days or fewer, 1 of 1, missing data treated as good. They come from an AWS Security Blog example.
- Retain on every exported resource; one template and one stack per Region; the names `waf-amr-alerts`, `waf-amr-DaysToExpiry`, `waf-amr-<region>`, `oam-link-<region>`.
- ops-monitor's design:
  - Plugin checks and the report format.
  - The read-only reader role instead of the pipeline's admin roles.
  - The settings fingerprint for Firewall Manager policies.
  - Report-only WAF settings.
  - An email every day, also when nothing is wrong.
- The rollout:
  - The code as a zip in S3.
  - New stacks start with the schedule off and no email.
  - Deploying never runs the Lambda, and `run-now` waits for the result.
  - The test events.
- 06:00 IST, the weekly IAM check, every threshold in `settings.json`, and 8 accounts in parallel.
- Not using PowerShell 5.1 `Compress-Archive`. This comes from community reports, not AWS documentation.

### References

Every link is AWS documentation unless it says otherwise.

**AWS WAF and Firewall Manager**

- New versions and updates (one shared topic): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html>
- Version expiration (`DaysToExpiry`): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html>
- Versioning and expiration: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html>
- Firewall Manager rule groups (first and last): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-policies-rule-groups.html>
- Creating a Firewall Manager AWS WAF policy: <https://docs.aws.amazon.com/waf/latest/developerguide/create-policy.html>
- `SecurityServicePolicyData` (`ManagedServiceData`): <https://docs.aws.amazon.com/fms/2018-01-01/APIReference/API_SecurityServicePolicyData.html>
- Firewall Manager default administrator (delegated administrator): <https://docs.aws.amazon.com/waf/latest/developerguide/enable-integration.html>
- AWS Security Blog, alarm settings: <https://aws.amazon.com/blogs/security/how-to-customize-behavior-of-aws-managed-rules-for-aws-waf/>

**CloudWatch**

- Cross-account observability: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Unified-Cross-Account.html>
- Linking accounts (template download, StackSet): <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Unified-Cross-Account-Setup.html>
- Alarms on Metrics Insights queries (monitoring accounts): <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-alarms.html>
- Multi-time-series alarms: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/multi-time-series-alarm.html>
- Metrics Insights quotas: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-limits.html>
- AWS blog, per-resource alarm notifications ($0.10 per alarm): <https://aws.amazon.com/blogs/mt/getting-per-resource-alarm-notifications-with-amazon-cloudwatch/>

**CloudFormation**

- IaC generator: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC.html>
- Start a resource scan: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-start-resource-scan.html>
- Create a template from scanned resources: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-template-from-scanned-resources.html>
- Create a stack from scanned resources (Import to stack, resync): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-stack-from-scanned-resources.html>
- Write-only properties: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC-write-only-properties.html>
- Import resources manually: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/import-resources-manually.html>
- Resolve drift with an import operation: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-resolve-drift.html>
- Resource type support (import, drift detection, IaC generator): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>
- Create a stack in the console: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stack.html>
- Update a stack directly: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/using-cfn-updating-stacks-direct.html>
- `AWS::CloudFormation::Interface`: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-cloudformation-interface.html>
- StackSets delegated administrator: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-delegated-admin.html>
- `AWS::Lambda::Function` `Code`: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-lambda-function-code.html>
- `AWS::Scheduler::Schedule`: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-scheduler-schedule.html>

**Lambda, Organizations, IAM**

- Python zip packages: <https://docs.aws.amazon.com/lambda/latest/dg/python-package.html>
- Testing in the console: <https://docs.aws.amazon.com/lambda/latest/dg/testing-functions.html>
- Python logging (Log output, 4 KB): <https://docs.aws.amazon.com/lambda/latest/dg/python-logging.html>
- `ListAccounts`: <https://docs.aws.amazon.com/organizations/latest/APIReference/API_ListAccounts.html>
- Roles (role chaining, one hour): <https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles.html>
- IAM best practices: <https://docs.aws.amazon.com/IAM/latest/UserGuide/best-practices.html>
- Management account best practices: <https://docs.aws.amazon.com/organizations/latest/userguide/orgs_best-practices_mgmt-acct.html>

**SNS and GitHub**

- Email subscriptions (48 hours): <https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html>
- re:Post, prevent unintended unsubscribes: <https://repost.aws/knowledge-center/prevent-unsubscribe-all-sns-topic>
- re:Post, troubleshoot SNS email (allow `no-reply@sns.amazonaws.com`): <https://repost.aws/knowledge-center/sns-topic-email-notifications>
- GitHub, manually running a workflow: <https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/manually-running-a-workflow>

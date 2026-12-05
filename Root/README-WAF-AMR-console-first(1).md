# AWS WAF managed rule groups with Firewall Manager: console first, then IaC generator

This README follows the approach agreed with the client: **changes to Firewall Manager security policies, and to the web ACLs they create, are made by hand in the console, then exported to CloudFormation with IaC generator.** It covers the AWS managed rule groups in those policies: who is told about new versions, who is warned before a version expires, how it all gets into Git, and a daily Lambda check that reports anything missing or changed.

| Step | What | How |
|---|---|---|
| 1. Find | Every AWS managed rule group in your Firewall Manager WAF policies, its version, its SNS topic, and whether the team email is subscribed | Console, or `amr-inventory.py` (read-only) |
| 2. Subscribe | The team email to the AWS Managed Rules topic (us-east-1), and to an alerts topic in each Region | Console |
| 3. Alarm | One `DaysToExpiry` alarm per Region, in the central account, that sees every account's metrics | Console |
| 4. Export | The policies, topic, subscriptions, alarm and monitoring sink, to a template that is reviewed, put in Git and imported into a stack | Console (IaC generator), or `iac-export.py` |
| 5. Check | Every morning: what isn't subscribed, what expires soon, what changed, which accounts the alarm can't see | The `waf-amr` check of the ops-monitor Lambda, in report-only mode |

After that, every console change follows one loop: **change in the console → Step 4 again → pull request.** [After every console change](#after-every-console-change-keep-the-iac-in-sync) has the exact steps.

**About "metrics".** AWS WAF publishes the `DaysToExpiry` metrics itself. They aren't resources, so there is nothing to export. What you export is what watches them: the alarm, and the monitoring sink that lets the central account see them.

All the code is in this file: two helper scripts (Steps 1 and 4), a reference template (Steps 2 and 3) and the full `waf-amr` check (Step 5). The framework that runs the check (the ops-monitor stack, its reader role and its pipeline) is in `README-ops-monitor.md`.

Everything was tested offline against simulated AWS responses, and the samples below are real output of those tests. None of it has run against a real AWS account yet, so try the scripts in a non-production account first.

Last checked against AWS documentation: 4 December 2026.

---

## Contents

1. [Who does what](#who-does-what)
2. [Read this first: six facts that shape this approach](#read-this-first-six-facts-that-shape-this-approach)
3. [What lives where](#what-lives-where)
4. [Step 1. Find every AWS managed rule group](#step-1-find-every-aws-managed-rule-group)
5. [Step 2. Subscribe the team email](#step-2-subscribe-the-team-email)
6. [Step 3. One expiry alarm per Region](#step-3-one-expiry-alarm-per-region)
7. [Step 4. Export with IaC generator](#step-4-export-with-iac-generator)
8. [Step 5. The daily check (Lambda)](#step-5-the-daily-check-lambda)
9. [After every console change: keep the IaC in sync](#after-every-console-change-keep-the-iac-in-sync)
10. [What happens when something changes](#what-happens-when-something-changes)
11. [Test it](#test-it)
12. [Costs and limits](#costs-and-limits)
13. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
14. [References](#references)

---

## Who does what

| Role | Does |
|---|---|
| WAF engineer | Makes the console changes under an approved change request: Firewall Manager policies, subscriptions (Step 2), monitoring account and alarm (Step 3) |
| IaC owner | Runs Steps 1 and 4, reviews the export, raises the pull request, imports into the stack, and syncs the IaC after every change |
| Reviewer | Approves the pull request. The YAML diff must match the change request. |
| Whoever reads the daily email | Acts on **Needs attention**, and checks that **Added / Removed since last run** matches approved changes |

---

## Read this first: six facts that shape this approach

1. **One subscription covers every AWS managed rule group.** Every versioned AWS Managed Rules group publishes to the same AWS-owned SNS topic, `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`, and AWS says to subscribe in us-east-1. One confirmed email subscription with no filter covers every policy, including rule groups added later. AWS Marketplace rule groups have their own topics, and Step 1 lists them.

2. **The version lives in the Firewall Manager policy.** Firewall Manager puts the policy's rule groups into each account's `FMManagedWebACLV2-...` web ACL as "first" and "last" rule groups. Change a version in the policy ("Enable versioning", then the version), not in the web ACL. With versioning off, the policy uses the rule group's default version, which AWS updates. A pinned version stays until you change it. When it expires, AWS moves it to the default version.

3. **`DaysToExpiry` is in the accounts that use the version.** For Firewall Manager web ACLs, those are the member accounts, not the Firewall Manager administrator account. To have one alarm per Region in the central account, the member accounts share their metrics with it through **CloudWatch cross-account observability**. In a monitoring account, Metrics Insights alarms also watch the source accounts' metrics. The other option, an alarm in every account, is Part B of `README-WAF-AMR-automation.md`.

4. **IaC generator exports only resources that no stack manages.** Export each resource once and import it into a stack. From then on, sync it as described in [After every console change](#after-every-console-change-keep-the-iac-in-sync). The export script lists resources that are already in a stack and leaves them out.

5. **CloudFormation can't detect drift on Firewall Manager policies or SNS subscriptions.** Both support import, but not drift detection, so a console change to a policy, or an unsubscribe, never shows as drift. The daily check covers that gap. It records each policy's rule groups, versions and a fingerprint of its settings, and reports any change the next morning. It also reports any subscription that is missing or unconfirmed.

6. **No SNS topic policy is needed, which keeps the export complete.** The alarm and its topic are in the same account, and the console's default access policy lets the topic owner publish. That matters because IaC generator can't export topic policies: `AWS::SNS::TopicInlinePolicy` isn't supported by IaC generator, and `AWS::SNS::TopicPolicy` isn't in its support list.

---

## What lives where

**Central account** = the Firewall Manager administrator account (`security_infra`). Run the ops-monitor Lambda there too; Step 5 explains why.

| Resource | Account | Region | Created in | In IaC as |
|---|---|---|---|---|
| Firewall Manager WAF policies | Central | Each policy's Region (CloudFront policies: us-east-1, shown as "Global" in the console) | Already exist; changed in the console | `AWS::FMS::Policy`, exported in Step 4 |
| `FMManagedWebACLV2-...` web ACLs | Member accounts | Same as the policy | Firewall Manager creates them | Not exported. The policy is their IaC. |
| Email subscription to the AWS Managed Rules topic | Central | us-east-1 only | Step 2a | `AWS::SNS::Subscription` |
| `waf-amr-alerts` topic and its email subscription | Central | Each alarm Region | Step 2b | `AWS::SNS::Topic`, `AWS::SNS::Subscription` |
| Monitoring sink (cross-account observability) | Central | Each alarm Region | Step 3a | `AWS::Oam::Sink` |
| Links that share metrics with the sink | Member accounts | Each alarm Region | Step 3b, by a StackSet | `AWS::Oam::Link`, in the StackSet's stacks (already IaC) |
| `waf-amr-DaysToExpiry` alarm | Central | Each alarm Region | Step 3c | `AWS::CloudWatch::Alarm` |
| ops-monitor Lambda (`waf-amr` check) | Central | us-east-1 | Step 5 | The ops-monitor stack (`README-ops-monitor.md`) |

**Alarm Regions** = us-east-1 (for CloudFront) plus every Region that has a Firewall Manager WAF policy for Regional resources. Step 1 gives you the list.

---

## Step 1. Find every AWS managed rule group

**Console**, in the central account:

1. Open **AWS WAF & Shield → AWS Firewall Manager → Security policies**, and choose the Region (**Global** for CloudFront policies).
2. Open each AWS WAF policy. In its rules, under **First rule groups** and **Last rule groups**, note each AWS managed rule group and its version. A rule group without "Enable versioning" uses the default version.
3. Repeat for every Region.

**Script**, for the same result in all Regions at once. Run it in AWS CloudShell in the central account. It only reads.

```bash
python3 amr-inventory.py --regions us-east-1 eu-west-2 --email cloud-ops@example.com --csv amr-inventory.csv
```

Sample output, with two policies and the team address already subscribed and confirmed:

```text
$ python3 amr-inventory.py --regions us-east-1 eu-west-2 --email cloud-ops@example.com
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

- One row per managed rule group in each policy. **PLACE** is first or last rule group. **VERSION** `Default` means versioning is off.
- **TOPIC** groups the rule groups by SNS topic. All AWS Managed Rules groups share one topic (T1). A rule group that isn't versioned shows `none (not versioned)`, because there is nothing to subscribe to.
- Under each topic is the state of the `--email` subscription: **confirmed**, **pending confirmation** or **missing**. Anything not confirmed is Step 2.
- `--web-acls` also lists the central account's own web ACLs. Web ACLs in member accounts that Firewall Manager doesn't manage appear in the daily check's first email (Step 5), because it reads every account.

```python
#!/usr/bin/env python3
"""Step 1 (read-only): every AWS managed rule group in your Firewall Manager WAF policies, its version, its
SNS topic, and whether an email address is subscribed to that topic.

Run it in the Firewall Manager administrator account, for example in AWS CloudShell:

    python3 amr-inventory.py --regions us-east-1 eu-west-2 --email cloud-ops@example.com

Options:
    --web-acls   also list this account's own web ACLs (Regional, and CloudFront in us-east-1)
    --csv FILE   also write every row to a CSV file

It only reads: fms:ListPolicies, fms:GetPolicy, wafv2:DescribeManagedRuleGroup, sns:ListSubscriptions
(and wafv2:ListWebACLs, wafv2:GetWebACL with --web-acls).
"""
import argparse
import csv
import json
import sys

import boto3
from botocore.exceptions import ClientError

CLOUDFRONT_REGION = "us-east-1"   # CloudFront web ACLs, and the API calls about them, are in us-east-1
COLUMNS = ["region", "where", "name", "place", "rule_group", "version", "topic"]


def error_code(err):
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


def row(region, where, name, scope, place, vendor, group, version):
    return {"region": region, "where": where, "name": name, "scope": scope, "place": place,
            "vendor": vendor, "group": group, "rule_group": f"{vendor}/{group}", "version": version or "Default"}


def policy_rows(session, region):
    """One row per managed rule group in each Firewall Manager WAF policy of this Region."""
    fms = session.client("fms", region_name=region)
    rows = []
    for summary in list_all(lambda **kw: fms.list_policies(MaxResults=100, **kw), "PolicyList"):
        if summary.get("SecurityServiceType") != "WAFV2":
            continue
        policy = fms.get_policy(PolicyId=summary["PolicyId"])["Policy"]
        data = json.loads(policy["SecurityServicePolicyData"].get("ManagedServiceData") or "{}")
        types = [policy.get("ResourceType")] + list(policy.get("ResourceTypeList") or [])
        scope = "CLOUDFRONT" if "AWS::CloudFront::Distribution" in types else "REGIONAL"
        for key, place in (("preProcessRuleGroups", "first"), ("postProcessRuleGroups", "last")):
            for group in data.get(key) or []:
                ident = group.get("managedRuleGroupIdentifier")
                if group.get("ruleGroupType") != "ManagedRuleGroup" or not ident:
                    continue
                # A version applies only with versionEnabled; otherwise the policy uses the default version.
                version = ident.get("version") if ident.get("versionEnabled") else None
                rows.append(row(region, "FMS policy", policy["PolicyName"], scope, place, ident.get("vendorName"),
                                ident.get("managedRuleGroupName"), version))
    return rows


def web_acl_rows(session, region):
    """One row per managed rule group in this account's web ACLs, Firewall Manager first/last groups too."""
    waf = session.client("wafv2", region_name=region)
    rows = []
    for scope in ["REGIONAL"] + (["CLOUDFRONT"] if region == CLOUDFRONT_REGION else []):
        marker = None
        while True:
            page = waf.list_web_acls(Scope=scope, Limit=100, **({"NextMarker": marker} if marker else {}))
            for summary in page.get("WebACLs", []):
                acl = waf.get_web_acl(Name=summary["Name"], Scope=scope, Id=summary["Id"])["WebACL"]
                where = "web ACL (FMS)" if acl.get("ManagedByFirewallManager") else "web ACL"
                found = [("rule", (r.get("Statement") or {}).get("ManagedRuleGroupStatement"))
                         for r in acl.get("Rules") or []]
                for key, place in (("PreProcessFirewallManagerRuleGroups", "first"),
                                   ("PostProcessFirewallManagerRuleGroups", "last")):
                    found += [(place, (g.get("FirewallManagerStatement") or {}).get("ManagedRuleGroupStatement"))
                              for g in acl.get(key) or []]
                rows += [row(region, where, acl["Name"], scope, place, stmt.get("VendorName"), stmt.get("Name"),
                             stmt.get("Version")) for place, stmt in found if stmt]
            new_marker = page.get("NextMarker")
            if not new_marker or new_marker == marker or not page.get("WebACLs"):
                break
            marker = new_marker
    return rows


def add_topics(session, rows):
    """The SNS topic of each rule group (empty = not versioned, nothing to subscribe to)."""
    cache = {}
    for r in rows:
        key = (r["vendor"], r["group"], r["scope"])
        if key not in cache:
            region = CLOUDFRONT_REGION if r["scope"] == "CLOUDFRONT" else r["region"]
            try:
                waf = session.client("wafv2", region_name=region)
                cache[key] = waf.describe_managed_rule_group(VendorName=r["vendor"], Name=r["group"],
                                                             Scope=r["scope"]).get("SnsTopicArn") or ""
            except ClientError as err:
                cache[key] = f"lookup failed ({error_code(err)})"
        r["topic_arn"] = cache[key]


def subscription_status(session, topics, email):
    """confirmed, pending or missing, from this account's own subscriptions in each topic's Region."""
    status, regions = {}, sorted({arn.split(":")[3] for arn in topics})
    for region in regions:
        mine = {}
        for page in session.client("sns", region_name=region).get_paginator("list_subscriptions").paginate():
            for sub in page.get("Subscriptions", []):
                if sub.get("Protocol") == "email" and sub.get("Endpoint", "").lower() == email.lower():
                    mine[sub["TopicArn"]] = sub["SubscriptionArn"]
        for arn in (a for a in topics if a.split(":")[3] == region):
            sub = mine.get(arn)
            status[arn] = ("missing" if sub in (None, "Deleted") else
                           "pending confirmation" if sub == "PendingConfirmation" else "confirmed")
    return status


def print_table(rows):
    widths = {c: max([len(c)] + [len(str(r[c])) for r in rows]) for c in COLUMNS}
    print("  ".join(c.upper().replace("_", " ").ljust(widths[c]) for c in COLUMNS))
    for r in rows:
        print("  ".join(str(r[c]).ljust(widths[c]) for c in COLUMNS).rstrip())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--regions", nargs="+", required=True, help="Regions of your Firewall Manager policies")
    parser.add_argument("--email", help="check that this address is subscribed to each topic")
    parser.add_argument("--web-acls", action="store_true", help="also list this account's own web ACLs")
    parser.add_argument("--csv", help="also write the rows to this CSV file")
    args = parser.parse_args(argv)

    session = boto3.Session()
    rows, problems = [], 0
    for region in args.regions:
        try:
            rows += policy_rows(session, region)
        except ClientError as err:
            problems += 1
            print(f"{region}: cannot read Firewall Manager policies ({error_code(err)}). Run this in the Firewall "
                  f"Manager administrator account.", file=sys.stderr)
        if args.web_acls:
            try:
                rows += web_acl_rows(session, region)
            except ClientError as err:
                problems += 1
                print(f"{region}: cannot read web ACLs ({error_code(err)}).", file=sys.stderr)
    if not rows:
        print("No AWS managed rule groups found.")
        return 1 if problems else 0

    add_topics(session, rows)
    topics = sorted({r["topic_arn"] for r in rows if r["topic_arn"].startswith("arn:")})
    labels = {arn: f"T{n}" for n, arn in enumerate(topics, 1)}
    for r in rows:
        r["topic"] = labels.get(r["topic_arn"]) or ("none (not versioned)" if not r["topic_arn"] else r["topic_arn"])
    rows.sort(key=lambda r: (r["region"], r["where"], r["name"], r["place"], r["rule_group"]))
    status = subscription_status(session, topics, args.email) if args.email else {}

    print_table(rows)
    print("\nTOPICS")
    for arn in topics:
        users = sorted({r["rule_group"].split("/", 1)[1] for r in rows if r["topic_arn"] == arn})
        state = f"{args.email}: {status[arn]}" if args.email else "subscription not checked (no --email)"
        print(f"  {labels[arn]}  {arn}\n      {state}\n      used by {', '.join(users)}")
    if args.csv:
        with open(args.csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS[:-1] + ["topic_arn", "subscription"])
            writer.writeheader()
            for r in rows:
                writer.writerow({**{c: r[c] for c in COLUMNS[:-1]}, "topic_arn": r["topic_arn"],
                                 "subscription": status.get(r["topic_arn"], "")})
        print(f"\nCSV written to {args.csv}")
    missing = [arn for arn in topics if status.get(arn, "confirmed") != "confirmed"]
    policies = {(r["region"], r["name"]) for r in rows if r["where"] == "FMS policy"}
    print(f"\n{len(policies)} Firewall Manager policy(ies), {len(rows)} managed rule group use(s), {len(topics)} "
          f"topic(s)" + (f", {len(missing)} without a confirmed subscription for {args.email}." if args.email else "."))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
```

---

## Step 2. Subscribe the team email

Use a team distribution list, not a person's address.

### 2a. The AWS Managed Rules topic (us-east-1, once)

1. Sign in to the central account and switch to **US East (N. Virginia)**.
2. Open **Amazon SNS → Subscriptions → Create subscription**.
3. **Topic ARN**: type `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`. It's AWS's topic, so it isn't in your list.
4. **Protocol**: Email. **Endpoint**: the team address.
5. Leave **Subscription filter policy** off, so every rule group is covered, including ones added later.
6. Choose **Create subscription**, then confirm it with authentication (below).

### 2b. The alerts topic (each alarm Region)

The alarm in Step 3 sends its emails through this topic.

1. In the central account and the alarm Region, open **Amazon SNS → Topics → Create topic**.
2. **Type**: Standard. **Name**: `waf-amr-alerts`. **Display name**: `WAF AMR alerts`.
3. Leave **Access policy** at the default (Basic: only the topic owner can publish). That is enough, because the alarm is in the same account.
4. Choose **Create topic**. Then choose **Create subscription**: protocol Email, endpoint the team address. Confirm it with authentication.
5. Repeat in every alarm Region.

### Confirm with authentication

Every SNS email has an unsubscribe link. Anyone who clicks it, or a mail scanner that opens links, removes the subscription for the whole team. Confirm it this way, so that unsubscribing needs AWS credentials:

1. In the **AWS Notification - Subscription Confirmation** email, copy the **Confirm subscription** link. Don't open it.
2. In the SNS console, in the subscription's Region, choose **Subscriptions**, select the pending subscription and choose **Confirm subscription**. Paste the link and confirm.

CLI alternative: `aws sns confirm-subscription --region <region> --topic-arn <topic ARN> --token <token> --authenticate-on-unsubscribe true`. The token is the part of the link after `Token=` and before `&Endpoint`.

**Confirm before Step 4.** SNS deletes unconfirmed subscriptions after 48 hours. If the email doesn't arrive, select the subscription and choose **Request confirmation**.

---

## Step 3. One expiry alarm per Region

### 3a. Make the central account a monitoring account (each alarm Region)

1. In the central account and Region, open **CloudWatch → Settings**. Under **Monitoring account configuration**, choose **Configure**.
2. **Select data**: at least **Metrics**. Add logs or traces if you want them in the central account too.
3. **List source accounts**: your organization ID (`o-...`), or OU paths in the exact format `o-a1b2c3d4e5/r-f6g7h8i9j0example/ou-def0-awsbbbb/` (it must end with `/`).
4. Choose **Configure**. This creates the sink and its policy.
5. Still in **Settings**, choose **Resources to link accounts → AWS organization → Download CloudFormation template**. Do it now: after the first account is linked, the template can't be downloaded any more. Commit it to Git as `waf-amr/cfn/oam-link-<region>.yaml`.

### 3b. Link the member accounts (a StackSet)

1. Sign in to the organization's management account (or your StackSets delegated administrator account). In the alarm Region, open **CloudFormation → StackSets → Create StackSet**.
2. Choose **Template is ready → Upload a template file**, and upload the template from 3a. Name the StackSet `oam-link-<region>`.
3. **Deploy new stacks** to the organization, or to the OUs that hold your workload accounts. If the central account is in one of those OUs, leave it out (**Account filter type**: Difference, with its account ID), because it's the monitoring account.
4. **Specify regions**: only the Region of this template.
5. Submit, and wait until every stack instance is **CREATE_COMPLETE**.

With automatic deployment on (the console's default for service-managed StackSets), new accounts in those OUs are linked too. A member account can share with up to five monitoring accounts, so an existing central observability account doesn't stop you from adding this one.

### 3c. Create the alarm (each alarm Region)

1. In the central account and Region, open **CloudWatch → Alarms → All alarms → Create alarm → Select metric**.
2. Choose **Multi source query**, switch to **Editor**, paste this query, choose **Run**, then **Select metric**:

   ```sql
   SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC
   ```

3. **Period**: 5 minutes.
4. **Conditions**: Static, **Lower/Equal**, than **60**.
5. **Additional configuration**: **Datapoints to alarm** 1 out of 1. **Missing data treatment**: Treat missing data as good (not breaching threshold).
6. Choose **Next**. Under **Notification**, for **In alarm**, select the existing SNS topic `waf-amr-alerts`. Choose **Next**.
7. **Name**: `waf-amr-DaysToExpiry`. **Description**, for example: "An AWS WAF managed rule group version used in this organization expires in 60 days or less. Change the version in the Firewall Manager policy, then sync its IaC." Choose **Next**, then **Create alarm**.

How it works: each rule group version, across every linked account, is a separate contributor. The alarm goes into ALARM as soon as one version has 60 days or fewer left, and CloudWatch sends a separate contributor event for each version that crosses the threshold. New versions are picked up automatically. `waf-amr-console-reference.yaml` (Step 4) has the same alarm as CloudFormation.

**If you can't use cross-account observability**, set `alarm_mode` in the daily check to one of these:

- `member`: an alarm in every account and Region, deployed by the StackSet in Part B of `README-WAF-AMR-automation.md`.
- `off`: no alarm. The daily check alone warns at `expiry_warn_days`.

---

## Step 4. Export with IaC generator

Export in each alarm Region. us-east-1 also has the CloudFront policies and the AWS Managed Rules subscription.

### 4a. Console

1. In the central account and Region, open **CloudFormation → IaC generator**.
2. Choose **Start a new scan → Scan specific resources**. Select these types, then choose **Start scan**: `AWS::FMS::Policy`, `AWS::SNS::Topic`, `AWS::SNS::Subscription`, `AWS::CloudWatch::Alarm`, `AWS::Oam::Sink`.
3. When the scan is complete, choose **Templates → Create template → Start from a new template**. **Template name**: `waf-amr-<region>`. **Deletion policy**: Retain. **Update replace policy**: Retain. Choose **Next**.
4. **Add scanned resources**: filter by type, and select the Firewall Manager WAF policies, the `waf-amr-alerts` topic and its subscription, the AWS Managed Rules subscription (us-east-1 only), the `waf-amr-DaysToExpiry` alarm and the sink. Choose **Next**.
5. **Add related resources**: add nothing that isn't on that list. Choose **Next**, then **Create template**.
6. On the **Template definition** tab, switch to YAML, and copy or download the template.

### 4b. Script (the same, one command per Region)

It starts the partial scan, picks the same resources by name, sets Retain, waits, and writes the YAML plus a file for an import with the AWS CLI. It changes none of your resources.

```text
$ python3 iac-export.py --region us-east-1 --out waf-amr-us-east-1.yaml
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

The `.import.json` file. You need it only for an import with the CLI.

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

Options: `--scan-id` reuses a finished scan (scans count against a daily quota). `--replace` overwrites an earlier generated template of the same name. `--no-policies` leaves the policies out. `--topic-name` and `--alarm-name` are for other names than the ones in Steps 2 and 3.

```python
#!/usr/bin/env python3
"""Step 4: export this approach's resources with CloudFormation IaC generator, one Region per run.

It starts a partial scan, picks the resources this approach owns, creates a generated template with
DeletionPolicy and UpdateReplacePolicy set to Retain, waits for it, and saves it as YAML. It changes none of
your resources. Importing the template into a stack is a separate, reviewed step.

    python3 iac-export.py --region us-east-1 --out waf-amr-us-east-1.yaml

It also writes waf-amr-us-east-1.import.json: the same resources in the format of the AWS CLI option
--resources-to-import, for an import with create-change-set (the console's "Import to stack" doesn't need it).

Resources it picks in the Region:
    AWS::FMS::Policy         every Firewall Manager WAF policy (--no-policies to leave them out)
    AWS::SNS::Topic          the alerts topic (--topic-name, default waf-amr-alerts)
    AWS::SNS::Subscription   subscriptions to the alerts topic and, in us-east-1, to the AWS Managed Rules topic
    AWS::CloudWatch::Alarm   the expiry alarm (--alarm-name, default waf-amr-DaysToExpiry)
    AWS::Oam::Sink           the CloudWatch monitoring sink (cross-account observability)
Resources that a stack already manages are listed and left out: IaC generator only exports the others.

Options: --scan-id ARN reuses a scan (scans count against a daily quota); --replace deletes an earlier
generated template of the same name first; --template-name sets its name (default waf-amr-<region>).
"""
import argparse
import json
import os
import re
import sys
import time

import boto3
from botocore.exceptions import ClientError

AMR_TOPIC = "arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications"
SCAN_TYPES = ["AWS::FMS::Policy", "AWS::SNS::Topic", "AWS::SNS::Subscription", "AWS::CloudWatch::Alarm",
              "AWS::Oam::Sink"]
SCAN_WAIT = 30 * 60      # seconds
TEMPLATE_WAIT = 15 * 60


def error_code(err):
    return err.response.get("Error", {}).get("Code", "Error")


def list_all(call, key):
    items, token = [], None
    while True:
        page = call(**({"NextToken": token} if token else {}))
        items.extend(page.get(key) or [])
        token = page.get("NextToken")
        if not token:
            return items


def wait(describe, done, failed, limit, pause, what):
    start = time.monotonic()
    while True:
        result = describe()
        status = result.get("Status")
        if status in done:
            return result
        if status in failed:
            sys.exit(f"{what} {status}: {result.get('StatusReason', '')}")
        if time.monotonic() - start > limit:
            sys.exit(f"{what} still {status} after {limit // 60} minutes; run again later with the same options.")
        time.sleep(pause)


def scan(cfn, scan_id):
    if not scan_id:
        try:
            scan_id = cfn.start_resource_scan(ScanFilters=[{"Types": SCAN_TYPES}])["ResourceScanId"]
        except ClientError as err:
            if error_code(err) == "ResourceScanInProgress":
                sys.exit("A resource scan is already running in this Region. Wait for it, then pass its ARN "
                         "with --scan-id (IaC generator page, Scans).")
            raise
        print(f"Started partial scan {scan_id}")
    wait(lambda: cfn.describe_resource_scan(ResourceScanId=scan_id), {"COMPLETE"}, {"FAILED", "EXPIRED"},
         SCAN_WAIT, 10, "Resource scan")
    return list_all(lambda **kw: cfn.list_resource_scan_resources(ResourceScanId=scan_id, **kw), "Resources")


def logical_id(base, used):
    """Letters and digits only, each word capitalised: FmsPolicy + shop-cloudfront = FmsPolicyShopCloudfront."""
    name = "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", base))[:200] or "Resource"
    candidate, n = name, 2
    while candidate in used:
        candidate, n = f"{name}{n}", n + 1
    used.add(candidate)
    return candidate


def pick(scanned, region, account, policies, args):
    """The scanned resources this approach owns, as ResourceDefinitions, plus the ones a stack already manages."""
    alerts_topic = f"arn:aws:sns:{region}:{account}:{args.topic_name}"
    topics = {alerts_topic: "AlertsSubscription"}
    if region == "us-east-1":
        topics[args.amr_topic] = "AmrSubscription"
    chosen, managed, used = [], [], set()
    for res in scanned:
        rtype, ident = res["ResourceType"], res.get("ResourceIdentifier") or {}
        values = set(ident.values())
        if rtype == "AWS::FMS::Policy" and not args.no_policies and values & set(policies):
            base = "FmsPolicy-" + policies[(values & set(policies)).pop()]
        elif rtype == "AWS::SNS::Topic" and any(v.split(":")[-1] == args.topic_name for v in values):
            base = "AlertsTopic"
        elif rtype == "AWS::SNS::Subscription" and any(v.rsplit(":", 1)[0] in topics for v in values):
            base = next(topics[v.rsplit(":", 1)[0]] for v in values if v.rsplit(":", 1)[0] in topics)
        elif rtype == "AWS::CloudWatch::Alarm" and args.alarm_name in values:
            base = "ExpiryAlarm"
        elif rtype == "AWS::Oam::Sink":
            base = "MonitoringSink"
        else:
            continue
        if res.get("ManagedByStack"):
            managed.append(f"{rtype} {', '.join(sorted(values))}")
            continue
        chosen.append({"ResourceType": rtype, "LogicalResourceId": logical_id(base, used), "ResourceIdentifier": ident})
    return chosen, managed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--region", required=True)
    parser.add_argument("--out", required=True, help="YAML file to write")
    parser.add_argument("--template-name", help="generated template name (default waf-amr-<region>)")
    parser.add_argument("--topic-name", default="waf-amr-alerts")
    parser.add_argument("--alarm-name", default="waf-amr-DaysToExpiry")
    parser.add_argument("--amr-topic", default=AMR_TOPIC, help="the AWS Managed Rules topic ARN")
    parser.add_argument("--no-policies", action="store_true", help="leave the Firewall Manager policies out")
    parser.add_argument("--scan-id", help="use this finished scan instead of starting one")
    parser.add_argument("--replace", action="store_true", help="delete an earlier generated template of this name")
    args = parser.parse_args(argv)
    name = args.template_name or f"waf-amr-{args.region}"

    session = boto3.Session()
    account = session.client("sts", region_name=args.region).get_caller_identity()["Account"]
    cfn = session.client("cloudformation", region_name=args.region)
    policies = {}
    if not args.no_policies:
        fms = session.client("fms", region_name=args.region)
        try:
            policies = {p["PolicyId"]: p["PolicyName"]
                        for p in list_all(lambda **kw: fms.list_policies(MaxResults=100, **kw), "PolicyList")
                        if p.get("SecurityServiceType") == "WAFV2"}
        except ClientError as err:
            sys.exit(f"Cannot list Firewall Manager policies ({error_code(err)}). Run this in the Firewall Manager "
                     f"administrator account, or add --no-policies.")

    chosen, managed = pick(scan(cfn, args.scan_id), args.region, account, policies, args)
    for line in managed:
        print(f"Already in a stack, left out: {line}")
    if not chosen:
        sys.exit("Nothing to export in this Region.")
    for res in chosen:
        ident = ", ".join(f"{k}={v}" for k, v in res["ResourceIdentifier"].items())
        print(f"Exporting {res['LogicalResourceId']}: {res['ResourceType']} {ident}")

    config = {"DeletionPolicy": "RETAIN", "UpdateReplacePolicy": "RETAIN"}
    try:
        cfn.create_generated_template(GeneratedTemplateName=name, Resources=chosen, TemplateConfiguration=config)
    except ClientError as err:
        if error_code(err) != "AlreadyExists":
            raise
        if not args.replace:
            sys.exit(f"A generated template named {name} already exists. Add --replace, or use --template-name.")
        cfn.delete_generated_template(GeneratedTemplateName=name)
        time.sleep(5)
        cfn.create_generated_template(GeneratedTemplateName=name, Resources=chosen, TemplateConfiguration=config)
    result = wait(lambda: cfn.describe_generated_template(GeneratedTemplateName=name), {"COMPLETE"}, {"FAILED"},
                  TEMPLATE_WAIT, 5, "Generated template")
    for res in result.get("Resources", []):
        for warning in res.get("Warnings") or []:
            props = ", ".join(p.get("PropertyPath", "?") for p in warning.get("Properties") or [])
            print(f"Warning: {res['LogicalResourceId']} ({res['ResourceType']}): {warning.get('Type')}: {props}")
    body = cfn.get_generated_template(GeneratedTemplateName=name, Format="YAML")["TemplateBody"]
    with open(args.out, "w") as f:
        f.write(body)
    imports = os.path.splitext(args.out)[0] + ".import.json"
    with open(imports, "w") as f:
        json.dump(chosen, f, indent=2)
        f.write("\n")
    print(f"Wrote {args.out} ({len(chosen)} resource(s)) and {imports} (--resources-to-import).")
    print("Review the template, put it in Git, then import it into a stack.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### 4c. Review, commit and import

Review before the pull request:

- Every resource has `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`. An import needs a DeletionPolicy, and Retain means that taking a resource out of the stack never deletes it.
- Each policy's `ManagedServiceData` shows the versions from Step 1.
- A **Warning** line from the script, or a warning in the console, means IaC generator couldn't read a property (write-only properties). Fill it in from the console or `aws fms get-policy`.
- If the scan didn't list a resource, for example the subscription to AWS's topic, copy its definition from `waf-amr-console-reference.yaml` below. Add it to the import with its identifier. `aws sns list-subscriptions` gives the subscription ARN.
- Nothing else slipped in.

Git layout:

```text
waf-amr/
├── scripts/
│   ├── amr-inventory.py
│   └── iac-export.py
├── cfn/
│   ├── waf-amr-console-reference.yaml
│   └── oam-link-<region>.yaml             # downloaded in Step 3a, one per Region
└── iac-generator/
    ├── waf-amr-us-east-1.yaml             # the reviewed exports, one per Region
    ├── waf-amr-us-east-1.import.json
    ├── waf-amr-eu-west-2.yaml
    └── waf-amr-eu-west-2.import.json
```

Import into a stack, once per Region, after the pull request is merged:

- **Console:** IaC generator → **Templates** → `waf-amr-<region>` → **Template definition** → **Import to stack**. Stack name: `waf-amr-<region>`. Review, then choose **Import resources**.
- **CLI:**

  ```bash
  aws cloudformation create-change-set --region us-east-1 --stack-name waf-amr-us-east-1 \
    --change-set-name import-1 --change-set-type IMPORT \
    --template-body file://waf-amr-us-east-1.yaml --resources-to-import file://waf-amr-us-east-1.import.json
  aws cloudformation wait change-set-create-complete --region us-east-1 \
    --stack-name waf-amr-us-east-1 --change-set-name import-1
  aws cloudformation describe-change-set --region us-east-1 --stack-name waf-amr-us-east-1 \
    --change-set-name import-1 --query "Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType]" --output table
  aws cloudformation execute-change-set --region us-east-1 --stack-name waf-amr-us-east-1 --change-set-name import-1
  ```

An import only adopts the resources. It creates, deletes and changes nothing, and it doesn't check that the template matches them. So run drift detection afterwards (**Stack actions → Detect drift**). It covers the topic, alarm and sink, but not the policies and subscriptions (fact 5), which is why the daily check watches those. A resource can be in only one stack per Region.

**Web ACLs you manage yourself** (not `FMManagedWebACLV2-...`) export the same way, in their own account: follow 4a with the type `AWS::WAFv2::WebACL`. Don't export Firewall Manager's web ACLs. Firewall Manager creates and updates them from the policy.

### Reference template: what Steps 2 and 3 create

This template isn't for deploying: the template you keep is the export. Use it to check the export, or to describe a resource that the scan didn't list.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Reference only: what console steps 2 and 3 create in the central account, in one Region. The template you
  keep is the one IaC generator exports. Use this file to review that export, or to describe a resource that
  IaC generator didn't list, then import it. Every resource keeps DeletionPolicy and UpdateReplacePolicy
  Retain, which an import needs.

Parameters:
  NotifyEmail:
    Type: String
    Description: The team address that receives the AWS Managed Rules notices and the alarm emails.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
  AlertsTopicName:
    Type: String
    Default: waf-amr-alerts
  AlarmName:
    Type: String
    Default: waf-amr-DaysToExpiry
  ThresholdDays:
    Type: Number
    Default: 60
    MinValue: 1
    Description: Alarm when any version has this many days or fewer left (60 = AWS Security Blog example).

Conditions:
  InUsEast1: !Equals [!Ref "AWS::Region", us-east-1]

Resources:
  # Step 2a, us-east-1 only: one subscription covers every versioned AWS Managed Rules group.
  AmrSubscription:
    Type: AWS::SNS::Subscription
    Condition: InUsEast1
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications
      Protocol: email
      Endpoint: !Ref NotifyEmail

  # Step 2b: the alerts topic. The default access policy lets alarms in this account publish to it.
  AlertsTopic:
    Type: AWS::SNS::Topic
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicName: !Ref AlertsTopicName
      DisplayName: WAF AMR alerts

  AlertsSubscription:
    Type: AWS::SNS::Subscription
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: !Ref AlertsTopic
      Protocol: email
      Endpoint: !Ref NotifyEmail

  # Step 3c: one alarm for every account linked to this Region's monitoring sink, one contributor per version.
  ExpiryAlarm:
    Type: AWS::CloudWatch::Alarm
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      AlarmName: !Ref AlarmName
      AlarmDescription: !Sub >-
        An AWS WAF managed rule group version used in this organization expires in ${ThresholdDays} days or
        less. Each version is a separate contributor. Change the version in the Firewall Manager policy (or
        the web ACL), then export it again with IaC generator.
      Metrics:
        - Id: q1
          # In a monitoring account, the query also reads the metrics of every linked source account.
          Expression: 'SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC'
          Period: 300
          ReturnData: true
      ComparisonOperator: LessThanOrEqualToThreshold
      Threshold: !Ref ThresholdDays
      EvaluationPeriods: 1
      DatapointsToAlarm: 1
      TreatMissingData: notBreaching
      AlarmActions:
        - !Ref AlertsTopic

Outputs:
  AlertsTopicArn:
    Value: !Ref AlertsTopic
```

---

## Step 5. The daily check (Lambda)

The Lambda is ops-monitor, which you already have, running its `waf-amr` check with this approach's settings. Every morning it reads every account and emails one report. **It creates and changes nothing** (`auto_subscribe` is false), so the console stays the only place where changes are made, and the export stays complete.

### What it reports

| Finding | In the email | What to do |
|---|---|---|
| A topic in use with no confirmed subscription | "No email subscription for … (used by …; Firewall Manager policies: …)", or "… is not confirmed yet" | Step 2, then sync |
| An alerts topic that doesn't exist | "The alerts topic … does not exist" | Step 2b, or remove the Region from `alert_regions` |
| A subscription filter that leaves out rule groups in use | "… has a filter that leaves out rule groups in use" | Remove the filter in the console, then sync |
| A policy that pins a version close to expiry | "Firewall Manager policy … pins … which expires in N days" | Change the version in the policy, then sync |
| A web ACL that uses a version close to expiry | "… expires in N days. Pinned by: …" | The same, or change the web ACL if Firewall Manager doesn't manage it |
| No expiry alarm in a Region that needs one | "The expiry alarm … is missing in …" | Step 3c |
| Central account not a monitoring account in a Region | "The central account isn't a CloudWatch monitoring account in …" | Step 3a |
| An account that doesn't share its metrics | "… doesn't share its CloudWatch metrics with the central account …" | Step 3b: its OU and Region in the StackSet, with Metrics in the link |
| A policy changed since the last run | Added / Removed lines: its versions and its "settings fingerprint" | Check that the change was approved, then sync |
| A rule group version added or removed in any account | Added / Removed lines | Nothing; it's the record |
| Policies that can't be read | "cannot read the Firewall Manager policies in …" | Run ops-monitor in the Firewall Manager administrator account, or leave `fms_regions` empty |

### Settings

In ops-monitor's `lambda/settings.json`:

```json
"waf-amr": {
  "expiry_warn_days": 60,
  "expiry_alarm_name": "waf-amr-DaysToExpiry",
  "alerts_topic_name": "waf-amr-alerts",
  "alert_regions": [
    "us-east-1",
    "eu-west-2"
  ],
  "filter_mode": "none",
  "auto_subscribe": false,
  "alarm_mode": "central",
  "fms_regions": [
    "us-east-1",
    "eu-west-2"
  ]
}
```

Three of these differ from the defaults:

- `auto_subscribe: false` reports missing subscriptions and filters, and creates nothing.
- `alarm_mode: "central"` expects the alarm (`expiry_alarm_name`) in the central account in each Region where versioned rule groups are in use, and checks that the accounts using them share their metrics with it.
- `fms_regions` reads the Firewall Manager WAF policies in these Regions. The Lambda reads them with its own role, so ops-monitor must run in the Firewall Manager administrator account. If it runs elsewhere, leave the list empty. The rest still works.

`alert_regions` lists the Regions where you created `waf-amr-alerts` (Step 2b). The email address is the ops-monitor stack's `NotifyEmail`.

### Extra Lambda permissions

This statement goes in the Lambda role in `cfn/ops-monitor.yaml`, after the `SubscribeEmail` statement. It's read-only. The reader role in the member accounts doesn't change.

<!-- role -->
```yaml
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
```

### Sample email

This is day 2 of the offline test. Overnight, four things changed:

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

How to read it:

- Change 1 appears twice: once for the policy that pins the version, and once for the account whose web ACL uses it. The alarm fires too.
- Change 2 appears under Added / Removed: the new version, the old one, and the policy's new settings fingerprint. That's the cue to check the change was approved and to sync the IaC.
- Change 3 is a missing subscription. Do Step 2a again, then sync it (the new subscription has a new ARN).
- Change 4: the central alarm can't see dev-app's metrics in eu-west-2. Link that account with Metrics (Step 3b).

### The check's code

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

### Deploy it

1. Replace `lambda/checks/waf_amr.py` in your ops-monitor repository with the code above.
2. Replace the `"waf-amr"` block in `lambda/settings.json` with the settings above, with your Regions.
3. Add the `WafAmrCentralReads` statement above to the Lambda role in `cfn/ops-monitor.yaml`.
4. Raise a pull request. After the merge, run the `ops-monitor-deploy` workflow with action `lambda`: deploy = no, review the change set, then deploy = yes.
5. Run it once on demand: action `run-now` with checks `waf-amr`, or the CLI command in [Test it](#test-it).

`README-ops-monitor.md` has the same code and settings, so the two READMEs agree.

---

## After every console change: keep the IaC in sync

The loop, for every approved change:

1. Make the change in the console.
2. The same day, sync the IaC (below) and raise a pull request. The diff is the change; link it in the change request.
3. The next morning, check that the daily email's **Added / Removed since last run** matches.

### If the resource isn't in a stack yet

Run Step 4 again with `--replace`, or in the console open the generated template, go to **Template resources**, select the resource and choose **Resync**. Commit the new YAML.

### If it's already in a stack: take it out and import it again (recommended)

This is AWS's "resolve drift with an import operation" procedure, and it never writes to the resource. For example, after a change to `shop-cloudfront`, which is `FmsPolicyShopCloudfront` in the stack `waf-amr-us-east-1`:

1. **Take it out of the stack.** Remove `FmsPolicyShopCloudfront` from the stack's template and update the stack (console: **Update → Replace current template**, or your pipeline). The stack events show `DELETE_SKIPPED`: because of `DeletionPolicy: Retain`, the policy itself is untouched.
2. **Export it again.** Run `python3 iac-export.py --region us-east-1 --out sync.yaml --replace`. Only the policy is exported now. Everything else shows as "Already in a stack, left out".
3. **Put it back.** Paste the policy from `sync.yaml` into the stack's template. Then import it with **Stack actions → Import resources into stack**, or with `create-change-set --change-set-type IMPORT`, the full template and `--resources-to-import file://sync.import.json`.
4. **Commit** the stack's template. The pull request diff shows exactly what changed in the console.

### Alternative: update the stack instead (writes to the resource)

Change the resource in the stack's template to match the console, then deploy a normal stack update. CloudFormation then calls the update API with the template's values, so any difference between the template and the console is applied to the live policy. Review the change set carefully. These commands show the live values:

```bash
# Names and IDs of the WAF policies
aws fms list-policies --region us-east-1 \
  --query "PolicyList[?SecurityServiceType=='WAFV2'].[PolicyName,PolicyId]" --output table
# The whole live policy
aws fms get-policy --region us-east-1 --policy-id <PolicyId> --query Policy --output json
# Only its rule groups and versions, readable
aws fms get-policy --region us-east-1 --policy-id <PolicyId> \
  --query Policy.SecurityServicePolicyData.ManagedServiceData --output text | python3 -m json.tool
```

### Subscriptions are replaced, not changed

If someone unsubscribes and you subscribe again (Step 2), the new subscription has a new ARN. The stack still points at the old one, which no longer exists. Take the old resource out of the stack (step 1 above), then export and import the new one (steps 2 to 4).

---

## What happens when something changes

| Event | What you see | What to do |
|---|---|---|
| AWS releases a new version of a rule group | An email from the AWS Managed Rules topic | Decide when to move. Change the version in the policy, then sync. |
| A pinned version reaches 60 days | An alarm email (`waf-amr-alerts`) and the daily email | Change the version in the policy, then sync |
| A version expires before anyone moves it | The alarm and daily warnings before it; then AWS switches the web ACLs to the default version | Pin a supported version in the policy, then sync |
| Someone changes a policy in the console | Daily email: Added / Removed lines for that policy | Check that it was approved, then sync |
| A new Firewall Manager WAF policy | Daily email: the new policy's lines. Its AWS managed rule groups are already covered by the subscription. | Export it (Step 4) and import it |
| Someone unsubscribes, or nobody confirms within 48 hours | Daily email: "No email subscription for …" | Step 2 again, then sync (new ARN) |
| A new account joins a targeted OU | Firewall Manager applies the policies, and the StackSet links the account | Nothing, unless the daily email says the account doesn't share its metrics |
| Policies in a new Region | Daily email: alarm missing, or no monitoring account, in that Region | Steps 2b and 3a to 3c there. Add the Region to `fms_regions` and `alert_regions`. Then Step 4. |
| A rule group gets no traffic for over 3 hours | The alarm has no data for it and treats it as OK | Nothing. The daily check still reads the last value. |

---

## Test it

```bash
# 1. Subscriptions: every topic should show "confirmed"
python3 amr-inventory.py --regions us-east-1 eu-west-2 --email cloud-ops@example.com

# 2. The alarm: its state. To see which accounts it covers, run this query in
#    CloudWatch → Metrics → All metrics → Multi source query → Editor:
#    SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY AWS.AccountId, "ManagedRuleGroup", "Version"
aws cloudwatch describe-alarms --region us-east-1 --alarm-names waf-amr-DaysToExpiry \
  --query "MetricAlarms[].[AlarmName,StateValue,StateReason]" --output table

# 3. The email path: send a test message through the alerts topic
aws sns publish --region us-east-1 --topic-arn arn:aws:sns:us-east-1:<central account ID>:waf-amr-alerts \
  --subject "Test: WAF AMR alerts" --message "Test message for the WAF AMR alerts topic."

# 4. The daily check, on demand (the report arrives by email)
aws lambda invoke --region us-east-1 --function-name ops-monitor --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out --payload '{"checks": ["waf-amr"], "source": "on-demand"}' \
  out.json && cat out.json

# 5. After each import: drift detection (covers the topic, alarm and sink)
aws cloudformation detect-stack-drift --region us-east-1 --stack-name waf-amr-us-east-1
```

---

## Costs and limits

- **Alarm.** A Metrics Insights alarm costs $0.10 a month (AWS blog), and you have one per alarm Region. A query returns at most 500 time series, and `ORDER BY MIN() ASC` keeps the versions closest to expiry. Alarms read the last 3 hours of data.
- **Cross-account observability.** No extra cost for metrics. Each account can have one sink per Region, and a member account can share with up to five monitoring accounts.
- **IaC generator.** 10 scans a day (for scans of fewer than 10,000 resources). A partial scan takes up to 100 resource types and expires after 30 days, so `--scan-id` can reuse one. Up to 500 resources per template and 1,000 generated templates per account.
- **Daily check.** See `README-ops-monitor.md`.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- One shared SNS topic for versioned AWS Managed Rules groups; subscribe in us-east-1.
- Track `DaysToExpiry` and set an alarm on it. The AWS WAF guide gives no number of days. An expired AWS Managed Rules version moves to the rule group's default version.
- Firewall Manager first and last rule groups, and versioning in the Firewall Manager policy. The policy's rule groups are in `ManagedServiceData`.
- Cross-account observability: one sink per Region per account, managed by the monitoring account. Links are managed by the source account. A source account can share with up to five monitoring accounts. No extra cost for metrics. Organizations is recommended so that new accounts are onboarded. The organization template must be downloaded before the first account is linked, and AWS's steps deploy it as a StackSet from the management account.
- In a monitoring account, Metrics Insights alarms watch the source accounts too, and `AWS.AccountId` filters or groups by account.
- Multi-time-series alarms (`GROUP BY` and `ORDER BY`): the alarm goes into ALARM as soon as one contributor does, and each breaching contributor gets its own contributor event.
- IaC generator works on resources that CloudFormation doesn't manage yet. Partial scans take up to 100 resource types. Scans expire after 30 days. The quotas in Costs and limits. Deletion policy and update replace policy options. Import to stack, and resync from the Template resources tab. Write-only properties must be filled in by hand.
- Import: each imported resource needs a `DeletionPolicy`. An import creates, deletes and changes nothing. CloudFormation doesn't check that the template matches the resource. The same resource can't be in two stacks in one Region. Run drift detection afterwards.
- Resolving drift with an import: Retain, take the resource out of the stack, then import it with its current state.
- Resource type support: `AWS::FMS::Policy` and `AWS::SNS::Subscription` support import but not drift detection. `AWS::SNS::TopicInlinePolicy` isn't supported by IaC generator.
- SNS deletes unconfirmed subscriptions after 48 hours. Confirming with `AuthenticateOnUnsubscribe` means only the topic owner or the subscription owner can unsubscribe, with AWS credentials.

**My choices (change them freely)**

- One alarm per Region in the central account, through cross-account observability, instead of one per account. Grouping by version only, not by account, because a version expires on the same day in every account. The daily email says which accounts use it.
- The alarm settings: Minimum, 5-minute period, 60 days or fewer, 1 of 1 datapoints, missing data treated as good. They come from the AWS Security Blog example (December 2021); the AWS WAF guide doesn't set them.
- Retain for both policies on every exported resource. One generated template, and one stack, per Region.
- The names: `waf-amr-alerts`, `waf-amr-DaysToExpiry`, `waf-amr-<region>`, `oam-link-<region>`, and the logical IDs the script builds.
- Which resources `iac-export.py` picks (by type and name), and the extra `.import.json` file.
- Report-only daily check (`auto_subscribe: false`), so that the console stays the only place where changes are made.
- The settings fingerprint: SHA-256 of the policy without its ID, ARN, update token and status.
- Re-import (not a stack update) as the default way to sync a console change.
- Authenticated confirmation for every subscription.
- Python and boto3 in CloudShell for the two scripts.

---

## References

Every link is AWS documentation unless it says **AWS blog**, **What's New** or **re:Post**.

**AWS WAF and Firewall Manager**

- Getting notified of new versions and updates: one shared topic, subscribe in us-east-1. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html>
- Tracking a rule group's version expiration: `DaysToExpiry` and its alarm. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html>
- Version expiration for managed rule groups: an expired version moves to the default version. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html>
- Best practices for handling managed rule group versions. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-best-practice.html>
- Firewall Manager rule group management: first and last rule groups. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-policies-rule-groups.html>
- Creating a Firewall Manager AWS WAF policy ("Enable versioning"). <https://docs.aws.amazon.com/waf/latest/developerguide/create-policy.html>
- SecurityServicePolicyData (`ManagedServiceData`). <https://docs.aws.amazon.com/fms/2018-01-01/APIReference/API_SecurityServicePolicyData.html>
- **AWS blog**, "How to customize behavior of AWS Managed Rules for AWS WAF" (December 2021): the alarm settings. <https://aws.amazon.com/blogs/security/how-to-customize-behavior-of-aws-managed-rules-for-aws-waf/>

**Amazon SNS**

- Email subscriptions: unconfirmed subscriptions are deleted after 48 hours. <https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html>
- ConfirmSubscription: `AuthenticateOnUnsubscribe`. <https://docs.aws.amazon.com/sns/latest/api/API_ConfirmSubscription.html>
- Security best practices: enforce authentication on unsubscribe, and where the token is in the confirmation link. <https://docs.aws.amazon.com/sns/latest/dg/sns-security-best-practices.html>
- **re:Post** Knowledge Center: prevent unintended email unsubscribes (confirm in the console with the copied link). <https://repost.aws/knowledge-center/prevent-unsubscribe-all-sns-topic>

**Amazon CloudWatch**

- Cross-account observability: sinks, links, five monitoring accounts, no extra cost for metrics. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Unified-Cross-Account.html>
- Link monitoring accounts with source accounts: console steps, when to download the organization template, the StackSet. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Unified-Cross-Account-Setup.html>
- Alarms on Metrics Insights queries: in a monitoring account they watch source accounts too. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-alarms.html>
- Metrics Insights query syntax: `AWS.AccountId`, `CURRENT_ACCOUNT_ID()`. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-querylanguage.html>
- Multi-time-series alarms: contributors. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/multi-time-series-alarm.html>
- Metrics Insights quotas: 500 time series per query, 3 hours of data for alarms. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-limits.html>
- `AWS::Oam::Link`: `ResourceTypes` (`AWS::CloudWatch::Metric`). <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-oam-link.html>
- **What's New**, December 2023: cross-account Metrics Insights queries and alarms. <https://aws.amazon.com/about-aws/whats-new/2023/12/amazon-cloudwatch-cross-account-metrics-insights/>
- **AWS blog**, "Getting per-resource alarm notifications with Amazon CloudWatch": $0.10 per alarm per month. <https://aws.amazon.com/blogs/mt/getting-per-resource-alarm-notifications-with-amazon-cloudwatch/>

**AWS CloudFormation**

- Generate templates from existing resources with IaC generator: resources not managed by CloudFormation, 30-day scans, quotas. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC.html>
- Start a resource scan: partial scans, up to 100 resource types. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-start-resource-scan.html>
- Create a template from scanned resources: deletion policy and update replace policy. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-template-from-scanned-resources.html>
- Create a stack from scanned resources: Import to stack, and resync on the Template resources tab. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-stack-from-scanned-resources.html>
- Resolve write-only properties. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC-write-only-properties.html>
- Import resources manually: considerations (DeletionPolicy, no template check, one stack per Region, drift detection afterwards). <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/import-resources-manually.html>
- Resolve drift with an import operation. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-resolve-drift.html>
- Resource type support: import, drift detection and IaC generator, per type. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>

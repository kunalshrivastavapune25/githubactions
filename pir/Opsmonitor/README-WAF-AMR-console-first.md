# AWS WAF managed rule groups with Firewall Manager: console first, then IaC generator

**Version 3.6, 9 December 2026.**

- **New in 3.6: the daily email opens with a summary.** A header (report date, scope, total alerts), a summary table of the checks, then a BAU part and a FinOps part with each check's summary, findings, accounts and recommended action, and the links to the full report. The WAF report and every issue follow, in the details. See the sample email in [Step 5](#step-5-the-daily-check-ops-monitor).
- **New in 3.5: the daily check needs only the IMS mailbox.** An account is fine once `IMS_AWS_Accounts@tescoinsurance.com` is subscribed and confirmed there. Your own address isn't checked. Also: deploy all three code files together (Step 5). With only `checks/waf_amr.py` new, the email says that the WAF report can't be shown.
- **New in 3.4: the WAF report in the daily email.** The WAF section now opens with one analysis per account: its web ACLs (and, in the central account, its policies), its rule groups by kind with the nearest expiry, whether both addresses are subscribed to AWS's topic there, whether its alarms email both addresses, and a numbered list of what to do in that account. It needs one more permission in the reader role. See [Step 5](#step-5-the-daily-check-ops-monitor).
- **New in 3.3: AWS's topic is subscribed per account.** A subscription notifies only the account it's made in, so every account that uses a versioned rule group subscribes its own two addresses to AWS's topic (us-east-1), not just the central account. The worklist checks each account and gives the steps, and the export includes them.
- **New in 3.2: what each worklist line means.** Step 1 now has a table of every `action` in the worklist's CSV: three of them mean nothing to do, and none of those is about your own rule groups. The worklist now lists your own rule groups by name ("your own rule group"), and marks the IP reputation lists in each policy as "not versioned".
- **New in 3.1: two addresses on every email subscription.** The client's mailbox `IMS_AWS_Accounts@tescoinsurance.com` and your own `kunal.shrivastava@tescoinsurance.com`, so that you can confirm your subscriptions and see every notice and alarm yourself. The worklist and the daily check look for both. See [The two addresses](#the-two-addresses).
- **The Firewall Manager policy is a console-only exception, agreed with the client.** Its rule group versions are changed in the console, and the policy isn't exported to IaC.
- **New: `waf-amr-worklist.py`.** Run it in each account. It lists every web ACL there, Firewall Manager's and your own, each AWS managed rule group and version, the days left, the alarms and who they email. Then it prints the console steps that account still needs.
- **The export now covers your own web ACLs** as well as each account's alarm, topic and subscriptions. It never exports a Firewall Manager policy or a Firewall Manager web ACL.
- Unchanged since version 2: the expiry alarms are in each account that uses a pinned version, not in the central account.

This README covers the AWS managed rule groups in your web ACLs: who is told about new versions, who is warned before a version expires, how the changes get into Git, and the daily check that reports anything missing or changed. **Every change is made by hand in the console.** Your own web ACLs and the alarms are then exported to CloudFormation with IaC generator; the Firewall Manager policies are not.

| Step | What | How |
|---|---|---|
| 1. Find | In each account: every web ACL (Firewall Manager's and your own), its AWS managed rule groups and versions, the days left, the alarms, and the steps still to do | `waf-amr-worklist.py` (read-only), and the daily email for which accounts to look at |
| 2. Subscribe | The two addresses to AWS's managed rules topic, once, in the central account (us-east-1) | Console |
| 3. Alarm | In each account and Region that uses a pinned version: an alerts topic, a subscription for each of the two addresses, and one `DaysToExpiry` alarm for every rule group. Versions are moved in the policy or the web ACL. | Console, following the worklist |
| 4. Export | Your own web ACLs, and each account's alarm, topic and subscriptions (plus the subscriptions to AWS's topic in the central account). Reviewed, put in Git, imported into stacks | Console (IaC generator), or `iac-export.py` |
| 5. Check | Every morning: versions without an alarm that emails someone, versions close to expiry, version and policy changes, the subscriptions to AWS's topic | ops-monitor's `waf-amr` check, report-only |

After that, every console change follows one loop: **change in the console → Step 4 again → pull request**, except for the Firewall Manager policies, where the daily email is the record. [After every console change](#after-every-console-change-keep-the-iac-in-sync) has the exact steps.

**About "metrics".** AWS WAF publishes the `DaysToExpiry` metrics itself, in the account that uses the version. They aren't resources, so there is nothing to export. What you export is what watches them: each account's alarm, its topic and the subscriptions.

All the code is in this file: two scripts (Steps 1 and 4) and two reference templates (Steps 2 and 3). The daily check is in ops-monitor (`lambda/checks/waf_amr.py`), already deployed, so this README only gives its settings.

Everything was tested offline against simulated AWS responses, and the samples below are real output of those tests. The accounts and web ACLs in them are made up. None of it has run against a real AWS account yet, so try the scripts in a non-production account first.

Last checked against AWS documentation: 8 December 2026.

---

## Contents

1. [Task list](#task-list)
2. [Who does what](#who-does-what)
3. [Read this first: six facts that shape this approach](#read-this-first-six-facts-that-shape-this-approach)
4. [What lives where](#what-lives-where)
5. [Step 1. Find what each account needs](#step-1-find-what-each-account-needs)
6. [Step 2. Subscribe the two addresses to AWS's topic](#step-2-subscribe-the-two-addresses-to-awss-topic)
7. [Step 3. An expiry alarm in each account](#step-3-an-expiry-alarm-in-each-account)
8. [Step 4. Export with IaC generator](#step-4-export-with-iac-generator)
9. [Step 5. The daily check (ops-monitor)](#step-5-the-daily-check-ops-monitor)
10. [After every console change: keep the IaC in sync](#after-every-console-change-keep-the-iac-in-sync)
11. [What happens when something changes](#what-happens-when-something-changes)
12. [Test it](#test-it)
13. [Clean up the central parts of the 5 December version](#clean-up-the-central-parts-of-the-5-december-version)
14. [Costs and limits](#costs-and-limits)
15. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
16. [References](#references)

---

## Task list

In this order. Every console change goes under an approved change request.

| # | Task | Where |
|---|---|---|
| 1 | Run the worklist in each account that has web ACLs. Start with the accounts and Regions that the daily email names. Each run prints that account's TO DO list. | [Step 1](#step-1-find-what-each-account-needs) |
| 2 | Check that every rule group you depend on is pinned: in its Firewall Manager policy, or in your own web ACL. The worklist shows `Default` for any that isn't. | [3d](#3d-change-a-version) |
| 3 | In the central account, and in each account that uses a versioned rule group (us-east-1): `IMS_AWS_Accounts@tescoinsurance.com` and `kunal.shrivastava@tescoinsurance.com` subscribed to AWS's managed rules topic and confirmed with authentication. The worklist says which accounts need it. You confirm yours from your inbox; for the team mailbox, ask whoever reads it to forward you the confirmation email, within 48 hours. The team mailbox's confirmed subscription closes SCTASK0019525 (RITM0019743). The worklist checks both when you run it there. | [Step 2](#step-2-subscribe-the-two-addresses-to-awss-topic) |
| 4 | Work through each account's TO DO list: alerts topic, a subscription for each of the two addresses, one alarm for every rule group, then the old Bot Control alarms deleted, and any version close to expiry moved | [Step 3](#step-3-an-expiry-alarm-in-each-account) |
| 5 | Deploy the 9 December daily check: the reader role's one new permission, the IMS mailbox in `subscription_emails` in ops-monitor's `settings.json`, and the eight code files. Then run it | [Step 5](#step-5-the-daily-check-ops-monitor) |
| 6 | Export to IaC, account by account: the web ACLs of yours that you changed, and the alarm, topic and subscriptions. Review, pull request, merge, import, drift detection. | [Step 4](#step-4-export-with-iac-generator) |
| 7 | Test: the worklist says "Nothing to do" in each account, and the daily email's WAF section is clean | [Test it](#test-it) |
| 8 | From then on, after every console change to a web ACL or an alarm: export again and raise a pull request. Policy changes: the daily email is the record. | [After every console change](#after-every-console-change-keep-the-iac-in-sync) |

Only if you set up any central part of the 5 December version: [clean it up](#clean-up-the-central-parts-of-the-5-december-version).

---

## Who does what

| Role | Does |
|---|---|
| Whoever makes the change | Under an approved change request: the console change (policy, web ACL, subscription, alarm), then the export (Step 4) and the pull request |
| Whoever reads `IMS_AWS_Accounts@tescoinsurance.com` | Forwards each **AWS Notification - Subscription Confirmation** email that arrives there to `kunal.shrivastava@tescoinsurance.com`, without opening its link, and reads the notices and alarms |
| Reviewer | Approves the pull request. The YAML diff must match the change request. |
| Whoever reads the daily email | Acts on the WAF issues, and checks that **Added since the last run** and **Removed since the last run** match approved changes |

---

## Read this first: six facts that shape this approach

1. **Every account needs its own subscription to AWS's topic.** Every versioned AWS Managed Rules group publishes to the same AWS-owned SNS topic, `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`, and AWS says to subscribe in us-east-1. A subscription notifies only the account it is made in, so each account that uses a versioned group subscribes once per address, in us-east-1. One confirmed subscription with no filter covers every web ACL in that account, Firewall Manager's and your own, including rule groups added later. So you never subscribe per web ACL or per rule group. The central account needs one too, because that is where the Firewall Manager policies are set. AWS Marketplace rule groups have their own topics, and the worklist names them.

2. **Where a version is set depends on who owns the web ACL.** Firewall Manager puts a policy's rule groups into each account's `FMManagedWebACLV2-...` web ACL as "first" and "last" rule groups: change their version in the policy ("Enable versioning", then the version), never in that web ACL. In a member account they show as rules named `PREFMManaged-...` (first) and `POSTFMManaged-...` (last), and the console won't let you edit them there: only the policy, in the central account, can. In your own (local) web ACLs, the version is in the web ACL's rule. A rule group with versioning off uses its default version, which AWS changes when it chooses. A pinned version stays until you change it. When it expires, AWS moves it to the default version.

3. **`DaysToExpiry` is in the accounts that use the version, so the alarms go there.** AWS WAF publishes the metric in the account and Region of the web ACL (us-east-1 for CloudFront), while the web ACL evaluates traffic. For Firewall Manager web ACLs, those are the member accounts, not the Firewall Manager administrator account. So each of those accounts gets its own topic, subscriptions and alarm, and no metrics are shared with the central account. One alarm per account and Region covers every web ACL and rule group there.

4. **IaC generator exports only resources that no stack manages.** Export each resource once and import it into a stack. From then on, sync it as described in [After every console change](#after-every-console-change-keep-the-iac-in-sync). The export script lists resources that are already in a stack and leaves them out.

5. **The Firewall Manager policy stays out of IaC, and the daily check is its record.** That's the exception agreed with the client: CloudFormation can't detect drift on a Firewall Manager policy. SNS subscriptions support import but not drift detection either, so an unsubscribe never shows as drift. The daily check covers both. It records each policy's rule groups, versions and a fingerprint of its settings, and reports any change the next morning. It also reports any alarm whose topic has no confirmed subscription, and a missing or unconfirmed subscription to AWS's topic.

6. **No SNS topic policy is needed, which keeps the export complete.** Each alarm and its topic are in the same account, and the console's default access policy lets the topic owner publish. That matters because IaC generator can't export topic policies: `AWS::SNS::TopicInlinePolicy` isn't supported by IaC generator, and `AWS::SNS::TopicPolicy` isn't in its support list.

---

## What lives where

**Central account** = the Firewall Manager administrator account (`security_infra`). ops-monitor runs there too.

| Resource | Account | Region | Changed in | In IaC as |
|---|---|---|---|---|
| Firewall Manager WAF policies | Central | Each policy's Region (CloudFront policies: us-east-1, shown as "Global" in the console) | The console | Not in IaC: the agreed exception |
| `FMManagedWebACLV2-...` web ACLs | Member accounts | Same as the policy | Firewall Manager, from the policy | Not exported. The policy is their source. |
| Your own web ACLs | Their accounts | Their Region (CloudFront: us-east-1) | The console | `AWS::WAFv2::WebACL`, exported from that account |
| The two addresses' subscriptions to AWS's managed rules topic | Central, and each account that uses a versioned group | us-east-1 only | Step 2 | Two `AWS::SNS::Subscription` in each of those accounts, exported from that account |
| `waf-managed-rule-expiry-alerts` topic and the two addresses' subscriptions | Each alarm account | Each alarm Region | Step 3a | `AWS::SNS::Topic`, two `AWS::SNS::Subscription`, exported from that account |
| `waf-managed-rule-days-to-expiry` alarm | Each alarm account | Each alarm Region | Step 3b | `AWS::CloudWatch::Alarm`, exported from that account |
| ops-monitor Lambda (`waf-amr` check) | Central | us-east-1 | Already deployed | The ops-monitor stack |

**Alarm accounts and Regions** = every account whose web ACLs, Firewall Manager's or your own, use a pinned version: in us-east-1 for CloudFront web ACLs, and in the web ACL's own Region for Regional ones (Application Load Balancer, API Gateway). The worklist tells you, account by account.

### The two addresses

Every email subscription in this README, to AWS's topic and to each alerts topic, is made twice, once for each address:

| Address | Whose | Who confirms it |
|---|---|---|
| `IMS_AWS_Accounts@tescoinsurance.com` | The team mailbox: the address the client gave in RITM0019743 | You, with the link from its confirmation email, which whoever reads that mailbox forwards to you |
| `kunal.shrivastava@tescoinsurance.com` | Yours, so that you can confirm your own subscriptions and see every notice and alarm | You, from your own inbox |

Your address is in addition to the team mailbox, never instead of it: the request is done when the team mailbox's subscriptions are confirmed.

---

## Step 1. Find what each account needs

`waf-amr-worklist.py` reads one account, the one you're signed in to, and changes nothing. Run it in AWS CloudShell in each account that has web ACLs. The script is at the end of this step. It replaces the one in the earlier zip, which took only one `--email`. To get it into CloudShell, copy it into a new file on your machine and save it as `waf-amr-worklist.py` (in Notepad, **Save as type: All files**, so that it doesn't become `.txt`). Then in CloudShell choose **Actions → Upload file**.

```bash
python3 waf-amr-worklist.py --regions us-east-1 eu-west-1 \
    --email IMS_AWS_Accounts@tescoinsurance.com --email kunal.shrivastava@tescoinsurance.com \
    --csv worklist.csv | tee worklist.txt
```

`--email` is there once for each of the two addresses. For each one, the worklist checks that it has a confirmed subscription on every topic that needs one, and gives a step for each that hasn't: subscribe it, or confirm its pending email.

**Which accounts.** Start with the daily email (Step 5). Its WAF section names every account and Region where a pinned version has no alarm that emails someone. Then run the worklist in each of those accounts, and in any other account with web ACLs of your own. Download `worklist.csv` and `worklist.txt` with **Actions → Download file**.

Sample output, from a made-up account with a Firewall Manager web ACL, two web ACLs of its own, and the 2 December Bot Control alarm:

```text
$ python3 waf-amr-worklist.py --regions us-east-1 eu-west-1 \
    --email IMS_AWS_Accounts@tescoinsurance.com --email kunal.shrivastava@tescoinsurance.com \
    --csv worklist.csv | tee worklist.txt
WAF managed rule groups in account 222222222222, 2026-12-09 00:30 UTC. Read-only.

=== us-east-1 ===
Web ACLs: 2 (1 Firewall Manager, 1 local)
  FMManagedWebACLV2-cf-sites-1733212345678  [CLOUDFRONT, Firewall Manager (cf-sites)]
      first  AWS/AWSManagedRulesCommonRuleSet  Default  (default version)
      first  AWS/AWSManagedRulesBotControlRuleSet  Version_3.0  (180 days left)
      first  cf-sites-exceptions  (your own rule group: no versions, nothing to do)
  shop-cf-acl  [CLOUDFRONT, local]
      rule   AWS/AWSManagedRulesCommonRuleSet  Version_1.12  (45 days left)
      rule   AWS/AWSManagedRulesAmazonIpReputationList  (not versioned)
Alarms on DaysToExpiry: 1
  waf-AWSManagedRulesBotControlRuleSet-days-to-expiry: watches only AWSManagedRulesBotControlRuleSet; emails kunal.shrivastava@tescoinsurance.com; waiting for confirmation: IMS_AWS_Accounts@tescoinsurance.com
TO DO in us-east-1:
  1. Confirm the pending email IMS_AWS_Accounts@tescoinsurance.com on topic waf-managed-rule-expiry-alerts: copy the Confirm subscription link from the AWS Notification email without opening it (for a mailbox you can't read, its owner forwards it); SNS > Subscriptions > select it > Confirm subscription > paste the link. (Email gone: Request confirmation.)
  2. Create the expiry alarm waf-managed-rule-days-to-expiry: CloudWatch > Alarms > Create alarm > Select metric > Query (or Multi source query) > Editor > paste the query below > Run > Select metric. Period 5 minutes; Static, Lower/Equal, 60; Datapoints to alarm 1 out of 1; missing data: treat as good. Next > In alarm: Select an existing SNS topic, waf-managed-rule-expiry-alerts > Next > Name waf-managed-rule-days-to-expiry > Next > Create alarm.
        SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC
  3. Once waf-managed-rule-days-to-expiry shows OK, delete alarm waf-AWSManagedRulesBotControlRuleSet-days-to-expiry: it watches only AWSManagedRulesBotControlRuleSet, so a rule group or version pinned later would have no alarm. CloudWatch > Alarms > select it > Actions > Delete.
  4. AWS/AWSManagedRulesCommonRuleSet Version_1.12 expires in 45 days. Move it to a newer version in web ACL shop-cf-acl (here): open the rule group > Edit > Version > Save rule, then save.

=== eu-west-1 ===
Web ACLs: 1 (0 Firewall Manager, 1 local)
  alb-acl  [REGIONAL, local]
      rule   AWS/AWSManagedRulesBotControlRuleSet  Version_3.0  (150 days left)
Alarms on DaysToExpiry: none
TO DO in eu-west-1:
  1. Create the alerts topic (skip if waf-managed-rule-expiry-alerts already exists here): SNS > Topics > Create topic > Standard, name waf-managed-rule-expiry-alerts > Create topic.
  2. Subscribe IMS_AWS_Accounts@tescoinsurance.com: SNS > Topics > waf-managed-rule-expiry-alerts > Create subscription > Email, IMS_AWS_Accounts@tescoinsurance.com > Create subscription. Then copy the Confirm subscription link from the AWS Notification email without opening it; SNS > Subscriptions > select it > Confirm subscription > paste the link.
  3. Subscribe kunal.shrivastava@tescoinsurance.com: SNS > Topics > waf-managed-rule-expiry-alerts > Create subscription > Email, kunal.shrivastava@tescoinsurance.com > Create subscription. Then copy the Confirm subscription link from the AWS Notification email without opening it; SNS > Subscriptions > select it > Confirm subscription > paste the link.
  4. Create the expiry alarm waf-managed-rule-days-to-expiry: CloudWatch > Alarms > Create alarm > Select metric > Query (or Multi source query) > Editor > paste the query below > Run > Select metric. Period 5 minutes; Static, Lower/Equal, 60; Datapoints to alarm 1 out of 1; missing data: treat as good. Next > In alarm: Select an existing SNS topic, waf-managed-rule-expiry-alerts > Next > Name waf-managed-rule-days-to-expiry > Next > Create alarm.
        SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC

=== AWS's managed rules topic (us-east-1) ===
IMS_AWS_Accounts@tescoinsurance.com: not subscribed.
kunal.shrivastava@tescoinsurance.com: not subscribed.
TO DO:
  1. Subscribe IMS_AWS_Accounts@tescoinsurance.com: SNS (us-east-1) > Subscriptions > Create subscription > Topic ARN arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications > Email, IMS_AWS_Accounts@tescoinsurance.com > leave the filter off > Create subscription. Then copy the Confirm subscription link from the AWS Notification email without opening it; SNS > Subscriptions > select it > Confirm subscription > paste the link.
  2. Subscribe kunal.shrivastava@tescoinsurance.com: SNS (us-east-1) > Subscriptions > Create subscription > Topic ARN arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications > Email, kunal.shrivastava@tescoinsurance.com > leave the filter off > Create subscription. Then copy the Confirm subscription link from the AWS Notification email without opening it; SNS > Subscriptions > select it > Confirm subscription > paste the link.

CSV written to worklist.csv: 5 row(s).

10 thing(s) to do in account 222222222222.
```

How to read it:

- Each web ACL shows who owns it: **Firewall Manager** (with the policy's name) or **local**. **local, with Firewall Manager rule groups** is your own web ACL into which a policy also puts its first and last rule groups.
- Each managed rule group shows its version and the days left on it, or **(default version)**, or **(not versioned)**. Your own rule groups, in a policy or in your web ACL, show as **your own rule group**: they have no versions, so there's nothing to do for them. The table under the CSV explains each case.
- **Alarms on DaysToExpiry** shows what each alarm watches and who it emails. An alarm that watches "only" one rule group or one version is the 2 December kind (3c).
- **TO DO** is the list for that Region, in order, with the console path for each step. The steps are those of Step 3. A version close to expiry says where to change it: in the Firewall Manager policy (in the central account) or in your own web ACL.

The CSV has one row per managed rule group in each web ACL, with what to do for it:

```csv
account,region,scope,web_acl,managed_by,place,rule_group,version,days_to_expiry,alarm,alarm_emails,action
222222222222,us-east-1,CLOUDFRONT,FMManagedWebACLV2-cf-sites-1733212345678,Firewall Manager (cf-sites),first,AWS/AWSManagedRulesCommonRuleSet,Default,,,,"Nothing: default version. AWS keeps it current, so it never expires; AWS's topic tells you before the default changes."
222222222222,us-east-1,CLOUDFRONT,FMManagedWebACLV2-cf-sites-1733212345678,Firewall Manager (cf-sites),first,AWS/AWSManagedRulesBotControlRuleSet,Version_3.0,180,waf-AWSManagedRulesBotControlRuleSet-days-to-expiry,kunal.shrivastava@tescoinsurance.com,Covered for now; replace the alarm (TO DO in us-east-1).
222222222222,us-east-1,CLOUDFRONT,shop-cf-acl,local,rule,AWS/AWSManagedRulesCommonRuleSet,Version_1.12,45,,,Expires in 45 days: move the version. No alarm that emails someone covers it yet (TO DO in us-east-1).
222222222222,us-east-1,CLOUDFRONT,shop-cf-acl,local,rule,AWS/AWSManagedRulesAmazonIpReputationList,,,,,"Nothing: not versioned, so no version can expire (AWS's IP reputation lists are like this)."
222222222222,eu-west-1,REGIONAL,alb-acl,local,rule,AWS/AWSManagedRulesBotControlRuleSet,Version_3.0,150,,,No alarm that emails someone covers it yet (TO DO in eu-west-1).
```

**What the `action` column means.** Three values mean there is nothing to do. The others point to a step in that Region's TO DO list.

| `action` starts with | What it means | What to do |
|---|---|---|
| `Nothing: not versioned` | An AWS managed rule group that has no versions. For AWS, that's only the IP reputation lists (`AWSManagedRulesAmazonIpReputationList`, `AWSManagedRulesAnonymousIpList`): no version to pin, nothing expires, no SNS topic. It is **not** about your own rule groups: those show as "your own rule group" and aren't in the CSV. | Nothing |
| `Nothing: default version` | A versioned rule group with versioning off: **Enable versioning** off in the policy, or Version **Default** in your web ACL. AWS WAF keeps the default on the version AWS currently recommends and moves it forward itself, so it never expires and needs no alarm. Before AWS changes the default, AWS's topic (Step 2) emails the addresses subscribed to it. | Nothing for expiry. The catch: its rules change when AWS moves the default. If that's a risk for a rule group you depend on, pin it (task 2); from then on it needs the alarm. |
| `OK.` | Pinned, and the alarm in that account and Region watches it and emails a confirmed address | Nothing, until an email arrives |
| `Covered; finish the email subscriptions` | The alarm watches it, but an address isn't subscribed or confirmed on the alarm's topic | The Subscribe or Confirm step in TO DO |
| `Covered for now; replace the alarm` | Only a 2 December alarm, which watches one rule group, covers it | 3c |
| `No alarm that emails someone covers it yet` | Pinned, and no alarm here both watches it and emails a confirmed address | 3a and 3b |
| `Expires in N days: move the version.` (in front of one of the above) | 60 days or fewer left on the pinned version | 3d: in the Firewall Manager policy for an `FMManagedWebACLV2-...` web ACL, in the web ACL for your own |
| `Alarms couldn't be read` or `Couldn't look this rule group up` | A read failed (access or throttling). The error is printed above it. | Fix the access and run the worklist again. Never read these as "nothing to do". |

Each account that uses a versioned rule group checks both addresses' subscriptions to AWS's topic. In the central account it also lists each Firewall Manager policy's rule groups (versions, the ones that aren't versioned, and your own):

```text
$ python3 waf-amr-worklist.py --regions us-east-1 eu-west-1 \
    --email IMS_AWS_Accounts@tescoinsurance.com --email kunal.shrivastava@tescoinsurance.com
(… the Regions, as above …)
Firewall Manager WAF policies in us-east-1: 1
  cf-sites  first  AWS/AWSManagedRulesCommonRuleSet  Default
  cf-sites  first  AWS/AWSManagedRulesBotControlRuleSet  Version_3.0
  cf-sites  first  AWS/AWSManagedRulesAmazonIpReputationList  (not versioned)
  cf-sites  first  cf-sites-exceptions  (your own rule group: no versions, nothing to do)
Firewall Manager WAF policies in eu-west-1: 1
  alb-sites  first  AWS/AWSManagedRulesBotControlRuleSet  Version_3.0

=== AWS's managed rules topic (us-east-1) ===
IMS_AWS_Accounts@tescoinsurance.com: confirmed.
kunal.shrivastava@tescoinsurance.com: confirmed.
Nothing to do.

Nothing to do in account 111111111111.
```

The script:

```python
#!/usr/bin/env python3
"""Read-only worklist: what this account still needs so that every AWS managed rule group version in use has an
expiry alarm that emails your team, and AWS's notices reach every address you give with --email.

Run it in AWS CloudShell, in each account that has web ACLs (Firewall Manager's or your own):

    python3 waf-amr-worklist.py --regions us-east-1 eu-west-1 \
        --email IMS_AWS_Accounts@tescoinsurance.com --email kunal.shrivastava@tescoinsurance.com \
        --csv worklist.csv | tee worklist.txt

For each Region it prints:
  - every web ACL, Firewall Manager's or local, and each managed rule group in it, with its version and the days
    left on that version (DaysToExpiry). Your own rule groups are listed too, as "your own rule group": they have
    no versions, so nothing expires and there is nothing to do for them;
  - the alarms on DaysToExpiry: what each one watches, and which emails it reaches;
  - TO DO: the console steps this account and Region still need, in order: also a subscription, or its
    confirmation, for every --email address that its alerts topic doesn't reach yet.
In any account that uses a versioned AWS managed rule group, it checks each --email address's subscription to
AWS's managed rules topic (us-east-1), because a subscription notifies only the account it is made in.
In the Firewall Manager administrator account (security_infra) it also lists each policy's managed rule groups.
--csv FILE writes one row per managed rule group in each web ACL, with what to do for it.

It only reads: sts:GetCallerIdentity, wafv2:ListWebACLs, wafv2:GetWebACL, wafv2:DescribeManagedRuleGroup,
cloudwatch:ListMetrics, cloudwatch:GetMetricData, cloudwatch:DescribeAlarms, sns:ListSubscriptions,
sns:ListSubscriptionsByTopic, fms:ListPolicies, fms:GetPolicy.
"""
import argparse
import csv
import json
import re
import sys
from datetime import datetime, timedelta, timezone

import boto3
from botocore.exceptions import ClientError

AMR_TOPIC = "arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications"
CLOUDFRONT_REGION = "us-east-1"            # CloudFront web ACLs, their metrics and their API calls are in us-east-1
TOPIC_NAME = "waf-managed-rule-expiry-alerts"
ALARM_NAME = "waf-managed-rule-days-to-expiry"
QUERY = ('SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" '
         'ORDER BY MIN() ASC')
WARN_DAYS = 60
LOOKBACK = timedelta(days=3)               # AWS WAF sends DaysToExpiry only while a web ACL gets traffic
FMS_ACL = re.compile(r"^FMManagedWebACLV2-(?P<policy>.+)-\d{13}$")
WHERE_ONE = re.compile(r"ManagedRuleGroup\"?\s*=\s*'([^']+)'", re.I)
WHERE_IN = re.compile(r"ManagedRuleGroup\"?\s+IN\s*\(([^)]*)\)", re.I)
COLUMNS = ["account", "region", "scope", "web_acl", "managed_by", "place", "rule_group", "version",
           "days_to_expiry", "alarm", "alarm_emails", "action"]


def code(err):
    """The AWS error code of an error."""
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


def web_acls(waf, scope):
    """Every web ACL of one scope, with its full definition."""
    found, marker = [], None
    while True:
        page = waf.list_web_acls(Scope=scope, Limit=100, **({"NextMarker": marker} if marker else {}))
        for summary in page.get("WebACLs", []):
            found.append(waf.get_web_acl(Name=summary["Name"], Scope=scope, Id=summary["Id"])["WebACL"])
        new = page.get("NextMarker")
        if not new or new == marker or not page.get("WebACLs"):
            return found
        marker = new


def managed_by(acl):
    """Who manages a web ACL: Firewall Manager (with its policy's name), or you (local)."""
    if acl.get("ManagedByFirewallManager"):
        match = FMS_ACL.match(acl["Name"])
        return f"Firewall Manager ({match.group('policy')})" if match else "Firewall Manager"
    if acl.get("PreProcessFirewallManagerRuleGroups") or acl.get("PostProcessFirewallManagerRuleGroups"):
        return "local, with Firewall Manager rule groups"
    return "local"


def rule_groups(acl):
    """The managed rule groups of a web ACL: its own rules, and Firewall Manager's first and last rule groups."""
    found = []
    for rule in acl.get("Rules") or []:
        stmt = (rule.get("Statement") or {}).get("ManagedRuleGroupStatement")
        if stmt:
            found.append(("rule", stmt))
    for key, place in (("PreProcessFirewallManagerRuleGroups", "first"),
                       ("PostProcessFirewallManagerRuleGroups", "last")):
        for group in acl.get(key) or []:
            stmt = (group.get("FirewallManagerStatement") or {}).get("ManagedRuleGroupStatement")
            if stmt:
                found.append((place, stmt))
    return [{"place": place, "vendor": s.get("VendorName"), "name": s.get("Name"),
             "version": s.get("Version") or "Default"} for place, s in found]


def own_rule_groups(acl):
    """Your own rule groups in a web ACL (rule group references, not managed rule groups), with their names from
    the ARN (...:global/rulegroup/NAME/ID): its rules, and Firewall Manager's first and last rule groups."""
    found = [("rule", (rule.get("Statement") or {}).get("RuleGroupReferenceStatement")) for rule in acl.get("Rules") or []]
    for key, place in (("PreProcessFirewallManagerRuleGroups", "first"),
                       ("PostProcessFirewallManagerRuleGroups", "last")):
        found += [(place, (group.get("FirewallManagerStatement") or {}).get("RuleGroupReferenceStatement"))
                  for group in acl.get(key) or []]
    names = []
    for place, stmt in found:
        if stmt:
            parts = (stmt.get("ARN") or "").split("/")
            names.append({"place": place, "name": parts[-2] if len(parts) >= 3 else stmt.get("ARN") or "?"})
    return names


def days_left(cloudwatch, now):
    """{(vendor, rule group, version): days left, or None} from the DaysToExpiry metrics here. The newest value of
    the last 3 days is brought up to date by taking off the days since it was sent."""
    metrics = []
    for page in cloudwatch.get_paginator("list_metrics").paginate(Namespace="AWS/WAFV2", MetricName="DaysToExpiry"):
        metrics.extend(page.get("Metrics", []))
    result = {}
    for start in range(0, len(metrics), 500):
        chunk = metrics[start:start + 500]
        queries = [{"Id": f"m{i}", "ReturnData": True, "MetricStat": {"Metric": m, "Period": 3600, "Stat": "Minimum"}}
                   for i, m in enumerate(chunk)]
        values, token = {}, None
        while True:
            kwargs = {"MetricDataQueries": queries, "StartTime": now - LOOKBACK, "EndTime": now}
            if token:
                kwargs["NextToken"] = token
            resp = cloudwatch.get_metric_data(**kwargs)
            for res in resp.get("MetricDataResults", []):
                if res.get("Values") and res["Id"] not in values:
                    when = (res.get("Timestamps") or [None])[0]
                    age = max((now - when).total_seconds(), 0) / 86400 if when else 0
                    values[res["Id"]] = round(res["Values"][0] - age)
            token = resp.get("NextToken")
            if not token:
                break
        for i, metric in enumerate(chunk):
            dims = {d["Name"]: d["Value"] for d in metric.get("Dimensions", [])}
            if not dims.get("ManagedRuleGroup"):
                continue
            key = (dims.get("Vendor") or "AWS", dims["ManagedRuleGroup"], dims.get("Version") or "Default")
            value = values.get(f"m{i}")
            if value is None:
                result.setdefault(key, None)
            else:
                result[key] = value if result.get(key) is None else min(value, result[key])
    return result


def expiry_alarms(cloudwatch):
    """This account's alarms on DaysToExpiry here, and what each one watches: "all" (a query over every rule group),
    a set of rule group names (a query with WHERE ManagedRuleGroup ...), "filtered" (another WHERE), or the
    dimensions of the version metrics it watches."""
    found = []
    for page in cloudwatch.get_paginator("describe_alarms").paginate(AlarmTypes=["MetricAlarm"]):
        for alarm in page.get("MetricAlarms", []):
            queries = alarm.get("Metrics") or []
            expression = next((m.get("Expression") for m in queries if "DaysToExpiry" in (m.get("Expression") or "")),
                              None)
            stats = [alarm] + [(m.get("MetricStat") or {}).get("Metric") or {} for m in queries]
            dims = [{d["Name"]: d["Value"] for d in s.get("Dimensions") or []} for s in stats
                    if s.get("Namespace") == "AWS/WAFV2" and s.get("MetricName") == "DaysToExpiry"]
            if expression:
                if "WHERE" not in expression.upper():
                    watches = "all"
                else:
                    names = WHERE_ONE.findall(expression) + [n.strip(" '\"") for found_in in WHERE_IN.findall(expression)
                                                             for n in found_in.split(",") if n.strip(" '\"")]
                    watches = set(names) or "filtered"
            elif dims:
                watches = dims
            else:
                continue
            found.append({"name": alarm["AlarmName"], "enabled": alarm.get("ActionsEnabled", True), "watches": watches,
                          "expression": expression,
                          "topics": [a for a in alarm.get("AlarmActions") or [] if a.split(":")[2:3] == ["sns"]]})
    return found


def covers(alarm, name, version):
    """Whether an alarm watches this rule group version."""
    watches = alarm["watches"]
    if watches == "all":
        return True
    if watches == "filtered":
        return False
    if isinstance(watches, set):
        return name in watches
    return any(d.get("ManagedRuleGroup") == name and d.get("Version", version) == version for d in watches)


def watches_text(alarm):
    watches = alarm["watches"]
    if watches == "all":
        return "every rule group and version"
    if watches == "filtered":
        return f"a filtered query, check it by hand: {alarm['expression']}"
    if isinstance(watches, set):
        return "only " + ", ".join(sorted(watches))
    return "only " + "; ".join(f"{d.get('ManagedRuleGroup', '?')} {d.get('Version', 'any version')}" for d in watches)


class Topics:
    """The email subscriptions of SNS topics in this account, read once each."""

    def __init__(self, session, account):
        self.session, self.account, self.cache = session, account, {}

    def emails(self, arn):
        """(confirmed, pending) email endpoints of a topic in this account; None if the topic is elsewhere."""
        if arn not in self.cache:
            region, owner = arn.split(":")[3], arn.split(":")[4]
            if owner != self.account:
                self.cache[arn] = None
            else:
                sns = self.session.client("sns", region_name=region)
                confirmed, pending = [], []
                for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=arn):
                    for sub in page.get("Subscriptions", []):
                        if sub.get("SubscriptionArn") == "PendingConfirmation":
                            pending.append(sub.get("Endpoint", ""))
                        elif sub.get("SubscriptionArn", "").startswith("arn:"):
                            confirmed.append(sub.get("Endpoint", ""))
                self.cache[arn] = (confirmed, pending)
        return self.cache[arn]


def reach(alarm, topics):
    """(emails the alarm reaches, why it reaches nobody). Pending ones are listed by waiting()."""
    if not alarm["enabled"]:
        return [], "its actions are turned off"
    if not alarm["topics"]:
        return [], "it has no SNS action"
    emails, why = [], []
    for arn in alarm["topics"]:
        got = topics.emails(arn)
        if got is None:
            why.append(f"its topic {arn} is in another account: check it there")
        elif got[0]:
            emails.extend(got[0])
        elif got[1]:
            why.append(f"the email to its topic {arn.split(':')[-1]} isn't confirmed yet")
        else:
            why.append(f"its topic {arn.split(':')[-1]} has no email subscription")
    return emails, "; ".join(why)


def alarm_steps(region, account, emails, needed, alarms, reached, topics):
    """The console steps that give this account and Region one working alarm over every rule group (alerts topic,
    a confirmed subscription for each address, the alarm), and then remove the alarms that watch only part of it.
    emails: the addresses that must get the alarm's emails; empty means "any one confirmed email will do"."""
    steps = []
    wide = [a for a in alarms if a["watches"] == "all"]
    narrow = [a for a in alarms if a["watches"] != "all"]
    here = lambda alarm: [t for t in alarm["topics"] if t.split(":")[3:5] == [region, account]]  # noqa: E731
    if needed:
        alarm = next((a for a in wide if reached[a["name"]][0]), wide[0] if wide else None)
        if alarm and alarm["topics"] and not here(alarm):
            if not reached[alarm["name"]][0]:
                steps.append(f"Alarm {alarm['name']} sends to {', '.join(alarm['topics'])}, outside this account and "
                             f"Region. Check that topic's email there, or edit the alarm to use a topic here.")
        else:
            # The topic to use: the wide alarm's, else one that a narrow alarm already uses here, else a new one.
            mine = (here(alarm) if alarm else []) or [t for a in narrow for t in here(a)]
            topic = mine[0] if mine else None
            name = topic.split(":")[-1] if topic else TOPIC_NAME
            if topic is None:
                steps.append(f"Create the alerts topic (skip if {TOPIC_NAME} already exists here): SNS > Topics > "
                             f"Create topic > Standard, name {TOPIC_NAME} > Create topic.")
            confirmed, pending = (topics.emails(topic) or ([], [])) if topic else ([], [])
            if emails:
                steps.extend(email_steps(name, emails, confirmed, pending))
            elif not confirmed:
                steps.extend(email_steps(name, pending or ["<team mailbox>"], [], pending))
            if alarm is None:
                steps.append(f"Create the expiry alarm {ALARM_NAME}: CloudWatch > Alarms > Create alarm > Select "
                             f"metric > Query (or Multi source query) > Editor > paste the query below > Run > Select "
                             f"metric. Period 5 minutes; Static, Lower/Equal, 60; Datapoints to alarm 1 out of 1; "
                             f"missing data: treat as good. Next > In alarm: Select an existing SNS topic, {name} > "
                             f"Next > Name {ALARM_NAME} > Next > Create alarm.\n        {QUERY}")
            else:
                if not alarm["enabled"]:
                    steps.append(f"Turn the actions of alarm {alarm['name']} back on. In CloudShell: aws cloudwatch "
                                 f"enable-alarm-actions --region {region} --alarm-names {alarm['name']}")
                if not alarm["topics"]:
                    steps.append(f"Give alarm {alarm['name']} its email: CloudWatch > Alarms > {alarm['name']} > "
                                 f"Edit > Next > Notification: In alarm, Select an existing SNS topic, {name} > "
                                 f"Update alarm.")
    if needed or wide:
        for alarm in narrow:
            steps.append(f"Once {ALARM_NAME} shows OK, delete alarm {alarm['name']}: it watches "
                         f"{watches_text(alarm)}, so a rule group or version pinned later would have no alarm. "
                         f"CloudWatch > Alarms > select it > Actions > Delete.")
    return steps


def waiting(alarm, topics):
    """The emails on the alarm's topics that wait for confirmation."""
    found = []
    for arn in alarm["topics"]:
        got = topics.emails(arn)
        if got:
            found.extend(got[1])
    return found


def email_steps(topic_name, emails, confirmed, pending):
    """A subscribe step for each address the topic doesn't have, and a confirm step for each one waiting."""
    steps = []
    have = {e.lower() for e in confirmed}
    wait = {e.lower() for e in pending}
    for email in emails:
        if email.lower() in have:
            continue
        if email.lower() in wait:
            steps.append(f"Confirm the pending email {email} on topic {topic_name}: copy the Confirm subscription "
                         f"link from the AWS Notification email without opening it (for a mailbox you can't read, its "
                         f"owner forwards it); SNS > Subscriptions > select it > Confirm subscription > paste the "
                         f"link. (Email gone: Request confirmation.)")
        else:
            steps.append(f"Subscribe {email}: SNS > Topics > {topic_name} > Create subscription > Email, {email} > "
                         f"Create subscription. Then copy the Confirm subscription link from the AWS Notification "
                         f"email without opening it; SNS > Subscriptions > select it > Confirm subscription > paste "
                         f"the link.")
    return steps


def fms_policies(session, region):
    """The Firewall Manager WAF policies in one Region with their managed rule groups and your own rule groups;
    None if this account isn't the Firewall Manager administrator."""
    fms = session.client("fms", region_name=region)
    try:
        listed = list_all(lambda **kw: fms.list_policies(MaxResults=100, **kw), "PolicyList")
    except ClientError as err:
        if code(err) in ("AccessDeniedException", "AccessDenied", "InvalidOperationException",
                         "ResourceNotFoundException"):
            return None
        raise
    policies = []
    for summary in listed:
        if summary.get("SecurityServiceType") != "WAFV2":
            continue
        policy = fms.get_policy(PolicyId=summary["PolicyId"])["Policy"]
        data = json.loads(policy["SecurityServicePolicyData"].get("ManagedServiceData") or "{}")
        groups, own = [], []
        for key, place in (("preProcessRuleGroups", "first"), ("postProcessRuleGroups", "last")):
            for group in data.get(key) or []:
                ident = group.get("managedRuleGroupIdentifier") or {}
                if group.get("ruleGroupType") == "ManagedRuleGroup" and ident.get("managedRuleGroupName"):
                    groups.append({"place": place, "vendor": ident.get("vendorName"), "name": ident["managedRuleGroupName"],
                                   "version": ident.get("version") or "Default"})
                elif group.get("ruleGroupType") == "RuleGroup":
                    parts = (group.get("ruleGroupArn") or "").split("/")
                    own.append({"place": place, "name": parts[-2] if len(parts) >= 3 else group.get("ruleGroupArn") or "?"})
        cloudfront = "AWS::CloudFront::Distribution" in [policy.get("ResourceType")] + (policy.get("ResourceTypeList") or [])
        policies.append({"name": policy["PolicyName"], "groups": groups, "own": own,
                         "scope": "CLOUDFRONT" if cloudfront else "REGIONAL"})
    return policies


def scan_region(session, account, region, emails, now, topics_reader):
    """Read one Region, print what's there and its TO DO list; return (CSV rows, number of steps)."""
    print(f"\n=== {region} ===")
    waf = session.client("wafv2", region_name=region)
    acls = []
    for scope in ["REGIONAL"] + (["CLOUDFRONT"] if region == CLOUDFRONT_REGION else []):
        try:
            acls.extend((scope, acl) for acl in web_acls(waf, scope))
        except ClientError as err:
            print(f"  cannot read the {scope} web ACLs ({code(err)})")

    # The SNS topic of each managed rule group (no topic = not versioned), read in the Region of its scope.
    topic_of, lookup_failed = {}, set()
    for scope, acl in acls:
        for g in rule_groups(acl):
            key = (g["vendor"], g["name"], scope)
            if key not in topic_of:
                where = CLOUDFRONT_REGION if scope == "CLOUDFRONT" else region
                try:
                    topic_of[key] = session.client("wafv2", region_name=where).describe_managed_rule_group(
                        VendorName=g["vendor"], Name=g["name"], Scope=scope).get("SnsTopicArn")
                except ClientError as err:
                    topic_of[key] = None
                    lookup_failed.add(key)
                    print(f"  cannot look up {g['vendor']}/{g['name']} ({code(err)})")

    cloudwatch = session.client("cloudwatch", region_name=region)
    try:
        days = days_left(cloudwatch, now)
    except ClientError as err:
        days = {}
        print(f"  cannot read DaysToExpiry ({code(err)})")
    try:
        alarms = expiry_alarms(cloudwatch)
    except ClientError as err:
        alarms = None
        print(f"  cannot read the CloudWatch alarms ({code(err)})")

    # What's in use: every managed rule group in every web ACL.
    uses = []
    for scope, acl in acls:
        owner = managed_by(acl)
        for g in rule_groups(acl):
            uses.append({**g, "scope": scope, "web_acl": acl["Name"], "managed_by": owner,
                         "topic": topic_of.get((g["vendor"], g["name"], scope)),
                         "lookup_failed": (g["vendor"], g["name"], scope) in lookup_failed,
                         "days": days.get((g["vendor"], g["name"], g["version"]))})
    fms_count = sum(managed_by(acl).startswith("Firewall Manager") for _, acl in acls)
    print(f"Web ACLs: {len(acls)} ({fms_count} Firewall Manager, {len(acls) - fms_count} local)")
    for scope, acl in acls:
        print(f"  {acl['Name']}  [{scope}, {managed_by(acl)}]")
        groups = rule_groups(acl)
        if not groups:
            print("      no managed rule groups")
        for g in groups:
            left = days.get((g["vendor"], g["name"], g["version"]))
            key = (g["vendor"], g["name"], scope)
            if not topic_of.get(key) and g["version"] == "Default":
                why = "couldn't look it up: see above" if key in lookup_failed else "not versioned"
                print(f"      {g['place']:<5}  {g['vendor']}/{g['name']}  ({why})")
                continue
            note = ("default version" if g["version"] == "Default" else f"{left} days left" if left is not None
                    else "pinned; no DaysToExpiry value in the last 3 days")
            print(f"      {g['place']:<5}  {g['vendor']}/{g['name']}  {g['version']}  ({note})")
        for g in own_rule_groups(acl):
            print(f"      {g['place']:<5}  {g['name']}  (your own rule group: no versions, nothing to do)")

    reached, steps = {}, []
    if alarms is not None:
        print(f"Alarms on DaysToExpiry: {len(alarms) or 'none'}")
        for alarm in alarms:
            gets, why = reach(alarm, topics_reader)
            reached[alarm["name"]] = (gets, why)
            state = f"emails {', '.join(sorted(set(gets)))}" if gets else f"emails nobody: {why}"
            pending = sorted(set(waiting(alarm, topics_reader)))
            if pending and alarm["enabled"]:
                state += f"; waiting for confirmation: {', '.join(pending)}"
            print(f"  {alarm['name']}: watches {watches_text(alarm)}; {state}")

    # TO DO. An alarm is needed where a versioned rule group is pinned, or a DaysToExpiry value exists.
    pinned = sorted({(u["vendor"], u["name"], u["version"]) for u in uses if u["version"] != "Default"})
    needed = bool(pinned) or any(k[1] for k in days)
    if alarms is not None:
        steps.extend(alarm_steps(region, account, emails, needed, alarms, reached, topics_reader))
    for (vendor, name, version), left in sorted(days.items()):
        if left is not None and left <= WARN_DAYS:
            users = sorted({(u["managed_by"], u["web_acl"]) for u in uses
                            if (u["vendor"], u["name"], u["version"]) == (vendor, name, version)})
            policies = sorted({owner[len("Firewall Manager ("):-1] for owner, _ in users
                               if owner.startswith("Firewall Manager (")})
            local = sorted(acl for owner, acl in users if not owner.startswith("Firewall Manager"))
            where = ([f"Firewall Manager policy {', '.join(policies)} (in security_infra)"] if policies else []) + \
                    ([f"web ACL {', '.join(local)} (here)"] if local else [])
            steps.append(f"{vendor}/{name} {version} expires in {left} days. Move it to a newer version in "
                         f"{' and '.join(where) or 'the web ACL or policy that pins it'}: open the rule group > Edit "
                         f"> Version > Save rule, then save.")
    if steps:
        print(f"TO DO in {region}:")
        for n, step in enumerate(steps, 1):
            print(f"  {n}. {step}")
    else:
        print(f"TO DO in {region}: nothing." + ("" if needed else " No pinned versions here, so no alarm is needed."))

    # One CSV row per managed rule group in each web ACL, with what to do for it.
    rows = []
    for u in uses:
        alarm, action = "", ""
        if u["version"] == "Default" and not u["topic"]:
            action = ("Couldn't look this rule group up: see the error above, then run the worklist again."
                      if u["lookup_failed"] else
                      "Nothing: not versioned, so no version can expire (AWS's IP reputation lists are like this).")
        elif u["version"] == "Default":
            action = ("Nothing: default version. AWS keeps it current, so it never expires; AWS's topic tells you "
                      "before the default changes.")
        else:
            mine = [a for a in (alarms or []) if covers(a, u["name"], u["version"])]
            good = [a for a in mine if reached[a["name"]][0]]
            if alarms is None:
                action = "Alarms couldn't be read: see the error above."
            elif any(a["watches"] == "all" for a in good):
                action = ("Covered; finish the email subscriptions (TO DO in {}).".format(region)
                          if any(step.startswith(("Subscribe ", "Confirm the pending email")) for step in steps)
                          else "OK.")
            elif good:
                action = f"Covered for now; replace the alarm (TO DO in {region})."
            else:
                action = f"No alarm that emails someone covers it yet (TO DO in {region})."
            alarm = ", ".join(a["name"] for a in (good or mine))
        if u["days"] is not None and u["days"] <= WARN_DAYS:
            action = f"Expires in {u['days']} days: move the version. " + action
        reaches = sorted({e for a in (alarms or []) if a["name"] in alarm.split(", ") for e in reached[a["name"]][0]})
        rows.append({"account": account, "region": region, "scope": u["scope"], "web_acl": u["web_acl"],
                     "managed_by": u["managed_by"], "place": u["place"], "rule_group": f"{u['vendor']}/{u['name']}",
                     "version": u["version"] if u["topic"] or u["version"] != "Default" else "", "days_to_expiry": "" if u["days"] is None else u["days"],
                     "alarm": alarm, "alarm_emails": "; ".join(reaches), "action": action})
    return rows, len(steps), uses


def policy_topic(session, region, scope, g, looked_up):
    """The SNS topic of a policy's managed rule group (None: not versioned, or the lookup failed).
    looked_up[(vendor, name, scope)] is True once read, False if the lookup failed."""
    key = (g["vendor"], g["name"], scope)
    if key not in looked_up:
        try:
            looked_up[key] = True
            looked_up[key + ("topic",)] = session.client(
                "wafv2", region_name=CLOUDFRONT_REGION if scope == "CLOUDFRONT" else region).describe_managed_rule_group(
                VendorName=g["vendor"], Name=g["name"], Scope=scope).get("SnsTopicArn")
        except ClientError as err:
            looked_up[key] = False
            print(f"  cannot look up {g['vendor']}/{g['name']} ({code(err)})")
    return looked_up.get(key + ("topic",))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--regions", nargs="+", default=["us-east-1", "eu-west-1"])
    parser.add_argument("--email", action="append", default=[], metavar="ADDRESS",
                        help="an address that must get the emails; repeat it (the team mailbox, and yours)")
    parser.add_argument("--csv", help="also write one row per managed rule group in each web ACL to this CSV file")
    args = parser.parse_args(argv)
    session = boto3.Session()
    account = session.client("sts", region_name=args.regions[0]).get_caller_identity()["Account"]
    now = datetime.now(timezone.utc)
    print(f"WAF managed rule groups in account {account}, {now:%Y-%m-%d %H:%M} UTC. Read-only.")
    topics_reader = Topics(session, account)
    rows, total, all_uses, admin, looked_up = [], 0, [], False, {}

    for region in dict.fromkeys(args.regions):
        try:
            region_rows, steps, uses = scan_region(session, account, region, args.email, now, topics_reader)
        except ClientError as err:
            print(f"  cannot read {region} ({code(err)}); is the Region enabled?")
            continue
        rows.extend(region_rows)
        all_uses.extend(uses)
        total += steps
        try:
            policies = fms_policies(session, region)
        except ClientError as err:
            print(f"  cannot read the Firewall Manager policies in {region} ({code(err)})")
            policies = None
        if policies is not None:
            admin = True
            print(f"Firewall Manager WAF policies in {region}: {len(policies) or 'none'}")
            for policy in policies:
                for g in policy["groups"] or [{"place": "-", "vendor": "", "name": "no managed rule groups", "version": ""}]:
                    label = g["version"]
                    if label == "Default" and not policy_topic(session, region, policy["scope"], g, looked_up):
                        label = "(not versioned)" if looked_up[(g["vendor"], g["name"], policy["scope"])] else \
                            "(couldn't look it up: see above)"
                    print(f"  {policy['name']}  {g['place']:<5}  {g['vendor']}/{g['name']}  {label}")
                for g in policy["own"]:
                    print(f"  {policy['name']}  {g['place']:<5}  {g['name']}  (your own rule group: no versions, nothing to do)")

    # AWS's managed rules topic: each account that uses a versioned rule group needs its own confirmed
    # subscription in us-east-1. A subscription in another account only notifies that account.
    print("\n=== AWS's managed rules topic (us-east-1) ===")
    # Firewall Manager's policies are set in the central account, so it needs one too, even with no web ACLs of its own.
    uses_versioned = admin or any(u["topic"] == AMR_TOPIC for u in all_uses)
    if uses_versioned:
        sns = session.client("sns", region_name="us-east-1")
        subs = [s for page in sns.get_paginator("list_subscriptions").paginate() for s in page.get("Subscriptions", [])
                if s.get("TopicArn") == AMR_TOPIC]
        confirmed = [s["Endpoint"] for s in subs if s.get("SubscriptionArn", "").startswith("arn:")]
        pending = [s["Endpoint"] for s in subs if s.get("SubscriptionArn") == "PendingConfirmation"]
        for email in args.email:
            state = ("confirmed" if email.lower() in {e.lower() for e in confirmed} else
                     "waiting for confirmation" if email.lower() in {e.lower() for e in pending} else "not subscribed")
            print(f"{email}: {state}.")
        asked = {e.lower() for e in args.email}
        others_on_topic = sorted({e for e in confirmed + pending if e.lower() not in asked}, key=str.lower)
        if others_on_topic:
            print(f"{'Also subscribed' if args.email else 'Subscribed'}: {', '.join(others_on_topic)}")
        elif not args.email:
            print("Nobody is subscribed.")
        wanted = args.email or ((pending or ["<team mailbox>"]) if not confirmed else [])
        amr_steps = [step.replace("SNS > Topics > (AWS's topic) > Create subscription > Email",
                                  f"SNS (us-east-1) > Subscriptions > Create subscription > Topic ARN {AMR_TOPIC} > Email")
                         .replace(" on topic (AWS's topic):", " on AWS's topic:")
                         .replace(" > Create subscription. Then", " > leave the filter off > Create subscription. Then")
                     for step in email_steps("(AWS's topic)", wanted, confirmed, pending)]
        if amr_steps:
            total += len(amr_steps)
            print("TO DO:")
            for n, step in enumerate(amr_steps, 1):
                print(f"  {n}. {step}")
        else:
            print("Nothing to do.")
        others = sorted({u["topic"] for u in all_uses if u["topic"] and u["topic"] != AMR_TOPIC})
        for arn in others:
            print(f"Also in use here: {arn} (not AWS's). Subscribe the addresses to it the same way, in its Region.")
    else:
        print("No versioned AWS managed rule group is in use in this account: nothing to subscribe to AWS's topic here.")

    if args.csv:
        with open(args.csv, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nCSV written to {args.csv}: {len(rows)} row(s).")
    print(f"\n{total} thing(s) to do in account {account}." if total else f"\nNothing to do in account {account}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

---

## Step 2. Subscribe the two addresses to AWS's topic

In us-east-1, once in the central account and once in each other account that the worklist lists for AWS's topic. This is the SNS email part of CHG0035667, and it closes SCTASK0019525 (RITM0019743). Each account's subscriptions are separate, so the central account's don't notify the others.

1. Sign in to the central account and switch to **US East (N. Virginia)**.
2. Open **Amazon SNS → Subscriptions → Create subscription**.
3. **Topic ARN**: type `arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications`. It's AWS's topic, so it isn't in your list.
4. **Protocol**: Email. **Endpoint**: `IMS_AWS_Accounts@tescoinsurance.com`.
5. Leave **Subscription filter policy** off, so every rule group is covered, including ones added later.
6. Choose **Create subscription**.
7. Do 2 to 6 again with **Endpoint**: `kunal.shrivastava@tescoinsurance.com`.
8. Confirm both with authentication (below). Ask whoever reads the team mailbox to forward you its confirmation email straight away: SNS deletes a subscription that isn't confirmed within 48 hours.

**If they already exist:** in **Amazon SNS → Subscriptions** (us-east-1), search for `aws-managed-waf-rule-notifications`. There must be one row for each address, and both must show **Confirmed**. If one shows **Pending confirmation**, select it, choose **Request confirmation**, and confirm it as below. If one is missing, create it (2 to 6).

When you run the worklist in an account, it checks both subscriptions there, and gives the steps for any that are missing.

You can't send a test message through AWS's topic, because only AWS can publish to it. "Confirmed" is the check. The first real notice from AWS is the end-to-end proof.

### Confirm with authentication

This is for every subscription in Steps 2 and 3. Every SNS email has an unsubscribe link. Anyone who clicks it, or a mail scanner that opens links, removes the subscription for the whole team. Confirm it this way, so that unsubscribing needs AWS credentials:

1. Get the **AWS Notification - Subscription Confirmation** email and copy its **Confirm subscription** link. Don't open the link.
   - `kunal.shrivastava@tescoinsurance.com`: the email is in your inbox.
   - `IMS_AWS_Accounts@tescoinsurance.com`: you can't read that mailbox, so whoever reads it forwards you the email, without opening the link.

   The email names the topic ARN, which tells you the account and Region it's for. If the copied link starts with a mail-security address (such as `…safelinks.protection.outlook.com/?url=…`), the SNS link is inside it, URL-encoded: decode it first, or take the token from it for the CLI alternative.
2. In the SNS console, in that account and Region, choose **Subscriptions**, select that address's pending subscription and choose **Confirm subscription**. Paste the link and confirm.

CLI alternative: `aws sns confirm-subscription --region <region> --topic-arn <topic ARN> --token <token> --authenticate-on-unsubscribe true`. The token is the part of the link after `Token=` and before `&Endpoint`.

Each address gets one confirmation email per subscription: one for AWS's topic, and one for each alarm account and Region. So the team mailbox gets as many as you do, and each one has to be forwarded to you.

**Confirm before Step 4.** SNS deletes unconfirmed subscriptions after 48 hours, so the team mailbox's forward has to reach you within that time. If an email doesn't arrive, select the subscription and choose **Request confirmation**. If the 48 hours have passed, create the subscription again.

---

## Step 3. An expiry alarm in each account

Do what each account's worklist says (Step 1). Its TO DO steps are these, in this order. Sign in to that account and choose the Region.

### 3a. The alerts topic and its two emails

1. Open **Amazon SNS → Topics → Create topic**.
2. **Type**: Standard. **Name**: `waf-managed-rule-expiry-alerts`. **Display name**: optional; it becomes the email's sender name.
3. **Access policy**: leave the default (only the topic owner can publish). That's enough, because the alarm is in the same account.
4. **Encryption**: leave it off, or use a customer managed KMS key whose key policy lets `cloudwatch.amazonaws.com` use it. Not the AWS managed key `alias/aws/sns`: alarms can't publish to a topic encrypted with it.
5. Choose **Create topic**. Then choose **Create subscription**: protocol **Email**, endpoint `IMS_AWS_Accounts@tescoinsurance.com`, then **Create subscription**.
6. On the topic's page, choose **Create subscription** again: protocol **Email**, endpoint `kunal.shrivastava@tescoinsurance.com`, then **Create subscription**.
7. Confirm both with authentication ([Step 2](#confirm-with-authentication)). The topic's **Subscriptions** tab must show both addresses as **Confirmed**.

### 3b. The alarm

1. Open **CloudWatch → Alarms → All alarms → Create alarm → Select metric**.
2. Open the query tab (**Multi source query**, or **Query**), switch to **Editor**, paste this query, choose **Run**, then **Select metric**:

   ```sql
   SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC
   ```

3. **Period**: 5 minutes.
4. **Conditions**: Static, **Lower/Equal**, than **60**.
5. **Additional configuration**: **Datapoints to alarm** 1 out of 1. **Missing data treatment**: Treat missing data as good (not breaching threshold).
6. Choose **Next**. Under **Notification**, for **In alarm**, choose **Select an existing SNS topic** and `waf-managed-rule-expiry-alerts`. Choose **Next**.
7. **Name**: `waf-managed-rule-days-to-expiry`. **Description**, for example: "An AWS WAF managed rule group version used in this account expires in 60 days or less. Change the version in the Firewall Manager policy, or in the web ACL." Choose **Next**, then **Create alarm**.

How it works: the query returns one time series for each rule group version used in this account and Region, and each one is a contributor with its own state. The alarm goes into ALARM as soon as one version has 60 days or fewer left, and the email names that version. When you move a pin, the new version is picked up by itself, so the alarm never needs editing. Day to day it shows OK. "Insufficient data" only means there's no metric yet: no traffic, or no pinned version in this account.

`waf-amr-account-reference.yaml` (Step 4) has the same topic, the two subscriptions and the alarm as CloudFormation.

### 3c. Replace an alarm that watches only Bot Control

The alarms made on 2 December (CHG0035667) in the NetworkServices accounts watch Bot Control only: either a query with `WHERE ManagedRuleGroup = 'AWSManagedRulesBotControlRuleSet'`, or the `DaysToExpiry` metric of one Bot Control version. Replace them, for two reasons:

- Any other rule group you pin later, for example the Core rule set, would have no alarm.
- With the query kind, the daily check can't see the `WHERE`. It counts any query alarm on `DaysToExpiry` as covering every version in that account, so it would show the gap as OK. With the one-version kind, the alarm watches only that version, so after the next version move it watches nothing in use.

In each of those accounts: create the alarm of 3b (it uses the same topic), check that it shows OK, then delete the Bot Control alarm. Do this before Step 4, so the export has only the new alarm. Editing the old alarm's query works too, but an alarm can't be renamed, and a Bot Control name on an alarm for every rule group would mislead whoever reads it later.

### 3d. Change a version

Test the new version in non-production first, with the rule group's action set to Count, and watch the WAF logs.

**In a Firewall Manager policy** (central account), for the `FMManagedWebACLV2-...` web ACLs. In the member account, the console shows their rule groups as `PREFMManaged-...` and `POSTFMManaged-...` rules and won't let you edit them: that's expected, because only the policy can change them.

1. Open **AWS WAF & Shield → AWS Firewall Manager → Security policies**, choose the Region (**Global** for CloudFront), open the policy and choose **Edit**.
2. Under **Policy rules**, find the managed rule group. Turn on **Enable versioning** if it's off, choose **Edit**, pick the **Version**, and choose **Save rule**.
3. Go through the remaining pages without changing anything else, and save. Don't touch Association config, CAPTCHA, Challenge or Token domain list: changing any of them makes Firewall Manager overwrite those values in the member accounts' web ACLs.
4. Firewall Manager updates every `FMManagedWebACLV2-...` web ACL in the policy's scope. Rerun the worklist in one of those accounts to see the new version.

**In your own web ACL** (its account):

1. Open **AWS WAF & Shield → Web ACLs** (in the new console: **Resources & protection packs**), choose the Region (**Global** for CloudFront) and the web ACL.
2. On **Rules**, select the managed rule group, choose **Edit**, pick the **Version**, choose **Save rule**, then **Save**.
3. Export it again (Step 4).

A version that isn't in the **Version** list is scheduled to expire or has expired, and can't be chosen.

---

## Step 4. Export with IaC generator

Export account by account, in each Region where you changed something:

| Account | Region | Exported | Generated template and stack |
|---|---|---|---|
| Central | us-east-1 | The two subscriptions to AWS's topic, and any web ACLs of its own | `waf-us-east-1` |
| Each account with web ACLs of its own, or an alarm | Each Region where it has them | Its own web ACLs, and the alarm, its topic and the topic's two subscriptions | `waf-<region>` in that account |

Never exported: the Firewall Manager policies (the agreed exception), and Firewall Manager's `FMManagedWebACLV2-...` web ACLs, which Firewall Manager creates and updates from the policy.

### 4a. Console

1. In the account and Region, open **CloudFormation → IaC generator**.
2. Choose **Start a new scan → Scan specific resources**. Select `AWS::WAFv2::WebACL`, `AWS::CloudWatch::Alarm`, `AWS::SNS::Topic` and `AWS::SNS::Subscription`, then choose **Start scan**.
3. When the scan is complete, choose **Templates → Create template → Start from a new template**. **Template name**: `waf-<region>`. **Deletion policy**: Retain. **Update replace policy**: Retain. Choose **Next**.
4. **Add scanned resources**: filter by type, and select:
   - your own web ACLs that you changed (never an `FMManagedWebACLV2-...` one);
   - the `waf-managed-rule-days-to-expiry` alarm, the `waf-managed-rule-expiry-alerts` topic and its two subscriptions;
   - in that account, in us-east-1, the two subscriptions to AWS's topic (if it has any).

   Choose **Next**.
5. **Add related resources**: add nothing that isn't on that list. Choose **Next**, then **Create template**.
6. On the **Template definition** tab, switch to YAML, and copy or download the template.

### 4b. Script (the same, one command per account and Region)

Run it in AWS CloudShell, signed in to the account (**Actions → Upload file**, as in Step 1). It starts the partial scan, picks the resources, sets Retain, waits, and writes the YAML plus a file for an import with the AWS CLI. It changes none of your resources. It finds your web ACLs (and leaves Firewall Manager's out), the alarms by what they watch (any alarm on `DaysToExpiry`), and the topics from the alarms' actions, so it needs no names.

In an account with web ACLs of its own and an alarm, after its TO DO list is done:

```text
$ python3 iac-export.py --region us-east-1 --out waf-us-east-1.yaml
Left out, Firewall Manager owns them: FMManagedWebACLV2-cf-sites-1733212345678
Started partial scan arn:aws:cloudformation:us-east-1:222222222222:resourceScan/0a699f15-489c-43ca-a3ef-3e6ecfa5da01
Exporting WebAclShopCfAcl: AWS::WAFv2::WebACL Name=shop-cf-acl, Id=shop-cf-acl, Scope=CLOUDFRONT
Exporting ExpiryAlarm: AWS::CloudWatch::Alarm AlarmName=waf-managed-rule-days-to-expiry
Exporting AlertsTopic: AWS::SNS::Topic TopicArn=arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts
Exporting AlertsSubscription: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e02
Exporting AlertsSubscription2: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e12
Exporting AmrSubscription: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e21
Exporting AmrSubscription2: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e31
Wrote waf-us-east-1.yaml (7 resource(s)) and waf-us-east-1.import.json (--resources-to-import).
Review the template, put it in Git, then import it into a stack.
```

The `.import.json` file of that run. You need it only for an import with the CLI.

```json
[
  {
    "ResourceType": "AWS::WAFv2::WebACL",
    "LogicalResourceId": "WebAclShopCfAcl",
    "ResourceIdentifier": {
      "Name": "shop-cf-acl",
      "Id": "shop-cf-acl",
      "Scope": "CLOUDFRONT"
    }
  },
  {
    "ResourceType": "AWS::CloudWatch::Alarm",
    "LogicalResourceId": "ExpiryAlarm",
    "ResourceIdentifier": {
      "AlarmName": "waf-managed-rule-days-to-expiry"
    }
  },
  {
    "ResourceType": "AWS::SNS::Topic",
    "LogicalResourceId": "AlertsTopic",
    "ResourceIdentifier": {
      "TopicArn": "arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AlertsSubscription",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e02"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AlertsSubscription2",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:222222222222:waf-managed-rule-expiry-alerts:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e12"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AmrSubscription",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e21"
    }
  },
  {
    "ResourceType": "AWS::SNS::Subscription",
    "LogicalResourceId": "AmrSubscription2",
    "ResourceIdentifier": {
      "SubscriptionArn": "arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e31"
    }
  }
]
```

In the central account, which here has no web ACLs of its own:

```text
$ python3 iac-export.py --region us-east-1 --out waf-us-east-1.yaml
Started partial scan arn:aws:cloudformation:us-east-1:111111111111:resourceScan/0a699f15-489c-43ca-a3ef-3e6ecfa5da01
Exporting AmrSubscription: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e01
Exporting AmrSubscription2: AWS::SNS::Subscription SubscriptionArn=arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications:6f1c2d3e-4a5b-4c6d-8e7f-9a0b1c2d3e11
Wrote waf-us-east-1.yaml (2 resource(s)) and waf-us-east-1.import.json (--resources-to-import).
Review the template, put it in Git, then import it into a stack.
```

It also prints:

- `Left out, Firewall Manager owns them: …` for the `FMManagedWebACLV2-...` web ACLs;
- `Already in a stack, left out: …` for resources that a stack already manages;
- `Not in the scan: …` for a resource it expected but the scan didn't list. If you made the resource after the scan started, run again without `--scan-id`. If not, add it by hand (4c);
- `Note: …` for an alarm whose topic is in another account or Region, or that sends to no topic.

Options:

- `--web-acl NAME` exports only that web ACL of yours; repeat it for more. Add `--no-alerts` to leave out the alarm, topic and subscriptions, for example `--web-acl shop-cf-acl --no-alerts` after a change to that web ACL only.
- `--no-web-acls` leaves the web ACLs out.
- `--scan-id` reuses a finished scan (scans count against a daily quota). `--replace` overwrites an earlier generated template of the same name. `--template-name` sets another name, for example your stack naming convention.

```python
#!/usr/bin/env python3
"""Step 4: export your WAF changes with CloudFormation IaC generator, one account and Region per run.

Run it in AWS CloudShell, signed in to the account and Region to export. It starts a partial scan, picks this
setup's resources, creates a generated template with DeletionPolicy and UpdateReplacePolicy set to Retain, waits
for it and saves it as YAML. It changes none of your resources. Importing the template into a stack is a
separate, reviewed step.

    python3 iac-export.py --region us-east-1 --out waf-us-east-1.yaml
    python3 iac-export.py --region us-east-1 --web-acl shop-cf-acl --no-alerts --out shop-cf-acl.yaml   (one web ACL)

It also writes <out>.import.json: the same resources in the format of the AWS CLI option --resources-to-import,
for an import with create-change-set (the console's "Import to stack" doesn't need it).

Resources it picks in the account and Region:
    AWS::WAFv2::WebACL       your own web ACLs (CloudFront ones in us-east-1); --web-acl NAME for only some
    AWS::CloudWatch::Alarm   every alarm on AWS WAF's DaysToExpiry metric (on the metric itself, or a query)
    AWS::SNS::Topic          the SNS topics those alarms send to, when they are in this account and Region
    AWS::SNS::Subscription   the subscriptions to those topics and, in us-east-1, to the AWS Managed Rules topic
--no-web-acls leaves the web ACLs out; --no-alerts leaves out the alarms, topics and subscriptions.
Never exported: Firewall Manager policies (a console-only exception) and Firewall Manager's FMManagedWebACLV2-...
web ACLs, which Firewall Manager creates and updates from the policy.
Resources that a stack already manages are listed and left out: IaC generator only exports the others.
Resources that the scan didn't list are named, so that you can add them by hand.

Options: --scan-id ARN reuses a scan (scans count against a daily quota); --replace deletes an earlier
generated template of the same name first; --template-name sets its name (default waf-<region>).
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
SCAN_TYPES = ["AWS::WAFv2::WebACL", "AWS::CloudWatch::Alarm", "AWS::SNS::Topic", "AWS::SNS::Subscription"]
CLOUDFRONT_REGION = "us-east-1"   # CloudFront web ACLs are in us-east-1
SCAN_WAIT = 30 * 60      # seconds
TEMPLATE_WAIT = 15 * 60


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


def wait(describe, done, failed, limit, pause, what):
    """Poll until the status is done; stop the script if it failed or took too long."""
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
    """Start a partial scan of the four resource types (or reuse one), wait for it, and list what it found."""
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


def web_acls(session, region):
    """({web ACL Id: (name, scope)} of this account's own web ACLs here, names of Firewall Manager's web ACLs)."""
    waf = session.client("wafv2", region_name=region)
    own, fms = {}, []
    for scope in ["REGIONAL"] + (["CLOUDFRONT"] if region == CLOUDFRONT_REGION else []):
        marker = None
        while True:
            page = waf.list_web_acls(Scope=scope, Limit=100, **({"NextMarker": marker} if marker else {}))
            for summary in page.get("WebACLs", []):
                acl = waf.get_web_acl(Name=summary["Name"], Scope=scope, Id=summary["Id"])["WebACL"]
                if acl.get("ManagedByFirewallManager"):
                    fms.append(summary["Name"])
                else:
                    own[summary["Id"]] = (summary["Name"], scope)
            new = page.get("NextMarker")
            if not new or new == marker or not page.get("WebACLs"):
                break
            marker = new
    return own, sorted(fms)


def expiry_alarms(cloudwatch):
    """{alarm name: its SNS topic ARNs} for this account's alarms on AWS WAF's DaysToExpiry metric: an alarm on
    the metric itself, or on a query that reads it (the same test as the daily check's)."""
    found = {}
    for page in cloudwatch.get_paginator("describe_alarms").paginate(AlarmTypes=["MetricAlarm"]):
        for alarm in page.get("MetricAlarms", []):
            queries = alarm.get("Metrics") or []
            watched = [alarm] + [(m.get("MetricStat") or {}).get("Metric") or {} for m in queries]
            if (any(w.get("Namespace") == "AWS/WAFV2" and w.get("MetricName") == "DaysToExpiry" for w in watched)
                    or any("DaysToExpiry" in (m.get("Expression") or "") for m in queries)):
                found[alarm["AlarmName"]] = [a for a in alarm.get("AlarmActions") or [] if a.split(":")[2:3] == ["sns"]]
    return found


def subscriptions_to(sns, topics):
    """{subscription ARN: topic ARN} of this account's confirmed subscriptions to these topics, in this Region."""
    found = {}
    for page in sns.get_paginator("list_subscriptions").paginate():
        for sub in page.get("Subscriptions", []):
            if sub.get("TopicArn") in topics and sub.get("SubscriptionArn", "").startswith("arn:"):
                found[sub["SubscriptionArn"]] = sub["TopicArn"]
    return found


def logical_id(base, used):
    """Letters and digits only, each word capitalised: WebAcl + shop-cf-acl = WebAclShopCfAcl."""
    name = "".join(part[:1].upper() + part[1:] for part in re.split(r"[^A-Za-z0-9]+", base))[:200] or "Resource"
    candidate, n = name, 2
    while candidate in used:
        candidate, n = f"{name}{n}", n + 1
    used.add(candidate)
    return candidate


def pick(scanned, acls, alarms, topics, subscribed):
    """The scanned resources of this setup, as ResourceDefinitions; the ones a stack already manages; and the
    expected ones the scan didn't list.
    acls: {web ACL Id: (name, scope)}; topics: the alarms' topics in this account and Region;
    subscribed: {topic ARN: logical ID base}."""
    chosen, managed, used, seen = [], [], set(), set()
    for res in scanned:
        rtype, ident = res["ResourceType"], res.get("ResourceIdentifier") or {}
        values = set(ident.values())
        if rtype == "AWS::WAFv2::WebACL" and values & set(acls):
            base = "WebAcl-" + acls[(values & set(acls)).pop()][0]
        elif rtype == "AWS::CloudWatch::Alarm" and values & set(alarms):
            base = "ExpiryAlarm"
        elif rtype == "AWS::SNS::Topic" and values & set(topics):
            base = "AlertsTopic"
        elif rtype == "AWS::SNS::Subscription" and any(v.rsplit(":", 1)[0] in subscribed for v in values):
            base = next(subscribed[v.rsplit(":", 1)[0]] for v in values if v.rsplit(":", 1)[0] in subscribed)
        else:
            continue
        seen |= values
        if res.get("ManagedByStack"):
            managed.append(f"{rtype} {', '.join(sorted(values))}")
            continue
        chosen.append({"ResourceType": rtype, "LogicalResourceId": logical_id(base, used), "ResourceIdentifier": ident})
    return chosen, managed, seen


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--region", required=True)
    parser.add_argument("--out", required=True, help="YAML file to write")
    parser.add_argument("--template-name", help="generated template name (default waf-<region>)")
    parser.add_argument("--amr-topic", default=AMR_TOPIC, help="the AWS Managed Rules topic ARN")
    parser.add_argument("--web-acl", action="append", default=[], metavar="NAME",
                        help="export only this web ACL of yours (repeat it for more); default: all of them")
    parser.add_argument("--no-web-acls", action="store_true", help="leave the web ACLs out")
    parser.add_argument("--no-alerts", action="store_true",
                        help="leave out the DaysToExpiry alarms, their topics and the subscriptions")
    parser.add_argument("--scan-id", help="use this finished scan instead of starting one")
    parser.add_argument("--replace", action="store_true", help="delete an earlier generated template of this name")
    args = parser.parse_args(argv)
    name = args.template_name or f"waf-{args.region}"

    session = boto3.Session()
    account = session.client("sts", region_name=args.region).get_caller_identity()["Account"]
    cfn = session.client("cloudformation", region_name=args.region)

    # 1. What this account has: its own web ACLs, its DaysToExpiry alarms and their topics, and the subscriptions.
    acls = {}
    if not args.no_web_acls:
        acls, fms = web_acls(session, args.region)
        if fms:
            print(f"Left out, Firewall Manager owns them: {', '.join(fms)}")
        if args.web_acl:
            wanted = set(args.web_acl)
            for missing in sorted(wanted - {n for n, _ in acls.values()}):
                why = " (Firewall Manager's web ACLs are never exported)" if missing in fms else ""
                print(f"Note: no web ACL of yours named {missing} in {args.region}{why}.")
            acls = {i: v for i, v in acls.items() if v[0] in wanted}
    alarms, topics, subscribed, subscriptions = {}, [], {}, {}
    if not args.no_alerts:
        alarms = expiry_alarms(session.client("cloudwatch", region_name=args.region))
        topics = sorted({arn for arns in alarms.values() for arn in arns
                         if arn.split(":")[3:5] == [args.region, account]})
        for alarm, arns in sorted(alarms.items()):
            for arn in arns:
                if arn not in topics:
                    print(f"Note: alarm {alarm} sends to {arn}, which is in another account or Region. Export it there.")
            if not arns:
                print(f"Note: alarm {alarm} sends to no SNS topic, so it emails nobody.")
        subscribed = {arn: "AlertsSubscription" for arn in topics}
        if args.region == "us-east-1":
            subscribed[args.amr_topic] = "AmrSubscription"
        subscriptions = subscriptions_to(session.client("sns", region_name=args.region), set(subscribed))

    # 2. The scan, and the resources picked from it.
    chosen, managed, seen = pick(scan(cfn, args.scan_id), acls, alarms, topics, subscribed)
    for line in managed:
        print(f"Already in a stack, left out: {line}")
    expected = ([("AWS::WAFv2::WebACL", f"{n} ({scope})", i) for i, (n, scope) in sorted(acls.items())]
                + [("AWS::CloudWatch::Alarm", a, a) for a in sorted(alarms)]
                + [("AWS::SNS::Topic", t, t) for t in topics]
                + [("AWS::SNS::Subscription", s, s) for s in sorted(subscriptions)])
    for rtype, label, ident in expected:
        if ident not in seen:
            print(f"Not in the scan: {rtype} {label}. If it was made after the scan started, run again without "
                  f"--scan-id; otherwise add it by hand (README Step 4c).")
    if not chosen:
        sys.exit("Nothing to export in this account and Region.")
    for res in chosen:
        ident = ", ".join(f"{k}={v}" for k, v in res["ResourceIdentifier"].items())
        print(f"Exporting {res['LogicalResourceId']}: {res['ResourceType']} {ident}")

    # 3. The generated template, with Retain on every resource, saved as YAML; and the import file.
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
- Each web ACL's managed rule groups have the versions you set, and there is no `FMManagedWebACLV2-...` web ACL and no `AWS::FMS::Policy`.
- Each alarm has the query of Step 3b, and its `AlarmActions` is the topic in the same template.
- A **Warning** line from the script, or a warning in the console, means IaC generator couldn't read a property (write-only properties). Fill it in from the console, or from `aws wafv2 get-web-acl` for a web ACL.
- If the scan didn't list a resource, add it by hand: for the topic, subscription and alarm, copy its definition from the reference templates below; for a web ACL, export it in the console (4a) or with `--web-acl`. Add it to the import with its identifier. `aws sns list-subscriptions` gives a subscription's ARN.
- Nothing else slipped in.

Git layout, in your repository's folder for each account:

```text
cloudformation/production/security-Infra/us-east-1/waf-amr/
├── README-WAF-AMR-console-first.md
├── waf-us-east-1.yaml                  # export: the two subscriptions to AWS's topic
├── waf-us-east-1.import.json
├── scripts/
│   ├── waf-amr-worklist.py
│   └── iac-export.py
└── reference/
    ├── waf-amr-central-reference.yaml
    └── waf-amr-account-reference.yaml
cloudformation/production/<account's folder>/us-east-1/waf-amr/
├── waf-us-east-1.yaml                  # export: its own web ACLs, the alarm, its topic and the two subscriptions
└── waf-us-east-1.import.json
cloudformation/production/<account's folder>/eu-west-1/waf-amr/
├── waf-eu-west-1.yaml
└── waf-eu-west-1.import.json
```

Import into a stack, once per account and Region, after the pull request is merged:

- **Console:** IaC generator → **Templates** → `waf-<region>` → **Template definition** → **Import to stack**. Stack name: `waf-<region>`, or your naming convention. Review, then choose **Import resources**.
- **CLI:**

  ```bash
  aws cloudformation create-change-set --region us-east-1 --stack-name waf-us-east-1 \
    --change-set-name import-1 --change-set-type IMPORT \
    --template-body file://waf-us-east-1.yaml --resources-to-import file://waf-us-east-1.import.json
  aws cloudformation wait change-set-create-complete --region us-east-1 \
    --stack-name waf-us-east-1 --change-set-name import-1
  aws cloudformation describe-change-set --region us-east-1 --stack-name waf-us-east-1 \
    --change-set-name import-1 --query "Changes[].ResourceChange.[Action,LogicalResourceId,ResourceType]" --output table
  aws cloudformation execute-change-set --region us-east-1 --stack-name waf-us-east-1 --change-set-name import-1
  ```

An import only adopts the resources. It creates, deletes and changes nothing, and it doesn't check that the template matches them. So run drift detection afterwards (**Stack actions → Detect drift**). It covers the web ACLs, the topic and the alarm, but not the subscriptions (fact 5), which is why the daily check watches those. A resource can be in only one stack per Region.

A web ACL that was already created by a CloudFormation stack is in IaC already: the script shows it as "Already in a stack". Sync a console change to it as in [After every console change](#after-every-console-change-keep-the-iac-in-sync).

### Reference templates: what Steps 2 and 3 create

These aren't for deploying: the templates you keep are the exports. Use them to check an export, or to describe a topic, subscription or alarm that the scan didn't list.

`waf-amr-central-reference.yaml`, the central account, us-east-1:

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Reference only: what console step 2 creates in the central account (the Firewall Manager administrator), in
  us-east-1: two email subscriptions to AWS's managed rules topic, one for the team mailbox and one for your own
  address. The template you keep is the one IaC generator exports. Use this file to review that export, or to
  describe a subscription that the scan didn't list, then import it. DeletionPolicy and UpdateReplacePolicy are
  Retain, which an import needs.

Parameters:
  NotifyEmail:
    Type: String
    Default: IMS_AWS_Accounts@tescoinsurance.com
    Description: The team mailbox that gets AWS's notices about managed rule group versions and updates.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
  SecondEmail:
    Type: String
    Default: kunal.shrivastava@tescoinsurance.com
    Description: Your own address, which you can read, so that you confirm its subscription yourself and see every notice.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"

Resources:
  # us-east-1 only. A subscription with no filter covers every versioned AWS Managed Rules group, in every
  # account. One per address.
  AmrSubscription:
    Type: AWS::SNS::Subscription
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications
      Protocol: email
      Endpoint: !Ref NotifyEmail

  AmrSubscription2:
    Type: AWS::SNS::Subscription
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications
      Protocol: email
      Endpoint: !Ref SecondEmail
```

`waf-amr-account-reference.yaml`, each alarm account and Region:

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Reference only: what console step 3 creates in one account and Region that uses a pinned AWS managed rule group
  version: the alerts topic, its two email subscriptions and the DaysToExpiry alarm. The template you keep is the one
  IaC generator exports from that account. Use this file to review the export, or to describe a resource that the
  scan didn't list, then import it. Every resource keeps DeletionPolicy and UpdateReplacePolicy Retain, which an
  import needs.

Parameters:
  NotifyEmail:
    Type: String
    Default: IMS_AWS_Accounts@tescoinsurance.com
    Description: The team mailbox that gets the alarm's emails.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
  SecondEmail:
    Type: String
    Default: kunal.shrivastava@tescoinsurance.com
    Description: Your own address, which you can read, so that you confirm its subscription yourself and see every alarm.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
  AlertsTopicName:
    Type: String
    Default: waf-managed-rule-expiry-alerts
  AlarmName:
    Type: String
    Default: waf-managed-rule-days-to-expiry
  ThresholdDays:
    Type: Number
    Default: 60
    MinValue: 1
    Description: Alarm when any version has this many days or fewer left (60 = AWS Security Blog example).

Resources:
  # Step 3a: the alerts topic. Its default access policy lets alarms in this account publish to it.
  # Add DisplayName if you set one in the console.
  AlertsTopic:
    Type: AWS::SNS::Topic
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicName: !Ref AlertsTopicName

  AlertsSubscription:
    Type: AWS::SNS::Subscription
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: !Ref AlertsTopic
      Protocol: email
      Endpoint: !Ref NotifyEmail

  AlertsSubscription2:
    Type: AWS::SNS::Subscription
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      TopicArn: !Ref AlertsTopic
      Protocol: email
      Endpoint: !Ref SecondEmail

  # Step 3b: one alarm for every managed rule group version used in this account and Region; each version is a
  # separate contributor, so the email names the rule group and version.
  ExpiryAlarm:
    Type: AWS::CloudWatch::Alarm
    DeletionPolicy: Retain
    UpdateReplacePolicy: Retain
    Properties:
      AlarmName: !Ref AlarmName
      AlarmDescription: !Sub >-
        An AWS WAF managed rule group version used in this account and Region expires in ${ThresholdDays} days or
        less. Each version is a separate contributor. Change the version in the Firewall Manager policy, or in
        the web ACL (then export the web ACL again with IaC generator).
      Metrics:
        - Id: q1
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

## Step 5. The daily check (ops-monitor)

The check is in ops-monitor, in `lambda/checks/waf_amr.py`. Every morning it reads every account and Region. The email opens with a summary: the WAF check's row in the summary table, then its part under BAU (the open items of each account, and what to do). In the email's details, the WAF section opens with the **WAF report**, then lists each issue:

- the WAF report: the accounts with web ACLs and the account with the security (Firewall Manager) policies. Then, for each account, the central account last: its web ACLs (and, in the central account, its policies); its rule groups by kind (not versioned, default version, pinned version) with the nearest expiry; whether both addresses are subscribed to AWS's topic there; whether its DaysToExpiry alarms email both addresses; and a numbered list of what to do in that account;
- each pinned version in use with no alarm in its account and Region, or whose alarm emails nobody (actions off, no SNS action, or no confirmed subscription on its topic);
- versions close to expiry, and pinned versions that AWS has scheduled to expire;
- the Firewall Manager policies' rule groups, versions and settings, and any change since the last run;
- the subscriptions to AWS's topic, for each address in `subscription_emails`: in the central account as issues, and in every other account that uses a versioned rule group, in that account's analysis.

In the issue list, one confirmed address on an alarm's topic is enough. The WAF report and the worklist (Step 1) check that both are there.

**It creates and changes nothing** (`auto_subscribe` is false), so the console stays the only place where changes are made, and the export stays complete.

### Settings

In ops-monitor's `lambda/settings.json`:

```json
"waf-amr": {
  "expiry_warn_days": 60,
  "expiry_alarm_name": "waf-amr-DaysToExpiry",
  "alerts_topic_name": "waf-amr-alerts",
  "alert_regions": [],
  "filter_mode": "none",
  "auto_subscribe": false,
  "alarm_mode": "member",
  "fms_regions": [
    "us-east-1",
    "eu-west-1"
  ],
  "subscription_emails": [
    "IMS_AWS_Accounts@tescoinsurance.com"
  ],
  "exceptions": []
}
```

- `alarm_mode: "member"` checks the alarms in each account, as Step 3 sets them up.
- `alert_regions: []`: there are no central alerts topics to check.
- `fms_regions` reads the Firewall Manager WAF policies in these Regions. The Lambda reads them with its own role, which is why ops-monitor runs in the Firewall Manager administrator account.
- `subscription_emails` lists the addresses that must be subscribed and confirmed in each account: only the IMS mailbox. An account is fine once the mailbox is confirmed on AWS's topic (Step 2) and on its alarm topics (Step 3). Your own address isn't checked: subscribe it where you can, but the check doesn't need it. Left empty, it would look only for the report's own address (`NotifyEmail`, yours), and the team mailbox would go unchecked. **This line is the one change to `settings.json`.**
- `expiry_alarm_name` and `alerts_topic_name` are only used with `alarm_mode: "central"`. Leave them.

### Permissions: one line to add

The reader role in every account (`ops-monitor-reader-stackset.yaml`) needs one more action for the WAF report: `sns:ListSubscriptions`, to read each account's own subscriptions to AWS's topic. With it, the statement is:

<!-- quoted -->
```yaml
                      - Sid: WafAmr
                        Effect: Allow
                        Action:
                          - wafv2:ListWebACLs
                          - wafv2:GetWebACL
                          - wafv2:DescribeManagedRuleGroup
                          - cloudwatch:ListMetrics
                          - cloudwatch:GetMetricData
                          - cloudwatch:DescribeAlarms
                          - sns:ListSubscriptionsByTopic
                          - sns:ListSubscriptions
                        Resource: "*"
```

`sns:ListSubscriptionsByTopic` lets the check read each alarm topic's subscriptions in its own account. Until the role has `sns:ListSubscriptions`, each member account's analysis says "couldn't be read (AuthorizationError)", and COULD NOT CHECK names the missing permission. The Lambda's own role (`ops-monitor.yaml`) reads the policies, the subscriptions to AWS's topic and the available versions in the central account. Its two `oam:` actions are for `alarm_mode: "central"` and are unused now. They're harmless, so leave them until you next change that template.

### What it reports

| Finding | In the email | What to do |
|---|---|---|
| A pinned version in use with no alarm in its account and Region | "No DaysToExpiry alarm for … Create one …" | Step 3 in that account and Region |
| An alarm that emails nobody | "The DaysToExpiry alarm for … notifies nobody: …", with the reason: actions disabled, no SNS action, or no confirmed subscription | Turn the actions on, add the topic, or confirm the email ([Step 2](#confirm-with-authentication)) |
| A version close to expiry (60 days, `expiry_warn_days`) | "… expires in N days. Pinned by: …" | Change the version in the policy, then sync |
| A policy that pins a version close to expiry | "Firewall Manager policy … pins …, which expires in N days" | The same |
| A pinned version that AWS no longer lists | "… is scheduled to expire …" | Move to an available version before then, then sync |
| An address with no subscription to AWS's topic, or not confirmed | "No email subscription for <address> …", or "… is not confirmed yet" | Step 2 for that address, then sync |
| A filter on that subscription that leaves out rule groups in use | "… has a filter that leaves out rule groups in use" | Remove the filter in the console, then sync |
| A policy changed since the last run | **Added / Removed since the last run**: its versions and its "settings fingerprint" | Check that the change was approved, then sync |
| A rule group version added or removed in any account | **Added / Removed since the last run** | Nothing; it's the record |
| Policies that can't be read | "cannot read the Firewall Manager policies in …" | ops-monitor must run in the Firewall Manager administrator account |

### Sample email

A made-up day 2, run with the WAF check only: the email's summary, then the WAF section of its details (the links to the full report and the footer are left out). On day 1 the setup had two gaps: neither address had confirmed the PPE account's alarm emails yet, and the PRD account had no alarm in eu-west-1, where a Regional policy pins Bot Control. Overnight, both PPE confirmations were done, and Bot Control moved from Version_3.0 to Version_4.0 in the CloudFront policy.

```text
Subject: [Ops Monitor] 2026-12-10: 1 issue - WAF 1

================================================================================
AWS OPERATIONS MONITOR SUMMARY
================================================================================
Report Date : 2026-12-10 06:00 (UTC+05:30)
Scope       : 3 AWS Accounts | 2 Regions (eu-west-1, us-east-1)
Total Alerts: 1 Issue Requiring Attention
Resolved    : 1 since the last report

--------------------------------------------------------------------------------
1. EXECUTIVE SUMMARY
--------------------------------------------------------------------------------
Category                  Status      Issues    Key Highlights
------------------------  ----------  --------  --------------------------------
AWS WAF Rule Groups       Attention   1         4/5 OK; nearest expiry 180 days
------------------------  ----------  --------  --------------------------------

--------------------------------------------------------------------------------
2. BAU OPERATIONS
--------------------------------------------------------------------------------

[ACTION REQUIRED] AWS WAF MANAGED RULE GROUPS (1 Issue | 1 Resolved)
- Summary: 5 rule group versions in use checked, 4 OK; the nearest pinned
  version expires in 180 days.
- Finding: 1 pinned version in 1 account has no DaysToExpiry alarm, or one
  that emails nobody.
- Impacted Accounts:
  * 222222222222 (network-services-prd) : no DaysToExpiry alarm in eu-west-1
- Recommended Action: Create the DaysToExpiry alarm where one is missing, with
  an alerts topic that emails IMS_AWS_Accounts@tescoinsurance.com (README Step
  3).

────────────────────────────────────────
⚠️ AWS WAF MANAGED RULE GROUPS: 1 issue; 1 resolved since the last report
5 rule group versions in use checked, 4 OK; nearest expiry 180 days

Waf report

Waf ACL accounts: 222222222222 (network-services-prd), 333333333333
    (network-services-ppe)
Sec pol accounts: 111111111111 (security-infra)

Account 222222222222 (network-services-prd) analysis
Total acls: 2
Total rulegrps: 3
Total rulegrps with no version : 0
Total rulegrps with def version: 1 , min days of expiry : none, the default version
    never expires
Total rulegrps with pin version: 2 min days of expiry : 180
    (AWS/AWSManagedRulesBotControlRuleSet Version_3.0, eu-west-1, web ACL
    FMManagedWebACLV2-alb-sites-1733298765432; not scheduled to expire yet)
Does account has AWS topic with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: yes, confirmed
Does daysofexpiry alarm exists with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: no. eu-west-1: no alarm for 1 pinned version;
    us-east-1: waf-managed-rule-days-to-expiry (every rule group), topic
    waf-managed-rule-expiry-alerts: confirmed

Action needed
1. Create the DaysToExpiry alarm in eu-west-1, with an alerts topic that emails
    IMS_AWS_Accounts@tescoinsurance.com (README Step 3).

Account 333333333333 (network-services-ppe) analysis
Total acls: 1
Total rulegrps: 2
Total rulegrps with no version : 0
Total rulegrps with def version: 1 , min days of expiry : none, the default version
    never expires
Total rulegrps with pin version: 1 min days of expiry : 180
    (AWS/AWSManagedRulesBotControlRuleSet Version_4.0, CLOUDFRONT, web ACL
    FMManagedWebACLV2-cf-sites-1733212345678; not scheduled to expire yet)
Does account has AWS topic with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: yes, confirmed
Does daysofexpiry alarm exists with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: yes. us-east-1: waf-managed-rule-days-to-expiry
    (every rule group), topic waf-managed-rule-expiry-alerts: confirmed

Action needed
None.

Account 111111111111 (security-infra) analysis
Total acls: 0
Total sec pols: 2 (1 in eu-west-1, 1 in us-east-1)
Total rulegrps: 3 (0 in web ACLs, 3 in sec pols)
Total rulegrps with no version : 0
Total rulegrps with def version: 1 , min days of expiry : none, the default version
    never expires
Total rulegrps with pin version: 2 min days of expiry : 180
    (AWS/AWSManagedRulesBotControlRuleSet Version_4.0, CLOUDFRONT, sec pol cf-sites; not
    scheduled to expire yet)
Does account has AWS topic with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: yes, confirmed
Does daysofexpiry alarm exists with subscription with mailids
    IMS_AWS_Accounts@tescoinsurance.com: not needed, no pinned version in a web ACL here;
    the sec pols' pinned versions are watched by the alarms in the accounts that use them

Action needed
None.

222222222222 network-services-prd · eu-west-1
  • No DaysToExpiry alarm for AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (REGIONAL).
    Create one on its DaysToExpiry metric, with an SNS topic that emails your team.

How to fix: Each line says what to change. Alarms: in the account and Region named, create
a CloudWatch alarm on the version's DaysToExpiry metric, with an SNS topic that emails
your team, and confirm the email. Subscriptions: subscribe the address in the SNS console
in that Region and confirm it.

Resolved since the last report (1)
  • 333333333333 network-services-ppe, us-east-1: The DaysToExpiry alarm for
    AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (CLOUDFRONT) notifies nobody: the
    topic arn:aws:sns:us-east-1:333333333333:waf-managed-rule-expiry-alerts of alarm
    waf-managed-rule-days-to-expiry has no confirmed subscription (2 waiting for
    confirmation).

Added since the last run (6)
  • 222222222222 network-services-prd, us-east-1: DaysToExpiry metric for
    AWS/AWSManagedRulesBotControlRuleSet Version_4.0 (CLOUDFRONT)
  • 222222222222 network-services-prd, us-east-1: rule group
    AWS/AWSManagedRulesBotControlRuleSet Version_4.0 in use (CLOUDFRONT, 1 web ACL(s))
  • 333333333333 network-services-ppe, us-east-1: DaysToExpiry metric for
    AWS/AWSManagedRulesBotControlRuleSet Version_4.0 (CLOUDFRONT)
  • 333333333333 network-services-ppe, us-east-1: rule group
    AWS/AWSManagedRulesBotControlRuleSet Version_4.0 in use (CLOUDFRONT, 1 web ACL(s))
  • 111111111111 security-infra (central account): Firewall Manager policy cf-sites
    (us-east-1): settings fingerprint 3a3439b73189
  • 111111111111 security-infra (central account): Firewall Manager policy cf-sites
    (us-east-1): AWS/AWSManagedRulesBotControlRuleSet Version_4.0 (first rule group)

Removed since the last run (6)
  • 222222222222 network-services-prd, us-east-1: DaysToExpiry metric for
    AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (CLOUDFRONT)
  • 222222222222 network-services-prd, us-east-1: rule group
    AWS/AWSManagedRulesBotControlRuleSet Version_3.0 in use (CLOUDFRONT, 1 web ACL(s))
  • 333333333333 network-services-ppe, us-east-1: DaysToExpiry metric for
    AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (CLOUDFRONT)
  • 333333333333 network-services-ppe, us-east-1: rule group
    AWS/AWSManagedRulesBotControlRuleSet Version_3.0 in use (CLOUDFRONT, 1 web ACL(s))
  • 111111111111 security-infra (central account): Firewall Manager policy cf-sites
    (us-east-1): settings fingerprint 8499d943fede
  • 111111111111 security-infra (central account): Firewall Manager policy cf-sites
    (us-east-1): AWS/AWSManagedRulesBotControlRuleSet Version_3.0 (first rule group)
```

How to read it:

- **The summary** comes first: the summary table, then the WAF check's part under BAU, with each account's open items and what to do. **The WAF report** follows, in the details: one analysis per account, the central account last. Each account's **Action needed** list is what to do in that account. Here only PRD has something to do: the alarm in eu-west-1. The central account needs no alarm, because the policies' pinned versions are watched in the accounts that use them.
- The one issue left: PRD has no alarm in eu-west-1. Do Step 3 there, then Step 4.
- **Resolved**: PPE's alarm topic now has confirmed subscriptions.
- **Added / Removed**: the version move, in each account and in the policy, with its new settings fingerprint. That's the cue to check that the change was approved and to sync the IaC. The new version needed no alarm change: the query alarm picked it up.
- "5 rule group versions in use checked, 4 OK" counts each version in each account and Region. The Core rule set on its default version counts as OK: AWS keeps the default version current, so nothing of yours expires.

The full report in S3 adds these lines every day, so a quiet report still shows what was checked:

```text
DaysToExpiry alarms: 2 of 3 version row(s) have an alarm whose SNS topic has a confirmed subscription.
DaysToExpiry: 2 version(s) with a value, in 2 account(s). The nearest: AWS/AWSManagedRulesBotControlRuleSet Version_4.0 (CLOUDFRONT), 180 days.
Pinned versions in use: 2, all still available: none is scheduled to expire.
Subscriptions to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications (used by 2 rule group(s) in 2 Firewall Manager policies): IMS_AWS_Accounts@tescoinsurance.com confirmed.
```

### Deploy the 9 December version

Four changes, in this order: the reader role first, so that the new code can read what it needs on its first run.

1. **The reader role's new line.** In GitHub, open `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/ops-monitor-reader-stackset-template.yaml` and choose the pencil icon. In the `WafAmr` statement, under `- sns:ListSubscriptionsByTopic`, add this line with the same indent:

   ```yaml
                             - sns:ListSubscriptions
   ```

   Commit it to a new branch, open a pull request, and merge it. Then **Actions → ops-monitor reader StackSet → Run workflow**, from main, with `action = plan`. The plan must show only that added line. Run it again with `action = deploy`. Every account must end with its stack instance current.
2. **The address.** Open `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/settings.json` and choose the pencil icon. In the `"waf-amr"` block, change only the `subscription_emails` line, to:

   ```json
       "subscription_emails": ["IMS_AWS_Accounts@tescoinsurance.com"],
   ```

   The daily check looks for this address in every account. An account is fine once the IMS mailbox is subscribed and confirmed there.
3. **The code: all eight files.** In a new branch, replace these files with the ones from the zip, which has them at their repo paths. Directly under `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/`: `opsmon.py` and `report.py`. Under its `checks/` folder: `backup_jobs.py`, `ebs_unattached.py`, `iam_unused_policies.py`, `log_retention.py`, `patch_compliance.py` and `waf_amr.py`. They work only together: a file left from an older release is named under PROBLEMS WITH THIS RUN in the email. Open a pull request with steps 2 and 3, and merge it.
4. **Deploy.** **Actions → CloudFormation Stack using S3 as required → Run workflow**, from main:

   ```text
   folderPath          = production/security-Infra/us-east-1/ops-monitor
   stackName           = ops-monitor
   account             = Infrastructure-PRD-SecurityInfra
   AWS_REGION          = us-east-1        <- the default is eu-west-1: change it
   deploy              = no
   removeManualChanges = no
   ```

   The change set must show only `Modify  Function  AWS::Lambda::Function` (the new code, with the new settings). Run it again with `deploy = yes`. It must end with "Deployed - ops-monitor is UPDATE_COMPLETE".

Then run it: **Actions → ops-monitor-run-now → Run workflow**: `checks = waf-amr`, `email = yes`. The result must show `"report_sent": true`. The email must open with "AWS OPERATIONS MONITOR SUMMARY", its details must start the WAF section with "Waf report", and no account may say "couldn't be read".

---

## After every console change: keep the IaC in sync

The loop, for every approved change:

1. Make the change in the console.
2. The same day:
   - **A Firewall Manager policy:** nothing to export (the agreed exception). The next daily email's **Added / Removed since the last run** lines, with the policy's versions and settings fingerprint, are the record: link that email in the change request.
   - **Your own web ACL, an alarm, a topic or a subscription:** sync the IaC of that account and Region (below), and raise a pull request. The diff is the change; link it in the change request.
3. The next morning, check that the daily email's **Added since the last run** and **Removed since the last run** match.

### If the resource isn't in a stack yet

Run Step 4 again with `--replace`, or in the console open the generated template, go to **Template resources**, select the resource and choose **Resync**. Commit the new YAML.

### If it's already in a stack: take it out and import it again (recommended)

This is AWS's "resolve drift with an import operation" procedure, and it never writes to the resource. For example, after a change to your web ACL `shop-cf-acl`, which is `WebAclShopCfAcl` in the stack `waf-us-east-1` of its account:

1. **Take it out of the stack.** Remove `WebAclShopCfAcl` from the stack's template and update the stack (console: **Update → Replace current template**). The stack events show `DELETE_SKIPPED`: because of `DeletionPolicy: Retain`, the web ACL itself is untouched.
2. **Export it again.** Run `python3 iac-export.py --region us-east-1 --web-acl shop-cf-acl --no-alerts --out sync.yaml --replace`.
3. **Put it back.** Paste the web ACL from `sync.yaml` into the stack's template. Then import it with **Stack actions → Import resources into stack**, or with `create-change-set --change-set-type IMPORT`, the full template and `--resources-to-import file://sync.import.json`.
4. **Commit** the stack's template. The pull request diff shows exactly what changed in the console.

The same works for an alarm or a topic: there, run the export without `--web-acl` and `--no-alerts`.

### Alternative: update the stack instead (writes to the resource)

Change the resource in the stack's template to match the console, then deploy a normal stack update. CloudFormation then calls the update API with the template's values, so any difference between the template and the console is applied to the live resource. Review the change set carefully. These commands show a web ACL's live values:

```bash
# Names, IDs and scopes of your web ACLs (CloudFront ones: --scope CLOUDFRONT in us-east-1)
aws wafv2 list-web-acls --region us-east-1 --scope CLOUDFRONT --query "WebACLs[].[Name,Id]" --output table
# Its managed rule groups and their versions, readable
aws wafv2 get-web-acl --region us-east-1 --scope CLOUDFRONT --name <name> --id <id> \
  --query "WebACL.Rules[].[Name,Statement.ManagedRuleGroupStatement.Name,Statement.ManagedRuleGroupStatement.Version]" \
  --output table
```

### Subscriptions are replaced, not changed

If someone unsubscribes and you subscribe again (Step 2 or 3a), the new subscription has a new ARN. The stack still points at the old one, which no longer exists. Take the old resource out of the stack (step 1 above), then export and import the new one (steps 2 to 4).

---

## What happens when something changes

| Event | What you see | What to do |
|---|---|---|
| AWS releases a new version of a rule group | An email from AWS's managed rules topic | Decide when to move. Change the version (3d), then sync. |
| A pinned version reaches 60 days | An alarm email from each account that uses it, and the daily email | Change the version (3d), then sync |
| A version expires before anyone moves it | The alarm and daily warnings before it; then AWS switches the web ACLs to the default version | Pin a supported version (3d), then sync |
| Someone changes a policy in the console | Daily email: Added / Removed lines for that policy | Check that it was approved. Nothing to export. |
| Someone changes a web ACL of yours in the console | Daily email: Added / Removed lines for its versions (other changes show only as stack drift) | Check that it was approved, then export it again (Step 4) |
| A new Firewall Manager WAF policy | Daily email: the new policy's lines. Its AWS managed rule groups are covered by the subscriptions to AWS's topic in the accounts that use them. | Nothing to export. Run the worklist where it applies. |
| Someone unsubscribes, or nobody confirms within 48 hours | Daily email: "No email subscription for <address> …" (AWS's topic), or "… notifies nobody …" (an alarm's topic, once neither address is confirmed). The worklist shows each address. | Step 2 or 3a again for that address, confirm it, then sync (new ARN) |
| An account starts using a pinned version (a new web ACL, or Firewall Manager brings a new account into a policy's scope) | Daily email: "No DaysToExpiry alarm for …" in that account | Run the worklist there, do its TO DO list, then Step 4 |
| A pinned version in a new Region | Daily email: "No DaysToExpiry alarm for …" in that Region | The same. If the central account has policies in that Region, add it to `fms_regions`. ops-monitor's `Regions` parameter must include it too. |
| A rule group gets no traffic for over 3 hours | The alarm has no data for it and treats it as OK | Nothing. The daily check reads the last 3 days. |

---

## Test it

```bash
# 1. In each account, after its TO DO list: the worklist ends with "Nothing to do in account <ID>."
python3 waf-amr-worklist.py --regions us-east-1 eu-west-1 \
    --email IMS_AWS_Accounts@tescoinsurance.com --email kunal.shrivastava@tescoinsurance.com

# 2. ... the email path: a test message through the alerts topic. You get it; check with whoever reads the
#    team mailbox that it arrived there too.
aws sns publish --region us-east-1 \
  --topic-arn arn:aws:sns:us-east-1:<account ID>:waf-managed-rule-expiry-alerts \
  --subject "Test: WAF expiry alerts" --message "Test message for the WAF expiry alerts topic."

# 3. The daily check, on demand: GitHub Actions > ops-monitor-run-now > checks = waf-amr, email = yes.
#    The WAF section must have no "No DaysToExpiry alarm" or "notifies nobody" line, and the full report
#    must say "DaysToExpiry alarms: N of N version row(s) have an alarm whose SNS topic has a confirmed
#    subscription." and "Subscriptions to arn:aws:sns:us-east-1:248400274283:aws-managed-waf-rule-notifications
#    (…): IMS_AWS_Accounts@tescoinsurance.com confirmed; kunal.shrivastava@tescoinsurance.com confirmed."

# 4. After each import: drift detection (it covers web ACLs, topics and alarms, not subscriptions)
aws cloudformation detect-stack-drift --region us-east-1 --stack-name waf-us-east-1
```

---

## Clean up the central parts of the 5 December version

Only if you set up any of these. If you didn't, skip this section.

- **The central alarm and topics.** In the central account, in each Region: the `waf-amr-DaysToExpiry` alarm, the `waf-amr-alerts` topic and its subscription.
- **The metric sharing.** First the links: delete the stack instances of the `oam-link-<region>` StackSet (in the management account), then the StackSet. Then, in the central account, remove its monitoring account configuration (**CloudWatch → Settings**).
- **ops-monitor:** nothing. Its final version already uses `alarm_mode: "member"`.

---

## Costs and limits

- **Alarms.** One Metrics Insights alarm per alarm account and Region. AWS's blog gives $0.10 a month per Metrics Insights alarm; the CloudWatch pricing page has the current rate. By default an account can have 200 Metrics Insights alarms per Region. An alarm on several time series shows at most 100 contributors in ALARM. A query returns at most 500 time series, and `ORDER BY MIN() ASC` keeps the versions closest to expiry. Alarms read the last 3 hours of data.
- **IaC generator.** 10 scans a day (for scans of fewer than 10,000 resources). A partial scan takes up to 100 resource types and expires after 30 days, so `--scan-id` can reuse one. Up to 500 resources per template and 1,000 generated templates per account.
- **Daily check.** No extra cost: it is part of ops-monitor's daily run.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- One shared SNS topic for versioned AWS Managed Rules groups; subscribe in us-east-1.
- `DaysToExpiry`: its dimensions are Region, ManagedRuleGroup, Vendor and Version. You get it for a managed rule group that's in a web ACL evaluating traffic. Set an alarm on it. The AWS WAF guide gives no number of days.
- An expired AWS Managed Rules version is moved to the rule group's default version. While a web ACL still has an expired version, AWS WAF blocks updates to it that don't move that rule group to an available version.
- Firewall Manager first and last rule groups, and versioning in the Firewall Manager policy. The policy's rule groups are in `ManagedServiceData`.
- Alarms on Metrics Insights queries, including queries that return several time series (`GROUP BY` and `ORDER BY`): each time series is a contributor with its own state, and the alarm goes into ALARM as soon as one contributor does. 200 such alarms per account per Region by default; at most 100 contributors shown in ALARM.
- An alarm can't publish to an SNS topic encrypted with the AWS managed key `alias/aws/sns`; a customer managed key needs a key policy that lets CloudWatch use it.
- IaC generator works on resources that CloudFormation doesn't manage yet. Partial scans take up to 100 resource types. Scans expire after 30 days. The quotas in Costs and limits. Deletion policy and update replace policy options. Import to stack, and resync from the Template resources tab. Write-only properties must be filled in by hand.
- Import: each imported resource needs a `DeletionPolicy`. An import creates, deletes and changes nothing. CloudFormation doesn't check that the template matches the resource. The same resource can't be in two stacks in one Region. Run drift detection afterwards.
- Resolving drift with an import: Retain, take the resource out of the stack, then import it with its current state.
- Resource type support: `AWS::WAFv2::WebACL`, `AWS::SNS::Topic` and `AWS::CloudWatch::Alarm` support import, drift detection and IaC generator. `AWS::SNS::Subscription` supports import and IaC generator, but not drift detection. `AWS::SNS::TopicInlinePolicy` isn't supported by IaC generator.
- A version that isn't in a rule group's version list is scheduled to expire or has expired, and can't be chosen. In a Firewall Manager policy, managed rule group versioning is turned on with **Enable versioning** under **Policy rules**. Changing Association config, CAPTCHA, Challenge or Token domain list in an existing policy overwrites those values in the local web ACLs.
- SNS deletes unconfirmed subscriptions after 48 hours. Confirming with `AuthenticateOnUnsubscribe` means only the topic owner or the subscription owner can unsubscribe, with AWS credentials.

**My choices (change them freely)**

- The Firewall Manager policies stay out of IaC (the exception agreed with the client); the daily check records their versions and settings.
- One alarm per account and Region, on a query over every rule group, instead of one alarm per version (AWS's example) or one central alarm with shared metrics. It needs no edit when a version moves, and no metric sharing.
- The alarm settings: Minimum, 5-minute period, 60 days or fewer, 1 of 1 datapoints, missing data treated as good. They come from the AWS Security Blog example (December 2021); the AWS WAF guide doesn't set them.
- Retain for both policies on every exported resource. One generated template, and one stack, per account and Region.
- The worklist's rule: an account and Region needs an alarm when a versioned rule group is pinned there, or a `DaysToExpiry` value exists there.
- The names: `waf-managed-rule-expiry-alerts` (as in CHG0035667), `waf-managed-rule-days-to-expiry`, `waf-<region>`, and the logical IDs the script builds.
- Which resources `iac-export.py` picks (your own web ACLs, alarms by what they watch, topics from the alarms' actions), and the extra `.import.json` file.
- Report-only daily check (`auto_subscribe: false`), so that the console stays the only place where changes are made.
- The settings fingerprint: SHA-256 of the policy without its ID, ARN, update token and status.
- Re-import (not a stack update) as the default way to sync a console change.
- Two addresses on every subscription: the team mailbox, which the client asked for, and yours, which you can read and confirm.
- Authenticated confirmation for every subscription.
- Python and boto3 in CloudShell for the two scripts, one account at a time.

---

## References

Every link is AWS documentation unless it says **AWS blog** or **re:Post**.

**AWS WAF and Firewall Manager**

- Getting notified of new versions and updates: one shared topic, subscribe in us-east-1. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html>
- Tracking a rule group's version expiration: `DaysToExpiry`, its dimensions, and its alarm. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html>
- Version expiration for managed rule groups: an expired version moves to the default version. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html>
- Version management with managed rule groups. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning.html>
- Best practices for handling managed rule group versions. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-best-practice.html>
- Firewall Manager rule group management: first and last rule groups. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-policies-rule-groups.html>
- Creating a Firewall Manager AWS WAF policy ("Enable versioning", and what editing an existing policy overwrites). <https://docs.aws.amazon.com/waf/latest/developerguide/create-policy.html>
- Retrieving the available versions for a managed rule group (the console's Version list). <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-versions.html>
- Editing a protection pack (web ACL) in the new console. <https://docs.aws.amazon.com/waf/latest/developerguide/web-acl-editing.html>
- SecurityServicePolicyData (`ManagedServiceData`). <https://docs.aws.amazon.com/fms/2018-01-01/APIReference/API_SecurityServicePolicyData.html>
- **AWS blog**, "How to customize behavior of AWS Managed Rules for AWS WAF" (December 2021): the alarm settings. <https://aws.amazon.com/blogs/security/how-to-customize-behavior-of-aws-managed-rules-for-aws-waf/>

**Amazon SNS**

- Email subscriptions: unconfirmed subscriptions are deleted after 48 hours. <https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html>
- ConfirmSubscription: `AuthenticateOnUnsubscribe`. <https://docs.aws.amazon.com/sns/latest/api/API_ConfirmSubscription.html>
- Security best practices: enforce authentication on unsubscribe, and where the token is in the confirmation link. <https://docs.aws.amazon.com/sns/latest/dg/sns-security-best-practices.html>
- **re:Post** Knowledge Center: prevent unintended email unsubscribes (confirm in the console with the copied link). <https://repost.aws/knowledge-center/prevent-unsubscribe-all-sns-topic>
- **re:Post** Knowledge Center: configure a CloudWatch alarm with an encrypted SNS topic (`alias/aws/sns` doesn't work). <https://repost.aws/knowledge-center/cloudwatch-configure-alarm-sns>

**Amazon CloudWatch**

- Alarm data queries: alarms on any Metrics Insights query, each returned time series a contributor. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-data-queries.html>
- Create an alarm based on a multi time series Metrics Insights query. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/multi-time-series-alarm.html>
- Limits of alarms on Metrics Insights queries: 200 per account per Region, 100 contributors in ALARM. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-limits.html>
- Metrics Insights quotas: 500 time series per query, 3 hours of data for alarms. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-limits.html>
- **AWS blog**, "Getting per-resource alarm notifications with Amazon CloudWatch": $0.10 per Metrics Insights alarm per month. <https://aws.amazon.com/blogs/mt/getting-per-resource-alarm-notifications-with-amazon-cloudwatch/>

**AWS CloudFormation**

- Generate templates from existing resources with IaC generator: resources not managed by CloudFormation, 30-day scans, quotas. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC.html>
- Start a resource scan: partial scans, up to 100 resource types. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-start-resource-scan.html>
- Create a template from scanned resources: deletion policy and update replace policy. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-template-from-scanned-resources.html>
- Create a stack from scanned resources: Import to stack, and resync on the Template resources tab. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-stack-from-scanned-resources.html>
- Resolve write-only properties. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC-write-only-properties.html>
- Import resources manually: considerations (DeletionPolicy, no template check, one stack per Region, drift detection afterwards). <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/import-resources-manually.html>
- Resolve drift with an import operation. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-resolve-drift.html>
- Resource type support: import, drift detection and IaC generator, per type. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>
- `AWS::WAFv2::WebACL`: its properties, and its identifier (name, ID and scope). <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-wafv2-webacl.html>

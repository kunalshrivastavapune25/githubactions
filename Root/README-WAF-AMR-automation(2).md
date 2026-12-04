# AWS WAF managed rule groups: subscriptions and expiry alerts at scale

This README covers organizations with many web ACLs (protection packs): some created by Firewall Manager, some by hand, some by CloudFront, each with its own mix of AWS managed and custom rule groups and many rule group versions.

- **Part A: CLI, one account.** Two scripts, each in two steps, as you asked:
  1. Script 1: find every managed rule group in the account, then subscribe to its SNS topic.
  2. Script 2: fetch every `DaysToExpiry` metric with its value, then create the expiry alarm.
- **Part B: organization-wide, day to day.** A StackSet that puts the expiry alarm in every account automatically, plus a daily check that finds what is missing. The daily check is the `waf-amr` check of **ops-monitor** (`README-ops-monitor.md`), one Lambda that also runs your other daily checks (backups, patching, and so on).
- **Part C: run it all from Git (last section).** The same stacks deployed by a GitHub Actions workflow: drift check, change set, then execute only when you choose deploy = yes.

Everything was tested offline against simulated AWS responses that match your screenshots (Firewall Manager web ACLs showing "0 rules", several versions per rule group). The pipeline was tested the same way, against a simulated CloudFormation. None of it has been run against a real AWS account yet. Do a dry run first (`-n` for the scripts, deploy = no for the pipeline).

Last checked against AWS documentation: 3 December 2026.

---

## Contents

1. [Read this first: four facts that shape the design](#read-this-first-four-facts-that-shape-the-design)
2. [What runs where](#what-runs-where)
3. [Part A: CLI, one account](#part-a-cli-one-account)
4. [Part B: organization-wide automation (day to day)](#part-b-organization-wide-automation-day-to-day)
5. [What happens when something changes](#what-happens-when-something-changes)
6. [Test after deploying](#test-after-deploying)
7. [Costs and limits](#costs-and-limits)
8. [What is from AWS docs and what is my choice](#what-is-from-aws-docs-and-what-is-my-choice)
9. [References](#references)
10. [Part C: run it all from Git (IaC pipeline)](#part-c-run-it-all-from-git-iac-pipeline)

---

## Read this first: four facts that shape the design

1. **You never subscribe per rule group.** Every versioned AWS Managed Rules group publishes to the **same** AWS-owned SNS topic. In Script 1's output, every rule group shows the same topic ARN. So **one** confirmed email subscription covers every AWS managed rule group in every web ACL, including groups added later, as long as the subscription has **no filter**. The only extra topics come from AWS Marketplace rule groups, and the scripts handle those too.

2. **Firewall Manager web ACLs keep their rule groups separately.** The console shows "0 rules" for `FMManagedWebACLV2-...` because Firewall Manager rule groups are stored as "first" and "last" rule groups (`PreProcessFirewallManagerRuleGroups` / `PostProcessFirewallManagerRuleGroups`), not under `Rules`. The scripts and the ops-monitor `waf-amr` check read both places. To change a version in a Firewall Manager web ACL, change it in the **Firewall Manager policy** (turn on "Enable versioning"), not in the web ACL.

3. **One alarm per Region replaces one alarm per version.** Your metrics screenshot shows 10 `DaysToExpiry` metrics in N. Virginia. Since September 2025, CloudWatch can raise one alarm from a Metrics Insights query that uses `GROUP BY` and `ORDER BY`:
   - Each rule group version becomes a separate **contributor** with its own state.
   - Each version that crosses the threshold gets **its own notification**, naming the rule group and version.
   - New rule groups and versions are added automatically. You never create per-version alarms again.

4. **Don't put the ops-monitor Lambda in the management ("root") account.** AWS recommends keeping workloads out of the organization's management account. Run it in the **Firewall Manager administrator account** or your security-tooling account instead.
   - Organizations allows a delegated administrator member account to list the organization's accounts.
   - The Firewall Manager administrator is normally one, so it can find accounts by itself.
   - If yours is not, give the Lambda an explicit account list (`AccountIds`).

---

## What runs where

| Piece | Account | Region | Deployed by | Day-to-day behaviour |
|---|---|---|---|---|
| Email subscription to the AWS Managed Rules topic | Central | us-east-1 | Script 1 once, or ops-monitor (auto-subscribe) | New AWS rule groups are covered automatically; ops-monitor re-creates it if SNS removes it |
| `waf-amr-alerts` SNS topic (alarm emails) | Central | us-east-1 + each Region with regional web ACLs | B1 stack, one per Region | n/a |
| Email subscription to each `waf-amr-alerts` topic | Central | Same as the topic | ops-monitor, on its first run | ops-monitor re-creates it if SNS removes it |
| `waf-amr-DaysToExpiry` Metrics Insights alarm | Every account | us-east-1 + each Region with regional web ACLs | B2 StackSet (auto-deploys to new accounts) | New rule groups and versions are picked up automatically |
| `OpsMonitorReader` read-only role | Every account | Global | ops-monitor-reader StackSet (`README-ops-monitor.md`) | n/a |
| `ops-monitor` Lambda (daily, `waf-amr` check) | Central | us-east-1 | ops-monitor stack (`README-ops-monitor.md`) | Finds and reports anything missing, in the same email as your other daily checks |

CloudFront web ACLs, their API calls and their metrics are all in **us-east-1**. AWS also says to create the AWS Managed Rules subscription only in us-east-1.

---

## Part A: CLI, one account

Run in **AWS CloudShell** (it has the AWS CLI v2, jq and bash 4+), signed in to the account you want to check. Save each script, then run `chmod +x <script>`.

### A1. Script 1: `amr-subscriptions.sh` (rule groups, then subscriptions)

**Step 1** lists every managed rule group in every web ACL:

- both scopes: CloudFront in us-east-1, and Regional in the Regions you choose
- your own rules and the Firewall Manager first/last rule groups
- the output is `amr-inventory.tsv`

**Step 2** looks up each rule group's SNS topic, reduces the list to unique topics, and makes sure there is one email subscription per topic. It never creates duplicates, and it reports pending subscriptions. With `-f in-use` it also keeps the subscription filter equal to the rule groups in use.

```bash
# 1) Dry run: see what is in the account; changes nothing
./amr-subscriptions.sh -n -r all

# 2) Subscribe (no filter = every AWS Managed Rules notification; recommended)
./amr-subscriptions.sh -e team@example.com -r all

# Only the rule groups you use (then re-run, or let ops-monitor keep it in sync, when groups are added)
./amr-subscriptions.sh -e team@example.com -r all -f in-use
```

`-r all` scans every enabled Region and takes a few minutes. To be quicker, list your Regions, for example `-r us-east-1,eu-west-2`. Here `us-east-1` means Regional web ACLs in N. Virginia; CloudFront is always scanned.

Sample output (test data):

```text
Step 1: managed rule groups used by web ACLs in account 111111111111
  - CLOUDFRONT scope (us-east-1)
  - REGIONAL scope (eu-west-2)

Found 10 managed rule group usages in 4 web ACLs:
  VENDOR  RULE GROUP                                     VERSION           WEB ACLs
  AWS     AWSManagedRulesAdminProtectionRuleSet          Version_1.1       1
  AWS     AWSManagedRulesAmazonIpReputationList          Default           2
  AWS     AWSManagedRulesBotControlRuleSet               Version_3.2       1
  AWS     AWSManagedRulesCommonRuleSet                   Default           2
  AWS     AWSManagedRulesCommonRuleSet                   Version_1.12      1
  AWS     AWSManagedRulesKnownBadInputsRuleSet           Default           2
  AWS     AWSManagedRulesSQLiRuleSet                     Version_2.0       1

SNS topic per rule group:
  AWS     AWSManagedRulesAdminProtectionRuleSet          arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications
  AWS     AWSManagedRulesAmazonIpReputationList          none
  AWS     AWSManagedRulesBotControlRuleSet               arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications
  AWS     AWSManagedRulesCommonRuleSet                   arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications
  AWS     AWSManagedRulesKnownBadInputsRuleSet           arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications
  AWS     AWSManagedRulesSQLiRuleSet                     arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications
  (no topic = not versioned, no notifications to subscribe to: AWS/AWSManagedRulesAmazonIpReputationList)

Step 2: 1 unique topic(s) -> one email subscription each (SNS, us-east-1)
  Topic arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications (vendor: AWS)
    SUBSCRIBED: arn:aws:sns:us-east-1:000000000000:aws-managed-waf-rule-notifications:1a2b3c4d-0000-4000-8000-000000000000
    -> Open the AWS Notifications email sent to team@example.com and choose 'Confirm subscription' (within 48 hours).

Done. Inventory: amr-inventory.tsv   Topics: amr-topics.tsv
```

Then confirm the email: open the AWS Notifications message and choose **Confirm subscription** within 48 hours.

If you already subscribed in another account (for example by following the first README), keep only **one** subscription, or you will get every email twice.

```bash
#!/usr/bin/env bash
# amr-subscriptions.sh
#
# Step 1: Find every managed rule group used by every web ACL (protection pack) in this account:
#         - both scopes: CLOUDFRONT (always us-east-1) and REGIONAL (the Regions you choose)
#         - rules you added yourself AND Firewall Manager "first"/"last" rule groups
#           (the console shows "0 rules" for Firewall Manager web ACLs because those groups are kept separately)
# Step 2: Look up each rule group's SNS topic and make sure there is ONE email subscription per topic.
#         All versioned AWS Managed Rules groups share one AWS-owned topic, so this is normally one subscription.
#         Groups without a topic (unversioned, e.g. IP reputation lists) are listed but need nothing.
#
# Needs: AWS CLI v2 and jq (both available in AWS CloudShell).
# Read permissions: sts:GetCallerIdentity, ec2:DescribeRegions (only with -r all), wafv2:ListWebACLs,
#                   wafv2:GetWebACL, wafv2:DescribeManagedRuleGroup, sns:ListSubscriptions, sns:GetSubscriptionAttributes
# Write permissions (step 2 only): sns:Subscribe, sns:SetSubscriptionAttributes
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: amr-subscriptions.sh -e EMAIL [-r REGIONS] [-f none|in-use] [-n]

  -e EMAIL    Address to subscribe (required unless -n).
  -r REGIONS  REGIONAL-scope Regions to scan, comma- or space-separated, or "all" (default: all).
              CloudFront web ACLs are always scanned (us-east-1).
  -f MODE     none   = receive every AWS Managed Rules notification (default).
                       New rule groups are then covered automatically.
              in-use = filter the subscription to the rule groups found in step 1.
                       Re-run (or let ops-monitor do it) whenever rule groups are added.
  -n          Dry run: do step 1, then only print what step 2 would do.

Output files in the current folder: amr-inventory.tsv, amr-topics.tsv
EOF
}

EMAIL=""; REGIONS="all"; FILTER_MODE="none"; DRY_RUN=0
while getopts "e:r:f:nh" opt; do
  case $opt in
    e) EMAIL=$OPTARG ;;
    r) REGIONS=$OPTARG ;;
    f) FILTER_MODE=$OPTARG ;;
    n) DRY_RUN=1 ;;
    h) usage; exit 0 ;;
    *) usage; exit 1 ;;
  esac
done
[[ $FILTER_MODE == none || $FILTER_MODE == in-use ]] || { echo "ERROR: -f must be none or in-use" >&2; exit 1; }
[[ $DRY_RUN -eq 1 || -n $EMAIL ]] || { echo "ERROR: -e EMAIL is required (or use -n for a dry run)" >&2; usage; exit 1; }
command -v jq >/dev/null || { echo "ERROR: jq is required" >&2; exit 1; }

SNS_REGION="us-east-1"   # AWS: create the AWS Managed Rules subscription in us-east-1 only
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
if [[ $REGIONS == all ]]; then
  REGIONS=$(aws ec2 describe-regions --region us-east-1 --query 'Regions[].RegionName' --output text)
fi
REGIONS=${REGIONS//,/ }

INV="amr-inventory.tsv"
TOPICS="amr-topics.tsv"
ERRF=$(mktemp)
trap 'rm -f "$ERRF"' EXIT
printf 'account\tscope\tregion\twebacl\tmanaged_by_fms\tplacement\tvendor\trule_group\tversion\n' > "$INV"

# jq program: one TSV line per managed rule group used in a web ACL.
# ManagedRuleGroupStatement can only be a top-level rule statement, so Rules + Firewall Manager groups is complete.
JQ_EXTRACT='
  .WebACL as $w
  | ( [ ($w.Rules // [])[]
          | select(.Statement.ManagedRuleGroupStatement != null)
          | {p: "rule", s: .Statement.ManagedRuleGroupStatement} ]
    + [ ($w.PreProcessFirewallManagerRuleGroups // [])[]
          | select(.FirewallManagerStatement.ManagedRuleGroupStatement != null)
          | {p: "fms-first", s: .FirewallManagerStatement.ManagedRuleGroupStatement} ]
    + [ ($w.PostProcessFirewallManagerRuleGroups // [])[]
          | select(.FirewallManagerStatement.ManagedRuleGroupStatement != null)
          | {p: "fms-last", s: .FirewallManagerStatement.ManagedRuleGroupStatement} ] )[]
  | [$acct, $scope, $region, $w.Name, (($w.ManagedByFirewallManager // false) | tostring),
     .p, .s.VendorName, .s.Name, (.s.Version // "Default")]
  | @tsv'

scan() {   # $1 = scope, $2 = region
  local scope=$1 region=$2 marker="" prev="" page acl name id count
  while :; do
    local args=(wafv2 list-web-acls --scope "$scope" --region "$region" --limit 100 --output json)
    [[ -n $marker ]] && args+=(--next-marker "$marker")
    if ! page=$(aws "${args[@]}" 2>"$ERRF"); then
      echo "    ! cannot list web ACLs - skipped: $(head -c 300 "$ERRF" | tr -s '\n' ' ')" >&2
      return 0
    fi
    while IFS=$'\t' read -r name id; do
      [[ -z $name ]] && continue
      if ! acl=$(aws wafv2 get-web-acl --scope "$scope" --region "$region" --name "$name" --id "$id" --output json 2>"$ERRF"); then
        echo "    ! cannot read web ACL $name - skipped: $(head -c 300 "$ERRF" | tr -s '\n' ' ')" >&2
        continue
      fi
      jq -r --arg acct "$ACCOUNT" --arg scope "$scope" --arg region "$region" "$JQ_EXTRACT" <<<"$acl" >> "$INV"
    done < <(jq -r '.WebACLs[]? | [.Name, .Id] | @tsv' <<<"$page")
    count=$(jq '.WebACLs | length' <<<"$page")
    prev=$marker
    marker=$(jq -r '.NextMarker // empty' <<<"$page")
    [[ -z $marker || $count -eq 0 || $marker == "$prev" ]] && break
  done
}

# ---------------------------------------------------------------- Step 1
echo "Step 1: managed rule groups used by web ACLs in account $ACCOUNT"
echo "  - CLOUDFRONT scope (us-east-1)"
scan CLOUDFRONT us-east-1
for r in $REGIONS; do
  echo "  - REGIONAL scope ($r)"
  scan REGIONAL "$r"
done

USAGES=$(($(wc -l < "$INV") - 1))
if (( USAGES == 0 )); then
  echo "No managed rule groups found. Nothing to do."
  exit 0
fi
WEBACLS=$(tail -n +2 "$INV" | cut -f2,3,4 | sort -u | wc -l | tr -d ' ')
echo
echo "Found $USAGES managed rule group usages in $WEBACLS web ACLs:"
printf '  %-6s  %-45s  %-16s  %s\n' "VENDOR" "RULE GROUP" "VERSION" "WEB ACLs"
tail -n +2 "$INV" | awk -F'\t' '{k=$7"\t"$8"\t"$9; n[k]++} END {for (k in n) print k"\t"n[k]}' | sort \
  | awk -F'\t' '{printf "  %-6s  %-45s  %-16s  %s\n", $1, $2, $3, $4}'

# SNS topic per vendor + rule group (looked up where the group was found)
printf 'vendor\trule_group\tsns_topic_arn\n' > "$TOPICS"
while IFS=$'\t' read -r scope region vendor group; do
  arn=$(aws wafv2 describe-managed-rule-group --scope "$scope" --region "$region" \
          --vendor-name "$vendor" --name "$group" --query SnsTopicArn --output text 2>/dev/null) || arn="ERROR"
  [[ -z $arn || $arn == None || $arn == null ]] && arn="none"
  printf '%s\t%s\t%s\n' "$vendor" "$group" "$arn" >> "$TOPICS"
done < <(tail -n +2 "$INV" | awk -F'\t' '!seen[$7 FS $8]++ {print $2"\t"$3"\t"$7"\t"$8}')

echo
echo "SNS topic per rule group:"
tail -n +2 "$TOPICS" | sort | awk -F'\t' '{printf "  %-6s  %-45s  %s\n", $1, $2, $3}'
NO_TOPIC=$(awk -F'\t' 'NR>1 && $3=="none" {print $1"/"$2}' "$TOPICS" | sort -u | paste -sd, - || true)
[[ -n $NO_TOPIC ]] && echo "  (no topic = not versioned, no notifications to subscribe to: $NO_TOPIC)"
ERRORS=$(awk -F'\t' 'NR>1 && $3=="ERROR" {print $1"/"$2}' "$TOPICS" | sort -u | paste -sd, - || true)
[[ -n $ERRORS ]] && echo "  ! could not look up: $ERRORS (check wafv2:DescribeManagedRuleGroup permission)" >&2

# ---------------------------------------------------------------- Step 2
mapfile -t UNIQUE_TOPICS < <(awk -F'\t' 'NR>1 && $3 ~ /^arn:/ {print $3}' "$TOPICS" | sort -u)
echo
echo "Step 2: ${#UNIQUE_TOPICS[@]} unique topic(s) -> one email subscription each (SNS, $SNS_REGION)"
if (( ${#UNIQUE_TOPICS[@]} == 0 )); then
  echo "  No versioned managed rule groups in use. Nothing to subscribe to."
  exit 0
fi

EXISTING=$(aws sns list-subscriptions --region "$SNS_REGION" --output json)

for t in "${UNIQUE_TOPICS[@]}"; do
  vendors=$(awk -F'\t' -v t="$t" 'NR>1 && $3==t {print $1}' "$TOPICS" | sort -u | paste -sd, -)
  desired=""
  if [[ $FILTER_MODE == in-use && $vendors == AWS ]]; then
    desired=$(awk -F'\t' -v t="$t" 'NR>1 && $3==t {print $2}' "$TOPICS" | jq -R . | jq -cs '{managed_rule_group: (unique)}')
  fi
  echo "  Topic $t (vendor: $vendors)"

  sub=$(jq -r --arg t "$t" --arg e "$EMAIL" \
          '[.Subscriptions[] | select(.TopicArn==$t and .Protocol=="email" and (.Endpoint|ascii_downcase)==($e|ascii_downcase))][0].SubscriptionArn // empty' \
          <<<"$EXISTING")

  if [[ -z $sub ]]; then
    if (( DRY_RUN )); then
      echo "    would subscribe ${EMAIL:-<EMAIL>}${desired:+ with filter $desired}"
      continue
    fi
    sub_args=(sns subscribe --region "$SNS_REGION" --topic-arn "$t" --protocol email
              --notification-endpoint "$EMAIL" --return-subscription-arn --output text --query SubscriptionArn)
    [[ -n $desired ]] && sub_args+=(--attributes "$(jq -cn --arg fp "$desired" '{FilterPolicy: $fp}')")
    new=$(aws "${sub_args[@]}")
    echo "    SUBSCRIBED: $new"
    echo "    -> Open the AWS Notifications email sent to $EMAIL and choose 'Confirm subscription' (within 48 hours)."
  elif [[ $sub == PendingConfirmation ]]; then
    echo "    PENDING: subscription exists but is not confirmed yet - confirm it from the email sent to $EMAIL"
  else
    echo "    OK: confirmed subscription $sub"
    current=$(aws sns get-subscription-attributes --region "$SNS_REGION" --subscription-arn "$sub" \
                --query Attributes.FilterPolicy --output text)
    [[ $current == None ]] && current=""
    if [[ -n $desired ]]; then
      norm='with_entries(.value |= (if type == "array" then sort else . end))'
      have=""
      [[ -n $current ]] && have=$(jq -cS "$norm" <<<"$current")
      want=$(jq -cS "$norm" <<<"$desired")
      if [[ "$have" == "$want" ]]; then
        echo "    filter already matches the rule groups in use"
      elif (( DRY_RUN )); then
        echo "    would set filter: $desired"
      else
        aws sns set-subscription-attributes --region "$SNS_REGION" --subscription-arn "$sub" \
          --attribute-name FilterPolicy --attribute-value "$desired"
        echo "    FILTER UPDATED: $desired (takes up to 15 minutes)"
      fi
    elif [[ -n $current ]]; then
      echo "    note: this subscription has a filter ($current)."
      echo "          Rule groups not listed in it will NOT email you. Use -f in-use to keep it in sync,"
      echo "          or remove it: aws sns set-subscription-attributes --region $SNS_REGION --subscription-arn $sub --attribute-name FilterPolicy --attribute-value '{}'"
    fi
  fi
done

echo
echo "Done. Inventory: $INV   Topics: $TOPICS"
```

### A2. Script 2: `amr-expiry.sh` (metrics, then one alarm per Region)

**Step 1** lists every `DaysToExpiry` metric in each Region with its latest value from the last 24 hours, sorted by days left. The output is `amr-expiry.tsv`.

**Step 2** creates or updates **one** Metrics Insights alarm per Region (`waf-amr-DaysToExpiry`) that watches all of them:

```sql
SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2"
GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC
```

`FROM "AWS/WAFV2"` matches the metric whatever its dimensions. CloudFront metrics have `ManagedRuleGroup, Vendor, Version` (as in your screenshot), and Regional ones also have `Region`.

```bash
# Dry run
./amr-expiry.sh -n -r us-east-1,eu-west-2

# Single account: create a waf-amr-alerts topic in each Region and subscribe your email
./amr-expiry.sh -r us-east-1,eu-west-2 -d 60 -e team@example.com

# Or send to the central topics from Part B ({region} is replaced per Region)
./amr-expiry.sh -r us-east-1,eu-west-2 -d 60 -t 'arn:aws:sns:{region}:<CENTRAL_ACCOUNT_ID>:waf-amr-alerts'
```

Sample output (test data):

```text
Step 1: DaysToExpiry for every managed rule group version (latest value, last 24 hours)
  us-east-1: 3 metric(s)
  eu-west-2: 1 metric(s)

  REGION      VENDOR  RULE GROUP                                     VERSION           DAYS LEFT
  eu-west-2   AWS     AWSManagedRulesBotControlRuleSet               Version_3.2       20   <-- within 60 days
  us-east-1   AWS     AWSManagedRulesCommonRuleSet                   Version_1.12      45   <-- within 60 days
  us-east-1   AWS     AWSManagedRulesSQLiRuleSet                     Version_2.0       300
  us-east-1   AWS     AWSManagedRulesAdminProtectionRuleSet          Version_1.1       no-data
  (no-data = no traffic through that rule group in the last 24 hours, so no metric was published)

Step 2: one Metrics Insights alarm per Region: waf-amr-DaysToExpiry (ALARM when any version has <= 60 days left)
  us-east-1: alarm waf-amr-DaysToExpiry created/updated -> arn:aws:sns:us-east-1:111111111111:waf-amr-alerts
  eu-west-2: alarm waf-amr-DaysToExpiry created/updated -> arn:aws:sns:eu-west-2:111111111111:waf-amr-alerts

Done. Report: amr-expiry.tsv
```

You already have one per-version alarm (AdminProtection `Version_1.1`, "1 alarm(s)" in your screenshot). Once the new alarm is in place, delete the old one so you don't get two emails.

```bash
#!/usr/bin/env bash
# amr-expiry.sh
#
# Step 1: For each Region, list every DaysToExpiry metric (every managed rule group and version that is
#         evaluating traffic in this account) with its latest value from the last 24 hours.
# Step 2: Create or update ONE CloudWatch Metrics Insights alarm per Region that watches all of them.
#         GROUP BY Vendor, ManagedRuleGroup, Version turns each version into a "contributor" with its own
#         state and its own notification. New rule groups and versions are picked up automatically,
#         so you never create alarms per version again.
#
# Needs: AWS CLI v2 and jq (both available in AWS CloudShell).
# Permissions: cloudwatch:ListMetrics, cloudwatch:GetMetricData, cloudwatch:PutMetricAlarm,
#              and with -e: sns:CreateTopic, sns:ListSubscriptionsByTopic, sns:Subscribe
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: amr-expiry.sh [-r REGIONS] [-d DAYS] (-t TOPIC_ARN | -e EMAIL) [-a ALARM_NAME] [-n]

  -r REGIONS    Regions to check, comma- or space-separated (default: us-east-1, where CloudFront
                web ACL metrics are). Add every Region where you have REGIONAL web ACLs.
  -d DAYS       Alarm when a version has DAYS or fewer days left (default: 60, the AWS Security Blog example).
  -t TOPIC_ARN  SNS topic for the alarm. May contain {region}, for example
                arn:aws:sns:{region}:111122223333:waf-amr-alerts  (topic must be in the alarm's Region).
  -e EMAIL      Instead of -t: create/reuse a topic named waf-amr-alerts in each Region and subscribe EMAIL.
  -a NAME       Alarm name (default: waf-amr-DaysToExpiry).
  -n            Dry run: do step 1, then only print what step 2 would do.

Output file in the current folder: amr-expiry.tsv
EOF
}

REGIONS="us-east-1"; DAYS=60; TOPIC_TMPL=""; EMAIL=""; ALARM="waf-amr-DaysToExpiry"; DRY_RUN=0
while getopts "r:d:t:e:a:nh" opt; do
  case $opt in
    r) REGIONS=$OPTARG ;;
    d) DAYS=$OPTARG ;;
    t) TOPIC_TMPL=$OPTARG ;;
    e) EMAIL=$OPTARG ;;
    a) ALARM=$OPTARG ;;
    n) DRY_RUN=1 ;;
    h) usage; exit 0 ;;
    *) usage; exit 1 ;;
  esac
done
REGIONS=${REGIONS//,/ }
[[ $DAYS =~ ^[0-9]+$ ]] || { echo "ERROR: -d must be a whole number of days" >&2; exit 1; }
[[ $DRY_RUN -eq 1 || -n $TOPIC_TMPL || -n $EMAIL ]] || { echo "ERROR: give -t TOPIC_ARN or -e EMAIL (or -n)" >&2; usage; exit 1; }
command -v jq >/dev/null || { echo "ERROR: jq is required" >&2; exit 1; }

# One query covers every DaysToExpiry metric in the Region, whatever its dimensions
# (CloudFront metrics have ManagedRuleGroup, Vendor, Version; Regional ones also have Region).
# Double quotes around names are always valid in Metrics Insights.
QUERY='SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC'

END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
START=$(date -u -d '24 hours ago' +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -v-24H +%Y-%m-%dT%H:%M:%SZ)
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

REPORT="amr-expiry.tsv"
printf 'region\tvendor\trule_group\tversion\tdays_to_expiry\n' > "$REPORT"

# ---------------------------------------------------------------- Step 1
echo "Step 1: DaysToExpiry for every managed rule group version (latest value, last 24 hours)"
for r in $REGIONS; do
  aws cloudwatch list-metrics --region "$r" --namespace AWS/WAFV2 --metric-name DaysToExpiry --output json > "$TMP/metrics.json"
  n=$(jq '.Metrics | length' "$TMP/metrics.json")
  echo "  $r: $n metric(s)"
  (( n == 0 )) && continue

  # index: query id -> vendor, rule group, version
  jq -r '.Metrics | to_entries[]
         | (.value.Dimensions | map({(.Name): .Value}) | add) as $d
         | ["m\(.key)", ($d.Vendor // "-"), ($d.ManagedRuleGroup // "-"), ($d.Version // "-")] | @tsv' \
     "$TMP/metrics.json" > "$TMP/index.tsv"

  : > "$TMP/values.tsv"
  i=0
  while (( i < n )); do   # GetMetricData accepts up to 500 queries per call
    jq -c --argjson s "$i" '[.Metrics[$s:$s+500] | to_entries[]
           | {Id: "m\(.key + $s)", MetricStat: {Metric: .value, Period: 3600, Stat: "Minimum"}, ReturnData: true}]' \
       "$TMP/metrics.json" > "$TMP/q.json"
    aws cloudwatch get-metric-data --region "$r" --metric-data-queries "file://$TMP/q.json" \
        --start-time "$START" --end-time "$END" --output json \
      | jq -r '.MetricDataResults[] | [.Id, (if (.Values | length) > 0 then (.Values[0] | tostring) else "no-data" end)] | @tsv' \
      >> "$TMP/values.tsv"
    i=$((i + 500))
  done

  awk -F'\t' -v r="$r" 'NR==FNR {v[$1]=$2; next} {print r"\t"$2"\t"$3"\t"$4"\t"(($1 in v) ? v[$1] : "no-data")}' \
      "$TMP/values.tsv" "$TMP/index.tsv" >> "$REPORT"
done

echo
printf '  %-10s  %-6s  %-45s  %-16s  %s\n' "REGION" "VENDOR" "RULE GROUP" "VERSION" "DAYS LEFT"
awk -F'\t' 'NR>1 {k = ($5 == "no-data") ? 999999 : $5; print k "\t" $0}' "$REPORT" | sort -t$'\t' -k1,1g | cut -f2- \
  | awk -F'\t' -v d="$DAYS" '{flag = ($5 != "no-data" && $5 + 0 <= d) ? "   <-- within " d " days" : "";
                             printf "  %-10s  %-6s  %-45s  %-16s  %s%s\n", $1, $2, $3, $4, $5, flag}'
echo "  (no-data = no traffic through that rule group in the last 24 hours, so no metric was published)"

# ---------------------------------------------------------------- Step 2
echo
echo "Step 2: one Metrics Insights alarm per Region: $ALARM (ALARM when any version has <= $DAYS days left)"
jq -n --arg q "$QUERY" '[{Id: "q1", Expression: $q, Period: 300, ReturnData: true}]' > "$TMP/alarm-metrics.json"
pat='{region}'

for r in $REGIONS; do
  if [[ -n $TOPIC_TMPL ]]; then
    topic=${TOPIC_TMPL//"$pat"/$r}
    topic_region=$(cut -d: -f4 <<<"$topic")
    if [[ $topic_region != "$r" ]]; then
      echo "  ! $r: topic $topic is in $topic_region; the alarm's topic must be in $r - skipped" >&2
      continue
    fi
  elif (( DRY_RUN )); then
    topic="<topic waf-amr-alerts in $r>"
  else
    topic=$(aws sns create-topic --region "$r" --name waf-amr-alerts --query TopicArn --output text)
    has_sub=$(aws sns list-subscriptions-by-topic --region "$r" --topic-arn "$topic" --output json \
                | jq -r --arg e "$EMAIL" '[.Subscriptions[] | select(.Protocol=="email" and (.Endpoint|ascii_downcase)==($e|ascii_downcase))] | length')
    if (( has_sub == 0 )); then
      aws sns subscribe --region "$r" --topic-arn "$topic" --protocol email --notification-endpoint "$EMAIL" >/dev/null
      echo "  $r: subscribed $EMAIL to $topic - confirm it from the AWS Notifications email (within 48 hours)"
    fi
  fi

  if (( DRY_RUN )); then
    echo "  $r: would create/update alarm $ALARM -> $topic"
    echo "      query: $QUERY"
    continue
  fi

  aws cloudwatch put-metric-alarm --region "$r" \
    --alarm-name "$ALARM" \
    --alarm-description "An AWS WAF managed rule group version expires in $DAYS days or less. Each version is a separate contributor; the notification names the rule group and version. Move to a newer version (or to Default) before it expires." \
    --metrics "file://$TMP/alarm-metrics.json" \
    --comparison-operator LessThanOrEqualToThreshold \
    --threshold "$DAYS" \
    --evaluation-periods 1 \
    --datapoints-to-alarm 1 \
    --treat-missing-data notBreaching \
    --alarm-actions "$topic"
  echo "  $r: alarm $ALARM created/updated -> $topic"
done

echo
echo "Done. Report: $REPORT"
```

---

## Part B: organization-wide automation (day to day)

### B0. Before you start

| You need | Where to get it |
|---|---|
| Central account ID | Firewall Manager administrator account (recommended) or security-tooling account |
| Organization ID (`o-...`) and root or OU IDs (`r-...` / `ou-...`) | `aws organizations describe-organization`, `aws organizations list-roots` |
| Regions with Regional web ACLs | Script 1 output, or the first ops-monitor report |
| StackSets trusted access with Organizations, run from the management account or a StackSets delegated administrator | CloudFormation console, **StackSets**. Register the central account as delegated administrator so you don't need the management account day to day. |

Deploy in this order: **B1** (topics) → **B2** (StackSet) → **B3** (ops-monitor, from its own README). Run the commands in CloudShell. Save each template under the file name in its heading.

Deploying from Git with the pipeline in Part C? Keep the B1 and B2 templates, but skip their deploy commands.

### B1. Central alerts topic: `waf-amr-central-alerts.yaml`

Deploy in the central account, once in us-east-1 and once in every Region with Regional web ACLs. The topic policy lets CloudWatch alarms from any account in your organization publish, but only alarms named `waf-amr-*`. It uses the `aws:SourceOrgID` and `aws:SourceArn` conditions that AWS recommends.

There is no email subscription in this template. The ops-monitor Lambda (its `waf-amr` check, B3) subscribes your address on its first run and re-creates the subscription whenever SNS removes it (someone clicks "unsubscribe", or nobody confirms within 48 hours). A stack can't do that, because CloudFormation drift detection doesn't cover `AWS::SNS::Subscription`, so it would never notice that the subscription is gone.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Central alert topic for AWS WAF managed rule group expiry alarms from every account in the
  organization. Deploy in the central account, once in us-east-1 and once in every other Region where
  you have REGIONAL web ACLs. The email subscription is not in this template: the ops-monitor Lambda
  (its waf-amr check) creates it and re-creates it if SNS removes it.

Parameters:
  OrganizationId:
    Type: String
    Description: Your AWS Organizations ID (o-xxxxxxxxxx). Only alarms from accounts in it can publish.
    AllowedPattern: "^o-[a-z0-9]{10,32}$"
  TopicName:
    Type: String
    Default: waf-amr-alerts
  AlarmNamePrefix:
    Type: String
    Default: waf-amr-
    Description: Only alarms whose names start with this prefix can publish.

Resources:
  AlertsTopic:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: !Ref TopicName
      DisplayName: WAF AMR alerts

  AlertsTopicPolicy:
    Type: AWS::SNS::TopicPolicy
    Properties:
      Topics:
        - !Ref AlertsTopic
      PolicyDocument:
        Version: "2012-10-17"
        Statement:
          - Sid: AllowOrgCloudWatchAlarms
            Effect: Allow
            Principal:
              Service: cloudwatch.amazonaws.com
            Action: sns:Publish
            Resource: !Ref AlertsTopic
            Condition:
              StringEquals:
                aws:SourceOrgID: !Ref OrganizationId
              ArnLike:
                aws:SourceArn: !Sub "arn:${AWS::Partition}:cloudwatch:${AWS::Region}:*:alarm:${AlarmNamePrefix}*"
          - Sid: AllowThisAccount
            Effect: Allow
            Principal:
              AWS: !Sub "arn:${AWS::Partition}:iam::${AWS::AccountId}:root"
            Action:
              - sns:Publish
              - sns:Subscribe
              - sns:GetTopicAttributes
              - sns:ListSubscriptionsByTopic
            Resource: !Ref AlertsTopic

Outputs:
  AlertsTopicArn:
    Value: !Ref AlertsTopic
```

```bash
for r in us-east-1 eu-west-2; do      # us-east-1 + every Region with Regional web ACLs
  aws cloudformation deploy --region "$r" --stack-name waf-amr-central-alerts \
    --template-file waf-amr-central-alerts.yaml \
    --parameter-overrides OrganizationId=o-xxxxxxxxxx
done
```

### B2. Member baseline StackSet: `waf-amr-member-baseline.yaml`

This deploys to every account in the target OUs, in us-east-1 plus your Regional Regions. With automatic deployment on, **new accounts get it automatically**. It creates the Metrics Insights expiry alarm (one per account and Region), sending to the central topic in the same Region. The read-only role for the daily check comes from ops-monitor's own StackSet.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Per-account baseline for AWS WAF managed rule group monitoring. Deploy with a service-managed
  StackSet to every account (automatic deployment on) in us-east-1 plus every Region with REGIONAL
  web ACLs. Creates one Metrics Insights alarm that watches DaysToExpiry for every rule group and
  version in the Region. (The read-only role for the daily check comes from the ops-monitor-reader StackSet.)

Parameters:
  CentralAccountId:
    Type: String
    AllowedPattern: "^[0-9]{12}$"
    Description: Account that holds the waf-amr-alerts topics.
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

Resources:
  DaysToExpiryAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      AlarmName: !Ref AlarmName
      AlarmDescription: !Sub >-
        An AWS WAF managed rule group version in this account and Region expires in ${ThresholdDays} days
        or less. Each version is a separate contributor; the notification names the rule group and version.
        Move to a newer version (Firewall Manager web ACLs: change it in the Firewall Manager policy).
      Metrics:
        - Id: q1
          # FROM "AWS/WAFV2" matches every DaysToExpiry metric whatever its dimensions.
          # GROUP BY + ORDER BY makes this a multi-time-series alarm: one contributor per version.
          Expression: 'SELECT MIN("DaysToExpiry") FROM "AWS/WAFV2" GROUP BY "Vendor", "ManagedRuleGroup", "Version" ORDER BY MIN() ASC'
          Period: 300
          ReturnData: true
      ComparisonOperator: LessThanOrEqualToThreshold
      Threshold: !Ref ThresholdDays
      EvaluationPeriods: 1
      DatapointsToAlarm: 1
      TreatMissingData: notBreaching
      AlarmActions:
        - !Sub "arn:${AWS::Partition}:sns:${AWS::Region}:${CentralAccountId}:${AlertsTopicName}"

Outputs:
  AlarmName:
    Value: !Ref DaysToExpiryAlarm
```

```bash
CALL_AS=DELEGATED_ADMIN        # use SELF if you run this in the management account

aws cloudformation create-stack-set --region us-east-1 --call-as "$CALL_AS" \
  --stack-set-name waf-amr-member-baseline \
  --template-body file://waf-amr-member-baseline.yaml \
  --permission-model SERVICE_MANAGED \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false \
  --parameters ParameterKey=CentralAccountId,ParameterValue=<CENTRAL_ACCOUNT_ID>

aws cloudformation create-stack-instances --region us-east-1 --call-as "$CALL_AS" \
  --stack-set-name waf-amr-member-baseline \
  --deployment-targets OrganizationalUnitIds=r-xxxx \
  --regions us-east-1 eu-west-2 \
  --operation-preferences MaxConcurrentPercentage=25,FailureTolerancePercentage=10
```

`r-xxxx` (the root) targets the whole organization; use `ou-...` IDs to limit it. Service-managed StackSets don't deploy to the management account. If the central account has web ACLs of its own, make sure its OU is targeted too.

### B3. Daily check: the `waf-amr` check of ops-monitor

The daily check is now the `waf-amr` check of **ops-monitor**: one Lambda that runs all your daily checks (AWS WAF, backups, patching, unattached EBS volumes, log retention, and any check you add) and sends one email. Deploy it from `README-ops-monitor.md`, which has all its code, templates and pipeline.

Every day the `waf-amr` check:

1. **Scans every web ACL** in every account: CloudFront in us-east-1 and Regional web ACLs in every enabled Region, Firewall Manager first and last rule groups included.
2. **Reads every `DaysToExpiry` metric.** It lists the versions with `expiry_warn_days` or fewer days left, and names the web ACLs that pin them.
3. **Checks the expiry alarm.** It must exist wherever versioned rule groups are used, which means B2 covers that account and Region.
4. **Keeps the email subscriptions** to the AWS Managed Rules topic and to `waf-amr-alerts` in each Region in `alert_regions`:
   - It creates a missing subscription and asks you to confirm it.
   - It reports pending ones.
   - With `filter_mode` = `in-use` it keeps the filter in sync.
5. **Shows what changed since the last run.** New rule group versions in use and new `DaysToExpiry` metrics are listed as added; anything that disappeared is listed as removed.

Its settings are in ops-monitor's `lambda/settings.json`:

| Setting | Default | Meaning |
|---|---|---|
| `expiry_warn_days` | `60` | Report versions with this many days or fewer left |
| `expiry_alarm_name` | `waf-amr-DaysToExpiry` | The alarm B2 creates |
| `alerts_topic_name` | `waf-amr-alerts` | The topic B1 creates |
| `alert_regions` | `["us-east-1"]` | The Regions where you deployed B1 |
| `filter_mode` | `none` | `in-use` keeps the AWS Managed Rules filter equal to the rule groups in use |
| `auto_subscribe` | `true` | `false` only reports missing subscriptions |

Member accounts are only read, with the `OpsMonitorReader` role. The only changes the check makes are SNS subscription changes in the central account.

---

## What happens when something changes

| Event | Email subscription | Expiry alarm | ops-monitor report (`waf-amr` check) |
|---|---|---|---|
| New AWS managed rule group added to any web ACL (Firewall Manager, manual or CloudFront-created) | Already covered (same topic). With `filter_mode` = `in-use`, ops-monitor adds it to the filter. | Becomes a new contributor automatically | Listed under "Added since last run" |
| Web ACL pins a new version | n/a | New contributor automatically | Listed as added; flagged once it reaches `expiry_warn_days` or fewer days left |
| New account joins a targeted OU | n/a | The StackSets deploy the alarm (B2) and the reader role (ops-monitor) automatically | Scanned on the next run |
| Regional web ACL appears in a new Region | n/a | Add the Region to B1, to the StackSet (`create-stack-instances --regions <new>`) and to `alert_regions` in ops-monitor's settings (Part C: `WAF_REGIONS` plus `alert_regions`) | Reports that the expiry alarm is missing there |
| Someone clicks "unsubscribe", or nobody confirms within 48 h | SNS removes it; ops-monitor re-creates it (AWS Managed Rules topic or `waf-amr-alerts` topic) and asks you to confirm | n/a | Reported until confirmed |
| AWS Marketplace rule group added | ops-monitor finds its own topic and subscribes | Covered if the seller publishes `DaysToExpiry` | Reported |
| A rule group gets no traffic for a while | n/a | Metrics Insights reads the last 3 hours only; no data counts as "not breaching" | The 24-hour check still sees the last value |
| Reader role missing in an account | n/a | n/a | "cannot sign in with OpsMonitorReader", meaning ops-monitor's StackSet doesn't cover it |

---

## Test after deploying

```bash
# Subscription status in the central account (PendingConfirmation = confirm the email).
# Repeat with --region for each other Region in alert_regions.
aws sns list-subscriptions --region us-east-1 \
  --query "Subscriptions[?Protocol=='email'].[TopicArn,SubscriptionArn,Endpoint]" --output table

# Cross-account alarm path: run in any member account; the email arrives through the central topic
aws cloudwatch set-alarm-state --region us-east-1 --alarm-name waf-amr-DaysToExpiry \
  --state-value ALARM --state-reason "Testing WAF AMR alert path"
# CloudWatch puts the alarm back to its real state at the next evaluation.

# The waf-amr check on demand (the report arrives by email)
aws lambda invoke --region us-east-1 --function-name ops-monitor --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out --payload '{"checks": ["waf-amr"], "source": "on-demand"}' \
  out.json && cat out.json
```

---

## Costs and limits

- **Alarms.** A Metrics Insights alarm costs **$0.10 per month**, however many contributors it groups. For example, 20 accounts × 2 Regions = 40 alarms ≈ $4/month. Lambda, EventBridge and SNS email costs are negligible at one run per day.
- **Time series per alarm.** A Metrics Insights query returns at most **500 time series**. `ORDER BY MIN() ASC` makes sure the versions closest to expiry are the ones evaluated.
- **Alarms per Region.** The limit is **200 Metrics Insights alarms per Region** per account. This design uses one.
- **Data window.** Metrics Insights reads only the **last 3 hours** of data. A rule group with no traffic for longer has no contributor value, and the daily ops-monitor check covers that gap.
- **Daily check.** ops-monitor's run time and limits are in its own README.

---

## What is from AWS docs and what is my choice

**From AWS documentation**

- Track the `DaysToExpiry` metric (dimensions `Region`, `ManagedRuleGroup`, `Vendor`, `Version`) and set an alarm on it, so you have time to move to a newer version. The AWS WAF guide gives no number of days.
- An expired AWS Managed Rules version is automatically changed to the rule group's default version.
- One shared SNS topic for versioned AWS Managed Rules; subscribe in us-east-1.
- Firewall Manager first/last rule groups (`PreProcess` / `PostProcessFirewallManagerRuleGroups`).
- `ManagedRuleGroupStatement` can only be a top-level rule statement.
- Metrics Insights multi-time-series alarms (`GROUP BY` + `ORDER BY`, a state-change event per contributor). The $0.10 per alarm price comes from an AWS blog post (see References).
- `FROM namespace` matches all dimensions.
- Cross-account alarm → SNS with `aws:SourceOrgID`.
- Service-managed StackSets with automatic deployment, and the `--call-as DELEGATED_ADMIN` option.
- Keep workloads out of the management account.
- `ListAccounts` works for delegated administrators.
- Firewall Manager supports managed rule group versions in its policy.
- CloudFormation drift detection doesn't support `AWS::SNS::Subscription`.
- The AWS CLI waits 60 seconds for a response by default (`--cli-read-timeout`), and AWS CLI v2 retries failed calls (2 retries by default).

**My choices (change them freely)**

- The alarm settings: 60-day threshold, Minimum, 5-minute period, 1 of 1 datapoints, "missing data = not breaching". I copied them from the example in the AWS Security Blog (December 2021); the AWS WAF guide itself doesn't set them.
- Resource and alarm names.
- No filter by default.
- ops-monitor, not a stack, owns the email subscriptions (follows from the drift detection fact above).
- `--cli-read-timeout 900` on manual Lambda runs.
- The `jq` inventory logic in the scripts.

---

## References

Every link is AWS documentation unless it says **AWS blog**, **What's New** or **re:Post**. Part C has its own list at its end.

**`DaysToExpiry` alarm: why to set one (AWS WAF Developer Guide)**

- Tracking a rule group's version expiration: the `DaysToExpiry` metric, its dimensions, and the step to set an alarm. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html>
- Best practices for handling managed rule group versions: "Avoid version expiration", with an alarm that leaves enough days to upgrade. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-best-practice.html>
- Version expiration for managed rule groups: an expired AWS Managed Rules version moves to the rule group's default version. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html>

None of these pages gives a number of days.

**`DaysToExpiry` alarm: the settings (AWS blog)**

- AWS Security Blog, "How to customize behavior of AWS Managed Rules for AWS WAF" (Madhu Kondur and Venugopal Pai, December 2021): Minimum statistic, 5-minute period, static threshold of 60 or lower, 1 of 1 datapoints, missing data treated as good. <https://aws.amazon.com/blogs/security/how-to-customize-behavior-of-aws-managed-rules-for-aws-waf/>

**`DaysToExpiry` alarm: one alarm for every version (CloudWatch)**

- Alarm data queries: a multi-time-series alarm query needs `GROUP BY` and `ORDER BY`, and each time series is a contributor. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarm-data-queries.html>
- Create an alarm based on Metrics Insights: a separate contributor state-change event for each version that crosses the threshold. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/multi-time-series-alarm.html>
- Create a Metrics Insights alarm (CLI example). <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-alarm-create.html>
- Metrics Insights query syntax. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-querylanguage.html>
- Metrics Insights quotas: 500 time series per query, the most recent 3 hours of data for alarms, 200 Metrics Insights alarms per Region. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-metrics-insights-limits.html>
- What's New, 3 September 2025: CloudWatch query alarms can monitor metrics individually. <https://aws.amazon.com/about-aws/whats-new/2025/09/amazon-cloudwatch-alarm-multiple-metrics/>
- AWS blog, "Getting per-resource alarm notifications with Amazon CloudWatch" (July 2026): one notification per contributor, $0.10 per alarm per month. <https://aws.amazon.com/blogs/mt/getting-per-resource-alarm-notifications-with-amazon-cloudwatch/>

**`DaysToExpiry` alarm: sending every account's alarm to the central topic**

- Notifying users on alarm changes: the `aws:SourceOrgID` condition in the SNS topic policy. <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/Notify_Users_Alarm_Changes.html>
- re:Post Knowledge Center: cross-account SNS topic for a CloudWatch alarm. <https://repost.aws/knowledge-center/cloudwatch-cross-account-sns>

**New-version emails (SNS)**

- Getting notified of new versions and updates: one shared topic for AWS Managed Rules; subscribe in us-east-1. <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html>

**Firewall Manager web ACLs and version pinning**

- Firewall Manager rule group management (first and last rule groups). <https://docs.aws.amazon.com/waf/latest/developerguide/waf-policies-rule-groups.html>
- WebACL API (`PreProcessFirewallManagerRuleGroups` / `PostProcessFirewallManagerRuleGroups`). <https://docs.aws.amazon.com/waf/latest/APIReference/API_WebACL.html>
- FirewallManagerStatement. <https://docs.aws.amazon.com/waf/latest/APIReference/API_FirewallManagerStatement.html>
- Creating a Firewall Manager WAF policy ("Enable versioning"). <https://docs.aws.amazon.com/waf/latest/developerguide/create-policy.html>
- What's New, February 2022: Firewall Manager versioning for managed rule groups. <https://aws.amazon.com/about-aws/whats-new/2022/02/aws-firewall-manager-waf-rule-group/>

**Scanning web ACLs (CLI)**

- `list-web-acls` (`NextMarker` paging, CloudFront in us-east-1). <https://docs.aws.amazon.com/cli/latest/reference/wafv2/list-web-acls.html>

**Organizations and StackSets**

- Best practices for the management account. <https://docs.aws.amazon.com/organizations/latest/userguide/orgs_best-practices_mgmt-acct.html>
- ListAccounts (management account or delegated administrator). <https://docs.aws.amazon.com/organizations/latest/APIReference/API_ListAccounts.html>
- StackSets with service-managed permissions. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-associate-stackset-with-org.html>
- Register a StackSets delegated administrator. <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-delegated-admin.html>

**CloudFormation and AWS CLI behaviour**

- Resource type support (drift detection, import). <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>
- `aws lambda invoke` (`--cli-read-timeout`, default 60 seconds). <https://docs.aws.amazon.com/cli/latest/reference/lambda/invoke.html>
- AWS CLI retries (standard mode, 2 retries by default). <https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-retries.html>

---

## Part C: run it all from Git (IaC pipeline)

This replaces the CLI deploy commands in B1 and B2. The templates, parameters and workflow all live in Git; ops-monitor (B3) has its own workflow in `README-ops-monitor.md`, and both workflows share one change set script. A GitHub Actions workflow deploys them one stack at a time: template check → drift check → change set. The change set is executed only when you choose **deploy = yes**, or when you execute it yourself in the console after reviewing it. It signs in like your other CloudFormation workflows: OIDC into the pipeline role, then the same-named role in the target account.

### C1. What owns what

| What | Owned by | How it changes |
|---|---|---|
| `waf-amr-alerts` topic and topic policy, per Region | `waf-amr-central-alerts` stack (B1 template), one per Region | Git → action `central-alerts` |
| Expiry alarm in every account and Region | StackSet `waf-amr-member-baseline` (B2 template). The StackSet itself is a resource in the `waf-amr-member-stackset` stack (C3). | Git → action `member-stackset`. New accounts get it automatically. |
| The daily check (Lambda, reader role, schedules) | The ops-monitor stacks | Git → `ops-monitor-deploy.yml` (`README-ops-monitor.md`) |
| Email subscriptions (AWS Managed Rules topic and each `waf-amr-alerts` topic) | ops-monitor. The address is `NotifyEmail` in its parameter file; `alert_regions` and `filter_mode` are in its `settings.json`. | Git → ops-monitor's `lambda` action. It re-creates removed subscriptions every day. |
| Rule group versions in web ACLs | Your web ACL templates or Firewall Manager policies | Your normal change process (C8) |

**Why the subscriptions aren't stack resources.** CloudFormation drift detection doesn't support `AWS::SNS::Subscription`. SNS also deletes email subscriptions by itself: when someone clicks "unsubscribe", or when nobody confirms within 48 hours. A stack would keep showing a subscription that no longer exists, and no change set would bring it back. The daily ops-monitor run checks and re-creates them.

### C2. Repository layout

```text
<your repo>/
├── .github/workflows/
│   ├── waf-amr-deploy.yml                  C6
│   └── ops-monitor-deploy.yml              README-ops-monitor.md
├── pipeline/cfn-changeset.sh               C5 (shared by both workflows)
├── waf-amr/
│   ├── waf-amr-central-alerts.yaml         B1
│   ├── waf-amr-member-baseline.yaml        B2 (the template the StackSet deploys)
│   ├── waf-amr-member-stackset.yaml        C3
│   └── params/
│       ├── waf-amr-central-alerts.json     C4
│       └── waf-amr-member-stackset.json    C4
└── ops-monitor/                            README-ops-monitor.md
```

The B1 and B2 files are exactly the ones in Part B. Only the C files are new.

### C3. The StackSet as a stack resource: `waf-amr-member-stackset.yaml`

B2 creates the StackSet with CLI commands. Here it is an `AWS::CloudFormation::StackSet` resource instead, so the pipeline makes a change set for it like for any other stack.

- **Where to deploy it.** us-east-1, in the account registered as StackSets delegated administrator, with `CallAs = DELEGATED_ADMIN`. Use `SELF` only if you deploy it in the management account. AWS stores service-managed StackSets in the management account, even when a delegated administrator creates them.
- **The member template.** `aws cloudformation package` doesn't upload StackSet templates: its list of supported resources has `TemplateURL` only for `AWS::CloudFormation::Stack`. So the workflow uploads `waf-amr-member-baseline.yaml` itself and passes the URL in `MemberTemplateUrl`. The S3 name contains a hash of the file, so the change set shows a StackSet change only when the file really changed.
- **Regions.** A template rule stops the change set if `TargetRegions` leaves out us-east-1.
- **Already created the StackSet with the B2 commands?** Import it into this stack (CloudFormation resource import supports `AWS::CloudFormation::StackSet`). Or delete it (`delete-stack-instances`, then `delete-stack-set`) and let the pipeline create it again; the alarms are missing in member accounts until the pipeline finishes.
- **From now on, change the StackSet only through Git.** AWS says to run deployments to a StackSet that belongs to a stack from that stack, not directly through the StackSet API.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  The waf-amr-member-baseline StackSet as a CloudFormation resource, so the Git pipeline manages it
  with change sets like any other stack. Deploy in us-east-1, in the StackSets delegated administrator
  account (CallAs DELEGATED_ADMIN) or in the management account (CallAs SELF). After this, change the
  StackSet only through this stack, not with update-stack-set or the StackSets console.

Parameters:
  MemberTemplateUrl:
    Type: String
    Description: https:// S3 URL of waf-amr-member-baseline.yaml. The pipeline uploads the file and sets this.
    AllowedPattern: "^https://.+"
  CallAs:
    Type: String
    AllowedValues: [DELEGATED_ADMIN, SELF]
    Default: DELEGATED_ADMIN
    Description: DELEGATED_ADMIN in a StackSets delegated administrator account, SELF in the management account.
  TargetOuIds:
    Type: CommaDelimitedList
    Description: The organization root ID (r-...) for every account, or OU IDs (ou-...).
  TargetRegions:
    Type: CommaDelimitedList
    Description: us-east-1 plus every Region with Regional web ACLs (the same Regions as the alerts topic).
  CentralAccountId:
    Type: String
    AllowedPattern: "^[0-9]{12}$"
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

Rules:
  UsEast1InTargetRegions:
    Assertions:
      - Assert: !Contains [!Ref TargetRegions, us-east-1]
        AssertDescription: >-
          TargetRegions must include us-east-1: CloudFront web ACLs and their metrics are there.

Resources:
  MemberBaselineStackSet:
    Type: AWS::CloudFormation::StackSet
    Properties:
      StackSetName: waf-amr-member-baseline
      Description: DaysToExpiry alarm in every account and Region (managed from Git).
      PermissionModel: SERVICE_MANAGED
      CallAs: !Ref CallAs
      AutoDeployment:
        Enabled: true
        RetainStacksOnAccountRemoval: false
      ManagedExecution:
        Active: true          # queue conflicting operations (e.g. an update while a new account is deploying)
      OperationPreferences:
        MaxConcurrentPercentage: 25
        FailureTolerancePercentage: 10
      TemplateURL: !Ref MemberTemplateUrl
      Parameters:
        - ParameterKey: CentralAccountId
          ParameterValue: !Ref CentralAccountId
        - ParameterKey: AlertsTopicName
          ParameterValue: !Ref AlertsTopicName
        - ParameterKey: AlarmName
          ParameterValue: !Ref AlarmName
        - ParameterKey: ThresholdDays
          ParameterValue: !Ref ThresholdDays
      StackInstancesGroup:
        - DeploymentTargets:
            OrganizationalUnitIds: !Ref TargetOuIds
          Regions: !Ref TargetRegions

Outputs:
  StackSetId:
    Value: !Ref MemberBaselineStackSet
```

### C4. Parameter files

There is one file per stack, in the CloudFormation format. The workflow adds the values that more than one stack needs, so you set them in one place (C6):

| Stack | Values the workflow adds |
|---|---|
| `waf-amr-central-alerts` | none |
| `waf-amr-member-stackset` | `MemberTemplateUrl`, `CentralAccountId`, `TargetRegions` (= `WAF_REGIONS`) |

`params/waf-amr-central-alerts.json`:

```json
[
  {"ParameterKey": "OrganizationId", "ParameterValue": "o-xxxxxxxxxx"},
  {"ParameterKey": "TopicName", "ParameterValue": "waf-amr-alerts"},
  {"ParameterKey": "AlarmNamePrefix", "ParameterValue": "waf-amr-"}
]
```

`params/waf-amr-member-stackset.json` (`r-xxxx` = the organization root, so every account):

```json
[
  {"ParameterKey": "CallAs", "ParameterValue": "DELEGATED_ADMIN"},
  {"ParameterKey": "TargetOuIds", "ParameterValue": "r-xxxx"},
  {"ParameterKey": "ThresholdDays", "ParameterValue": "60"}
]
```

### C5. Change set script: `pipeline/cfn-changeset.sh`

It sits at the repository root because both workflows use it. The workflow runs it for each stack and Region. It:

1. Checks the template (`validate-template`).
2. Merges the parameter file with the values from the workflow.
3. On an existing stack, runs drift detection and lists every resource changed outside CloudFormation.
4. Creates a change set and prints what it will add, modify or replace. If nothing changed, it says so, deletes the empty change set and stops.
5. Executes the change set only with deploy = yes, then waits. If the deployment fails, it prints the failed events.

With `revert_drift = yes` it creates a drift-aware change set (`--deployment-mode REVERT_DRIFT`, available since November 2025). That compares Git with what is really deployed and puts drifted resources back to what Git says. A normal change set compares Git only with the last deployment.

The change set description records the repository, commit and run ID. That gives you evidence for a change request.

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

### C6. Workflow: `.github/workflows/waf-amr-deploy.yml`

Set the values under `env` once. `WAF_REGIONS` is the list of Regions for the alerts topics and the StackSet; keep `alert_regions` in ops-monitor's `settings.json` the same.

| Input | Choices | What it does |
|---|---|---|
| `action` | `central-alerts`, `member-stackset` | Which stack to deploy |
| `deploy` | `no` (default), `yes` | `no` stops after the change set. Review it, then execute it in the console or run again with `yes`. |
| `revert_drift` | `no` (default), `yes` | Drift-aware change set (C5) |

- **Sign-in.** The two sign-in steps follow the `aws-actions/configure-aws-credentials` README for one role assuming another: the second step sets `role-chaining: true`. `id-token: write` lets the job get the OIDC token.
- **Target account.** `member-stackset` signs in to `STACKSET_ACCOUNT_ID`; `central-alerts` signs in to `CENTRAL_ACCOUNT_ID`.
- **Permissions.** If the pipeline role isn't an administrator, it needs to create what the templates contain (SNS topics and policies, StackSets as delegated administrator), plus write access to the S3 bucket.
- **Your GitHub Enterprise.** If your other workflows use a different runner label or action versions, use the same ones here.

```yaml
# waf-amr-deploy: deploys the WAF AMR monitoring stacks from Git.
# Each stack: template check -> drift check -> change set -> executed only when deploy = yes.
# Run it from the Actions tab (Run workflow). First time, in this order:
#   central-alerts -> member-stackset. The daily check is the ops-monitor Lambda (ops-monitor-deploy.yml).
name: waf-amr-deploy

on:
  workflow_dispatch:
    inputs:
      action:
        description: What to run
        type: choice
        options:
          - central-alerts    # alerts topic, in every Region in WAF_REGIONS
          - member-stackset   # StackSet: expiry alarm in every account and Region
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

permissions:
  id-token: write   # lets the job get the GitHub OIDC token for AWS
  contents: read

concurrency:
  group: waf-amr-deploy   # one run at a time
  cancel-in-progress: false

defaults:
  run:
    shell: bash

env:
  # ---- Set these once ----
  OIDC_ACCOUNT_ID: "000000000000"           # hop 1: account of the role your OIDC trust policy allows
  PIPELINE_ROLE_NAME: "your-pipeline-role"  # same role name in every account (hop 1 and hop 2)
  CENTRAL_ACCOUNT_ID: "111111111111"        # Firewall Manager administrator / security tooling account
  STACKSET_ACCOUNT_ID: "111111111111"       # StackSets delegated administrator (normally the central
                                            # account), or the management account with CallAs SELF
  STACKSET_BUCKET: "your-artifact-bucket"   # existing S3 bucket in us-east-1, STACKSET_ACCOUNT_ID
  WAF_REGIONS: "us-east-1,eu-west-2"        # us-east-1 + every Region with Regional web ACLs
  DIR: waf-amr                              # folder in this repo that holds the files
  # ---- Run inputs, passed to the scripts as variables ----
  ACTION: ${{ inputs.action }}
  DEPLOY: ${{ inputs.deploy }}
  REVERT: ${{ inputs.revert_drift }}

jobs:
  waf-amr:
    runs-on: ubuntu-latest   # GitHub-hosted Ubuntu runners include the AWS CLI v2 and jq
    steps:
      - uses: actions/checkout@v7

      - name: Choose the target account
        id: target
        run: |
          if [ "$ACTION" = member-stackset ]; then
            echo "account=$STACKSET_ACCOUNT_ID" >> "$GITHUB_OUTPUT"
          else
            echo "account=$CENTRAL_ACCOUNT_ID" >> "$GITHUB_OUTPUT"
          fi
          echo "Action: $ACTION  deploy: $DEPLOY  revert_drift: $REVERT  commit: $GITHUB_SHA"

      - name: AWS sign-in, hop 1 (OIDC)
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::${{ env.OIDC_ACCOUNT_ID }}:role/${{ env.PIPELINE_ROLE_NAME }}
          role-session-name: waf-amr-${{ github.run_id }}
          aws-region: us-east-1

      - name: AWS sign-in, hop 2 (target account)
        uses: aws-actions/configure-aws-credentials@v6
        with:
          role-to-assume: arn:aws:iam::${{ steps.target.outputs.account }}:role/${{ env.PIPELINE_ROLE_NAME }}
          role-chaining: true
          role-session-name: waf-amr-${{ github.run_id }}
          aws-region: us-east-1

      - name: Central alerts topic (every Region in WAF_REGIONS)
        if: inputs.action == 'central-alerts'
        run: |
          for region in ${WAF_REGIONS//,/ }; do
            bash pipeline/cfn-changeset.sh -s waf-amr-central-alerts -r "$region" \
              -t "$DIR/waf-amr-central-alerts.yaml" -p "$DIR/params/waf-amr-central-alerts.json" \
              -x "$DEPLOY" -d "$REVERT"
          done

      - name: Member StackSet (expiry alarm in every account and Region)
        if: inputs.action == 'member-stackset'
        run: |
          # "aws cloudformation package" doesn't upload StackSet templates, so upload it here. The S3 name
          # includes a hash of the file, so the change set shows a change only when the file changes.
          file="$DIR/waf-amr-member-baseline.yaml"
          key="waf-amr/waf-amr-member-baseline-$(sha256sum "$file" | cut -c1-16).yaml"
          aws s3 cp "$file" "s3://$STACKSET_BUCKET/$key" --region us-east-1 --only-show-errors
          bash pipeline/cfn-changeset.sh -s waf-amr-member-stackset -r us-east-1 \
            -t "$DIR/waf-amr-member-stackset.yaml" -p "$DIR/params/waf-amr-member-stackset.json" \
            -o "MemberTemplateUrl=https://$STACKSET_BUCKET.s3.us-east-1.amazonaws.com/$key" \
            -o "CentralAccountId=$CENTRAL_ACCOUNT_ID" -o "TargetRegions=$WAF_REGIONS" \
            -x "$DEPLOY" -d "$REVERT"
```

### C7. First deployment

1. **Once, in the management account.** Turn on StackSets trusted access with Organizations (B0), then register the central account as a StackSets delegated administrator (an organization can have up to five):

```bash
aws organizations register-delegated-administrator \
  --service-principal=member.org.stacksets.cloudformation.amazonaws.com \
  --account-id="<CENTRAL_ACCOUNT_ID>"
```

2. **Add the files.** Use the layout in C2, fill in the `env` values and the parameter files, then raise a PR, review and merge as usual.
3. **Run `central-alerts` with deploy = no.** Check the change sets (one per Region), then execute them in the console, or run again with deploy = yes.
4. **Run `member-stackset` the same way.** The stack finishes when the StackSet has reached every account in the target OUs.
5. **Deploy ops-monitor** with its own workflow (`README-ops-monitor.md`). Its first run subscribes the email to the topics and sends the first report.
6. **Confirm the emails.** Each topic sends one AWS Notifications confirmation: the AWS Managed Rules topic, plus `waf-amr-alerts` in each Region, plus the ops-monitor report topic. Confirm them all within 48 hours.

Then delete the old per-version alarm (A2), and any AMR subscription you made earlier from another account, so you don't get two emails.

### C8. Day-to-day changes through Git

| You want to | Change in Git | Then run |
|---|---|---|
| Add a Region with Regional web ACLs | `WAF_REGIONS` in the workflow, and `alert_regions` in ops-monitor's `settings.json` | `central-alerts`, then `member-stackset`, then ops-monitor's `lambda` |
| Change the alarm threshold | `ThresholdDays` in `waf-amr-member-stackset.json` (and `expiry_warn_days` in ops-monitor's `settings.json`) | `member-stackset` (and ops-monitor's `lambda`) |
| Change the email address | `NotifyEmail` in ops-monitor's `params/ops-monitor.json` | ops-monitor's `lambda`. Confirm the new emails, then unsubscribe the old address yourself: ops-monitor never removes other addresses. |
| Cover only some OUs | `TargetOuIds` in `waf-amr-member-stackset.json` | `member-stackset` |
| Undo a change someone made in the console | Nothing. The stack's drift check lists it; run that action with `revert_drift = yes` to put the Git version back. | The stack's action |
| New account, new rule group, new version | Nothing. The StackSet and the alarm pick them up, and ops-monitor reports them. | Nothing |
| An expiry alarm fired: move to a newer version | `Version` in the web ACL's `ManagedRuleGroupStatement`. For Firewall Manager web ACLs: `versionEnabled: true` and `version` in the policy's `ManagedServiceData`. | Your normal process for those resources |

### C9. Using your existing pipeline instead

The same files work with the pipeline you already have:

- `waf-amr-central-alerts.yaml` is a plain template. Deploy it once per Region.
- `waf-amr-member-stackset.yaml` needs the member template in S3 first. Pass its `https://` URL as `MemberTemplateUrl`.

### C10. What is from AWS docs and what is my choice (Part C)

**From AWS documentation**

- `AWS::CloudFormation::StackSet` properties:
  - `CallAs` is `DELEGATED_ADMIN` in a delegated administrator account and `SELF` in the management account.
  - Service-managed StackSets are stored in the management account.
  - `AutoDeployment` is required for service-managed StackSets.
  - `OrganizationalUnitIds` accepts the root ID or OU IDs.
  - `TemplateURL` must be an `https://` S3 URL, and you can't set both `TemplateBody` and `TemplateURL`.
  - `ManagedExecution` queues conflicting operations.
  - Run deployments to a StackSet that belongs to a stack from that stack, not through the StackSet API.
- `aws cloudformation package` lists `TemplateURL` only for `AWS::CloudFormation::Stack`.
- Resource type support:
  - Drift detection: not supported for `AWS::SNS::Subscription`, supported for `AWS::CloudFormation::StackSet`.
  - Resource import: supported for `AWS::CloudFormation::StackSet`.
- Drift-aware change sets (`--deployment-mode REVERT_DRIFT` on `create-change-set`).
- Change sets:
  - The "didn't contain changes" message for an empty change set.
  - Change set name rules and the `change-set-create-complete` waiter.
- Registering a StackSets delegated administrator (trusted access first; up to five).
- `configure-aws-credentials`: role chaining and the `id-token: write` permission.
- Firewall Manager: `versionEnabled` + `version` pin a managed rule group version.

**My choices (change them freely)**

- ops-monitor owns all email subscriptions.
- The workflow design:
  - one action per run, started by hand;
  - deploy = no by default;
  - the inputs and `env` names;
  - `WAF_REGIONS` as the only Region list.
- Uploading the member template under a hash name.
- `ManagedExecution` active.
- `CAPABILITY_NAMED_IAM` on every change set.
- How the script handles each stack state.

### C11. References (Part C)

- AWS::CloudFormation::StackSet: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudformation-stackset.html>
- StackSet DeploymentTargets: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-cloudformation-stackset-deploymenttargets.html>
- StackSet OperationPreferences: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-cloudformation-stackset-operationpreferences.html>
- StackSet AutoDeployment: <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-cloudformation-stackset-autodeployment.html>
- `aws cloudformation package`: <https://docs.aws.amazon.com/cli/latest/reference/cloudformation/package.html>
- Resource type support (drift detection, import): <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html>
- Drift-aware change sets: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/drift-aware-change-sets.html>
- Drift-aware change sets launch (November 2025): <https://aws.amazon.com/about-aws/whats-new/2025/11/configuration-drift-enhanced-cloudformation-sets/>
- `create-change-set`: <https://docs.aws.amazon.com/cli/latest/reference/cloudformation/create-change-set.html>
- `wait change-set-create-complete`: <https://docs.aws.amazon.com/cli/latest/reference/cloudformation/wait/change-set-create-complete.html>
- Change set errors ("didn't contain changes"): <https://repost.aws/knowledge-center/cloudformation-change-set-errors>
- Register a StackSets delegated administrator: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/stacksets-orgs-delegated-admin.html>
- `aws-actions/configure-aws-credentials` (role chaining, OIDC): <https://github.com/aws-actions/configure-aws-credentials>
- Firewall Manager `SecurityServicePolicyData` (`versionEnabled`, `version`): <https://docs.aws.amazon.com/fms/2018-01-01/APIReference/API_SecurityServicePolicyData.html>
- GitHub-hosted Ubuntu 24.04 runner software (AWS CLI, jq): <https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md>

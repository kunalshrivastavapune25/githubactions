# CHG0035667 – WAF managed rule groups: my tasks (IaC)

## In short

After the Bot Control outage, this change makes sure that we:

1. **hear from AWS** before it changes a managed rule version (email alerts);
2. **stop automatic changes** by pinning Bot Control to one tested version;
3. **get warned 60 days** before that pinned version expires (CloudWatch alarm).

**My part is the IaC.** Harshvardhan pins the version in the console. I give him the list of accounts and web ACLs or policies, and I take his confirmation when he's done.

**Alert mailbox:** `IMS_AWS_Accounts@tescoinsurance.com`. The client gave this address in **RITM0019743 / SCTASK0019525**. The CR assumed a "Security Operations distribution list", so update the CR's Phase 1 wording to this address.

**Assumption in this README:** Bot Control is used in three accounts:

- `Infrastructure-PRD-NetworkServices`
- `Infrastructure-PPE-NetworkServices`
- `Infrastructure-DEV-NetworkServices`

Step 1 (the org-wide scan) confirms this. Check the exact account names in the pipeline's account list.

> A production change restriction is in place from 27 Nov to 4 Dec. Unless the CR is expedited or an emergency change, plan the window after 4 Dec.

---

## Account-by-account plan

| Step | Account | Region | What I do | Stack or StackSet | When |
|---|---|---|---|---|---|
| 1 | IMS Root (`390403857119`) | us-east-1 | Deploy the scanner and its read-only role in every account, then run the scan | `waf-botcontrol-scanner` and StackSet `waf-botcontrol-scan-read-role` | Before the window. Read-only, no impact |
| 2 | `Infrastructure-PRD-SecurityInfra` (`119810927880`) | us-east-1 | Email alerts from AWS. One subscription covers every account | `ims-security-infra-waf-managedrule-notifications-useast1` | In the window |
| 3 | `Infrastructure-PRD-NetworkServices` | us-east-1 | Expiry alarm | `ims-net-ser-prd-waf-managedrule-expiry-alarm-useast1` | In the window |
| 4 | `Infrastructure-PPE-NetworkServices` | us-east-1 | Expiry alarm | `ims-net-ser-ppe-waf-managedrule-expiry-alarm-useast1` | Before or in the window (non-production) |
| 5 | `Infrastructure-DEV-NetworkServices` | us-east-1 | Expiry alarm | `ims-net-ser-dev-waf-managedrule-expiry-alarm-useast1` | Before or in the window (non-production) |
| 6 | – | – | Hand the list to Harshvardhan and get his confirmation | – | After steps 1 to 5 |
| 7 | Where the web ACL's code lives | – | Re-run the scan as evidence, sync Git, update the runbook | – | After his confirmation |

- **Region:** us-east-1 is right for CloudFront web ACLs. If the scan shows a REGIONAL web ACL (for example an ALB in eu-west-1), deploy that account's alarm stack in that Region as well.
- **Mailbox confirmations:** the mailbox gets **four** confirmation emails: one for AWS's topic and one for each account's alarm topic. Ask the owner to click **Confirm subscription** in all four.
- **Production only?** The CR's scope is production. The PPE and DEV alarms are optional, but they cost almost nothing and stop a pinned non-production version from expiring unnoticed.

---

### Step 1 – IMS Root: find where Bot Control is used

**What gets deployed (read-only):**

- **In IMS Root:** a Lambda function (`waf-botcontrol-scanner`) and its role (`iamr-waf-botcontrol-scanner-lambda`). Template: `waf-botcontrol-scanner-template.yml` (Appendix A).
- **In every other account:** a read-only role (`iamr-waf-botcontrol-scan-read`) that only that Lambda can use. It's deployed by a StackSet from `waf-botcontrol-scan-read-role-stackset.yml` (Appendix B).

**What the scan does:**

- It lists every active account in the organisation.
- In each account, it reads the CloudFront web ACLs (us-east-1) and regional web ACLs (eu-west-1 and eu-west-2 by default).
- It reads the Firewall Manager policies in `Infrastructure-PRD-SecurityInfra`.
- It reports every place Bot Control is used: account, Region, web ACL, version, who created the web ACL (Firewall Manager or a CloudFormation stack) and what it protects.

> This assumes IMS Root is the organisation's management account, or a delegated administrator for StackSets. If it isn't, create the StackSet from the management account instead. If the scan can't list accounts, fill the scanner stack's `AccountIds` parameter with a comma-separated list.

**1.1 Deploy the scanner stack (IMS Root, us-east-1)**

- **Console:** CloudFormation → **Create stack** → **With new resources** → upload `waf-botcontrol-scanner-template.yml` → stack name `waf-botcontrol-scanner` → keep the default parameters → tick **I acknowledge that AWS CloudFormation might create IAM resources with custom names** → **Submit**.
- **CLI:**

```bash
aws cloudformation deploy --region us-east-1 \
  --stack-name waf-botcontrol-scanner \
  --template-file waf-botcontrol-scanner-template.yml \
  --capabilities CAPABILITY_NAMED_IAM
```

**1.2 Create the StackSet (IMS Root, us-east-1)**

- **Console:**
  1. CloudFormation → **StackSets** → **Create StackSet**.
  2. Choose **Service-managed permissions**, then upload `waf-botcontrol-scan-read-role-stackset.yml`.
  3. Name it `waf-botcontrol-scan-read-role` and keep the default parameters.
  4. Deployment targets: **Deploy to organization**. Turn **Automatic deployment** on, and set **Account removal behavior** to **Delete stacks**.
  5. Regions: **us-east-1 only**. IAM roles are global, so one Region is enough.
  6. Deployment options: maximum concurrent accounts **100%**, failure tolerance **100%**. One failed account then doesn't stop the rest.
  7. Tick the IAM acknowledgement and choose **Submit**.
- **CLI:**

```bash
ROOT_OU=$(aws organizations list-roots --query 'Roots[0].Id' --output text)

aws cloudformation create-stack-set --region us-east-1 \
  --stack-set-name waf-botcontrol-scan-read-role \
  --template-body file://waf-botcontrol-scan-read-role-stackset.yml \
  --permission-model SERVICE_MANAGED \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false \
  --capabilities CAPABILITY_NAMED_IAM

aws cloudformation create-stack-instances --region us-east-1 \
  --stack-set-name waf-botcontrol-scan-read-role \
  --deployment-targets OrganizationalUnitIds=$ROOT_OU \
  --regions us-east-1 \
  --operation-preferences RegionConcurrencyType=PARALLEL,MaxConcurrentPercentage=100,FailureTolerancePercentage=100

# Wait until every account shows SUCCEEDED
aws cloudformation list-stack-instances --region us-east-1 \
  --stack-set-name waf-botcontrol-scan-read-role \
  --query 'Summaries[].[Account,StackInstanceStatus.DetailedStatus]' --output table
```

If IMS Root is a delegated administrator rather than the management account, add `--call-as DELEGATED_ADMIN` to the three StackSet commands.

**1.3 Run the scan**

- **Console:** Lambda → `waf-botcontrol-scanner` → **Test** → any event name, body `{}` → **Test**. The summary appears as the result, and a readable list appears in the log output.
- **CLI:**

```bash
aws lambda invoke --region us-east-1 --function-name waf-botcontrol-scanner \
  --cli-read-timeout 900 bot-control-summary.json
python3 -m json.tool bot-control-summary.json

# The readable list from the log
aws logs tail /aws/lambda/waf-botcontrol-scanner --region us-east-1 --since 30m
```

**1.4 Read the summary**

| Field | What it tells you |
|---|---|
| `accounts_with_rule_group` | Each account that uses Bot Control, with web ACL, scope, Region and version. **This is the list for Harshvardhan.** |
| `firewall_manager_policies_with_rule_group` | Firewall Manager policies that include Bot Control, and their version (`Default` = not pinned) |
| `web_acls[].managed_by_firewall_manager` | `true` = Firewall Manager made this web ACL, so the version is changed in the policy |
| `web_acls[].cloudformation_stack` | Not empty = a CloudFormation stack made this web ACL, so the version belongs in that stack's template |
| `web_acls[].protects` | The CloudFront sites (aliases) or load balancers behind the web ACL |
| `errors` | `cannot assume …` means the read role is missing in that account (or an SCP blocks it): check its StackSet instance. Firewall Manager errors in Regions where we don't use Firewall Manager are expected. |

A log line looks like this:

```text
- Infrastructure-PRD-NetworkServices (<account id>) | CLOUDFRONT us-east-1 | FMManagedWebACLV2-<policy>-<id> | version Default | made by: Firewall Manager | protects: <site aliases>
```

Save the summary in the CR as the "before" evidence.

---

### Step 2 – Infrastructure-PRD-SecurityInfra: email alerts from AWS

One subscription to AWS's topic covers all AWS managed rule groups for every account. Details and alternatives are in Task 1.

1. Add the template and `params.json` (Task 1, part A) to a branch and raise a PR:
   `cloudformation/production/security-Infra/waf/managed-rule-notifications/`
2. After merge, run the pipeline:

   | folderPath | stackName | account | AWS_REGION | deploy |
   |---|---|---|---|---|
   | `production/security-Infra/waf/managed-rule-notifications` | `ims-security-infra-waf-managedrule-notifications-useast1` | `Infrastructure-PRD-SecurityInfra` | `us-east-1` | `no` |

3. The change set must show **one Add**: `AWS::SNS::Subscription`. Execute it.
4. The mailbox owner clicks **Confirm subscription**.
5. Check: `aws sns list-subscriptions --region us-east-1` shows a full subscription ARN for `IMS_AWS_Accounts@tescoinsurance.com`, not `PendingConfirmation`.

---

### Step 3 – Infrastructure-PRD-NetworkServices: expiry alarm

The same template serves all three accounts. Details and alternatives are in Task 2.

1. Add the template and `params.json` (Task 2, part A, option 2B) to a branch and raise a PR:
   `cloudformation/production/network/waf/managed-rule-expiry-alarm/`
2. After merge, run the pipeline:

   | folderPath | stackName | account | AWS_REGION | deploy |
   |---|---|---|---|---|
   | `production/network/waf/managed-rule-expiry-alarm` | `ims-net-ser-prd-waf-managedrule-expiry-alarm-useast1` | `Infrastructure-PRD-NetworkServices` | `us-east-1` | `no` |

3. The change set must show **three Adds**: `AWS::SNS::Topic`, `AWS::SNS::Subscription` and `AWS::CloudWatch::Alarm`. Execute it.
4. The mailbox owner clicks **Confirm subscription** for the alarm topic.
5. Checks:

```bash
# Alarm exists and its actions are enabled
aws cloudwatch describe-alarms --region us-east-1 \
  --alarm-names waf-AWSManagedRulesBotControlRuleSet-days-to-expiry \
  --query 'MetricAlarms[].[AlarmName,StateValue,ActionsEnabled]' --output table

# Prove the email arrives. The alarm returns to its real state at the next 5-minute check.
aws cloudwatch set-alarm-state --region us-east-1 \
  --alarm-name waf-AWSManagedRulesBotControlRuleSet-days-to-expiry \
  --state-value ALARM --state-reason "CHG0035667 test"
```

---

### Step 4 – Infrastructure-PPE-NetworkServices: expiry alarm

Same as step 3, with these values. Put the folder under the top-level folder your other PPE stacks use.

| folderPath | stackName | account | AWS_REGION | deploy |
|---|---|---|---|---|
| `<PPE folder>/network/waf/managed-rule-expiry-alarm` | `ims-net-ser-ppe-waf-managedrule-expiry-alarm-useast1` | `Infrastructure-PPE-NetworkServices` | `us-east-1` | `no` |

Expect the same three Adds, then confirm the email and run the same checks in this account.

---

### Step 5 – Infrastructure-DEV-NetworkServices: expiry alarm

Same as step 3, with these values:

| folderPath | stackName | account | AWS_REGION | deploy |
|---|---|---|---|---|
| `<DEV folder>/network/waf/managed-rule-expiry-alarm` | `ims-net-ser-dev-waf-managedrule-expiry-alarm-useast1` | `Infrastructure-DEV-NetworkServices` | `us-east-1` | `no` |

Expect the same three Adds, then confirm the email and run the same checks in this account.

---

### Step 6 – Hand-off to Harshvardhan, and his confirmation

Send him the list from the scan. A message you can reuse:

```text
Hi Harshvardhan,

For CHG0035667, please pin AWS WAF Bot Control (AWSManagedRulesBotControlRuleSet)
to the agreed static version in these places. Today they use the version shown:

Account                              | Web ACL / Firewall Manager policy | Scope, Region     | Version today
Infrastructure-PRD-NetworkServices   | <from the scan>                   | CLOUDFRONT us-east-1 | <from the scan>
Infrastructure-PPE-NetworkServices   | <from the scan>                   | CLOUDFRONT us-east-1 | <from the scan>
Infrastructure-DEV-NetworkServices   | <from the scan>                   | CLOUDFRONT us-east-1 | <from the scan>

When you're done, please reply with:
- the version you pinned (a static Version_X.0, not Default or LATEST),
- where you changed it (Firewall Manager policy name, or web ACL),
- the date and time of the change.

Thanks,
Kunal
```

> **One IaC point to pass on:** if the scan shows a web ACL was made by a **CloudFormation stack**, a console change there shows up as drift, and the next deployment of that stack can undo it. For those web ACLs, change the template instead (Task 4) and deploy it through the pipeline.

---

### Step 7 – After his confirmation

1. **Re-run the scan** (step 1.3). Every row should now show `version Version_X.0`, and no row should show `Default`. Save the summary in the CR as the "after" evidence.
2. **Sync Git** (Task 4):
   - Web ACLs made by **Firewall Manager**: update the Firewall Manager policy template from `Infrastructure-PRD-SecurityInfra`.
   - Web ACLs made by a **CloudFormation stack**: update that stack's template.
3. **Alarm option 2A only:** set `RuleGroupVersion` to the new version in each account's `params.json`, raise a PR and run the pipeline again for each account. Option 2B needs no change.
4. **Runbook:** add Task 5 to the team runbook.
5. **Clean-up (optional):** keep the scanner for future checks, or remove it (Task 0, clean-up).

---

## Where each task comes from

Three sources ask for this work:

- the change request **CHG0035667** (written by us, partly on assumptions);
- **AWS** (the Support email and the AWS documentation);
- the **client** (RITM0019743), who asks only for the email alerts and gives the mailbox.

### Asked by both the CR and AWS

| What | Where in this README |
|---|---|
| Subscribe once to AWS's managed rules SNS topic, in us-east-1 (**the client asks for this too**, with the mailbox) | Step 2, Task 1 |
| Send the alerts to the team by email | Steps 2 to 5 |
| CloudWatch alarm on `DaysToExpiry`: 60 days or less, 5-minute period, 1 evaluation period | Steps 3 to 5, Task 2 |
| Pin Bot Control to a static version instead of Default | Harshvardhan. I hand over the list and take his confirmation (step 6) |
| Test a new version in non-production in Count mode first | Harshvardhan |
| Fix false positives with rule overrides, scope-down statements or exceptions | Harshvardhan |
| Write down the testing and approval process for future upgrades, and update the runbooks | Task 5 |

### Asked only by the CR

| What | Where in this README |
|---|---|
| Review payment transactions and business application flows during the Count test | Harshvardhan |
| Business sign-off before the production change | Harshvardhan, Task 5 |
| Functional checks: user login, payments, API transactions, application health, WAF log samples, unexpected blocks | Phase 4, with the app teams |
| Technical checks: subscription confirmed, alarm created and enabled, web ACL shows the static version, WAF change deployed | Steps 2, 3 and 7, Task 3 |
| "Confirm test notification delivery" | Task 3. This isn't possible for AWS's own topic, so we test the alarm email instead and reword this line |
| Out-of-hours maintenance window, time estimates (6 hours in total) and a 1-hour rollback | CR plan |

### Asked only by AWS

| What | Where in this README |
|---|---|
| Alarm details: statistic **Minimum**, missing data **treated as good**, 1 out of 1 datapoints | Task 2 |
| The metric only appears while traffic flows through the web ACL | Task 2, Task 3 |
| Read the AWS Managed Rules changelog for every new version (the emails don't list rule changes) | Task 5, step 2 |
| Keep the pinned version up to date; don't stay on old versions | Task 5 |
| Keep the email alerts after pinning, because AWS may still update static versions for urgent security fixes | Good to know |
| Never let a version expire: an expired version switches to Default, and web ACL edits are blocked | Task 5, Good to know |
| Never choose **LATEST** (Bot Control only; it changes without notice). From the AWS documentation | Step 6 message, Task 5 |
| Side-by-side test: the old version blocking and the new version counting in the same web ACL (API or JSON editor only) | Harshvardhan (optional) |
| Use IaC to manage version upgrades | Task 4 |
| Optional extras: a Lambda to route alerts and raise tickets; Firewall Manager and Shield SNS topics per Region; Security Hub, GuardDuty and Inspector alerts through EventBridge; WAF dashboards, block-rate alerts and SIEM; regular reviews of WAF settings and versions | Not in this CR. Raise a separate change |

### Not asked by either – added for safety

| What | Why | Where in this README |
|---|---|---|
| Org-wide scan (Lambda and StackSet) | Shows exactly which accounts, web ACLs and policies use Bot Control, and gives before/after evidence | Step 1, Step 7 |
| Alarm option 2B (one query alarm for any version) | No exact dimensions needed, and no update after each upgrade | Task 2 |
| Check that the alarm sees data | A wrong dimension makes the alarm silently watch nothing | Task 3 |
| Bring the pinned version into Git straight after the change | Otherwise a later deployment from Git could put Bot Control back on Default | Task 4 |

---

# Task reference

Each task shows the IaC way first (A), then the console (B) and the CLI (C) as alternatives or checks.

## Task 0 – Scanner clean-up, and a fallback without the scanner

When the scan is no longer needed, remove the StackSet first, then the scanner stack (IMS Root, us-east-1):

```bash
ROOT_OU=$(aws organizations list-roots --query 'Roots[0].Id' --output text)
aws cloudformation delete-stack-instances --region us-east-1 \
  --stack-set-name waf-botcontrol-scan-read-role \
  --deployment-targets OrganizationalUnitIds=$ROOT_OU --regions us-east-1 --no-retain-stacks
# wait until the instances are gone, then:
aws cloudformation delete-stack-set --region us-east-1 --stack-set-name waf-botcontrol-scan-read-role
aws cloudformation delete-stack --region us-east-1 --stack-name waf-botcontrol-scanner
```

If you can't deploy the scanner, the CLI loop below gives the same answer one account at a time:

```bash
# In each account, us-east-1 (CloudFront web ACLs). No "Version" line = Default version.
aws wafv2 list-web-acls --scope CLOUDFRONT --region us-east-1 \
  --query 'WebACLs[].[Name,Id]' --output text |
while read -r NAME ID; do
  echo "== $NAME"
  aws wafv2 get-web-acl --scope CLOUDFRONT --region us-east-1 --name "$NAME" --id "$ID" --output json \
    | grep -B2 -A2 '"AWSManagedRulesBotControlRuleSet"'
done
```

---

## Task 1 – Email alerts from AWS about managed rule updates

- **Account:** `Infrastructure-PRD-SecurityInfra`
- **Region:** `us-east-1`. AWS only accepts subscriptions to this topic in us-east-1.
- **Result:** `IMS_AWS_Accounts@tescoinsurance.com` gets AWS's emails about new versions, default-version changes (at least a week ahead) and urgent updates, for every AWS managed rule group.

### A. IaC (main way)

First get the AWS-owned topic ARN for `params.json`:

```bash
aws wafv2 describe-managed-rule-group --scope CLOUDFRONT --region us-east-1 \
  --vendor-name AWS --name AWSManagedRulesBotControlRuleSet \
  --query SnsTopicArn --output text
```

`secinfra-waf-managedrule-notifications-template.yml`

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  CHG0035667 / RITM0019743 - Email the IMS AWS team (IMS_AWS_Accounts@tescoinsurance.com) when AWS announces changes to
  AWS WAF managed rule groups (new versions, default-version changes, urgent updates).
  Deploy in us-east-1: AWS only accepts subscriptions to this topic there.

Parameters:
  ManagedRulesTopicArn:
    Type: String
    Description: AWS-owned SNS topic for AWS Managed Rules (SnsTopicArn from aws wafv2 describe-managed-rule-group).
    AllowedPattern: '^arn:aws:sns:us-east-1:[0-9]{12}:.+$'
  NotificationEmail:
    Type: String
    Default: IMS_AWS_Accounts@tescoinsurance.com
    Description: Mailbox for the alerts (given by the client in RITM0019743).

Resources:
  ManagedRulesEmailSubscription:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !Ref ManagedRulesTopicArn
      Region: us-east-1
      Protocol: email
      Endpoint: !Ref NotificationEmail
```

`params.json`

```json
[
  { "ParameterKey": "ManagedRulesTopicArn", "ParameterValue": "<SnsTopicArn from the command above>" },
  { "ParameterKey": "NotificationEmail",    "ParameterValue": "IMS_AWS_Accounts@tescoinsurance.com" }
]
```

**Rollback:** delete the stack.

### B. Console (from AWS's notes)

1. Sign in to `Infrastructure-PRD-SecurityInfra`, Region **us-east-1**.
2. Get the topic ARN: **AWS WAF → Web ACLs** → open any web ACL → **Rules** → select any AWS managed rule group → **Edit** → copy the **Amazon SNS topic ARN**. (If this account has no web ACL, use the CLI command in part A. The ARN is the same in every account.)
3. **Amazon SNS → Subscriptions → Create subscription**: Topic ARN = the ARN, Protocol = **Email**, Endpoint = `IMS_AWS_Accounts@tescoinsurance.com` → **Create subscription**.
4. The mailbox owner clicks **Confirm subscription** in the email "AWS Notification – Subscription Confirmation".
5. **SNS → Subscriptions** now shows **Confirmed**.

### C. CLI

```bash
TOPIC_ARN=$(aws wafv2 describe-managed-rule-group --scope CLOUDFRONT --region us-east-1 \
  --vendor-name AWS --name AWSManagedRulesBotControlRuleSet --query SnsTopicArn --output text)
aws sns subscribe --region us-east-1 --topic-arn "$TOPIC_ARN" \
  --protocol email --notification-endpoint IMS_AWS_Accounts@tescoinsurance.com
aws sns list-subscriptions --region us-east-1 \
  --query "Subscriptions[?TopicArn=='$TOPIC_ARN'].[Endpoint,SubscriptionArn]" --output table
```

---

## Task 2 – Alarm 60 days before the pinned version expires

- **Account:** each account with a Bot Control web ACL (steps 3 to 5). Not the security account: the metric is written in the account that owns the web ACL.
- **Region:** `us-east-1` for CloudFront web ACLs. AWS publishes CloudFront WAF metrics only there.
- **Alarm settings (from AWS):** metric `DaysToExpiry`, statistic **Minimum**, period **5 minutes**, threshold **≤ 60**, **1 out of 1** datapoints, missing data **treated as good**.

**Two ways – pick one (the template does both):**

- **2B – One alarm for any version (my suggestion):** a Metrics Insights query alarm that watches Bot Control whatever the version is. It needs no update after upgrades, and you can create it before the metric appears.
- **2A – AWS's way:** one alarm per version. It needs the exact dimension values, and you must update it after every upgrade.

### A. IaC (main way)

`waf-managedrule-expiry-alarm-template.yml`

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  CHG0035667 - Email the IMS AWS team (IMS_AWS_Accounts@tescoinsurance.com) 60 days before a pinned AWS WAF
  managed rule group version expires. Deploy in the account and Region of the web ACL
  (us-east-1 for CloudFront web ACLs).

Parameters:
  NotificationEmail:
    Type: String
    Default: IMS_AWS_Accounts@tescoinsurance.com
    Description: Mailbox for the alerts (given by the client in RITM0019743).
  AlarmStyle:
    Type: String
    Default: AnyVersion
    AllowedValues: [AnyVersion, PerVersion]
    Description: >-
      AnyVersion = one Metrics Insights alarm for every version (no update after upgrades).
      PerVersion = AWS's way, one alarm for one version (update RuleGroupVersion after each upgrade).
  RuleGroupName:
    Type: String
    Default: AWSManagedRulesBotControlRuleSet
    Description: Managed rule group to watch.
  RuleGroupVersion:
    Type: String
    Default: ''
    Description: PerVersion only. The pinned version, for example Version_X.0.
  RegionDimensionValue:
    Type: String
    Default: ''
    Description: >-
      PerVersion only. The Region dimension value exactly as shown by
      aws cloudwatch list-metrics. Leave empty if the metric has no Region dimension.
  ThresholdDays:
    Type: Number
    Default: 60
    Description: Alarm when this many days or fewer are left.

Rules:
  VersionNeededForPerVersion:
    RuleCondition: !Equals [!Ref AlarmStyle, PerVersion]
    Assertions:
      - Assert: !Not [!Equals [!Ref RuleGroupVersion, '']]
        AssertDescription: Set RuleGroupVersion (for example Version_X.0) when AlarmStyle is PerVersion.

Conditions:
  IsPerVersion: !Equals [!Ref AlarmStyle, PerVersion]
  HasRegionDimension: !Not [!Equals [!Ref RegionDimensionValue, '']]

Resources:
  ExpiryAlertTopic:
    Type: AWS::SNS::Topic
    Properties:
      TopicName: waf-managed-rule-expiry-alerts
      DisplayName: WAF managed rule expiry

  ExpiryAlertEmail:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !Ref ExpiryAlertTopic
      Protocol: email
      Endpoint: !Ref NotificationEmail

  ExpiryAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      AlarmName: !Sub 'waf-${RuleGroupName}-days-to-expiry'
      AlarmDescription: !Sub >-
        CHG0035667: a version of ${RuleGroupName} in use expires in ${ThresholdDays} days or less.
        Test the newer version in Count mode and upgrade before it expires.
      ComparisonOperator: LessThanOrEqualToThreshold
      Threshold: !Ref ThresholdDays
      EvaluationPeriods: 1
      DatapointsToAlarm: 1
      TreatMissingData: notBreaching
      AlarmActions:
        - !Ref ExpiryAlertTopic
      # 2A - AWS's way: one metric, one version
      Namespace: !If [IsPerVersion, AWS/WAFV2, !Ref AWS::NoValue]
      MetricName: !If [IsPerVersion, DaysToExpiry, !Ref AWS::NoValue]
      Statistic: !If [IsPerVersion, Minimum, !Ref AWS::NoValue]
      Period: !If [IsPerVersion, 300, !Ref AWS::NoValue]
      Dimensions: !If
        - IsPerVersion
        - - Name: ManagedRuleGroup
            Value: !Ref RuleGroupName
          - Name: Vendor
            Value: AWS
          - Name: Version
            Value: !Ref RuleGroupVersion
          - !If
            - HasRegionDimension
            - Name: Region
              Value: !Ref RegionDimensionValue
            - !Ref AWS::NoValue
        - !Ref AWS::NoValue
      # 2B - one Metrics Insights query for any version
      Metrics: !If
        - IsPerVersion
        - !Ref AWS::NoValue
        - - Id: q1
            Expression: !Sub >-
              SELECT MIN(DaysToExpiry) FROM "AWS/WAFV2" WHERE ManagedRuleGroup = '${RuleGroupName}'
            Period: 300
            ReturnData: true

Outputs:
  AlarmName:
    Value: !Ref ExpiryAlarm
  AlertTopicArn:
    Value: !Ref ExpiryAlertTopic
```

`params.json` for **2B** (the same file for PRD, PPE and DEV):

```json
[
  { "ParameterKey": "NotificationEmail", "ParameterValue": "IMS_AWS_Accounts@tescoinsurance.com" },
  { "ParameterKey": "AlarmStyle",        "ParameterValue": "AnyVersion" }
]
```

`params.json` for **2A** (per account, after the version is pinned):

```json
[
  { "ParameterKey": "NotificationEmail",    "ParameterValue": "IMS_AWS_Accounts@tescoinsurance.com" },
  { "ParameterKey": "AlarmStyle",           "ParameterValue": "PerVersion" },
  { "ParameterKey": "RuleGroupVersion",     "ParameterValue": "<Version_X.0>" },
  { "ParameterKey": "RegionDimensionValue", "ParameterValue": "<from list-metrics, or empty>" }
]
```

> If our landing zone requires encrypted SNS topics, use a customer-managed KMS key whose key policy lets CloudWatch use it. CloudWatch alarms can't publish to a topic encrypted with the AWS-managed `aws/sns` key.

**Rollback:** delete the stack.

### B. Console

1. **SNS (us-east-1) → Topics → Create topic**: Standard, name `waf-managed-rule-expiry-alerts` → **Create subscription**: Email, `IMS_AWS_Accounts@tescoinsurance.com` → confirm the email.
2. **CloudWatch → Alarms → Create alarm → Select metric**, then:
   - **2B:** open the query tab (**Multi source query** or **Query**) → **Editor** → paste `SELECT MIN(DaysToExpiry) FROM "AWS/WAFV2" WHERE ManagedRuleGroup = 'AWSManagedRulesBotControlRuleSet'` → **Run** → **Select metric**.
   - **2A (from AWS's notes):** **Browse → WAFV2 → ManagedRuleGroup** → tick the **DaysToExpiry** row for Bot Control and the pinned version → **Select metric**. Set the statistic to **Minimum**.
3. Set **Period** to 5 minutes. Under **Conditions**, choose **Static** and **Lower/Equal (<=)**, and enter **60**.
4. Under **Additional configuration**, set **Datapoints to alarm** to 1 out of 1, and **Missing data treatment** to **Treat missing data as good**.
5. **Notification:** In alarm → existing topic `waf-managed-rule-expiry-alerts`.
6. Name the alarm `waf-AWSManagedRulesBotControlRuleSet-days-to-expiry`, then choose **Create alarm**.

### C. CLI

```bash
TOPIC=$(aws sns create-topic --region us-east-1 --name waf-managed-rule-expiry-alerts --query TopicArn --output text)
aws sns subscribe --region us-east-1 --topic-arn "$TOPIC" \
  --protocol email --notification-endpoint IMS_AWS_Accounts@tescoinsurance.com

# 2B - one query alarm for any version
cat > alarm-2b.json <<EOF
{
  "AlarmName": "waf-AWSManagedRulesBotControlRuleSet-days-to-expiry",
  "AlarmDescription": "CHG0035667: a Bot Control version in use expires in 60 days or less. Test and upgrade now.",
  "Metrics": [{
    "Id": "q1",
    "Expression": "SELECT MIN(DaysToExpiry) FROM \"AWS/WAFV2\" WHERE ManagedRuleGroup = 'AWSManagedRulesBotControlRuleSet'",
    "Period": 300,
    "ReturnData": true
  }],
  "EvaluationPeriods": 1,
  "DatapointsToAlarm": 1,
  "Threshold": 60,
  "ComparisonOperator": "LessThanOrEqualToThreshold",
  "TreatMissingData": "notBreaching",
  "AlarmActions": ["$TOPIC"]
}
EOF
aws cloudwatch put-metric-alarm --region us-east-1 --cli-input-json file://alarm-2b.json

# 2A - first copy the exact dimensions, then create the alarm with them
aws cloudwatch list-metrics --region us-east-1 --namespace AWS/WAFV2 --metric-name DaysToExpiry
aws cloudwatch put-metric-alarm --region us-east-1 \
  --alarm-name waf-AWSManagedRulesBotControlRuleSet-days-to-expiry \
  --namespace AWS/WAFV2 --metric-name DaysToExpiry \
  --dimensions Name=ManagedRuleGroup,Value=AWSManagedRulesBotControlRuleSet Name=Vendor,Value=AWS \
               Name=Version,Value=<Version_X.0> Name=Region,Value=<as listed, or leave this one out> \
  --statistic Minimum --period 300 --evaluation-periods 1 --datapoints-to-alarm 1 \
  --threshold 60 --comparison-operator LessThanOrEqualToThreshold \
  --treat-missing-data notBreaching --alarm-actions "$TOPIC"
```

---

## Task 3 – Checks (Phase 4, my parts)

Run these in each account where you deployed something.

| Check | How |
|---|---|
| AWS-topic subscription is confirmed (SecurityInfra) | `aws sns list-subscriptions --region us-east-1` shows a full ARN, not `PendingConfirmation` |
| Alarm-topic subscriptions are confirmed (PRD, PPE, DEV) | Same command, in each account |
| Alarm exists and is enabled | `aws cloudwatch describe-alarms --region us-east-1 --alarm-names waf-AWSManagedRulesBotControlRuleSet-days-to-expiry` |
| The alarm email arrives | `aws cloudwatch set-alarm-state … --state-value ALARM` (step 3). In the console, use SNS → the topic → **Publish message** |
| The alarm sees data | In `StateReason`, "no datapoints were received" means no data yet. That's normal until AWS schedules an expiry. With 2A, also re-check the dimensions. |
| The version is pinned everywhere (after Harshvardhan) | Re-run the scan (step 7): no `Default` left |
| Stacks are healthy | All stacks show `CREATE_COMPLETE` |

> AWS's own topic can't be tested: only AWS can publish to it. For that part, "subscription Confirmed" is the check, so reword the CR's "Confirm test notification delivery" line.

---

## Task 4 – Bring the pinned version into Git

**Why:** if the template in Git still has no version, the next deployment of that stack could put Bot Control back on the Default version.

**Firewall Manager policy** (`AWS::FMS::Policy`, in `Infrastructure-PRD-SecurityInfra`). Inside `ManagedServiceData` (one JSON string in the template), the Bot Control entry needs `versionEnabled: true` and the version. Shown pretty-printed:

```json
{
  "ruleGroupType": "ManagedRuleGroup",
  "managedRuleGroupIdentifier": {
    "vendorName": "AWS",
    "managedRuleGroupName": "AWSManagedRulesBotControlRuleSet",
    "versionEnabled": true,
    "version": "Version_X.0"
  },
  "overrideAction": { "type": "NONE" }
}
```

To read the live value: `aws fms get-policy --region us-east-1 --policy-id <POLICY_ID> --query 'Policy.SecurityServicePolicyData.ManagedServiceData' --output text | python3 -m json.tool`. You can also use IaC generator in the console. As per our rule for Firewall Manager policies, Git is synced from the console. Don't deploy the policy from Git unless the template matches the live policy exactly.

**Web ACL made by a CloudFormation stack** (`AWS::WAFv2::WebACL`, stack named in the scan):

```yaml
- Name: AWS-AWSManagedRulesBotControlRuleSet
  Priority: <same as today>
  OverrideAction:
    None: {}
  Statement:
    ManagedRuleGroupStatement:
      VendorName: AWS
      Name: AWSManagedRulesBotControlRuleSet
      Version: Version_X.0     # pinned. Without this line, AWS uses the Default version.
  VisibilityConfig:
    SampledRequestsEnabled: true
    CloudWatchMetricsEnabled: true
    MetricName: AWS-AWSManagedRulesBotControlRuleSet
```

Keep the rule's other settings (for example the Bot Control inspection level) exactly as they are. Then run the pipeline with Deploy = no. The change set should show only a Modify on the web ACL.

---

## Task 5 – Runbook: how we handle future upgrades

Copy this into the team runbook.

1. **Trigger:** an AWS email arrives (new version, default-version change or urgent update), or the expiry alarm fires.
2. **Read the changelog** for that version. The emails don't say which rules changed.
3. **Raise a change request.**
4. **Test (Harshvardhan):** the newer version in non-production, in Count mode.
5. **Sign-off:** get business approval.
6. **Production:** switch to the new static version in the maintenance window.
7. **Me:** re-run the scan, update Git (Task 4). With alarm 2A, also update each account's alarm.
8. **Rules to keep:**
   - Never let the pinned version expire.
   - Never choose **Default** or **LATEST** in production.

---

## Good to know (from AWS, not in the CR)

- **A pinned version can still change.** AWS may update static versions for urgent security fixes, so keep the email subscription.
- **An expired version goes back to Default.** For AWS Managed Rules, an expired version switches to the default version, and AWS WAF blocks edits to the web ACL until you choose a valid version.
- **LATEST is Bot Control only,** and AWS updates it without advance notice.
- **The emails don't list rule changes.** Read the AWS Managed Rules changelog each time.
- **CloudFront WAF metrics live only in us-east-1.**

## References (AWS documentation)

- Getting notified of new versions and updates: https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html
- Version management with managed rule groups: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning.html
- Best practices for managed rule group versions: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-best-practice.html
- Tracking version expiration: https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html
- Version expiration: https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html
- AWS Managed Rules changelog: https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-changelog.html
- Firewall Manager policy data (versionEnabled / version): https://docs.aws.amazon.com/fms/2018-01-01/APIReference/API_SecurityServicePolicyData.html

---

## Appendix A – `waf-botcontrol-scanner-template.yml` (IMS Root, us-east-1)

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  CHG0035667 - Lambda that scans every account in the organisation and lists where the
  AWS WAF Bot Control managed rule group is used (account, Region, web ACL, version,
  Firewall Manager policy). Read-only. Deploy in IMS Root together with the StackSet
  waf-botcontrol-scan-read-role.

Parameters:
  ReadRoleName:
    Type: String
    Default: iamr-waf-botcontrol-scan-read
    Description: Read-only role that the StackSet creates in every account. Must match the StackSet.
  RegionalRegions:
    Type: String
    Default: eu-west-1,eu-west-2
    Description: >-
      Regions to check for regional web ACLs (ALB, API Gateway), comma-separated.
      CloudFront web ACLs are always checked in us-east-1.
  FmsAdminAccountId:
    Type: String
    Default: '119810927880'
    AllowedPattern: '^([0-9]{12})?$'
    Description: Firewall Manager admin account (Infrastructure-PRD-SecurityInfra), where the WAF policies live.
  AccountIds:
    Type: String
    Default: ''
    Description: >-
      Leave empty to scan every active account in the organisation. Fill in a comma-separated
      list only if this account can't list the organisation's accounts.
  RuleGroupName:
    Type: String
    Default: AWSManagedRulesBotControlRuleSet
    Description: Managed rule group to look for.

Resources:
  ScannerRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: iamr-waf-botcontrol-scanner-lambda
      Description: Execution role for the WAF Bot Control scanner (CHG0035667).
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Effect: Allow
            Principal:
              Service: lambda.amazonaws.com
            Action: sts:AssumeRole
      ManagedPolicyArns:
        - !Sub 'arn:${AWS::Partition}:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole'
      Policies:
        - PolicyName: waf-botcontrol-scanner
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: ListOrganisationAccounts
                Effect: Allow
                Action: organizations:ListAccounts
                Resource: '*'
              - Sid: UseTheReadOnlyRoleInEveryAccount
                Effect: Allow
                Action: sts:AssumeRole
                Resource: !Sub 'arn:${AWS::Partition}:iam::*:role/${ReadRoleName}'
              - Sid: ReadWafInThisAccount
                Effect: Allow
                Action:
                  - wafv2:ListWebACLs
                  - wafv2:GetWebACL
                  - wafv2:ListResourcesForWebACL
                  - wafv2:ListTagsForResource
                  - cloudfront:ListDistributionsByWebACLId
                  - fms:ListPolicies
                  - fms:GetPolicy
                Resource: '*'

  ScannerLogGroup:
    Type: AWS::Logs::LogGroup
    Properties:
      LogGroupName: /aws/lambda/waf-botcontrol-scanner
      RetentionInDays: 30

  ScannerFunction:
    Type: AWS::Lambda::Function
    DependsOn: ScannerLogGroup
    Properties:
      FunctionName: waf-botcontrol-scanner
      Description: Lists where AWS WAF Bot Control is used across the organisation (CHG0035667).
      Runtime: python3.12
      Handler: index.handler
      Role: !GetAtt ScannerRole.Arn
      Timeout: 900
      MemorySize: 512
      Environment:
        Variables:
          READ_ROLE_NAME: !Ref ReadRoleName
          REGIONAL_REGIONS: !Ref RegionalRegions
          FMS_ADMIN_ACCOUNT_ID: !Ref FmsAdminAccountId
          ACCOUNT_IDS: !Ref AccountIds
          RULE_GROUP_NAME: !Ref RuleGroupName
      Code:
        ZipFile: |
          """Find where AWS WAF Bot Control is used across the organisation (CHG0035667).

          Returns a JSON summary and prints a readable list to the function's log.
          Run it from the Lambda console (Test, any event) or with:
            aws lambda invoke --function-name waf-botcontrol-scanner --cli-read-timeout 900 out.json
          """
          import json
          import os
          from concurrent.futures import ThreadPoolExecutor

          import boto3
          from botocore.config import Config

          RULE_GROUP = os.environ.get('RULE_GROUP_NAME', 'AWSManagedRulesBotControlRuleSet')
          READ_ROLE = os.environ.get('READ_ROLE_NAME', 'iamr-waf-botcontrol-scan-read')
          REGIONS = [r.strip() for r in os.environ.get('REGIONAL_REGIONS', '').split(',') if r.strip()]
          FMS_ADMIN = os.environ.get('FMS_ADMIN_ACCOUNT_ID', '').strip()
          ACCOUNT_IDS = [a.strip() for a in os.environ.get('ACCOUNT_IDS', '').split(',') if a.strip()]
          CFG = Config(retries={'max_attempts': 10, 'mode': 'adaptive'})


          def list_accounts():
              """Active accounts from AWS Organizations, or the fixed list in ACCOUNT_IDS."""
              if ACCOUNT_IDS:
                  return [{'Id': a, 'Name': a} for a in ACCOUNT_IDS]
              org = boto3.session.Session().client('organizations', config=CFG)
              accounts = []
              for page in org.get_paginator('list_accounts').paginate():
                  for acct in page['Accounts']:
                      state = acct.get('State') or acct.get('Status') or 'ACTIVE'
                      if state == 'ACTIVE':
                          accounts.append({'Id': acct['Id'], 'Name': acct.get('Name', acct['Id'])})
              return accounts


          def session_for(account_id, own_account):
              """Own account: the function's role. Other accounts: the read-only role from the StackSet."""
              if account_id == own_account:
                  return boto3.session.Session()
              sts = boto3.session.Session().client('sts', config=CFG)
              creds = sts.assume_role(RoleArn=f'arn:aws:iam::{account_id}:role/{READ_ROLE}',
                                      RoleSessionName='waf-botcontrol-scan')['Credentials']
              return boto3.session.Session(aws_access_key_id=creds['AccessKeyId'],
                                           aws_secret_access_key=creds['SecretAccessKey'],
                                           aws_session_token=creds['SessionToken'])


          def rule_group_entries(acl):
              """The rule group's statements in a web ACL: its own rules and Firewall Manager rule groups."""
              found = []
              for rule in acl.get('Rules', []):
                  stmt = rule.get('Statement', {}).get('ManagedRuleGroupStatement')
                  if stmt and stmt.get('Name') == RULE_GROUP:
                      found.append((stmt, rule.get('OverrideAction', {}), 'web ACL rule'))
              for key, where in (('PreProcessFirewallManagerRuleGroups', 'Firewall Manager first rule group'),
                                 ('PostProcessFirewallManagerRuleGroups', 'Firewall Manager last rule group')):
                  for group in acl.get(key, []):
                      stmt = group.get('FirewallManagerStatement', {}).get('ManagedRuleGroupStatement')
                      if stmt and stmt.get('Name') == RULE_GROUP:
                          found.append((stmt, group.get('OverrideAction', {}), where))
              return found


          def protected_resources(session, scope, region, acl_arn):
              """What the web ACL protects (best effort): CloudFront aliases, or ALB / API Gateway ARNs."""
              try:
                  if scope == 'CLOUDFRONT':
                      cfront = session.client('cloudfront', config=CFG)
                      items = cfront.list_distributions_by_web_acl_id(WebACLId=acl_arn).get('DistributionList', {}).get('Items', [])
                      return [', '.join(d.get('Aliases', {}).get('Items', [])) or d['DomainName'] for d in items]
                  waf = session.client('wafv2', region_name=region, config=CFG)
                  arns = []
                  for rtype in ('APPLICATION_LOAD_BALANCER', 'API_GATEWAY'):
                      arns += waf.list_resources_for_web_acl(WebACLArn=acl_arn, ResourceType=rtype).get('ResourceArns', [])
                  return arns
              except Exception as err:  # optional detail: keep scanning if it fails
                  return [f'(could not list: {type(err).__name__})']


          def cloudformation_stack(waf, acl_arn):
              """Name of the CloudFormation stack that created the web ACL, from its aws:cloudformation tag."""
              try:
                  tags = waf.list_tags_for_resource(ResourceARN=acl_arn).get('TagInfoForResource', {}).get('TagList', [])
                  return next((t['Value'] for t in tags if t['Key'] == 'aws:cloudformation:stack-name'), '')
              except Exception:
                  return ''


          def scan_web_acls(session, account):
              rows, errors = [], []
              for scope, region in [('CLOUDFRONT', 'us-east-1')] + [('REGIONAL', r) for r in REGIONS]:
                  try:
                      waf = session.client('wafv2', region_name=region, config=CFG)
                      summaries, kwargs = [], {'Scope': scope, 'Limit': 100}
                      while True:
                          page = waf.list_web_acls(**kwargs)
                          summaries += page.get('WebACLs', [])
                          if not page.get('NextMarker'):
                              break
                          kwargs['NextMarker'] = page['NextMarker']
                      for summary in summaries:
                          acl = waf.get_web_acl(Name=summary['Name'], Scope=scope, Id=summary['Id'])['WebACL']
                          for stmt, override, where in rule_group_entries(acl):
                              level = next((c[RULE_GROUP].get('InspectionLevel', '')
                                            for c in stmt.get('ManagedRuleGroupConfigs', []) if RULE_GROUP in c), '')
                              rows.append({
                                  'account_name': account['Name'], 'account_id': account['Id'],
                                  'scope': scope, 'region': region,
                                  'web_acl': acl['Name'], 'web_acl_arn': acl['ARN'],
                                  'version': stmt.get('Version') or 'Default',
                                  'inspection_level': level,
                                  'whole_group_in_count_mode': 'Count' in override,
                                  'where': where,
                                  'managed_by_firewall_manager': bool(acl.get('ManagedByFirewallManager')),
                                  'cloudformation_stack': cloudformation_stack(waf, acl['ARN']),
                                  'protects': protected_resources(session, scope, region, acl['ARN']),
                              })
                  except Exception as err:
                      errors.append(f"{account['Name']} ({account['Id']}) {scope} {region}: {err}")
              return rows, errors


          def scan_fms_policies(session):
              """Firewall Manager WAF policies (in the Firewall Manager admin account) that include the rule group."""
              policies, errors = [], []
              for region in sorted({'us-east-1', *REGIONS}):
                  try:
                      fms = session.client('fms', region_name=region, config=CFG)
                      kwargs = {}
                      while True:
                          page = fms.list_policies(**kwargs)
                          for item in page.get('PolicyList', []):
                              if item.get('SecurityServiceType') != 'WAFV2':
                                  continue
                              policy = fms.get_policy(PolicyId=item['PolicyId'])['Policy']
                              data = json.loads(policy['SecurityServicePolicyData'].get('ManagedServiceData') or '{}')
                              for key, where in (('preProcessRuleGroups', 'first rule groups'), ('postProcessRuleGroups', 'last rule groups')):
                                  for group in data.get(key) or []:
                                      ident = group.get('managedRuleGroupIdentifier') or {}
                                      if ident.get('managedRuleGroupName') == RULE_GROUP:
                                          pinned = ident.get('versionEnabled') is True and ident.get('version')
                                          policies.append({
                                              'policy_name': item['PolicyName'], 'policy_id': item['PolicyId'],
                                              'region': region, 'resource_type': item.get('ResourceType', ''),
                                              'where': where, 'version': pinned or 'Default',
                                              'override': (group.get('overrideAction') or {}).get('type', ''),
                                          })
                          if not page.get('NextToken'):
                              break
                          kwargs['NextToken'] = page['NextToken']
                  except Exception as err:
                      errors.append(f'Firewall Manager policies, {region}: {err}')
              return policies, errors


          def scan_account(account, own_account):
              try:
                  session = session_for(account['Id'], own_account)
              except Exception as err:
                  return [], [f"{account['Name']} ({account['Id']}): cannot assume {READ_ROLE}: {err}"], []
              rows, errors = scan_web_acls(session, account)
              policies = []
              if account['Id'] == FMS_ADMIN:
                  policies, fms_errors = scan_fms_policies(session)
                  errors += fms_errors
              return rows, errors, policies


          def handler(event, context):
              own_account = boto3.session.Session().client('sts', config=CFG).get_caller_identity()['Account']
              accounts = list_accounts()
              rows, errors, policies = [], [], []
              with ThreadPoolExecutor(max_workers=8) as pool:
                  for found, errs, pols in pool.map(lambda a: scan_account(a, own_account), accounts):
                      rows += found
                      errors += errs
                      policies += pols
              rows.sort(key=lambda r: (r['account_name'], r['scope'], r['region'], r['web_acl']))
              per_account = {}
              for r in rows:
                  per_account.setdefault(f"{r['account_name']} ({r['account_id']})", []).append(
                      f"{r['web_acl']} | {r['scope']} {r['region']} | version {r['version']}")
              summary = {
                  'rule_group': RULE_GROUP,
                  'accounts_scanned': len(accounts),
                  'accounts_with_rule_group': per_account,
                  'firewall_manager_policies_with_rule_group': policies,
                  'web_acls': rows,
                  'errors': errors,
              }
              print(f'Scanned {len(accounts)} accounts. {RULE_GROUP} found in {len(per_account)} account(s), {len(rows)} web ACL(s).')
              for r in rows:
                  owner = 'Firewall Manager' if r['managed_by_firewall_manager'] else (
                      f"CloudFormation stack {r['cloudformation_stack']}" if r['cloudformation_stack'] else 'not CloudFormation')
                  print(f"- {r['account_name']} ({r['account_id']}) | {r['scope']} {r['region']} | {r['web_acl']} | "
                        f"version {r['version']} | made by: {owner} | protects: {'; '.join(r['protects']) or '-'}")
              for p in policies:
                  print(f"- Firewall Manager policy {p['policy_name']} ({p['region']}): version {p['version']}, in {p['where']}")
              for e in errors:
                  print(f'! {e}')
              return summary

Outputs:
  FunctionName:
    Value: !Ref ScannerFunction
  ScannerRoleArn:
    Description: The read-only role in every account trusts this role (StackSet parameter ScannerRoleName).
    Value: !GetAtt ScannerRole.Arn
  RunCommand:
    Description: Run the scan and save the summary to a file.
    Value: !Sub 'aws lambda invoke --region ${AWS::Region} --function-name ${ScannerFunction} --cli-read-timeout 900 bot-control-summary.json'
```

## Appendix B – `waf-botcontrol-scan-read-role-stackset.yml` (StackSet, every account)

```yaml
AWSTemplateFormatVersion: '2010-09-09'
Description: >-
  CHG0035667 - Read-only role that lets the WAF Bot Control scanner in IMS Root list web ACLs
  and Firewall Manager policies in this account. Deployed to every account by the StackSet
  waf-botcontrol-scan-read-role. Delete the StackSet when the scan is no longer needed.

Parameters:
  ScannerAccountId:
    Type: String
    Default: '390403857119'
    AllowedPattern: '^[0-9]{12}$'
    Description: Account that runs the scanner Lambda (IMS Root).
  ScannerRoleName:
    Type: String
    Default: iamr-waf-botcontrol-scanner-lambda
    Description: The scanner Lambda's execution role in that account.
  ReadRoleName:
    Type: String
    Default: iamr-waf-botcontrol-scan-read
    Description: Name of the read-only role created in this account. Must match the scanner stack.

Resources:
  ScanReadRole:
    Type: AWS::IAM::Role
    Properties:
      RoleName: !Ref ReadRoleName
      Description: Read-only access for the WAF Bot Control scanner in IMS Root (CHG0035667).
      MaxSessionDuration: 3600
      AssumeRolePolicyDocument:
        Version: '2012-10-17'
        Statement:
          - Sid: OnlyTheScannerLambda
            Effect: Allow
            Principal:
              AWS: !Sub 'arn:${AWS::Partition}:iam::${ScannerAccountId}:root'
            Action: sts:AssumeRole
            Condition:
              ArnEquals:
                aws:PrincipalArn: !Sub 'arn:${AWS::Partition}:iam::${ScannerAccountId}:role/${ScannerRoleName}'
      Policies:
        - PolicyName: waf-botcontrol-scan-read
          PolicyDocument:
            Version: '2012-10-17'
            Statement:
              - Sid: ReadWafAndFirewallManager
                Effect: Allow
                Action:
                  - wafv2:ListWebACLs
                  - wafv2:GetWebACL
                  - wafv2:ListResourcesForWebACL
                  - wafv2:ListTagsForResource
                  - cloudfront:ListDistributionsByWebACLId
                  - fms:ListPolicies
                  - fms:GetPolicy
                Resource: '*'
```

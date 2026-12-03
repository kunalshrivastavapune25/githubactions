# AWS WAF: Email alerts for AWS Managed Rules version changes

This runbook sets up email alerts for AWS Managed Rules (AMR) rule groups:

- a new version is released
- the **Default** version is about to change
- an urgent (exception) update or a rollback happens
- a version you have **pinned** is close to expiry

There are three ways to do it. Pick one:

- **Part A: Console** (click-through steps)
- **Part B: IaC** (CloudFormation YAML; all templates are pasted in this file)
- **Part C: CLI** (AWS CLI commands)

The steps follow AWS documentation (see [References](#references)). Anything that AWS documentation does not prescribe is marked **Not from AWS docs** and listed again in [Choices made in this README](#choices-made-in-this-readme-not-from-aws-docs).

Last checked against AWS documentation: 3 December 2026.

---

## Contents

1. [What you are setting up](#what-you-are-setting-up)
2. [Regions at a glance](#regions-at-a-glance)
3. [Before you start](#before-you-start)
4. [Part A: Console](#part-a-console)
5. [Part B: IaC (CloudFormation)](#part-b-iac-cloudformation)
6. [Part C: CLI](#part-c-cli)
7. [Verify and test](#verify-and-test)
8. [What each notification means](#what-each-notification-means)
9. [Remove or roll back](#remove-or-roll-back)
10. [Choices made in this README (not from AWS docs)](#choices-made-in-this-readme-not-from-aws-docs)
11. [References](#references)

---

## What you are setting up

| # | Step | Why (per AWS) | Console | IaC | CLI |
|---|------|---------------|---------|-----|-----|
| 1 | Find the AMR SNS topic ARN | One topic ARN covers every versioned AWS Managed Rules group | A1 | Lookup only (passed as a parameter) | C1 |
| 2 | Subscribe an email address to that topic | AWS announces new versions, default-version changes and urgent updates on it | A2 | Template 1 | C2 |
| 3 | Confirm the email subscription | Nothing is delivered until it is confirmed | A3 | Manual (click the email) | C3 |
| 4 | (Optional) Filter by rule group | Only receive mail for the groups you use | A4 | Template 1 parameter | C4 |
| 5 | Expiry alarm on `DaysToExpiry` | For **pinned (static)** versions: alert before the version expires | A5 | Templates 2 and 3 | C5 |
| 6 | Subscribe to the WAF guide's RSS feed | AWS: RSS feed + SNS topic = all AMR updates | A6 | Not applicable | C6 |
| 7 | (Optional) Pin a version when a Default change is announced | Delay the change until you have tested it | A7 | Template 4 | C7 |

Out of scope:

- **IP reputation rule groups** are not versioned, so they send no version notifications.
- **AWS Marketplace rule groups** have their own notifications and lifecycle. Ask the seller.

---

## Regions at a glance

| Item | Region |
|------|--------|
| AMR SNS email subscription (steps 2 to 4) | **us-east-1 only**, whatever Region your web ACLs are in |
| WAF CLI/API calls that use `--scope CLOUDFRONT` | us-east-1 |
| Expiry alarm and its SNS topic (step 5) | The web ACL's Region. For CloudFront web ACLs: **us-east-1** (CloudWatch shows WAF metrics for CloudFront only in US East (N. Virginia)) |

---

## Before you start

- An email address for the alerts. A team mailbox or distribution list is fine; see the mailing-list note in step 3.
- Know, for each rule group, whether it uses:
  - **Default**: AWS moves the version for you, after SNS notice. Steps 1 to 4 and 6 apply.
  - **A pinned static version** (for example `Version_1.5`): you move it yourself, and it eventually expires. Steps 1 to 6 apply, including the expiry alarm (step 5).
- IAM permissions. **Not from AWS docs** (typical minimum): `wafv2:DescribeManagedRuleGroup`, `wafv2:ListAvailableManagedRuleGroupVersions`, `wafv2:ListWebACLs`, `wafv2:GetWebACL`, `wafv2:UpdateWebACL` (step 7 only), `sns:Subscribe`, `sns:ConfirmSubscription`, `sns:GetSubscriptionAttributes`, `sns:SetSubscriptionAttributes`, `sns:CreateTopic`, `cloudwatch:ListMetrics`, `cloudwatch:PutMetricAlarm`, plus CloudFormation permissions for Part B.

---

## Part A: Console

### A1. Find the SNS topic ARN (AWS WAF console)

All versioned AWS Managed Rules groups use the **same** SNS topic ARN, so any one group is enough.

**Option 1: from a web ACL that already uses an AWS Managed Rules group**

1. Open the AWS WAF console: <https://console.aws.amazon.com/wafv2/homev2>
2. In the navigation pane, choose **Protection packs (web ACLs)**.
3. Open a web ACL that contains an AWS Managed Rules group.
4. Choose the **Rules** tab, select the AWS managed rule group, and choose **Edit**.
5. The rule group's details include its **Amazon SNS topic ARN**. Copy it.
6. Leave the page without saving.

**Option 2: while adding a rule group (nothing changes unless you finish the wizard)**

1. Open a web ACL, choose **Rules**, then **Add rules**, then **Add managed rule groups**.
2. Expand **AWS managed rule groups**.
3. For any group, choose **Add to protection pack (web ACL)**, then **Edit**. The details show the SNS topic ARN. Copy it.
4. Cancel without choosing **Add rules**.

### A2. Subscribe your email (Amazon SNS console, us-east-1)

1. Open the SNS console: <https://console.aws.amazon.com/sns/home>
2. In the Region selector (top right), choose **US East (N. Virginia) us-east-1**. AWS says to create this subscription only in us-east-1.
3. In the navigation pane, choose **Subscriptions**, then **Create subscription**.
4. **Topic ARN**: paste the ARN from A1.
5. **Protocol**: **Email**.
6. **Endpoint**: your email address.
7. (Optional, same screen) Expand **Subscription filter policy** and add the filter from A4.
8. Choose **Create subscription**. The status shows *Pending confirmation*.

### A3. Confirm the subscription (your inbox)

**Standard confirmation (one person's mailbox)**

1. Open the email from AWS Notifications and choose **Confirm subscription**.
2. On the page that opens, choose **Confirm Subscription**. The page then shows your subscription ID.
3. Do this within **48 hours**. Amazon SNS deletes unconfirmed subscriptions after 48 hours.

**Mailing list (AWS recommendation: require authentication to unsubscribe)**

With a distribution list, one recipient clicking "unsubscribe" in any email would stop the mail for everyone. AWS's Knowledge Center method prevents that:

1. In the confirmation email, **do not click** the link. Copy the link instead.
2. In the SNS console (us-east-1), choose **Subscriptions** and select the subscription that is *Pending confirmation*.
3. Choose **Confirm subscription**, paste the copied URL, and choose **Confirm subscription** again.
4. If the pending subscription is not listed (the topic belongs to an AWS-owned account), use the CLI method in [C3](#c3-confirm-the-subscription).

### A4. (Optional) Filter to the rule groups you use (SNS console)

AWS's sample notification carries two message attributes: `managed_rule_group` and `major_version`. Attribute-based filtering is the SNS default.

1. In the SNS console (us-east-1), choose **Subscriptions**, select your subscription, and choose **Edit**.
2. Expand **Subscription filter policy** and choose attribute-based filtering (message attributes).
3. In the **JSON editor**, paste the policy below. Edit the list to the rule groups you use.
4. Choose **Save changes**. A new or changed filter can take up to **15 minutes** to take effect.

```json
{
  "managed_rule_group": [
    "AWSManagedRulesCommonRuleSet",
    "AWSManagedRulesKnownBadInputsRuleSet",
    "AWSManagedRulesSQLiRuleSet"
  ]
}
```

**Not from AWS docs:** the policy content itself. It uses AWS's attribute name and SNS's documented filter syntax. Leave the filter off if you want every AMR notification.

### A5. Expiry alarm for pinned versions (SNS and CloudWatch consoles)

AWS says to track the `DaysToExpiry` metric and set an alarm so you have time to move to a newer version. The metric exists only for rule groups that are evaluating traffic in a web ACL.

**Region:** use the web ACL's Region. For CloudFront web ACLs, use **US East (N. Virginia)**.

#### A5a. SNS topic for the alarm emails (once per account and Region)

1. In the SNS console, choose **Topics**, then **Create topic**.
2. **Type**: **Standard**. Email subscriptions work only with standard topics.
3. **Name**: for example `waf-managed-rule-version-expiry`. Choose **Create topic**.
4. On the topic page, choose **Create subscription**. Set **Protocol** to **Email** and **Endpoint** to your address, then choose **Create subscription**.
5. Confirm it from the email, as in A3.

You can also create this topic from inside the alarm wizard in A5b instead.

#### A5b. CloudWatch alarm (one per pinned rule group and version)

1. Open the CloudWatch console in the correct Region: <https://console.aws.amazon.com/cloudwatch/>
2. Choose **Alarms**, **All alarms**, **Create alarm**, then **Select metric**.
3. Choose the **WAFV2** namespace (`AWS/WAFV2`), then the dimension group **ManagedRuleGroup, Region, Vendor, Version**. Tip: type `DaysToExpiry` in the search box.
4. Select **DaysToExpiry** for your rule group and pinned version, then choose **Select metric**.
5. Use these settings (from the AWS Security Blog example):
   - **Statistic**: Minimum
   - **Period**: 5 minutes
   - **Threshold type**: Static
   - **Whenever DaysToExpiry is**: **Lower/Equal** (`<=`) **than** `60`. The AWS blog example uses 60 days and AWS's best-practice guide uses 30. Pick the lead time your team needs to test and switch.
   - **Additional configuration**: **Datapoints to alarm** 1 out of 1. **Missing data treatment**: Treat missing data as good (not breaching threshold).
6. Choose **Next**. Under **Notification**, choose **In alarm** and select the topic from A5a. Choose **Next**.
7. Enter a name, for example `waf-AWSManagedRulesCommonRuleSet-Version_1.5-DaysToExpiry`, and a description. Choose **Next**, then **Create alarm**.

The alarm watches one version. When you move to a newer pinned version, create an alarm for the new version.

### A6. RSS feed (any feed reader)

AWS says that to receive **all** AMR updates you should subscribe to both the WAF guide's RSS feed and the SNS topic.

1. Feed URL: `https://docs.aws.amazon.com/waf/latest/developerguide/aws-waf-doc-history.rss`. This is AWS's "AWS WAF What's New" feed for the developer guide, linked from the Document history page.
2. Add the feed to your RSS reader. AWS documentation does not describe sending the feed by email.
3. AMR changelog page: <https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-changelog.html>

### A7. (Optional) When a "default version change" email arrives: pin a version

AWS sends this email at least one week before the change, and again when the change starts. To delay the change, pin the rule group to the static version the Default currently uses, **before** the change starts. AWS also says to check the new version for false positives first, and to set new rules to Count where needed.

1. In the WAF console, choose **Protection packs (web ACLs)**, open your web ACL, and choose **Rules**.
2. Select the managed rule group and choose **Edit**.
3. Open the **Version** dropdown. It shows which version the Default uses, for example `Default (using Version_1.4)`. Choose that static version, for example `Version_1.4`.
4. Choose **Save rule**.
5. The version is now pinned and will eventually expire, so add an expiry alarm for it (A5).

To follow the Default again later, repeat these steps and choose **Default** in the dropdown.

**Not from AWS docs:** if the web ACL is managed by CloudFormation, pin it in the template instead (Template 4). A console change would show up as stack drift.

---

## Part B: IaC (CloudFormation)

What stays manual even with IaC:

- Looking up the topic ARN (A1 or C1). It is passed to Template 1 as a parameter.
- Confirming each email subscription (A3 or C3).
- The RSS feed (A6).

### How to deploy any template below

Save each YAML block as a file with the name shown in its heading.

**Console**

1. Open the CloudFormation console: <https://console.aws.amazon.com/cloudformation>
2. In the top bar, choose the Region given for that template.
3. On the **Stacks** page, choose **Create stack**, then **With new resources (standard)**.
4. Choose **Choose an existing template**, then **Upload a template file**, then **Choose file**, and select the YAML file.
5. Choose **Next**.
6. Enter a **Stack name** and fill in the **Parameters**. Choose **Next**.
7. On **Configure stack options**, the defaults are fine. Choose **Next**.
8. On **Review and create**, choose **Submit**.
9. Watch the **Events** tab until the stack reaches `CREATE_COMPLETE`.

**CLI**: use the `aws cloudformation deploy` command given under each template.

### Template 1: `waf-amr-sns-email-subscription.yaml` (steps 2 and 4)

Deploy in **us-east-1**.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Email subscription to the AWS Managed Rules (AWS WAF) SNS topic for new versions,
  default-version changes and urgent updates. Deploy this stack in us-east-1:
  AWS says to create this subscription only in us-east-1.

Parameters:
  ManagedRulesTopicArn:
    Type: String
    Description: >-
      SnsTopicArn returned by "aws wafv2 describe-managed-rule-group", or the ARN
      shown on a managed rule group's Edit page in the AWS WAF console.
    AllowedPattern: "^arn:aws:sns:us-east-1:[0-9]{12}:[A-Za-z0-9_-]{1,256}$"
    ConstraintDescription: Must be an SNS topic ARN in us-east-1.
  NotificationEmail:
    Type: String
    Description: Address that receives the notifications (for example a team mailbox).
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
    ConstraintDescription: Must be an email address.
  FilterRuleGroups:
    Type: CommaDelimitedList
    Default: ""
    Description: >-
      Optional. Comma-separated rule group names to receive, with no spaces
      (for example AWSManagedRulesCommonRuleSet,AWSManagedRulesSQLiRuleSet).
      Leave empty to receive every AWS Managed Rules notification.

Conditions:
  HasFilter: !Not [!Equals [!Join ["", !Ref FilterRuleGroups], ""]]

Resources:
  ManagedRulesEmailSubscription:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !Ref ManagedRulesTopicArn
      Region: us-east-1
      Protocol: email
      Endpoint: !Ref NotificationEmail
      # Attribute-based filtering (the SNS default) on the managed_rule_group
      # message attribute that AWS includes in these notifications.
      FilterPolicy: !If
        - HasFilter
        - managed_rule_group: !Ref FilterRuleGroups
        - !Ref AWS::NoValue

Outputs:
  SubscriptionArn:
    Description: Email subscription ARN. Confirm it from the email AWS sends.
    Value: !Ref ManagedRulesEmailSubscription
```

Deploy with the CLI:

```bash
aws cloudformation deploy \
  --region us-east-1 \
  --stack-name waf-amr-sns-email-subscription \
  --template-file waf-amr-sns-email-subscription.yaml \
  --parameter-overrides \
      ManagedRulesTopicArn="<SnsTopicArn from step 1>" \
      NotificationEmail="team@example.com" \
      FilterRuleGroups="AWSManagedRulesCommonRuleSet,AWSManagedRulesSQLiRuleSet"
# Leave out FilterRuleGroups to receive every AMR notification.
```

After deploying:

- The stack completes before anyone confirms. The subscription stays *Pending confirmation* until the email is confirmed (A3 or C3). Per the AWS::SNS::Subscription documentation, the endpoint owner must confirm the subscription.
- **Not from AWS docs:** if this resource fails with an authorization error, create this one subscription with A2 or C2 (AWS's documented method). The other templates are not affected.

### Template 2: `waf-amr-expiry-alarm-topic.yaml` (step 5a)

Deploy in the web ACL's Region (CloudFront web ACLs: **us-east-1**). Deploy it once per account and Region.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  Standard SNS topic plus an email subscription for AWS WAF DaysToExpiry alarms.
  Deploy in the web ACL's Region (us-east-1 for CloudFront web ACLs).

Parameters:
  AlarmEmail:
    Type: String
    Description: Address that receives the expiry alarms.
    AllowedPattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"
    ConstraintDescription: Must be an email address.
  TopicName:
    Type: String
    Default: waf-managed-rule-version-expiry
    AllowedPattern: "^[A-Za-z0-9_-]{1,256}$"
    Description: Name of the SNS topic for the alarm emails.

Resources:
  ExpiryAlarmTopic:
    Type: AWS::SNS::Topic          # Standard topic (email needs a standard topic)
    Properties:
      TopicName: !Ref TopicName

  # Separate subscription resource. A subscription declared inside
  # AWS::SNS::Topic is not deleted when the topic is deleted.
  ExpiryAlarmEmailSubscription:
    Type: AWS::SNS::Subscription
    Properties:
      TopicArn: !Ref ExpiryAlarmTopic
      Protocol: email
      Endpoint: !Ref AlarmEmail

Outputs:
  AlarmTopicArn:
    Description: Use this as AlarmTopicArn in Template 3.
    Value: !Ref ExpiryAlarmTopic
    Export:
      Name: !Sub "${AWS::StackName}-AlarmTopicArn"
```

Deploy with the CLI:

```bash
REGION="us-east-1"   # the web ACL's Region (CloudFront web ACLs: us-east-1)

aws cloudformation deploy \
  --region "$REGION" \
  --stack-name waf-amr-expiry-alarm-topic \
  --template-file waf-amr-expiry-alarm-topic.yaml \
  --parameter-overrides AlarmEmail="team@example.com"

# Topic ARN for Template 3
aws cloudformation describe-stacks --region "$REGION" \
  --stack-name waf-amr-expiry-alarm-topic \
  --query "Stacks[0].Outputs[?OutputKey=='AlarmTopicArn'].OutputValue" --output text
```

Then confirm the email (as in A3).

### Template 3: `waf-amr-days-to-expiry-alarm.yaml` (step 5b)

Deploy in the same Region as Template 2. Deploy one stack per pinned rule group and version.

First get the exact dimension values. The alarm only works if its dimensions match the metric exactly.

```bash
aws cloudwatch list-metrics --region "$REGION" --namespace AWS/WAFV2 --metric-name DaysToExpiry
```

Map the dimensions from that output to the template parameters:

| `list-metrics` dimension | Template 3 parameter |
|---|---|
| `ManagedRuleGroup` | `RuleGroupName` |
| `Vendor` | `VendorName` |
| `Version` | `RuleGroupVersion` |
| `Region` | `RegionDimension` (leave empty only if no `Region` dimension is shown) |
| `WebACL` (only if shown) | `WebACLDimension` (otherwise leave empty) |

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  CloudWatch alarm on the AWS WAF DaysToExpiry metric for one managed rule group
  pinned to a static version. Deploy in the web ACL's Region (us-east-1 for
  CloudFront web ACLs). Copy dimension values exactly as
  "aws cloudwatch list-metrics --namespace AWS/WAFV2 --metric-name DaysToExpiry" shows them.

Parameters:
  AlarmTopicArn:
    Type: String
    Description: SNS topic ARN for alarm emails (output AlarmTopicArn of Template 2).
  RuleGroupName:
    Type: String
    Default: AWSManagedRulesCommonRuleSet
    Description: Value of the ManagedRuleGroup dimension.
  VendorName:
    Type: String
    Default: AWS
    Description: Value of the Vendor dimension.
  RuleGroupVersion:
    Type: String
    Description: Value of the Version dimension, which is the pinned static version (for example Version_1.5).
  RegionDimension:
    Type: String
    Default: ""
    Description: Value of the Region dimension exactly as list-metrics shows it. Leave empty only if list-metrics shows no Region dimension.
  WebACLDimension:
    Type: String
    Default: ""
    Description: Only if list-metrics shows a WebACL dimension for this metric. Otherwise leave empty.
  ThresholdDays:
    Type: Number
    Default: 60
    MinValue: 1
    Description: >-
      Alarm when DaysToExpiry is less than or equal to this many days. 60 is the
      AWS Security Blog example; the AWS Security Services Best Practices guide
      example is 30.

Conditions:
  HasRegionDimension: !Not [!Equals [!Ref RegionDimension, ""]]
  HasWebACLDimension: !Not [!Equals [!Ref WebACLDimension, ""]]

Resources:
  DaysToExpiryAlarm:
    Type: AWS::CloudWatch::Alarm
    Properties:
      AlarmName: !If
        - HasWebACLDimension
        - !Sub "waf-${WebACLDimension}-${RuleGroupName}-${RuleGroupVersion}-DaysToExpiry"
        - !Sub "waf-${RuleGroupName}-${RuleGroupVersion}-DaysToExpiry"
      AlarmDescription: !Sub >-
        AWS WAF managed rule group ${VendorName}/${RuleGroupName} ${RuleGroupVersion}
        expires in ${ThresholdDays} days or less. Test and move to a newer version
        before it expires (an expired version is switched to the Default version and
        blocks web ACL updates until you change it).
      Namespace: AWS/WAFV2
      MetricName: DaysToExpiry
      Dimensions:
        - !If
          - HasRegionDimension
          - Name: Region
            Value: !Ref RegionDimension
          - !Ref AWS::NoValue
        - !If
          - HasWebACLDimension
          - Name: WebACL
            Value: !Ref WebACLDimension
          - !Ref AWS::NoValue
        - Name: ManagedRuleGroup
          Value: !Ref RuleGroupName
        - Name: Vendor
          Value: !Ref VendorName
        - Name: Version
          Value: !Ref RuleGroupVersion
      # Settings from the AWS Security Blog example for DaysToExpiry alarms
      Statistic: Minimum
      Period: 300
      EvaluationPeriods: 1
      DatapointsToAlarm: 1
      Threshold: !Ref ThresholdDays
      ComparisonOperator: LessThanOrEqualToThreshold
      TreatMissingData: notBreaching
      AlarmActions:
        - !Ref AlarmTopicArn

Outputs:
  AlarmName:
    Value: !Ref DaysToExpiryAlarm
```

Deploy with the CLI:

```bash
aws cloudformation deploy \
  --region "$REGION" \
  --stack-name waf-amr-expiry-AWSManagedRulesCommonRuleSet \
  --template-file waf-amr-days-to-expiry-alarm.yaml \
  --parameter-overrides \
      AlarmTopicArn="<AlarmTopicArn output of Template 2>" \
      RuleGroupName="AWSManagedRulesCommonRuleSet" \
      VendorName="AWS" \
      RuleGroupVersion="Version_1.5" \
      RegionDimension="<Region value from list-metrics>" \
      ThresholdDays=60
```

When you move to a newer pinned version, update `RuleGroupVersion` on the same stack. CloudFormation then replaces the alarm with one for the new version.

### Template 4: `waf-webacl-pin-version-example.yaml` (step 7)

This is an **example**. Copy the `CommonRuleSetVersion` parameter, the `PinCommonRuleSet` condition and the `Version:` line into **your own** web ACL template. If you deploy this file as it is, it creates a separate web ACL that is not associated with any resource.

The `Version` property works like this, per the CloudFormation reference for `ManagedRuleGroupStatement`:

- **Set**: the version is fixed until you change it.
- **Not set**: AWS WAF uses the vendor's Default version and follows it when the vendor updates the Default.

```yaml
AWSTemplateFormatVersion: "2010-09-09"
Description: >-
  EXAMPLE ONLY. Shows how to pin (or un-pin) an AWS Managed Rules group version in
  AWS::WAFv2::WebACL. Merge the CommonRuleSetVersion parameter, PinCommonRuleSet
  condition and Version line into your own web ACL template.

Parameters:
  WebACLName:
    Type: String
    Default: example-amr-version-pinning
  WebACLScope:
    Type: String
    AllowedValues: [REGIONAL, CLOUDFRONT]
    Default: REGIONAL
    Description: CLOUDFRONT web ACLs must be deployed in us-east-1.
  CommonRuleSetVersion:
    Type: String
    Default: ""
    Description: >-
      Empty = follow AWS's Default version (AWS sends SNS notice before it moves).
      A static version such as Version_1.5 = pinned (add a DaysToExpiry alarm for it).

Conditions:
  PinCommonRuleSet: !Not [!Equals [!Ref CommonRuleSetVersion, ""]]

Resources:
  ExampleWebACL:
    Type: AWS::WAFv2::WebACL
    Properties:
      Name: !Ref WebACLName
      Scope: !Ref WebACLScope
      DefaultAction:
        Allow: {}
      VisibilityConfig:
        SampledRequestsEnabled: true
        CloudWatchMetricsEnabled: true
        MetricName: !Ref WebACLName
      Rules:
        - Name: AWS-AWSManagedRulesCommonRuleSet
          Priority: 0
          OverrideAction:
            None: {}
          Statement:
            ManagedRuleGroupStatement:
              VendorName: AWS
              Name: AWSManagedRulesCommonRuleSet
              # Pinned when CommonRuleSetVersion is set; follows Default when empty.
              Version: !If [PinCommonRuleSet, !Ref CommonRuleSetVersion, !Ref AWS::NoValue]
          VisibilityConfig:
            SampledRequestsEnabled: true
            CloudWatchMetricsEnabled: true
            MetricName: AWS-AWSManagedRulesCommonRuleSet
```

Find the version the Default uses right now (this is the value to pin to):

```bash
# REGIONAL scope: use the web ACL's Region. CLOUDFRONT scope: must use us-east-1.
aws wafv2 list-available-managed-rule-group-versions \
  --region "$REGION" --scope REGIONAL \
  --vendor-name AWS --name AWSManagedRulesCommonRuleSet \
  --query CurrentDefaultVersion --output text
```

Then update **your** web ACL stack with `CommonRuleSetVersion=<that version>`, **before** the announced Default change starts. To follow the Default again, set it back to an empty value.

---

## Part C: CLI

The commands use bash syntax, which works in AWS CloudShell. Set these first:

```bash
EMAIL="team@example.com"
RG_NAME="AWSManagedRulesCommonRuleSet"   # any AWS managed group works for C1
```

### C1. Find the SNS topic ARN

AWS documents this command:

```bash
aws wafv2 describe-managed-rule-group --scope=<CLOUDFRONT|REGIONAL> --vendor-name <vendor> --name <managedrule_name>
```

The same command filled in, returning just the ARN:

```bash
TOPIC_ARN=$(aws wafv2 describe-managed-rule-group \
  --scope REGIONAL --vendor-name AWS --name "$RG_NAME" \
  --region us-east-1 --query SnsTopicArn --output text)
echo "$TOPIC_ARN"
# With --scope CLOUDFRONT you must use --region us-east-1.
```

### C2. Subscribe your email (us-east-1)

Without a filter:

```bash
aws sns subscribe --region us-east-1 \
  --topic-arn "$TOPIC_ARN" \
  --protocol email \
  --notification-endpoint "$EMAIL" \
  --return-subscription-arn
```

With a filter set at creation (optional; see C4):

```bash
aws sns subscribe --region us-east-1 \
  --topic-arn "$TOPIC_ARN" \
  --protocol email \
  --notification-endpoint "$EMAIL" \
  --return-subscription-arn \
  --attributes '{"FilterPolicy":"{\"managed_rule_group\":[\"AWSManagedRulesCommonRuleSet\",\"AWSManagedRulesSQLiRuleSet\"]}"}'
```

Save the subscription ARN from the output:

```bash
SUB_ARN="<SubscriptionArn from the output>"
```

### C3. Confirm the subscription

**Standard:** click **Confirm subscription** in the AWS email within 48 hours.

**Mailing list (AWS Knowledge Center method: require authentication to unsubscribe):**

1. Copy the link from the confirmation email **without clicking it**.
2. Paste it into a text editor and join any line breaks.
3. The token is the text between `Token=` and `&Endpoint=`. Then run:

```bash
aws sns confirm-subscription --region us-east-1 \
  --topic-arn "$TOPIC_ARN" \
  --token "<TOKEN>" \
  --authenticate-on-unsubscribe true
```

Check the status. `PendingConfirmation` should be `false`. `ConfirmationWasAuthenticated` is `true` if you used the method above.

```bash
aws sns get-subscription-attributes --region us-east-1 \
  --subscription-arn "$SUB_ARN" \
  --query "Attributes.[PendingConfirmation,ConfirmationWasAuthenticated]"
```

### C4. (Optional) Add or change the filter later

```bash
aws sns set-subscription-attributes --region us-east-1 \
  --subscription-arn "$SUB_ARN" \
  --attribute-name FilterPolicy \
  --attribute-value '{"managed_rule_group":["AWSManagedRulesCommonRuleSet","AWSManagedRulesSQLiRuleSet"]}'

# Check it
aws sns get-subscription-attributes --region us-east-1 \
  --subscription-arn "$SUB_ARN" --query Attributes.FilterPolicy

# Remove the filter (receive everything again)
aws sns set-subscription-attributes --region us-east-1 \
  --subscription-arn "$SUB_ARN" \
  --attribute-name FilterPolicy --attribute-value "{}"
```

A new or changed filter can take up to 15 minutes to take effect.

### C5. Expiry alarm for pinned versions

```bash
REGION="us-east-1"   # the web ACL's Region (CloudFront web ACLs: us-east-1)

# 5.1 Exact dimension values of your DaysToExpiry metric
aws cloudwatch list-metrics --region "$REGION" \
  --namespace AWS/WAFV2 --metric-name DaysToExpiry

# 5.2 Standard SNS topic for alarm emails, plus an email subscription (confirm it from the email)
ALARM_TOPIC_ARN=$(aws sns create-topic --region "$REGION" \
  --name waf-managed-rule-version-expiry --query TopicArn --output text)
aws sns subscribe --region "$REGION" \
  --topic-arn "$ALARM_TOPIC_ARN" --protocol email --notification-endpoint "$EMAIL"

# 5.3 Alarm: settings from the AWS Security Blog example; dimensions from 5.1
aws cloudwatch put-metric-alarm --region "$REGION" \
  --alarm-name "waf-AWSManagedRulesCommonRuleSet-Version_1.5-DaysToExpiry" \
  --alarm-description "AWS WAF managed rule group version expires soon. Test and move to a newer version." \
  --namespace AWS/WAFV2 --metric-name DaysToExpiry \
  --dimensions Name=Region,Value="<Region value from 5.1>" \
               Name=ManagedRuleGroup,Value=AWSManagedRulesCommonRuleSet \
               Name=Vendor,Value=AWS \
               Name=Version,Value=Version_1.5 \
  --statistic Minimum --period 300 \
  --evaluation-periods 1 --datapoints-to-alarm 1 \
  --threshold 60 --comparison-operator LessThanOrEqualToThreshold \
  --treat-missing-data notBreaching \
  --alarm-actions "$ALARM_TOPIC_ARN"
```

`--dimensions` must match 5.1 exactly:

- Add `Name=WebACL,Value=...` if 5.1 shows a `WebACL` dimension.
- Drop `Region` if 5.1 does not show it.

### C6. RSS feed

There is nothing to configure with the CLI. Add the feed URL from A6 to your RSS reader. To check that the feed responds:

```bash
curl -s https://docs.aws.amazon.com/waf/latest/developerguide/aws-waf-doc-history.rss | head -n 20
```

### C7. (Optional) Pin a version when a Default change is announced

AWS documents `UpdateWebACL` as **completely replacing** the web ACL's mutable settings. The documented flow is: get the web ACL, change it, then send the **complete** specification back with the lock token.

```bash
REGION="us-east-1"; SCOPE="REGIONAL"   # CloudFront: SCOPE="CLOUDFRONT", REGION="us-east-1"
RG_NAME="AWSManagedRulesCommonRuleSet"

# 7.1 Which static version does the Default use right now?
aws wafv2 list-available-managed-rule-group-versions --region "$REGION" --scope "$SCOPE" \
  --vendor-name AWS --name "$RG_NAME" --query CurrentDefaultVersion --output text
PIN_VERSION="<value from 7.1, for example Version_1.4>"

# 7.2 Find the web ACL, then save its current specification and lock token
aws wafv2 list-web-acls --region "$REGION" --scope "$SCOPE" \
  --query "WebACLs[].[Name,Id]" --output table
WEBACL_NAME="<name>"; WEBACL_ID="<id>"
aws wafv2 get-web-acl --region "$REGION" --scope "$SCOPE" \
  --name "$WEBACL_NAME" --id "$WEBACL_ID" > current.json

# 7.3 Build the complete update input. Read-only fields are removed and Version is set
#     on the matching rule. Requires jq. (Helper script: not from AWS docs.)
jq --arg scope "$SCOPE" --arg rg "$RG_NAME" --arg ver "$PIN_VERSION" '
  (.WebACL
     | del(.ARN, .Capacity, .LabelNamespace, .ManagedByFirewallManager,
           .PreProcessFirewallManagerRuleGroups, .PostProcessFirewallManagerRuleGroups,
           .RetrofittedByFirewallManager))
  + {Scope: $scope, LockToken: .LockToken}
  | .Rules |= map(
      if .Statement.ManagedRuleGroupStatement.Name == $rg
      then .Statement.ManagedRuleGroupStatement.Version = $ver
      else . end)
' current.json > update.json

# 7.4 Review update.json: only the Version line should differ from current.json. Then apply:
aws wafv2 update-web-acl --region "$REGION" --cli-input-json file://update.json
```

If something goes wrong:

- **"Unknown parameter"**: remove that read-only field from `update.json` and run 7.4 again.
- **`WAFOptimisticLockException`**: someone changed the web ACL in the meantime. Run 7.2 to 7.4 again.
- Afterwards, add an expiry alarm for the pinned version (C5).

**To follow the Default again (un-pin)**, run 7.2, then this variant of 7.3 (it deletes `Version` instead of setting it), then 7.4:

```bash
jq --arg scope "$SCOPE" --arg rg "$RG_NAME" '
  (.WebACL
     | del(.ARN, .Capacity, .LabelNamespace, .ManagedByFirewallManager,
           .PreProcessFirewallManagerRuleGroups, .PostProcessFirewallManagerRuleGroups,
           .RetrofittedByFirewallManager))
  + {Scope: $scope, LockToken: .LockToken}
  | .Rules |= map(
      if .Statement.ManagedRuleGroupStatement.Name == $rg
      then del(.Statement.ManagedRuleGroupStatement.Version)
      else . end)
' current.json > update.json
```

---

## Verify and test

| Check | Console | CLI |
|---|---|---|
| AMR subscription is confirmed | SNS (us-east-1), **Subscriptions**: Status = *Confirmed* | `aws sns get-subscription-attributes --region us-east-1 --subscription-arn "$SUB_ARN" --query Attributes.PendingConfirmation` returns `"false"` |
| Filter is applied | SNS, **Subscriptions**, open the subscription: **Subscription filter policy** | `... --query Attributes.FilterPolicy` |
| Alarm topic delivers email | SNS, **Topics**, alarm topic, **Publish message** | `aws sns publish --region "$REGION" --topic-arn "$ALARM_TOPIC_ARN" --subject "Test - WAF expiry alerts" --message "Test message"` |
| Alarm sends email | (CLI only) | `aws cloudwatch set-alarm-state --region "$REGION" --alarm-name "<alarm name>" --state-value ALARM --state-reason "Testing notification"`. CloudWatch returns the alarm to its real state at the next evaluation. |
| Alarm sees data | CloudWatch, **Alarms**: state *OK* (not *Insufficient data*) | `aws cloudwatch describe-alarms --region "$REGION" --alarm-names "<alarm name>" --query "MetricAlarms[0].StateValue"` |

**Not from AWS docs:** you cannot publish a test message to AWS's AMR topic, because AWS owns it. The first real AWS notification is your end-to-end test.

---

## What each notification means

All versioned AMR groups use the one topic. Each notification includes `Subject`, `Message` and `MessageAttributes`. AWS's sample attributes are `managed_rule_group` and `major_version`. AWS's sample subject is "New version available for rule group AWSManagedRulesCommonRuleSet".

| Event | When the email arrives | What to do |
|---|---|---|
| **Release candidate (RC) started** | One email at the start, with an estimated testing time (usually about a week). **No email when it ends.** | Affects only Default users. RC rules are Count-only (named `*_RC_COUNT`), so traffic handling does not change. Optionally watch their metrics. An active RC shows as `_PLUS_RC_COUNT` in the Default version name. |
| **New static version** | Once the deployment completes | Review it. If you pin versions, test and plan the upgrade. The AMR changelog is updated as well. |
| **Default version change** | At least **one week** before, and again on the day it starts. Includes the target version, the date and the schedule for each Region. | If you want to delay it, pin **before** it starts (A7, Template 4 or C7). Review for false positives and use Count for new rules where needed. |
| **Exception (urgent) deployment** | As early as AWS can, and again at the start. Includes the rule group, the change and the date. | Review urgently. |
| **Default rollback** | One email when the rollback happens (no schedule by Region) | For information. AWS then speeds up the expiry of the faulty version and the release of a fixed one. |
| **Bot Control `LATEST`** | No separate email | The new-static-version email means a web ACL using `LATEST` is already on that version. |
| **Version expiry** (pinned versions) | No SNS email described for this in the WAF guide. Use the `DaysToExpiry` alarm (step 5). | When a pinned AWS version expires, it is moved to the Default version. Web ACL updates are blocked until you pick a current version or remove the group. |

---

## Remove or roll back

- **AMR email subscription**
  - Console: SNS (us-east-1), **Subscriptions**, select it, **Delete**.
  - CLI: `aws sns unsubscribe --region us-east-1 --subscription-arn "$SUB_ARN"`
  - IaC: delete the Template 1 stack.
- **Alarm and topic**
  - Delete the alarm in CloudWatch and the topic in SNS.
  - IaC: delete the Template 3 stacks, then the Template 2 stack.
- **Stop pinning (follow the Default again)**
  - Console: **Version** dropdown, choose **Default**, **Save rule**.
  - IaC: set `CommonRuleSetVersion` to empty.
  - CLI: the "un-pin" variant at the end of C7.

Example stack deletion:

```bash
aws cloudformation delete-stack --region us-east-1 --stack-name waf-amr-sns-email-subscription
```

---

## Choices made in this README (not from AWS docs)

1. **Filter policy content** (A4, C2, C4 and Template 1). It is built from AWS's attribute name (`managed_rule_group`) and SNS's documented filter syntax.
2. **Alarm settings.** AWS's WAF guide says to alarm on `DaysToExpiry` but does not give values. This README uses the **AWS Security Blog** example (December 2021): Minimum, 5 minutes, Lower/Equal, 1 of 1 data points, missing data treated as not breaching, threshold 60 days. AWS's best-practice guide uses 30 days. The blog is from 2021, so console labels may differ slightly.
3. **Dimensions.** The AWS WAF guide and the AWS blog list `Region, ManagedRuleGroup, Vendor, Version`. AWS's best-practice guide mentions `WebACL`. Template 3 therefore takes whatever `list-metrics` shows.
4. **Names**: the topic, stack, alarm and parameter names.
5. **Template guards**: the `AllowedPattern` checks, the `Region: us-east-1` setting on the Template 1 subscription, and the separate `AWS::SNS::Subscription` in Template 2.
6. **CLI conveniences**: `--query`, `--output`, the bash variables, and the `jq` helper in C7.
7. **The IAM permission list** in "Before you start".
8. **Fallback advice**: if CloudFormation cannot create the subscription to AWS's topic, use the console or CLI for that one subscription.
9. **Drift advice**: if the web ACL is managed by IaC, pin the version in the template rather than in the console or CLI.

---

## References

**AWS WAF Developer Guide**

- Getting notified of new versions and updates (SNS topic, us-east-1, finding the ARN): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-sns-topic.html>
- Deployment notifications (contents of the SNS messages; RSS + SNS): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-notifications.html>
- Release candidate deployments: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-release-candidate.html>
- Static version deployments: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-static-version.html>
- Default version deployments: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-default-version.html>
- Exception deployments: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-exceptions.html>
- Default deployment rollbacks: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-default-rollbacks.html>
- LATEST version updates: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-deployments-latest-version.html>
- Tracking version expiration (`DaysToExpiry`): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups-expiration.html>
- Version expiration: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-versioning-expiration.html>
- Best practices for handling managed rule group versions: <https://docs.aws.amazon.com/waf/latest/developerguide/waf-managed-rule-groups-best-practice.html>
- Working with managed rule groups (console Edit, Version setting): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-using-managed-rule-groups.html>
- Viewing metrics (CloudFront metrics only in US East (N. Virginia)): <https://docs.aws.amazon.com/waf/latest/developerguide/web-acl-testing-view-metrics.html>
- AWS WAF metrics and dimensions (`AWS/WAFV2`): <https://docs.aws.amazon.com/waf/latest/developerguide/waf-metrics.html>
- Document history (RSS feed): <https://docs.aws.amazon.com/waf/latest/developerguide/doc-history.html>
- AWS Managed Rules changelog: <https://docs.aws.amazon.com/waf/latest/developerguide/aws-managed-rule-groups-changelog.html>

**AWS WAF API reference**

- DescribeManagedRuleGroup (`SnsTopicArn`): <https://docs.aws.amazon.com/waf/latest/APIReference/API_DescribeManagedRuleGroup.html>
- ListAvailableManagedRuleGroupVersions (`CurrentDefaultVersion`): <https://docs.aws.amazon.com/waf/latest/APIReference/API_ListAvailableManagedRuleGroupVersions.html>
- UpdateWebACL (replaces the full specification; lock token): <https://docs.aws.amazon.com/waf/latest/APIReference/API_UpdateWebACL.html>

**Amazon SNS**

- Email subscription setup and management: <https://docs.aws.amazon.com/sns/latest/dg/sns-email-notifications.html>
- Subscription filter policies: <https://docs.aws.amazon.com/sns/latest/dg/sns-subscription-filter-policies.html>
- Applying a subscription filter policy: <https://docs.aws.amazon.com/sns/latest/dg/message-filtering-apply.html>
- Knowledge Center: prevent "unsubscribe all" for mailing lists: <https://aws.amazon.com/premiumsupport/knowledge-center/prevent-unsubscribe-all-sns-topic/>

**Amazon CloudWatch**

- Create an alarm based on a static threshold: <https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/ConsoleAlarms.html>

**AWS CloudFormation**

- Create a stack from the console: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stack.html>
- AWS::SNS::Subscription: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-resource-sns-subscription.html>
- AWS::CloudWatch::Alarm: <https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/aws-resource-cloudwatch-alarm.html>
- AWS::WAFv2::WebACL ManagedRuleGroupStatement (`Version`): <https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-wafv2-webacl-managedrulegroupstatement.html>
- Knowledge Center: cross-account and cross-Region SNS subscriptions in CloudFormation: <https://repost.aws/knowledge-center/sqs-sns-subscribe-cloudformation>

**Other AWS guidance**

- AWS Security Blog: How to customize behavior of AWS Managed Rules for AWS WAF (DaysToExpiry alarm example): <https://aws.amazon.com/blogs/security/how-to-customize-behavior-of-aws-managed-rules-for-aws-waf/>
- AWS Security Services Best Practices: AWS Managed Rules (versioning, expiry alarm): <https://aws.github.io/aws-security-services-best-practices/guides/waf/aws-managed-rules/docs/>

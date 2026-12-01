# CHG0035667 – my IaC tasks (quick version)

**Goal:** email alerts from AWS about managed rule changes, plus an alarm 60 days before the pinned Bot Control version expires. Harshvardhan pins the version. I hand him the list and take his confirmation.

- **Mailbox:** `IMS_AWS_Accounts@tescoinsurance.com` (from the client, RITM0019743). Update the CR's Phase 1 wording to this address.
- **Bot Control is assumed in:** NetworkServices PRD, PPE and DEV. Step 1 confirms this.
- **Change restriction until 4 Dec**, unless the CR is expedited or an emergency change.
- **Templates:** `CHG0035667_templates.zip` already has our repo's folder layout. The long version with console and CLI steps is in `reference/`.

| Step | Account | Region | What |
|---|---|---|---|
| 1 | IMS Root | us-east-1 | Scanner + StackSet, run the scan |
| 2 | Infrastructure-PRD-SecurityInfra | us-east-1 | Email alerts from AWS (one for all accounts) |
| 3–5 | Infrastructure-PRD / PPE / DEV-NetworkServices | us-east-1 | Expiry alarm |
| 6 | – | – | Hand-off to Harshvardhan, get his confirmation |
| 7 | – | – | Re-scan, sync Git, update the runbook |

---

## 1. IMS Root – find where Bot Control is used (read-only, before the window)

Files: `ims-root/`

```bash
# 1.1 Scanner (Lambda + role)
aws cloudformation deploy --region us-east-1 --stack-name waf-botcontrol-scanner \
  --template-file waf-botcontrol-scanner-template.yml --capabilities CAPABILITY_NAMED_IAM

# 1.2 Read-only role in every account (StackSet)
ROOT_OU=$(aws organizations list-roots --query 'Roots[0].Id' --output text)
aws cloudformation create-stack-set --region us-east-1 --stack-set-name waf-botcontrol-scan-read-role \
  --template-body file://waf-botcontrol-scan-read-role-stackset.yml --permission-model SERVICE_MANAGED \
  --auto-deployment Enabled=true,RetainStacksOnAccountRemoval=false --capabilities CAPABILITY_NAMED_IAM
aws cloudformation create-stack-instances --region us-east-1 --stack-set-name waf-botcontrol-scan-read-role \
  --deployment-targets OrganizationalUnitIds=$ROOT_OU --regions us-east-1 \
  --operation-preferences MaxConcurrentPercentage=100,FailureTolerancePercentage=100

# 1.3 Run the scan (after the StackSet instances show SUCCEEDED)
aws lambda invoke --region us-east-1 --function-name waf-botcontrol-scanner \
  --cli-read-timeout 900 before.json && python3 -m json.tool before.json
```

- **Read** `accounts_with_rule_group`: the accounts, web ACLs and versions. This is Harshvardhan's list. Save the file in the CR as the "before" evidence.
- **"cannot assume"** in `errors` means the read role is missing in that account. Check its StackSet instance.
- **Not the management account?** Create the StackSet from the management account (or add `--call-as DELEGATED_ADMIN`). Fill the scanner's `AccountIds` parameter if it can't list accounts.

---

## 2. Infrastructure-PRD-SecurityInfra – email alerts from AWS

Files: `cloudformation/production/security-Infra/waf/managed-rule-notifications/`

1. Get AWS's topic ARN and put it in `params.json`:

   ```bash
   aws wafv2 describe-managed-rule-group --scope CLOUDFRONT --region us-east-1 \
     --vendor-name AWS --name AWSManagedRulesBotControlRuleSet --query SnsTopicArn --output text
   ```

2. Raise a PR, merge, then run the pipeline:
   - **folderPath:** `production/security-Infra/waf/managed-rule-notifications`
   - **stackName:** `ims-security-infra-waf-managedrule-notifications-useast1`
   - **account:** `Infrastructure-PRD-SecurityInfra`
   - **AWS_REGION:** `us-east-1`
   - **deploy:** `no`
3. The change set should show **1 Add** (`AWS::SNS::Subscription`). Execute it.
4. The mailbox owner clicks **Confirm subscription**.

---

## 3–5. NetworkServices PRD, PPE, DEV – expiry alarm

Files: `cloudformation/production/network/waf/managed-rule-expiry-alarm/`. For PPE and DEV, copy the same two files into your PPE and DEV folders.

| Step | account | stackName | folderPath |
|---|---|---|---|
| 3 | `Infrastructure-PRD-NetworkServices` | `ims-net-ser-prd-waf-managedrule-expiry-alarm-useast1` | `production/network/waf/managed-rule-expiry-alarm` |
| 4 | `Infrastructure-PPE-NetworkServices` | `ims-net-ser-ppe-waf-managedrule-expiry-alarm-useast1` | `<PPE folder>/network/waf/managed-rule-expiry-alarm` |
| 5 | `Infrastructure-DEV-NetworkServices` | `ims-net-ser-dev-waf-managedrule-expiry-alarm-useast1` | `<DEV folder>/network/waf/managed-rule-expiry-alarm` |

For each row:

1. Run the pipeline with **AWS_REGION** `us-east-1` and **deploy** `no`.
2. The change set should show **3 Adds** (SNS topic, subscription, alarm). Execute it.
3. The mailbox owner clicks **Confirm subscription**.
4. Test that the email arrives:

   ```bash
   aws cloudwatch set-alarm-state --region us-east-1 \
     --alarm-name waf-AWSManagedRulesBotControlRuleSet-days-to-expiry \
     --state-value ALARM --state-reason "CHG0035667 test"
   ```

`params.json` uses `AlarmStyle = AnyVersion`: one alarm that watches every Bot Control version, so it needs no change after upgrades. `PerVersion` is AWS's one-alarm-per-version way.

---

## 6. Hand-off to Harshvardhan

- **Send him** the account, the web ACL or Firewall Manager policy, and today's version for each row of `accounts_with_rule_group`.
- **Ask him to reply with** the static version he pinned (not Default, not LATEST), where he changed it, and the date and time.
- **If the scan shows a web ACL was made by a CloudFormation stack:** a console change there is drift, and the next deployment can undo it. Change that stack's template instead (step 7).

---

## 7. After his confirmation

1. **Re-run the scan** into `after.json`. No row should show `Default`. Save it in the CR as the "after" evidence.
2. **Sync Git:**
   - **Firewall Manager policy:** in the Bot Control entry, set `"versionEnabled": true` and `"version": "Version_X.0"`.
   - **Web ACL template:** under `ManagedRuleGroupStatement`, add `Version: Version_X.0`.
3. **Runbook:** when an AWS email arrives or the alarm fires:
   - read the changelog;
   - raise a CR;
   - test in non-production in Count mode;
   - get sign-off;
   - switch production;
   - re-scan and sync Git.

   Never choose Default or LATEST, and never let the version expire.

---

## Where each task comes from

- **CR and AWS:**
  - SNS subscription (the client asks for this too)
  - email alerts
  - `DaysToExpiry` alarm: 60 days or less, 5-minute period
  - pinning a static version *
  - testing in non-production in Count mode *
  - runbook and upgrade process
- **Only the CR:**
  - payment and business-flow checks *
  - business sign-off *
  - functional tests (login, payments, APIs, application health)
  - technical checks
  - "test notification": this isn't possible on AWS's topic, so reword it to "subscription Confirmed"
  - maintenance window, timings and rollback
- **Only AWS:**
  - alarm statistic **Minimum**, with missing data treated as good
  - read the changelog for each version
  - keep the version current
  - keep the alerts after pinning
  - never let a version expire: it switches to Default, and web ACL edits are blocked
  - never choose LATEST
  - side-by-side version test *
  - IaC for upgrades
  - optional extras (alert-routing Lambda, Firewall Manager and Shield SNS, Security Hub, GuardDuty, Inspector, dashboards). These need a separate CR.
- **Added by me:**
  - the org-wide scan
  - the one-alarm-for-any-version option
  - the alarm email test
  - syncing Git straight after the pin

\* Harshvardhan's part. I only confirm.

## Must-know

- The alarm goes in the **web ACL's account** (not SecurityInfra). Use us-east-1 for CloudFront.
- The mailbox gets **4 confirmation emails**: one from AWS's topic and one per alarm. All 4 need **Confirm**.
- **Rollback:** delete the stack. For the version, go back to the previous static version, not Default.
- **Clean-up after the CR (optional):** delete the StackSet instances, then the StackSet, then the `waf-botcontrol-scanner` stack.

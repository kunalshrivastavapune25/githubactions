Release 2026-12-13.5 adds last month's total AWS bill to the top of the email. It also includes everything from 13.4 (FinOps Scan 08), so you only need to deploy this one. All six test suites pass (333 checks), and I've updated the LLD.

The new line sits with the other header lines and would read like this (example figures):

```
Scope        : 46 AWS Accounts | 2 Regions
AWS Bill     : $148,212.40 in November 2026, all accounts (before credits);
               savings found: $25,301 a month, 17% of it
Total Alerts : 382 Issues Requiring Attention (8 New)
```

**What the figure is:** the total for the last full calendar month, across all accounts, including tax. It's the cost before credits and refunds (unblended cost). It also shows the FinOps savings found as a share of that bill.

**Where it comes from:** Cost Explorer only has the bill for every account in the management (payer) account, 390403857119. Asked from Security_Infra, it would return Security_Infra's own cost only. So the Lambda signs in to 390403857119 with the reader role and asks there. That's set as `billing_account` in the `aws-savings` section of settings.json.

**What you need to provide:** an OpsMonitorReader role in 390403857119 that allows `ce:GetCostAndUsage`. The reader StackSet doesn't reach the management account, so that role has to be created there separately. Until it exists, the line will say "not read (AccessDeniedException)" and name the missing permission. Nothing else in the email is affected. Each Cost Explorer call costs about $0.01, so roughly $0.30 a month.

**Files** (under `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/`)

- `checks/aws_savings.py`: reads the bill
- `report.py`: the AWS Bill line
- `settings.json`: adds `billing_account`
- The 13.4 changes are included, and every `.py` file carries VERSION `2026-12-13.5`, so replace the whole `lambda/` folder.

**Pipelines**

1. "CloudFormation Stack using S3 as required", with the same inputs as before. Run it with deploy `no`, check that the change set shows only the Lambda function, then run it again with deploy `yes`.
2. "ops-monitor-run-now" with email `yes`.

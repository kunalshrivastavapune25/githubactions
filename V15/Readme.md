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





Now the test for the new scan.

I found a way to cover all of it. Release 2026-12-13.4 adds **FinOps Scan 08, "Low-hanging fruit: AWS savings recommendations"**. Once a run, it reads the same Cost Optimization Hub list that drives the console's Savings opportunities page. It doesn't repeat AWS's analysis.

I ran it in the test setup against your CSV, and scan08-your-data.png shows the email part it produced. The total comes out at **$24,503 a month**. All six test suites pass (330 checks), and I've updated the LLD.

**Why the existing scans missed it**

They look for waste: unattached volumes, idle or stopped instances, gp2 volumes and log retention. Most of the $25K is a different kind of saving: rightsizing, Graviton, newer volume types and Savings Plans or reserved instances. AWS works those out from 14–32 days of usage and from billing data in the payer account.

**What's in your CSV** (260 recommendations, $28,096 before AWS removes overlaps; the console's $25,361 is after)

| Activity | Count | $/month | Effort |
|---|---|---|---|
| Buy a Compute Savings Plan (IMS payer account) | 1 | 9,272 | very low |
| Rightsize EC2 instances | 43 | 6,138 | medium/high |
| Rightsize EBS volumes (provisioned IOPS/throughput far above use) | 14 | 3,712 | low |
| Move to Graviton | 35 | 3,684 | very high |
| Move EBS volumes to a newer type (gp3 → gp3a) | 78 | 3,159 | low |
| Delete unused volumes | 72 | 1,085 | low |
| Buy RDS reserved instances (IMS payer account) | 4 | 1,008 | very low |

**What the scan does**

- **Grouping:** recommendations are grouped by activity, lowest effort first. Each group lists accounts (ID and name) with their resources and the saving.
- **No double counting:** the 48 unattached volumes stay in FinOps Scan 01 and the 3 gp2 volumes in FinOps Scan 07.
- **Estimate:** the total is AWS's own de-duplicated figure, less those 51 volumes, which gives $24,503.

**The real low-hanging fruit**

- **EBS rightsizing:** three FIN volumes are set to 30,000 IOPS and 4,000 MB/s and save $1,080 a month each. You can change this online, without a restart.
- **gp3 → gp3a:** $3,159 a month, also low effort.

**Be careful with the Savings Plan.** It's 3 years, all upfront, at $23.897 an hour. That works out to about **$628,000 paid upfront**. It's a finance decision, not a quick fix.

**What it needs on the AWS side** (Scan 08 shows Unchecked with this reason until it's done; the other scans aren't affected)

- **Access:** Cost Optimization Hub data for the whole organization can only be read from the management account (390403857119) or a delegated administrator. I recommend making Security_Infra (119810927880) the Cost Optimization Hub delegated administrator. That's an Organizations setting someone has to change from the management account.
- **Permissions:** the ops-monitor Lambda's role needs `cost-optimization-hub:ListRecommendations` and `cost-optimization-hub:ListRecommendationSummaries`. You don't need to run the reader StackSet. If you'd rather read from the management account, set `source_account` in settings.json, but the reader StackSet doesn't reach that account.

**Files** (under `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/`)

- `checks/aws_savings.py`: new
- `checks/__init__.py`: lists it as FinOps Scan 08
- `results.py`: adjusts the total for overlapping AWS recommendations
- `report.py`: account rows can be sorted by saving
- `settings.json`: new `aws-savings` section
- Every other `.py` file: VERSION `2026-12-13.4` only, so replace the whole `lambda/` folder

**Pipelines**

1. "CloudFormation Stack using S3 as required", with the same inputs as last time (AWS_REGION `us-east-1`). Run it with deploy `no`, check that the change set shows only the Lambda function, then run with deploy `yes`.
2. "ops-monitor-run-now" with checks `aws-savings` and email `yes`.

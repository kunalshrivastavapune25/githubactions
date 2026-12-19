Finishing release 2026-12-18.1 now: tests, then the zip and samples.

Small cleanup: the report should take the inventory's command list from inventory.py instead of a duplicate.

Now making the CSPM table exact: a group with no findings for a control shows "no data" instead of "pass".

Release 2026-12-18.1 is ready. The code is in **ops-monitor-lambda-2026-12-18.1.zip**. All 497 test checks pass, including a run from a fresh unzip of that zip. The sample email, PDF and inventory file were made by the new code, using test data rather than your accounts.

**Step 1: Reader role (do this first)**

In `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset/ops-monitor-reader-stackset-template.yaml`, add this statement right after the `EbsEncryption` statement:

```yaml
                      - Sid: Inventory   # the inventory (inventory.py)
                        Effect: Allow
                        Action: [config:SelectResourceConfig, config:DescribeConfigurationRecorderStatus, backup:ListProtectedResources, tag:GetResources, ec2:DescribeVolumes]
                        Resource: "*"
```

Pipeline: **ops-monitor reader StackSet** (plan, then deploy).

**Step 2: Lambda**

- Replace everything in `cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/` with the `lambda` folder from the zip. It has 3 new files: `inventory.py`, `xlsx.py` and `fullreport.py`.
- If you haven't changed `params.json` for 9 AM yet, set it to `cron(0 9 * * ? *)`.
- Pipeline: **CloudFormation Stack using S3 as required**.
- To test, use Run workflow with email = yes.

**What's new**
- **Zensar Managed / IMS Managed:** these names replace Non-Workload / Workload, and the summary shows each group's exact OU names.
- **Inventory switch:** in `settings.json`, set `inventory` → `"enabled": "yes"` or `"no"`. It's set to yes and covers Zensar Managed accounts only.
- **Inventory file:** one Excel file with a Summary sheet, then one sheet per account. Each resource shows its latest backup: when, and in which vault, account and Region.
- **Inventory in the email:** section 4 gives only the S3 location, never a link.
- **1.3 Next Patch Installs:** shows each PatchConfig tag value and its next install date.
- **1.4 CSPM Score Explained:** a table in the email, with the Venn diagram in the full report.
- **Full report as tables:** the web page and PDF now use tables. The full text report keeps its list layout.

**Good to know**
- **Downloading the inventory:** in the S3 console, open the ops-monitor bucket, then the folder named in the email, then Download. Your read-only access needs `s3:GetObject`; AWS ReadOnlyAccess includes it. If the bucket uses a customer-managed KMS key, you also need `kms:Decrypt`.
- **Management account:** 390403857119 will appear under "Not read" in section 4 each day, because the Lambda doesn't sign in there.
- **Changes since the earlier samples:**
  - The CSPM table now says "no data" where a group has no findings for a control, instead of counting it as a pass.
  - Scores are shown as passed/controls, for example 24/34 = 71%.
- **Memory:** a test with 57,000 resources added about 100 MB, which fits the 1024 MB Lambda. If memory gets tight, the inventory stops reading and lists what it skipped. The daily email still goes out.

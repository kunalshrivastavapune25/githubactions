
From now on, each change will come as three things: the files, where they go in your repo, and the pipeline runs. All the offline tests pass with these files.

**This change: a DaysToExpiry alarm check for each version row**

**Files.** Put them on one branch, raise a PR, then merge. They're all in `cloudformation/production/security-Infra/us-east-1/ops-monitor`:

1. `lambda/checks/waf_amr.py`: upload `waf_amr.py` there (Add file → Upload files). A file with the same name replaces the old one.
2. `lambda/report.py`: upload `report.py`. I changed only the email footer, which now names this folder instead of `sec-infra/...`.
3. `lambda/settings.json`: in `"waf-amr"`, change these two lines:
```diff
-    "alert_regions": ["us-east-1", "eu-west-1"],
+    "alert_regions": [],
-    "alarm_mode": "central",
+    "alarm_mode": "member",
```
4. The reader template is the `*-template.yaml` in the folder that `DIR` points to in `.github/workflows/ops-monitor-reader-stackset.yml`. Under `Sid: WafAmr`, add the last line below, indented like the line above it:
```yaml
                          - cloudwatch:DescribeAlarms
                          - sns:ListSubscriptionsByTopic
```

Commit message: `waf-amr: check each version row's DaysToExpiry alarm and its subscription`

**Pipelines.** Run these after the merge, from your default branch, in this order:

1. **ops-monitor reader StackSet**, action `plan`: look for `+ - sns:ListSubscriptionsByTopic`.
2. The same workflow with action `deploy`: wait until every account shows SUCCEEDED.
3. **CloudFormation Stack using S3 as required** with these inputs:
   - folderPath `production/security-Infra/us-east-1/ops-monitor`
   - stackName `ops-monitor`
   - account `Infrastructure-PRD-SecurityInfra`
   - AWS_REGION `us-east-1`
   - deploy `no`
   - removeManualChanges `no`

   The change set should show Modify `Function` (the new code).
4. The same pipeline with deploy `yes`.
5. **ops-monitor-run-now** with checks `waf-amr` and email `no`, then open the `report_html` link in the log.

Deploy the reader first. If the Lambda goes first, the report says "… needs sns:ListSubscriptionsByTopic".

Until you create an alarm, its version row shows "No DaysToExpiry alarm for …". The summary line then counts the rows that are covered.

Which folder did you set as `DIR` for the reader? I'll use that exact path in every change from now on.



The email now has two parts, **BAU** (WAF, backup, patching) and **FinOps** (EBS, log retention). Each list in it shows at most 3 rows, then a line like "… and 5 more in the attached PDF". The PDF has every row, with bookmarks for BAU, FinOps and each check, and it's also saved in S3 next to the text and web-page copies. All the offline tests pass, including 4,000 rows in one run.

**SNS can't attach a file.** Its emails are plain text, so the PDF is attached only when the email goes through Amazon SES, which means setting `EmailSender`. Until you do that, you still get the short email, with a link to the PDF in S3.

**Files**, all under `cloudformation/production/security-Infra/us-east-1/ops-monitor/`:
- `lambda/`: upload `opsmon.py`, `report.py` and `pdf.py` (new; it builds the PDF without any extra package).
- `lambda/checks/`: upload `__init__.py`, `ebs_unattached.py` and `log_retention.py`. These mark EBS and log retention as FinOps.
- The folder itself: `ops-monitor-template.yaml`. Its SES policy now allows `ses:SendRawEmail`; AWS's troubleshooting guide asks for both ses:SendEmail and ses:SendRawEmail on the identity that sends.
- `params.json`: set `"EmailSender"` to your verified address once the SES step below is done.

Use Add file → Upload files in each folder, then one PR.

**SES, one time** (security_infra, us-east-1): go to SES → Identities → Create identity → Email address, then click the link AWS sends you.
- SES won't send from a From address or domain it hasn't verified.
- While the account is in the SES sandbox, each recipient has to be verified as well, so verify every NotifyEmail address the same way, or ask AWS for production access.
- If tescoinsurance.com enforces DMARC, a single verified address may land in junk. Verifying the whole domain with DKIM avoids that, but it needs DNS records from your mail team.
- SES limits a raw email, attachments included, to 10 MB, so a PDF over 7 MB is linked instead of attached.

**Pipeline**, after the merge:
1. **CloudFormation Stack using S3 as required**:
   - folderPath `production/security-Infra/us-east-1/ops-monitor`
   - stackName `ops-monitor`
   - account `Infrastructure-PRD-SecurityInfra`
   - AWS_REGION `us-east-1`
   - deploy `no`
   - removeManualChanges `no`

   The change set should show Modify `Function`, plus Modify `LambdaRole` once EmailSender is set.
2. Run it again with deploy `yes`.
3. **ops-monitor-run-now** with checks empty and email `yes`.

You don't need the reader StackSet pipeline this time, because there are no new read permissions.

To move a check to the other part later, add `"category": "FinOps"` (or `"BAU"`) to that check's block in `settings.json`. That needs only the Lambda pipeline run.

`sample-report (test data).pdf` shows what the attachment looks like, using test account IDs.

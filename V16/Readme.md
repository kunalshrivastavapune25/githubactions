Building the role YAML for Core Audit and Backup_Services now. The reader role already exists org-wide from the StackSet, so I'm making a small template that adds only the missing permissions to it, with an option to create the role if it's absent there.

I've made one small template and run it once per account, with a `params.json` for each. I only checked that the template parses and that each `params.json` matches its parameters. It hasn't been tested in CloudFormation or AWS.

The `OpsMonitorReader` role should already exist in both accounts, because the StackSet puts it in every account. So the template does not create a new role by default. It attaches one small read-only policy to the existing role:

- **Core Audit:** `securityhub:GetFindings`, for the CSPM score.
- **Backup_Services:** `backup:ListBackupJobs` and `backup:ListBackupPlans`. These are probably already in the role, so this is a safe no-op.

**Before you run it**, confirm the role exists in each account:

```
aws iam get-role --role-name OpsMonitorReader
```

If it's missing, set `CreateRole` to `true` in that account's `params.json`. The stack then creates the role with the same trust as the StackSet role: only `ops-monitor-lambda` in 119810927880 can assume it. Don't set it to `true` if the role exists, because the stack would fail on the duplicate name.

**Files** (unzip `ops-monitor-reader-access.zip` at the repo root):
- `cloudformation/production/core-audit/us-east-1/ops-monitor-reader-access/` (`Grant` = `securityhub`)
- `cloudformation/production/backup-services/us-east-1/ops-monitor-reader-access/` (`Grant` = `backup`)

I guessed the `core-audit` and `backup-services` folder names. Rename them to match how your repo names those accounts.

**Pipeline:** "CloudFormation Stack using S3 as required", run twice:

| | Core Audit | Backup_Services |
|---|---|---|
| folder | the `core-audit` folder above | the `backup-services` folder above |
| stackName | `ops-monitor-reader-access` | `ops-monitor-reader-access` |
| account | the pipeline's entry for Core Audit | the pipeline's entry for Backup_Services |
| region | `us-east-1` | `us-east-1` |

IAM is global, so one region is enough.

**Order:** run these two stacks first, then the Lambda release 14.3.

The Lambda's own role and the management-account role need no change.

# AWS Systems Manager: Centralized Patching & Logging Guide

This guide explains the end-to-end architecture, execution flow, UI verification steps, troubleshooting checklist, and IAM/S3 permissions required for centralized EC2 patching across AWS Organizations using **AWS Systems Manager (SSM) Quick Setup (Patch Manager)**.

---

## 1. End-to-End Architecture & Execution Flow

When you create a Patch Policy in Quick Setup targeting an Organizational Unit (OU) and filtering by tags (e.g., `Environment=Beta`), AWS orchestrates a two-tier deployment from your **Delegated Admin / Management Account** down to your **Target Member Accounts & Regions**.

```text
[Delegated Admin / Management Account]
   │
   ├── 1. SSM Quick Setup Patch Policy ("Beta-Patch-Policy")
   │        │
   │        ▼
   ├── 2. CloudFormation StackSet (AWS-QuickSetup-PatchPolicy-...)
   │        │  (Deploys automatically to target OUs & Regions)
   │        ▼
   ├── 3. Centralized S3 Bucket (Stores compliance, patch logs & baseline overrides)
   │
   ▼
[Target Member Account(s) in Target OU]
   │
   ├── 4. CloudFormation Stack (Created by the StackSet)
   │        │
   │        ├──► IAM Roles & Instance Profiles (Execution & Automation roles)
   │        ├──► SSM State Manager Association #1: SCAN (AWS-RunPatchBaseline)
   │        └──► SSM State Manager Association #2: INSTALL (AWS-RunPatchBaseline)
   │                  │
   │                  ▼ (Targets instances matching Tag Key/Value: Beta)
   └── 5. EC2 Instances (SSM Agent executes patch baseline & uploads logs to S3)
```

### What Gets Built Under the Hood

1. **CloudFormation StackSet (Management / Delegated Admin Account):**
   * Quick Setup creates a service-managed StackSet prefixed with `AWS-QuickSetup-PatchPolicy-<PolicyID>`.
   * Because it is service-managed, AWS automatically deploys stacks to any new accounts added to your target OUs in the future.
2. **CloudFormation Stacks (Member Accounts):**
   * In every account and region within your target OUs, the StackSet spins up a local CloudFormation stack (`StackSet-AWS-QuickSetup-PatchPolicy-...`).
3. **IAM Roles (Member Accounts):**
   * `AWS-QuickSetup-PatchPolicy-LocalExecutionRole`: Allows SSM Automation/State Manager to run patching workflows inside the member account.
   * `AWS-QuickSetup-PatchPolicy-RoleForSSM`: Allows the stack/SSM to trigger baseline scans and report compliance back to the central dashboard.
4. **SSM State Manager Associations (The Execution Engine):**
   * Inside each member account, the stack creates **one or two State Manager Associations** (depending on whether you configured *Scan only* or *Scan and Install*):
     * **Association 1 (Scan):** Runs `AWS-RunPatchBaseline` with `Operation=Scan` on your scan schedule.
     * **Association 2 (Install):** Runs `AWS-RunPatchBaseline` with `Operation=Install` on your maintenance/install schedule.
   * **Dynamic Tag Targeting:** These associations do **not** target static Instance IDs. Instead, they use **Tag Targets** (e.g., `tag:Env = Beta`). Every time the schedule triggers, State Manager dynamically queries EC2 for all running instances in that account/region matching that tag.

---

## 2. Step-by-Step UI Verification Guide

To verify that your policy deployed properly and is actively finding and patching your target EC2 instances, inspect the AWS Consoles in this order:

### Step 1: Verify Policy & StackSet Deployment (Delegated Admin / Management Account)
1. Open **AWS Systems Manager** $\rightarrow$ **Quick Setup** $\rightarrow$ **Patch Manager**.
2. Click on your policy name (e.g., `Beta-Policy`).
3. Check the **Configuration summary** status: it should display **Succeeded**.
4. Scroll to **Deployment status** to view the breakdown by Account ID and Region, and note the **StackSet ID/Name**.
5. *(Optional Deep Check)* Go to **CloudFormation** $\rightarrow$ **StackSets** $\rightarrow$ search for `AWS-QuickSetup-PatchPolicy`. Open the **Stack instances** tab to confirm every target account/region has a status of `CURRENT`.

### Step 2: Verify Stack & Resources in a Member Account
1. Log into a **target member account** (ensure you are in a region covered by the policy).
2. Open **CloudFormation** $\rightarrow$ **Stacks**.
3. Locate the stack named `StackSet-AWS-QuickSetup-PatchPolicy-<random-id>`.
4. Click the **Resources** tab inside the stack to confirm creation of:
   * `AWS::SSM::Association` (one for Scan, one for Install)
   * `AWS::IAM::Role` (execution roles)

### Step 3: Verify State Manager Associations & Tag Targeting (Member Account)
1. In the same member account, go to **AWS Systems Manager** $\rightarrow$ **State Manager** (under *Node Management*).
2. Locate the associations named `AWS-QuickSetup-PatchPolicy-...` (Document name: `AWS-RunPatchBaseline`).
3. Click an **Association ID** to inspect:
   * **Parameters tab:** Verify `Operation` is `Scan` (or `Install`), `RebootOption` matches your setting, and `BaselineOverride` points to your centralized S3 bucket JSON file.
   * **Targets tab:** Verify your tag filter is listed (e.g., `tag:Environment = Beta`).
   * **Execution history tab:** Click the latest **Execution ID** to see the exact list of EC2 instance IDs that matched the tag and ran the association.

### Step 4: Verify Compliance & Patch Execution Results
* **Member Account View:** Go to **Systems Manager** $\rightarrow$ **Patch Manager** $\rightarrow$ **Dashboard** (or **Compliance**). Filter by your tag (`Environment:Beta`) to see Compliant vs. Non-Compliant instances, missing updates, and last operation timestamps.
* **Centralized View (Admin Account):** Go to **Systems Manager** $\rightarrow$ **Explorer** or **Quick Setup** $\rightarrow$ **Patch Manager** $\rightarrow$ select your policy $\rightarrow$ **Compliance** tab to view cross-account status in one place.

---

## 3. Centralized S3 Logging: Roles & Permissions

To centralize patch logs across multiple AWS accounts into a single S3 bucket, **two distinct permission boundaries** must align:
1. **The S3 Bucket Policy (Resource-based):** Attached to the central S3 bucket in your Delegated Admin / Log account to allow cross-account writes.
2. **The EC2 Instance Profile (Identity-based):** Attached to every EC2 instance in your member accounts so the SSM Agent can upload stdout/stderr logs to S3.

### A. Central S3 Bucket Policy (Delegated Admin / Log Account)

Replace `<YOUR-CENTRAL-LOG-BUCKET>` and `<YOUR-ORG-ID>` (e.g., `o-xxxxxxxxxx`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowSSMToCheckBucketACL",
      "Effect": "Allow",
      "Principal": {
        "AWS": "*"
      },
      "Action": "s3:GetBucketAcl",
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>",
      "Condition": {
        "StringEquals": {
          "aws:PrincipalOrgID": "<YOUR-ORG-ID>"
        }
      }
    },
    {
      "Sid": "AllowCrossAccountSSMPatchLogsUpload",
      "Effect": "Allow",
      "Principal": {
        "AWS": "*"
      },
      "Action": "s3:PutObject",
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>/*",
      "Condition": {
        "StringEquals": {
          "aws:PrincipalOrgID": "<YOUR-ORG-ID>",
          "s3:x-amz-acl": "bucket-owner-full-control"
        }
      }
    },
    {
      "Sid": "AllowQuickSetupBaselineRead",
      "Effect": "Allow",
      "Principal": {
        "AWS": "*"
      },
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>/QuickSetup/*",
      "Condition": {
        "StringEquals": {
          "aws:PrincipalOrgID": "<YOUR-ORG-ID>"
        }
      }
    }
  ]
}
```

#### Important S3 Bucket Settings
* **Object Ownership:** Set **S3 Object Ownership** to **Bucket owner enforced** (ACLs disabled) or **Bucket owner preferred**. *(Note: If ACLs are disabled on the bucket, remove the `"s3:x-amz-acl": "bucket-owner-full-control"` condition from the bucket policy above.)*
* **Encryption (SSE-S3 vs. SSE-KMS):** Using standard **SSE-S3 (AES-256)** works out of the box. If you use **SSE-KMS** with a Customer Managed Key (CMK), you must also update the **KMS Key Policy** to allow `kms:GenerateDataKey*` and `kms:Decrypt` for `aws:PrincipalOrgID = <YOUR-ORG-ID>`, otherwise cross-account log uploads will fail with `AccessDenied`.

---

### B. EC2 Instance Profile Permissions (Member Accounts)

The AWS-managed `AmazonSSMManagedInstanceCore` policy does **not** include S3 write permissions. Attach the following least-privilege customer-managed policy alongside `AmazonSSMManagedInstanceCore` on your EC2 Instance Profiles:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "AllowSSMPatchLogUploads",
      "Effect": "Allow",
      "Action": [
        "s3:PutObject",
        "s3:PutObjectAcl"
      ],
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>/*"
    },
    {
      "Sid": "AllowReadCustomPatchBaselineFromS3",
      "Effect": "Allow",
      "Action": [
        "s3:GetObject"
      ],
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>/QuickSetup/*"
    },
    {
      "Sid": "AllowCheckCentralBucketEncryptionAndAcl",
      "Effect": "Allow",
      "Action": [
        "s3:GetBucketAcl",
        "s3:GetEncryptionConfiguration"
      ],
      "Resource": "arn:aws:s3:::<YOUR-CENTRAL-LOG-BUCKET>"
    }
  ]
}
```

> **IAM Cleanup Warning:** Do **not** delete `AWS-QuickSetup-PatchPolicy-LocalExecutionRole` or `AWS-QuickSetup-PatchPolicy-RoleForSSM` in your member accounts. These are managed by the Quick Setup CloudFormation StackSet to trigger associations and aggregate compliance data.

---

### C. Verifying S3 Log Delivery

1. **Check Bucket & Encryption (Admin Account):** Open **S3** $\rightarrow$ select your central log bucket $\rightarrow$ **Permissions** tab to verify the Bucket Policy and **Properties** $\rightarrow$ **Default encryption**.
2. **Check Association Output Parameters (Member Account):** Open **Systems Manager** $\rightarrow$ **State Manager** $\rightarrow$ click your `AWS-QuickSetup-PatchPolicy-...` association $\rightarrow$ **Parameters** tab. Verify `OutputS3BucketName` and `OutputS3KeyPrefix` match your central bucket.
3. **Trigger Test Scan & Inspect Output (Member Account):**
   * In **State Manager**, select the Scan association and click **Apply association now**.
   * Wait 1–2 minutes, then navigate to **Systems Manager** $\rightarrow$ **Run Command** $\rightarrow$ **Command history**.
   * Click the `AWS-RunPatchBaseline` execution $\rightarrow$ click an **Instance ID** $\rightarrow$ expand **Output** to confirm `stdout`/`stderr` files are written to `<bucket>/<prefix>/<command-id>/<instance-id>/`.

---

## 4. Troubleshooting & Debugging Checklist

| Symptom | Root Cause | How to Fix / Verify |
| :--- | :--- | :--- |
| **StackSet fails to deploy to an account** | AWS Organizations trusted access or service-linked roles missing, or an SCP is blocking IAM/SSM creation. | Check **CloudFormation $\rightarrow$ StackSets $\rightarrow$ Stack instances** and read the exact **Status reason** error message. |
| **Association runs, but "0 targets found"** | Tag mismatch (case-sensitive!) or instance is stopped/terminated. | EC2 tags are **case-sensitive** (`beta` $\neq$ `Beta`). Ensure the exact Key and Value match the State Manager **Targets** tab. |
| **Association status is `Failed` on an instance** | Instance lacks SSM connectivity or IAM permissions. | Verify the EC2 instance has an **IAM Instance Profile** attached with `AmazonSSMManagedInstanceCore`, and shows as **Online** under **Systems Manager $\rightarrow$ Fleet Manager**. |
| **Patching succeeds, but S3 logs are missing** | Missing S3 permissions on the EC2 Instance Profile, bucket policy mismatch, or KMS key policy blocking cross-account access. | Verify the EC2 Instance Profile has `s3:PutObject` for the central bucket, and check **Run Command $\rightarrow$ Command history** for S3 upload error messages. |
| **Patching fails during `Install` step** | OS package repository unreachable (missing NAT Gateway/VPC endpoints) or disk space full. | Go to **Systems Manager $\rightarrow$ Run Command $\rightarrow$ Command history**, find the failed `AWS-RunPatchBaseline` command ID, click the **Instance ID**, and inspect **Step 1 / Step 2 Output (stderr)**. |
| **Wrong patches installed** | Default OS Patch Baseline used instead of a custom one. | Check **Patch Manager $\rightarrow$ Patch baselines** in the member account to verify which baseline is set as **Default** for that OS, or verify your Quick Setup custom baseline override. |
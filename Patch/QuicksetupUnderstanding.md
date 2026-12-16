In AWS, centrally patching EC2 instances across Organizational Units (OUs) using a tag-based policy (e.g., targeting Environment=Beta) is orchestrated by AWS Systems Manager (SSM) Quick Setup (Patch Manager).
Under the hood, Quick Setup acts as an automation wrapper around AWS CloudFormation StackSets and SSM State Manager Associations.
1. End-to-End Architecture & Execution Flow
When you create a Patch Policy in Quick Setup targeting an OU and filtering by tags (e.g., PatchGroup=Beta or Env=Beta), AWS executes a two-tier deployment: Management/Delegated Admin Account \rightarrow Target Member Accounts & Regions.
[Delegated Admin / Management Account]
   │
   ├── 1. SSM Quick Setup Patch Policy ("Beta-Patch-Policy")
   │        │
   │        ▼
   ├── 2. CloudFormation StackSet (AWS-QuickSetup-PatchPolicy-...)
   │        │  (Deploys automatically to target OUs & Regions)
   │        ▼
   ├── 3. Centralized S3 Bucket (Stores compliance & patch logs)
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

What Gets Built Under the Hood
 * CloudFormation StackSet (Management/Delegated Admin Account): Quick Setup creates a service-managed StackSet prefixed with AWS-QuickSetup-PatchPolicy-<PolicyID>. Because it is service-managed, AWS automatically deploys stacks to any new accounts added to your target OUs in the future.
 * CloudFormation Stacks (Member Accounts): In every account and region within your target OUs, the StackSet spins up a local CloudFormation stack (StackSet-AWS-QuickSetup-PatchPolicy-...).
 * IAM Roles:
   * AWS-QuickSetup-PatchPolicy-LocalExecutionRole: Allows SSM Automation/State Manager to run patching workflows inside the member account.
   * AWS-QuickSetup-PatchPolicy-RoleForSSM: Allows the stack/SSM to trigger baseline scans and report compliance.
 * SSM State Manager Associations (The Engine): Inside each member account, the stack creates one or two State Manager Associations (depending on whether you configured Scan only or Scan and Install):
   * Association 1 (Scan): Runs AWS-RunPatchBaseline with Operation=Scan on your scan schedule.
   * Association 2 (Install): Runs AWS-RunPatchBaseline with Operation=Install on your maintenance/install schedule.
   * Targeting Mechanism: These associations do not target static Instance IDs. Instead, they are configured with Tag Targets (e.g., tag:Env = Beta). Every time the schedule triggers, State Manager dynamically queries EC2 for all running instances in that account/region matching that tag.
2. Step-by-Step UI Verification Guide
To verify that your policy deployed properly and is actively finding and patching your "Beta" EC2 instances, check the consoles in this exact order:
Step 1: Verify Policy & StackSet Deployment (Delegated Admin / Management Account)
 * Open AWS Systems Manager \rightarrow Quick Setup (left sidebar) \rightarrow Patch Manager.
 * Click on your policy name (e.g., Beta-Policy).
 * Check the Configuration summary status: it should say Succeeded (green).
 * Scroll to Deployment status to see the breakdown by Account ID and Region. Copy the StackSet ID/Name shown here.
 * (Optional Deep Check) Go to CloudFormation \rightarrow StackSets \rightarrow search for AWS-QuickSetup-PatchPolicy. Open the Stack instances tab to confirm every target account/region has a status of CURRENT.
Step 2: Verify Stack & Resources in a Member Account
 * Log into one of the target member accounts (ensure you are in a region covered by the policy).
 * Open CloudFormation \rightarrow Stacks.
 * Look for a stack named StackSet-AWS-QuickSetup-PatchPolicy-<random-id>.
 * Click the Resources tab inside the stack. You will see:
   * AWS::SSM::Association (one for Scan, one for Install)
   * AWS::IAM::Role (execution roles)
Step 3: Verify State Manager Associations & Tag Targeting (Member Account)
 * In the same member account, go to AWS Systems Manager \rightarrow State Manager (under Node Management).
 * You will see 1 or 2 associations named AWS-QuickSetup-PatchPolicy-... (Document name: AWS-RunPatchBaseline).
 * Click the Association ID to inspect it:
   * Parameters tab: Verify Operation is Scan (or Install), RebootOption matches your setting, and BaselineOverride points to your centralized S3 bucket JSON file.
   * Targets tab: Verify your tag filter is listed here (e.g., tag:Environment = Beta).
   * Execution history tab: Click the latest Execution ID to see the exact list of EC2 instance IDs that matched the tag and ran the association.
Step 4: Verify Compliance & Patch Execution Results
 * In Member Account: Go to Systems Manager \rightarrow Patch Manager \rightarrow Dashboard (or Compliance). Filter by your tag (Environment:Beta) to see Compliant vs. Non-Compliant instances, missing critical updates, and last operation time.
 * Centralized View (Admin Account): Go to Systems Manager \rightarrow Explorer or Quick Setup \rightarrow Patch Manager \rightarrow select your policy \rightarrow Compliance tab to view cross-account status in one place.
3. Troubleshooting & Debugging Checklist
If your "Beta" instances aren't getting scanned or patched, debug in this sequence:
| Symptom | Root Cause | How to Fix / Verify |
|---|---|---|
| StackSet fails to deploy to an account | AWS Organizations trusted access or service-linked roles missing, or SCP blocking IAM/SSM creation. | Check CloudFormation \rightarrow StackSets \rightarrow Stack instances and read the exact Status reason error message. |
| Association runs, but "0 targets found" | Tag mismatch (case-sensitive!) or instance is stopped/terminated. | EC2 tags are case-sensitive (beta \neq Beta). Ensure the exact Key and Value match the State Manager Targets tab. |
| Association status is Failed on an instance | Instance lacks SSM connectivity or IAM permissions. | Verify the EC2 instance has an IAM Instance Profile attached with AmazonSSMManagedInstanceCore, and shows as Online under Systems Manager \rightarrow Fleet Manager. |
| Patching fails during Install step | S3 log bucket permissions, OS repo unreachable (no NAT Gateway/VPC endpoints), or disk space full. | Go to Systems Manager \rightarrow Run Command \rightarrow Command history, find the failed AWS-RunPatchBaseline command ID, click the Instance ID, and inspect Step 1 / Step 2 Output (stderr). |
| Wrong patches installed | Default OS Patch Baseline used instead of a custom one. | Check Patch Manager \rightarrow Patch baselines in the member account to verify which baseline is set as Default for that OS (Amazon Linux, Ubuntu, Windows, etc.), or verify your Quick Setup custom baseline override. |



To centralize patch logs across multiple AWS accounts into a single S3 bucket, two distinct permission boundaries must align:
 * The S3 Bucket Policy (Resource-based): Located on the central S3 bucket in your Management/Delegated Admin account, granting cross-account write access.
 * The EC2 Instance Profile (Identity-based): Attached to every EC2 instance in your member accounts, allowing the SSM Agent on the instance to actually push those logs out to S3.
(Note: If you use Quick Setup's default S3 bucket, AWS configures this automatically. However, if you use a custom S3 bucket or are cleaning up/hardening your IAM roles, apply the exact configurations below.)
1. Central S3 Bucket Policy (Delegated Admin / Log Account)
Because EC2 instances in member accounts write logs directly to your central S3 bucket, the bucket policy must explicitly trust your AWS Organization (aws:PrincipalOrgID) and enforce bucket-owner-full-control so the central account actually owns the log files uploaded by member accounts.
Replace <YOUR-CENTRAL-LOG-BUCKET> and <YOUR-ORG-ID> (e.g., o-xxxxxxxxxx):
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

S3 Bucket Ownership & Encryption Settings
 * Object Ownership: Set S3 Object Ownership to Bucket owner enforced (ACLs disabled) or Bucket owner preferred. If ACLs are disabled, omit the "s3:x-amz-acl": "bucket-owner-full-control" condition line above.
 * KMS Encryption (Critical Gotcha): If your central S3 bucket uses SSE-KMS (a Customer Managed Key) instead of default SSE-S3 (AES-256), cross-account logging will fail with AccessDenied unless the KMS Key Policy also allows kms:GenerateDataKey* and kms:Decrypt for aws:PrincipalOrgID = <YOUR-ORG-ID>. Using standard SSE-S3 avoids cross-account KMS complexity.
2. EC2 Instance Profile Permissions (Member Accounts)
Many teams attach AmazonSSMManagedInstanceCore to their EC2 instances and wonder why patching works, but S3 logs never appear. AmazonSSMManagedInstanceCore intentionally does not include S3 write permissions.
To clean up your member account permissions, attach a single, scoped customer-managed IAM policy to your EC2 Instance Profiles alongside AmazonSSMManagedInstanceCore:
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

3. Quick Setup Execution Roles (Do Not Delete!)
When cleaning up IAM roles in your member accounts, make sure you do not delete the two roles created by the Quick Setup CloudFormation StackSet:
 * AWS-QuickSetup-PatchPolicy-LocalExecutionRole: Assumed by SSM Automation/State Manager in the member account to trigger the AWS-RunPatchBaseline document.
 * AWS-QuickSetup-PatchPolicy-RoleForSSM: Used by Quick Setup to report patch compliance back to the central Explorer/Quick Setup dashboard.
(Note: These two roles trigger the command, while the EC2 Instance Profile performs the actual s3:PutObject upload from the OS.)
4. Step-by-Step Verification in the AWS Console
 1. Verify Central S3 Bucket Policy & Encryption
   Delegated Admin Account
   Open S3 \rightarrow select your central log bucket \rightarrow Permissions tab. Confirm the Bucket Policy restricts access via aws:PrincipalOrgID and check Properties \rightarrow Default encryption (confirm SSE-S3, or verify KMS key policy if using SSE-KMS).
   Verification: Policy saves without syntax warnings and Block Public Access remains ON.
 2. Verify Association Output Location
   Member Account
   Open Systems Manager \rightarrow State Manager \rightarrow click your AWS-QuickSetup-PatchPolicy-... association \rightarrow Parameters tab. Check OutputS3BucketName and OutputS3KeyPrefix to confirm they match the bucket ARN in your IAM policies.
   Verification: The bucket name in State Manager matches the exact bucket name in your EC2 Instance Profile policy.
 3. Trigger a Test Scan & Check Run Command Output
   Member Account
   In State Manager, select the Scan association and click Apply association now. Wait 1–2 minutes, then go to Systems Manager \rightarrow Run Command \rightarrow Command history, click the AWS-RunPatchBaseline execution, and click an Instance ID.
   Verification: Under Output, expand the S3 output link—if permissions are clean, you will see stdout/stderr files written directly into your central bucket path (<bucket>/<prefix>/<command-id>/<instance-id>/...).

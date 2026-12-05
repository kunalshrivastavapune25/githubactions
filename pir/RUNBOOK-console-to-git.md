# Bring what you made in the console into Git

For anyone who built something in the AWS console, in any account, and wants it managed from Git. IaC generator writes the template and adopts the resources into a stack, without changing them. From then on, new-pipeline deploys that stack like any other.

## Contents

- [Quick steps](#quick-steps)
- [Reference](#reference)
  - [Where it goes in the repository](#where-it-goes-in-the-repository)
  - [What goes into Git, and how](#what-goes-into-git-and-how)
  - [Review the template](#review-the-template)
  - [StackSets made on the StackSets page](#stacksets-made-on-the-stacksets-page)
  - [Worked example: the ops-monitor code bucket](#worked-example-the-ops-monitor-code-bucket)
  - [Limits](#limits)
  - [From AWS docs, and my choices](#from-aws-docs-and-my-choices)

## Quick steps

1. **Scan:** sign in to the resource's account, in its Region (us-east-1 for global resources such as IAM roles). Open **CloudFormation → IaC generator → Start a new scan → Scan specific resources**. Select the resource types, then **Start scan**.
2. **Template:** when the scan is complete, choose **Templates → Create template → Start from a new template**.
   - **Template name**: the stack name you want, for example `ops-monitor-bucket`.
   - **Deletion policy** and **Update replace policy**: Retain.
   - **Add scanned resources**: only your resources. **Add related resources**: only what belongs in the same stack. Then **Create template**.
3. **Review** the **Template definition** tab, as in [Review the template](#review-the-template).
4. **Adopt:** choose **Import to stack**, then **Next**. **Stack name**: the same name. Enter any parameters, then **Next**, **Next** and **Import resources**. Wait for `IMPORT_COMPLETE`. Then choose **Stack actions → Detect drift**: expect `IN_SYNC`.
5. **Commit:** in a branch, choose **Add file → Create new file**:
   - `cloudformation/<account folder>/<Region>/<stack name>/<stack name>-template.yaml`: the template, from **Download** on the **Template definition** tab, as YAML;
   - `params.json` in the same folder: the values you entered in step 4, or `[]`.

   Raise a pull request, and merge it.
6. **Hand over:** run new-pipeline with that folder and **Deploy** `no`. Expect the drift check `IN_SYNC` and a change set with no changes. If it shows changes, the files differ from what you imported: fix the files, not the stack.

From then on, change it only in Git. Firewall Manager policies are the exception in step 6: deploy their stacks with your direct deployment pipeline, because CloudFormation can't drift-check them.

---

## Reference

### Where it goes in the repository

```text
your repository/
└── cloudformation/
    ├── RUNBOOK-console-to-git.md                               this runbook
    ├── Managment/                                              IMS root, 390403857119
    │   └── us-east-1/
    │       ├── ops-monitor-reader-stackset/                    a StackSet, with its member template inside
    │       └── oam-link-us-east-1/                             example: Wednesday's metric-link StackSet
    ├── sec-infra/                                              security_infra, 119810927880
    │   ├── us-east-1/
    │   │   ├── ops-monitor/                                    a stack with a build step (prepare.sh)
    │   │   └── ops-monitor-bucket/
    │   │       ├── ops-monitor-bucket-template.yaml            the worked example
    │   │       └── params.json
    │   └── eu-west-1/                                          stacks in eu-west-1
    └── <other account folders>/
```

1. **One stack, one folder**, named after the stack: `cloudformation/<account folder>/<Region>/<stack name>/`. The path says where the stack is, and new-pipeline's added step checks that the run's Region matches it.
2. **Two files**: `<stack name>-template.yaml` and `params.json`, a list of `ParameterKey` and `ParameterValue` pairs (`[]` when there are none). That is what new-pipeline looks for.
3. **Global resources**, such as IAM roles and CloudFront, go in the `us-east-1` folder.
4. **A StackSet** goes in the account that administers it, usually `Managment`, with its member template inside its template (`TemplateBody`).
5. **A build step**, such as zipping Lambda code, goes in a `prepare.sh` in the folder. new-pipeline's added step runs it.
6. **One owner per resource.** A bucket, role or topic is in one stack only. Leave out what other teams own, and resources that a StackSet deployed.

### What goes into Git, and how

| Made in the console | Into Git |
|---|---|
| A stack you created with **Create stack**, such as `ops-monitor` | Its template is already the Git file. Copy it into the folder, and make `params.json` equal its **Parameters** tab. No IaC generator, no import |
| Resources that a StackSet deployed, such as the `OpsMonitorReader` roles | Nothing: the StackSet owns them. Bring in the StackSet instead |
| A StackSet made on the StackSets page | The quick steps, type `AWS::CloudFormation::StackSet` ([below](#stacksets-made-on-the-stacksets-page)) |
| Buckets, SNS topics, CloudWatch alarms, WAF IP sets and rule groups | The quick steps |
| Firewall Manager policies, with Wednesday's WAF items | The guide's Step 5, then your direct deployment pipeline |
| Email subscriptions to the ops-monitor report topic | Leave them out: `NotifyEmail` manages them |

### Review the template

On the **Template definition** tab, before **Import to stack**:

- **Warnings:** choose **View warning details**. They name the write-only properties: values that AWS never returns, such as passwords. IaC generator turns most of them into parameters, which you fill in at import. It leaves out lists and optional ones. If something must be added, choose **Download**, edit the file, and choose **Import edited template**.
- **Retain:** every resource has `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`. A resource that leaves the template, or a deleted stack, then leaves the resource in place.
- **Your landing zone's rules:** for example, an S3 bucket needs a logging configuration. If the bucket has none, turn on server access logging in the S3 console first. Then, on the **Template resources** tab, resync the bucket.
- **Names:** IaC generator makes up each resource's logical ID from its type and name. Rename them now if you want shorter ones. After the import, a new logical ID means a new resource.
- **Only yours:** remove anything that another stack or another team owns.

### StackSets made on the StackSets page

Use the quick steps in the account that administers the StackSet (IMS root, folder `Managment`), in the StackSet's Region, with the type `AWS::CloudFormation::StackSet`. Before **Import to stack**, check:

- **`TemplateBody`** holds the member template. Keep it.
- **`StackInstancesGroup`** lists the same OUs or accounts, account filter and Regions as the StackSet's **Stack instances** tab. Add anything missing. A later update makes the stack instances match the template, so a missing target could remove its stack instances.
- **`CallAs`** and **`OperationPreferences`** can't be read back, so the template has neither. In the management account the default, `SELF`, is right. From a delegated administrator, add `CallAs: DELEGATED_ADMIN`. Add the operation preferences you want, for example `MaxConcurrentPercentage: 25` and `FailureTolerancePercentage: 10`.

After the import, change the StackSet only through its stack, in Git. A change made on the StackSets page shows up as drift, and the next update of that StackSet from Git replaces it.

### Worked example: the ops-monitor code bucket

The bucket `ops-monitor-119810927880` (security_infra, us-east-1) holds the ops-monitor code, state and reports.

1. Sign in to security_infra, **US East (N. Virginia)**. **CloudFormation → IaC generator → Start a new scan → Scan specific resources**: `AWS::S3::Bucket`. **Start scan**.
2. **Templates → Create template → Start from a new template**. **Template name**: `ops-monitor-bucket`. **Deletion policy**: Retain. **Update replace policy**: Retain. **Next**.
3. **Add scanned resources**: search for `ops-monitor-119810927880` and select it. **Next**. **Add related resources**: its bucket policy, if it has one, and nothing else. **Next**, **Create template**.
4. Review it. The landing zone's logging rule applies: the template must have `LoggingConfiguration`.
5. **Import to stack**. **Stack name**: `ops-monitor-bucket`. **Import resources**, then **Detect drift**.
6. In a branch, create `cloudformation/sec-infra/us-east-1/ops-monitor-bucket/ops-monitor-bucket-template.yaml` with the template, and `params.json` with `[]`. Pull request, merge.
7. Run new-pipeline: folder `sec-infra/us-east-1/ops-monitor-bucket`, stack name `ops-monitor-bucket`, account security_infra, Region us-east-1, **Deploy** `no`. Expect no changes.

The `ops-monitor` stack uses the bucket by its name, so nothing else changes. The template bucket in IMS root, `ops-monitor-templates-390403857119`, isn't used any more: delete it rather than adopt it.

### Limits

- **Scans:** 10 a day per account and Region, for an account with fewer than 10,000 resources. Scanning only the resource types you need is faster.
- **Template size:** up to 500 resources in one generated template.
- **One stack per resource:** the scan also lists resources that a stack already manages, and marks them as managed. Leave those out: a resource can be in one stack only.
- **An import changes nothing:** it doesn't check that the template matches the resource either. That is why you detect drift right after it.

### From AWS docs, and my choices

**From AWS docs:**

- IaC generator generates templates from resources that no CloudFormation stack manages, and imports them into a stack with **Import to stack**: [IaC generator](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC.html), [Create a stack from scanned resources](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/iac-generator-create-stack-from-scanned-resources.html).
- A scan also lists resources that a stack manages, marked `ManagedByStack`: [ScannedResource](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_ScannedResource.html). Quotas: 10 scans a day for fewer than 10,000 resources, 500 resources in one template: [IaC generator](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC.html).
- Write-only properties become parameters in most cases; lists and optional ones are left out: [Resolve write-only properties](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/generate-IaC-write-only-properties.html).
- `AWS::CloudFormation::StackSet` supports resource import, drift detection and IaC generator: [Resource type support](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/resource-import-supported-resources.html).
- A StackSet's `TemplateBody` holds up to 51,200 bytes, and AWS says to run deployments of a StackSet that a stack manages from that stack: [AWS::CloudFormation::StackSet](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-cloudformation-stackset.html).
- A StackSet, as AWS returns it, has no `CallAs` and no `OperationPreferences`: they belong to each request, so a generated template can't carry them: [StackSet data type](https://docs.aws.amazon.com/AWSCloudFormation/latest/APIReference/API_StackSet.html).

**My choices**, which you can change:

- The folder layout: account folder, then Region, then one folder per stack, named after the stack.
- Retain for every adopted resource.
- Console **Import to stack** for the adoption, and new-pipeline for every change after it.
- Member templates inside the StackSet's template, so a StackSet needs no S3 upload.

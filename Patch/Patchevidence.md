All the CLI commands are in one read-only script, `collect_patch_evidence.sh`, inside `patch-evidence-kit.zip`. Run it once in each account and send me the two zips it creates. It also writes every command it runs to `commands.txt`, so you can rerun any of them to check the output yourself.

**How to run it in CloudShell:** Actions > Upload file, then `unzip patch-evidence-kit.zip` and `cd patch-evidence-kit`. When it finishes, it prints the path of its zip; download it with Actions > Download file. You may need your PIM role if read-only can't open CloudShell.

**1. Security_Infra (member account)**
`bash collect_patch_evidence.sh member i-045bfddf95acb273d eu-west-1`
- Every association on the server and its last result, which shows which one fails: `ssm describe-instance-associations-status`
- Each association's settings (schedule, scan or install, reboot option, baseline file, error threshold): `ssm describe-association`
- Its last 6 runs and the result on each server: `ssm describe-association-executions`, `describe-association-execution-targets`
- The output and error of each run on this server: `ssm get-command-invocation`
- The patch state and when each patch was installed: `ssm describe-instance-patch-states`, `describe-instance-patches`
- The baseline file slow2 actually uses: `s3 cp` from the policy's bucket
- Tags, instance profile and its IAM policies: `ec2 describe-instances`, `iam get-instance-profile`
- Which Quick Setup stack created which association: `cloudformation list-stack-resources`

**2. Root (management) account**, in the Region where slow2 appears in Quick Setup
`bash collect_patch_evidence.sh root <that-region> 119810927880 eu-west-1`
- slow2's settings (target tag and OUs, scan and install schedules, reboot option, baselines, error threshold) and its deployment status: `ssm-quicksetup get-configuration-manager`
- Whether the slow2 StackSet is current in Security_Infra eu-west-1: `cloudformation list-stack-instances`
- Your custom patch baselines: `ssm get-patch-baseline`
- Which OU Security_Infra is in: `organizations list-parents`

**3. On the server, only if steps 1 and 2 don't show the error**
`on_server_checks.sh` is also in the zip. It needs a Session Manager session, which your read-only role can't open. It checks:
- running vs installed kernels
- free space on /boot (a full /boot often blocks kernel installs)
- whether dnf can see the 8 updates
- the dnf history and logs, and the last patch-run log

**About your theory**
- Each patch policy creates several associations in every account: for scan, install and supporting tasks. So 7–8 in total is normal, and the script will show which of them target this server.
- One failing association doesn't stop the others. It can still cause trouble in two ways:
  - If a supporting association that grants IAM permissions fails, the server can't read slow2's baseline file.
  - If the install association hits its error threshold, it stops before reaching the remaining servers.
- Your screenshot shows slow2 updated this server's patch data today at 00:07 UTC, so slow2 is running on it. Qualys shows kernel 553.191.1 is already installed, so installs have worked before. The missing updates came out on 2–3 December. The first thing I'll check is whether the slow2 install has run since then, and what it returned.

I tested the script against a mock of the AWS CLI only, not a real account. Some errors in the output are expected, for example runs older than 30 days, which Run Command no longer keeps.

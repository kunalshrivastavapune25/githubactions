These commands replace steps 1–5 of `0-START-HERE.txt` (the web uploads). Steps 6–7, the pipelines, stay the same. I ran the same Git steps on a copy of your repo's layout. The result was exactly 10 changed files, and `settings.json` changed in only its 2 lines.

Use **Windows PowerShell**, not Git Bash. Extract the zip first.

**1. Set the paths and check the zip is where the commands expect**
```powershell
$PACK   = "$HOME\Downloads\ops-monitor-change-2026-12-07\ops-monitor-2026-12-07"
$OPS    = "cloudformation\production\security-Infra\us-east-1\ops-monitor"
$READER = "cloudformation\Managment\us-east-1\ops-monitor-reader-stackset"
Test-Path "$PACK\0-START-HERE.txt"
```
This must print `True`. If it doesn't, change `$PACK` to the folder you extracted to.

**2. Clone and switch to your branch** (skip the clone if you already have the repo)

```powershell
cd $HOME
git clone <your repo URL>
cd <repo folder name>
git fetch origin
git branch -r --list "*ops*"
git checkout feat/ops-monitor
git pull --ff-only
git merge --no-edit origin/main
git status
```
- Get `<your repo URL>` from GitHub → Code → HTTPS.
- `git branch -r` shows your branch's exact name. If it isn't `feat/ops-monitor`, use the real name here and in step 6.
- `git status` must end with "nothing to commit, working tree clean".

**3. Check the two folders are where the zip expects them**
```powershell
git ls-files cloudformation/production/security-Infra/us-east-1/ops-monitor/ops-monitor-template.yaml
git grep -n "DIR:" -- .github/workflows/ops-monitor-reader-stackset.yml
```
- The first command must print that path.
- The second must show `cloudformation/Managment/us-east-1/ops-monitor-reader-stackset`. If it shows another folder, set `$READER` to that folder, with `\` instead of `/`.

**4. Copy the files over your files**
```powershell
robocopy "$PACK\1-UPLOAD-TO-GITHUB\$OPS" "$OPS" /E /NFL /NDL /NJH /NP
Copy-Item "$PACK\1-UPLOAD-TO-GITHUB\cloudformation\Managment\us-east-1\ops-monitor-reader-stackset\ops-monitor-reader-stackset-template.yaml" "$READER\" -Force
Copy-Item "$PACK\2-COMPLETE-PROJECT\$OPS\lambda\settings.json" "$OPS\lambda\settings.json" -Force
git --no-pager diff -- cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/settings.json
```
- **robocopy:** the summary should show Files Copied 8 and FAILED 0. "Extras" are your other files, such as `params.json`, and robocopy leaves them alone.
- **The diff must show only these 2 lines:**
  - `"alert_regions": [...]` becomes `"alert_regions": []`
  - `"alarm_mode": "central"` becomes `"alarm_mode": "member"`
- **If the diff shows any other line,** that's your own change to `settings.json`. Undo the copy and edit the 2 lines by hand, then save as UTF-8:
  ```powershell
  git checkout -- cloudformation/production/security-Infra/us-east-1/ops-monitor/lambda/settings.json
  notepad "$OPS\lambda\settings.json"
  ```

**5. Check exactly what changed**
```powershell
git status --short
```
You should see 10 lines:
- 9 lines starting with `M`: the reader template, `ops-monitor-template.yaml`, `opsmon.py`, `report.py`, `settings.json` and 4 files in `checks`.
- 1 line starting with `??`, for `lambda/pdf.py`.

If the reader template shows `??` instead of `M`, your template file has another name. Delete the copied file, and add the line `- sns:ListSubscriptionsByTopic` to your own template by hand.

**6. Commit and push**
```powershell
git add cloudformation/production/security-Infra/us-east-1/ops-monitor cloudformation/Managment/us-east-1/ops-monitor-reader-stackset
git commit -m "ops-monitor: DaysToExpiry alarm per version row (WAF); BAU/FinOps email with the full report as a PDF"
git push origin feat/ops-monitor
```

If Git asks "Please tell me who you are", run these once, then commit again:
```powershell
git config --global user.name "Kunal Shrivastava"
git config --global user.email "<your GitHub email>"
```

**Don't:**
- cut or delete any folder;
- add `/MIR` to robocopy, because it deletes your other files;
- copy `params.json` from the zip.

**After the push:** open the PR from `feat/ops-monitor` to main and check that "Files changed" shows 10, then merge. After that, run the pipelines as in steps 6–7 of the guide:
1. Reader StackSet with action `plan`, then `deploy`.
2. The Lambda pipeline with deploy `no`, then `yes`. Expect only Modify `Function`.
3. ops-monitor-run-now.

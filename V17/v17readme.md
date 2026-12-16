The Lambda doesn't check release dates or approval dates at all. What the console can't show is a RHEL patch's release date, and the Lambda doesn't need it. It works backwards from two things AWS does expose: the server's install schedule and the result of its last install.

**The rule, for each server with missing patches**
1. Find the server's install association in State Manager: the one whose Operation is Install. For sev-02 that's `InstallPatches-m8yaz`, with schedule `cron(0 4 ? * FRI *)`.
2. Work out from the schedule when the last install was due: Fri 11 Dec 04:00 UTC. If that time was less than 6 hours ago, it uses the install before it instead, because that one may still be running.
3. Check the server's last install run. It must have run at or after that time (sev-02's ran at 04:10 on 11 Dec) and ended Success.
4. Check the patch state. No patch may be Failed.

If all four hold, the missing patches are "waiting", and the next scheduled time (Fri 18 Dec 04:00 UTC) is shown as the install date. If any one fails, the server is reported as a problem: a missed install, a failed install, a failed patch, or no install schedule.

**Why that's enough**
- Patch Manager only lists a patch as Missing once the baseline has approved it.
- An install run installs every approved missing patch, and marks any it can't install as Failed.
- So a patch that is still Missing after an on-time, successful install, with nothing Failed, was approved after that install. It isn't waiting for approval. It's already approved and waiting for the next install.

**What it can't catch**
It can't catch a patch that every install skips without marking it Failed. That shouldn't happen within one patch policy. It could happen if a server is covered by two policies with different baselines, and then the patch would show as waiting every week.

I can add a safeguard: remember which patches each server was waiting for, and report any that are still missing after that install. It needs one more read permission (`ssm:DescribeInstancePatches`), so it's best added before you update the reader role. Should I add it to 14.7?

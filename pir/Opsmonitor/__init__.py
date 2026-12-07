"""Every check ops-monitor can run. To add one, write checks/<name>.py and list it in ALL below.

A check module defines:
  ID           short name, used in settings.json, ENABLED_CHECKS, the run event and the email
  TITLE        one line for the email
  SCOPE        "region":  scan() runs once per account and Region
               "account": scan() runs once per account (global services such as IAM), in us-east-1
               "central": no scans, only finish()
  DEFAULTS     default settings. settings.json and the run event can override them. Every check also
               accepts "regions": a list that narrows the Regions it scans.
  PERMISSIONS  read-only IAM actions the reader role needs (add them to the role's template inside
               ops-monitor-reader-stackset-template.yaml, under TemplateBody)
  SHORT        optional, a short name for the email subject and the per-account counts, for example "EBS"
  ADVICE       optional, one line for the email: how to fix what the check reports
  CATEGORY     optional, the part of the report it is in: "BAU" (the default) or "FinOps" (cost checks).
               "category" in its settings.json block overrides it
  ON_DEMAND    optional, True = not part of the daily run unless listed in ENABLED_CHECKS
  ALWAYS_REGIONS        optional, Regions to scan even if REGIONS leaves them out
  CENTRAL_PERMISSIONS   optional, actions finish() needs on the Lambda's own role (ops-monitor-template.yaml)

  scan(target, settings, out)          target.account, target.region, target.now, target.client("ec2")
  finish(ctx, settings, out, scans)    optional; once, in the central account, after all scans
  headline(counts, settings)           optional; one line of totals for the email, from out.count() numbers

"out" records the results: out.issue(key, text, details=[...]), out.seen(key, label), out.action(text),
out.error(text), out.note(text), out.count(name, value) (summed over every account and Region for
headline()), and out.data (a dict that finish() can read from each scan).
Every check also accepts the settings "regions" (narrows the Regions it scans) and "exceptions" (issues to
accept, each with a reason and an optional end date: see valid_exceptions() in opsmon.py).
Keys must stay the same from run to run (for example a resource ID): that is how the report tells new
issues from old ones, and what was added or removed since the last run.
An issue is listed in every report until it's gone. For an event, such as a failed job, use
out.issue(key, text, once=True): it's listed in the first report that finds it, then only counted.
"""
from . import backup_jobs, ebs_unattached, iam_unused_policies, log_retention, patch_compliance, waf_amr

ALL = {m.ID: m for m in (waf_amr, backup_jobs, patch_compliance, ebs_unattached, log_retention,
                         iam_unused_policies)}

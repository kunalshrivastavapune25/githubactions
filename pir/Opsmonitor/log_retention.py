"""log-retention: CloudWatch log groups whose events never expire and that already hold a lot of data.

A log group without a retention period keeps its events forever (CloudWatch doesn't return
retentionInDays for it). Only groups holding min_stored_gib or more are reported one by one; the summary
counts all of them.
"""
ID = "log-retention"
TITLE = "CloudWatch log groups that never expire"
SHORT = "logs"
CATEGORY = "FinOps"   # the report's FinOps part (cost)
ADVICE = ("Set a retention period on the log group: RetentionInDays in its CloudFormation template, or Actions > "
          "Edit retention setting in the CloudWatch console. Choose what your logging policy requires.")
SCOPE = "region"
DEFAULTS = {"min_stored_gib": 1}
PERMISSIONS = ["logs:DescribeLogGroups"]
GIB = 1024 ** 3


def scan(t, settings, out):
    logs = t.client("logs")
    never = large = 0
    large_bytes = never_bytes = 0
    for page in logs.get_paginator("describe_log_groups").paginate():
        for group in page.get("logGroups", []):
            if group.get("retentionInDays"):
                continue
            never += 1
            stored = group.get("storedBytes", 0)
            never_bytes += stored
            if stored >= settings["min_stored_gib"] * GIB:
                large += 1
                large_bytes += stored
                out.issue(f"log-group|{group['logGroupName']}",
                          f"{group['logGroupName']}: never expires, {stored / GIB:.1f} GiB stored.")
    out.count("never", never)
    out.count("never_bytes", never_bytes)
    out.count("large", large)
    if never:
        out.note(f"{t.account} {t.region}: {never} log group(s) never expire; {large} of them hold "
                 f"{settings['min_stored_gib']:g} GiB or more ({large_bytes / GIB:.1f} GiB together).")


def headline(counts, settings):
    if not counts.get("never"):
        return "Every log group has a retention period."
    return (f"{counts['never']:,} log group(s) never expire, {counts.get('never_bytes', 0) / GIB:,.1f} GiB stored in "
            f"them; {counts.get('large', 0):,} hold {settings['min_stored_gib']:g} GiB or more (listed below).")

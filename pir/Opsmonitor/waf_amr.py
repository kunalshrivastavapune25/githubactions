"""waf-amr: AWS WAF managed rule groups.

In each account and Region: reads every web ACL (Firewall Manager first and last rule groups too) and
records each managed rule group version in use; reads the DaysToExpiry metrics of the last 3 days and reports
versions close to expiry. AWS WAF publishes DaysToExpiry only for static versions, in the account and Region of
a web ACL that gets traffic. Each rule group version with a DaysToExpiry metric there is a "version row".
With alarm_mode "member", it also reads that account's CloudWatch alarms on DaysToExpiry: every version row must
have an alarm whose SNS topic has a confirmed subscription (checked from the central account, below).

Then once, in the central account:
  - With fms_regions, reads the Firewall Manager WAF policies (the central account must be the Firewall
    Manager administrator): their managed rule groups and versions, and a fingerprint of each policy's
    settings, so a change made in the console shows in the next report. CloudFormation drift detection
    doesn't cover Firewall Manager policies.
  - Looks up each rule group's SNS topic and checks that every subscription_emails address (empty = the
    NOTIFY_EMAIL addresses) is subscribed to every topic in use and to the waf-amr-alerts topic in each of
    alert_regions (empty: no alerts topic). With auto_subscribe it creates what's missing (SNS can remove email
    subscriptions; CloudFormation can't see that); without, it only reports it.
  - With alarm_mode "member": for every version row of every account, an alarm on its DaysToExpiry metric
    (one alarm per metric, or a query over DaysToExpiry such as Metrics Insights), with its actions enabled,
    whose SNS topic has at least one confirmed subscription. Topics are read with the reader role of the
    topic's account (sns:ListSubscriptionsByTopic).
  - With alarm_mode "central", checks that this account has the expiry alarm in each Region where versioned
    rule groups are used, and that the accounts using them share their metrics with it (CloudWatch
    cross-account observability).
  - Checks every pinned version in use (web ACLs and Firewall Manager policies) against AWS WAF's list of
    available versions: a version that is no longer listed is scheduled to expire. This needs no metric, so it
    works for web ACLs without traffic too.
  - Says every day what DaysToExpiry showed: the nearest expiry, or that no account had a value.
"""
import hashlib
import json
from datetime import timedelta

from botocore.exceptions import ClientError

ID = "waf-amr"
TITLE = "AWS WAF managed rule groups"
SHORT = "WAF"
ADVICE = ("Each line says what to change. Alarms: in the account and Region named, create a CloudWatch alarm on the "
          "version's DaysToExpiry metric, with an SNS topic that emails your team, and confirm the email. "
          "Subscriptions: subscribe the address in the SNS console in that Region and confirm it.")
SCOPE = "region"
ALWAYS_REGIONS = ["us-east-1"]   # CloudFront web ACLs and their metrics are in us-east-1
DEFAULTS = {
    "expiry_warn_days": 60,
    "expiry_alarm_name": "waf-amr-DaysToExpiry",
    "alerts_topic_name": "waf-amr-alerts",
    "alert_regions": ["us-east-1"],
    "filter_mode": "none",       # "in-use": keep the AWS Managed Rules filter equal to the groups in use
    "auto_subscribe": True,      # False: report missing subscriptions, don't create them
    "alarm_mode": "member",      # "member": in each account and Region, an alarm with a confirmed SNS subscription
                                 # for every version row (DaysToExpiry metric); "central": one alarm per Region in
                                 # the central account, with metric links; "off": don't check alarms
    "fms_regions": [],           # Regions of your Firewall Manager WAF policies; [] = don't read the policies
    "subscription_emails": [],   # addresses that must get the rule group and alarm emails; [] = NOTIFY_EMAIL's
}
PERMISSIONS = ["wafv2:ListWebACLs", "wafv2:GetWebACL", "wafv2:DescribeManagedRuleGroup",
               "cloudwatch:ListMetrics", "cloudwatch:GetMetricData", "cloudwatch:DescribeAlarms",
               "sns:ListSubscriptionsByTopic"]   # the last: the alarm topics of alarm_mode "member"
CENTRAL_PERMISSIONS = ["sns:ListSubscriptions", "sns:Subscribe", "sns:GetSubscriptionAttributes",
                       "sns:SetSubscriptionAttributes", "sns:GetTopicAttributes", "fms:ListPolicies",
                       "fms:GetPolicy", "cloudwatch:DescribeAlarms", "oam:ListSinks", "oam:ListAttachedLinks",
                       "wafv2:ListAvailableManagedRuleGroupVersions"]
CLOUDFRONT_REGION = "us-east-1"
METRIC_LOOKBACK = timedelta(days=3)   # DaysToExpiry comes only while a web ACL gets traffic
METRIC_LINK_TYPE = "AWS::CloudWatch::Metric"


def code(err):
    return err.response.get("Error", {}).get("Code", "Error")


def list_all(call, key):
    """Every item of a NextToken-paginated call."""
    items, token = [], None
    while True:
        page = call(**({"NextToken": token} if token else {}))
        items.extend(page.get(key) or [])
        token = page.get("NextToken")
        if not token:
            return items


def extract_managed_groups(web_acl):
    """Managed rule groups used by one web ACL: its own rules plus Firewall Manager first/last groups.

    A ManagedRuleGroupStatement can only be a top-level rule statement, so this list is complete.
    """
    found = []
    for rule in web_acl.get("Rules") or []:
        stmt = (rule.get("Statement") or {}).get("ManagedRuleGroupStatement")
        if stmt:
            found.append(("rule", stmt))
    for key, placement in (("PreProcessFirewallManagerRuleGroups", "fms-first"),
                           ("PostProcessFirewallManagerRuleGroups", "fms-last")):
        for group in web_acl.get(key) or []:
            stmt = (group.get("FirewallManagerStatement") or {}).get("ManagedRuleGroupStatement")
            if stmt:
                found.append((placement, stmt))
    return [{"placement": placement, "vendor": stmt.get("VendorName"), "name": stmt.get("Name"),
             "version": stmt.get("Version") or "Default"} for placement, stmt in found]


def desired_filter(group_names):
    return {"managed_rule_group": sorted(set(group_names))}


def normalize_policy(text):
    """Parse a FilterPolicy string so two policies can be compared regardless of order."""
    if not text:
        return None
    try:
        obj = json.loads(text)
    except ValueError:
        return text
    if not isinstance(obj, dict):
        return obj
    return {k: sorted(v) if isinstance(v, list) else v for k, v in obj.items()}


def read_web_acls(waf, scope):
    usages, marker = [], None
    while True:
        kwargs = {"Scope": scope, "Limit": 100}
        if marker:
            kwargs["NextMarker"] = marker
        page = waf.list_web_acls(**kwargs)
        for summary in page.get("WebACLs", []):
            acl = waf.get_web_acl(Name=summary["Name"], Scope=scope, Id=summary["Id"])["WebACL"]
            for usage in extract_managed_groups(acl):
                usage.update(scope=scope, web_acl=acl["Name"], fms=bool(acl.get("ManagedByFirewallManager")))
                usages.append(usage)
        new_marker = page.get("NextMarker")
        if not new_marker or new_marker == marker or not page.get("WebACLs"):
            return usages
        marker = new_marker


def latest_values(cloudwatch, metrics, now):
    """Yield (dimensions, days left now or None) for each metric, from its newest value of the last 3 days.

    GetMetricData returns the newest value first. A value from earlier is brought to now: minus the days since.
    """
    for start in range(0, len(metrics), 500):
        chunk = metrics[start:start + 500]
        queries = [{"Id": f"m{i}", "ReturnData": True,
                    "MetricStat": {"Metric": m, "Period": 3600, "Stat": "Minimum"}} for i, m in enumerate(chunk)]
        values, token = {}, None
        while True:
            kwargs = {"MetricDataQueries": queries, "StartTime": now - METRIC_LOOKBACK, "EndTime": now}
            if token:
                kwargs["NextToken"] = token
            resp = cloudwatch.get_metric_data(**kwargs)
            for result in resp.get("MetricDataResults", []):
                if result.get("Values") and result["Id"] not in values:
                    when = (result.get("Timestamps") or [None])[0]
                    age = max((now - when).total_seconds(), 0) / 86400 if when else 0
                    values[result["Id"]] = round(result["Values"][0] - age)
            token = resp.get("NextToken")
            if not token:
                break
        for i, m in enumerate(chunk):
            yield {d["Name"]: d["Value"] for d in m.get("Dimensions", [])}, values.get(f"m{i}")


def metric_group(dims, in_use):
    """(scope, vendor, name, version) of a DaysToExpiry metric, or None without a ManagedRuleGroup dimension.

    AWS documents the dimensions Region, ManagedRuleGroup, Vendor and Version. A metric without Vendor or
    Version takes them from the web ACL that uses the rule group (WebACL dimension). The scope is where that
    version is in use here; otherwise a Region dimension means REGIONAL (CloudFront metrics have none).
    """
    name = dims.get("ManagedRuleGroup")
    if not name:
        return None
    mine = [key for key in in_use if key[2] == name]
    if dims.get("WebACL"):
        mine = [key for key in mine if dims["WebACL"] in in_use[key]] or mine
    vendor = dims.get("Vendor") or next((key[1] for key in mine), "AWS")
    version = dims.get("Version") or next((key[3] for key in mine if key[3] != "Default"), "(version not given)")
    order = ("REGIONAL", "CLOUDFRONT") if dims.get("Region") else ("CLOUDFRONT", "REGIONAL")
    scope = next((sc for sc in order if (sc, vendor, name, version) in in_use), order[0])
    return scope, vendor, name, version


def scan(t, settings, out):
    usages = []
    waf = t.client("wafv2")
    for scope in ["REGIONAL"] + (["CLOUDFRONT"] if t.region == CLOUDFRONT_REGION else []):
        try:
            usages.extend(read_web_acls(waf, scope))
        except ClientError as err:
            out.error(f"cannot read {scope} web ACLs ({code(err)})")
    in_use = {}
    for u in usages:
        in_use.setdefault((u["scope"], u["vendor"], u["name"], u["version"]), set()).add(u["web_acl"])
    for (scope, vendor, name, version), acls in sorted(in_use.items()):
        out.seen(f"rg|{scope}|{vendor}|{name}|{version}",
                 f"rule group {vendor}/{name} {version} in use ({scope}, {len(acls)} web ACL(s))")

    alarms, expiry, listed, rows = None, {}, 0, {}
    cloudwatch = t.client("cloudwatch")
    try:
        metrics = []
        for page in cloudwatch.get_paginator("list_metrics").paginate(Namespace="AWS/WAFV2", MetricName="DaysToExpiry"):
            metrics.extend(page.get("Metrics", []))
        listed = len(metrics)
        for dims, days in latest_values(cloudwatch, metrics, t.now):
            group = metric_group(dims, in_use)
            if group is None:
                continue
            out.seen("metric|" + "|".join(group), f"DaysToExpiry metric for {group[1]}/{group[2]} {group[3]} ({group[0]})")
            rows.setdefault(group, []).append(dims)
            if days is not None:
                expiry[group] = min(days, expiry.get(group, days))
        lowest = {group: days for group, days in expiry.items() if days <= settings["expiry_warn_days"]}
        for (scope, vendor, name, version), days in sorted(lowest.items()):
            pinned = sorted(in_use.get((scope, vendor, name, version), []))
            used = (f"Pinned by: {', '.join(pinned)}. Move pinned web ACLs to a newer version (Firewall Manager "
                    f"web ACLs: in the Firewall Manager policy)." if pinned
                    else "Not pinned by any web ACL here (likely the default version, which AWS moves for you).")
            out.issue(f"expiring|{scope}|{vendor}|{name}|{version}",
                      f"{vendor}/{name} {version} ({scope}) expires in {days:g} days. {used}")
    except ClientError as err:
        out.error(f"cannot check DaysToExpiry ({code(err)})")
    if settings["alarm_mode"] == "member" and rows:
        try:
            alarms = expiry_alarms(cloudwatch)
        except ClientError as err:
            out.error(f"cannot read the CloudWatch alarms ({code(err)})")
    out.data.update(usages=usages, alarms=alarms, rows=rows, expiry=expiry, metrics_listed=listed)


def expiry_alarms(cloudwatch):
    """This account's metric alarms on DaysToExpiry, in this Region: name, actions enabled, SNS topics, and what
    they cover: "all" (an expression over DaysToExpiry, such as a Metrics Insights query) or the dimension sets of
    the DaysToExpiry metrics they watch (an alarm on one metric, or metric math over metrics)."""
    found = []
    for page in cloudwatch.get_paginator("describe_alarms").paginate(AlarmTypes=["MetricAlarm"]):
        for alarm in page.get("MetricAlarms", []):
            covers = []
            if alarm.get("Namespace") == "AWS/WAFV2" and alarm.get("MetricName") == "DaysToExpiry":
                covers.append({d["Name"]: d["Value"] for d in alarm.get("Dimensions") or []})
            for m in alarm.get("Metrics") or []:
                metric = (m.get("MetricStat") or {}).get("Metric") or {}
                if metric.get("Namespace") == "AWS/WAFV2" and metric.get("MetricName") == "DaysToExpiry":
                    covers.append({d["Name"]: d["Value"] for d in metric.get("Dimensions") or []})
                elif "DaysToExpiry" in (m.get("Expression") or ""):
                    covers = "all"
                    break
            if covers:
                found.append({"name": alarm["AlarmName"], "enabled": alarm.get("ActionsEnabled", True), "covers": covers,
                              "topics": [a for a in alarm.get("AlarmActions") or [] if a.split(":")[2:3] == ["sns"]]})
    return found


def finish(ctx, settings, out, scans):
    usages = [{**u, "account": s.account, "region": s.region} for s in scans for u in s.data.get("usages", [])]
    policies = read_fms_policies(ctx, settings, out)

    # SNS topic of each rule group in use (web ACLs and Firewall Manager policies). No topic = not versioned.
    topics = {}
    lookups = [(u["vendor"], u["name"], u["scope"], u["account"], u["region"]) for u in usages]
    lookups += [(g["vendor"], g["name"], p["scope"], ctx.account, p["region"])
                for p in policies for g in p["groups"]]
    for vendor, name, scope, account, region in lookups:
        if (vendor, name) in topics:
            continue
        try:
            waf = ctx.reader_session(account).client("wafv2", region_name=region)
            topics[(vendor, name)] = waf.describe_managed_rule_group(VendorName=vendor, Name=name,
                                                                     Scope=scope).get("SnsTopicArn")
        except ClientError as err:
            topics[(vendor, name)] = None
            out.error(f"cannot look up the SNS topic of {vendor}/{name} in {account} ({code(err)})")

    # The expiry alarm must cover every account and Region where versioned rule groups are used.
    versioned = sorted({(s.account, s.region) for s in scans
                        if any(topics.get((u["vendor"], u["name"])) for u in s.data.get("usages", []))})
    if settings["alarm_mode"] == "member":
        check_member_alarms(ctx, out, scans)
    elif settings["alarm_mode"] == "central":
        check_central_alarm(ctx, settings, out, versioned)

    # DaysToExpiry of every version, the lowest value of any account; a Firewall Manager policy that pins a
    # version close to expiry: name the policy to change.
    expiry = {}
    for s in scans:
        for group, days in s.data.get("expiry", {}).items():
            expiry[group] = min(days, expiry.get(group, days))
    for p in policies:
        for g in p["groups"]:
            days = expiry.get((p["scope"], g["vendor"], g["name"], g["version"]))
            if g["version"] != "Default" and days is not None and days <= settings["expiry_warn_days"]:
                out.issue(f"fms-expiring|{p['region']}|{p['id']}|{g['vendor']}|{g['name']}|{g['version']}",
                          f"Firewall Manager policy {p['name']} ({p['region']}) pins {g['vendor']}/{g['name']} "
                          f"{g['version']}, which expires in {days:g} days. Change the version in the policy, "
                          f"then update its IaC.")

    pinned = check_available_versions(ctx, settings, out, usages, policies, expiry)
    expiry_summary(settings, out, scans, expiry, pinned)

    if settings["subscription_emails"] or ctx.cfg["emails"]:
        reconcile_subscriptions(ctx, settings, out, topics, policies)
    else:
        out.error("NOTIFY_EMAIL is not set, so the SNS subscriptions were not checked")

    web_acls = {(u["account"], u["region"], u["web_acl"]) for u in usages}
    versions = {(u["vendor"], u["name"], u["version"]) for u in usages}
    out.count("web_acls", len(web_acls))
    out.count("versions", len(versions))
    if settings["fms_regions"]:
        out.count("policies", len(policies))
        out.count("policy_groups", sum(len(p["groups"]) for p in policies))
        out.count("pinned", sum(g["version"] != "Default" for p in policies for g in p["groups"]))
    no_topic = sorted(f"{v}/{n}" for (v, n), arn in topics.items() if not arn)
    if no_topic:
        out.note(f"No SNS topic (not versioned, nothing to subscribe to): {', '.join(no_topic)}")


def read_fms_policies(ctx, settings, out):
    """The Firewall Manager WAF policies in fms_regions, with their managed rule groups.

    Records each policy's rule group versions and a fingerprint of all its settings, so that a change made in
    the console shows as added/removed in the next report.
    """
    found = []
    for region in dict.fromkeys(settings["fms_regions"]):
        fms = ctx.central.client("fms", region_name=region)
        try:
            summaries = list_all(lambda **kw: fms.list_policies(MaxResults=100, **kw), "PolicyList")
        except ClientError as err:
            out.error(f"cannot read the Firewall Manager policies in {region} ({code(err)}). The central account "
                      f"must be the Firewall Manager administrator.")
            continue
        for summary in summaries:
            if summary.get("SecurityServiceType") != "WAFV2":
                continue
            try:
                policy = fms.get_policy(PolicyId=summary["PolicyId"])["Policy"]
                data = json.loads(policy["SecurityServicePolicyData"].get("ManagedServiceData") or "{}")
            except ClientError as err:
                out.error(f"cannot read Firewall Manager policy {summary.get('PolicyName')} in {region} ({code(err)})")
                continue
            except ValueError:
                out.error(f"cannot parse Firewall Manager policy {summary.get('PolicyName')} in {region}")
                continue
            types = [policy.get("ResourceType")] + list(policy.get("ResourceTypeList") or [])
            entry = {"region": region, "id": summary["PolicyId"], "name": policy.get("PolicyName", summary["PolicyId"]),
                     "scope": "CLOUDFRONT" if "AWS::CloudFront::Distribution" in types else "REGIONAL", "groups": []}
            for key, placement in (("preProcessRuleGroups", "first"), ("postProcessRuleGroups", "last")):
                for group in data.get(key) or []:
                    ident = group.get("managedRuleGroupIdentifier")
                    if group.get("ruleGroupType") == "ManagedRuleGroup" and ident:
                        # A version applies only with versionEnabled; otherwise the policy uses the default version.
                        version = ident.get("version") if ident.get("versionEnabled") else None
                        entry["groups"].append({"vendor": ident.get("vendorName"),
                                                "name": ident.get("managedRuleGroupName"),
                                                "version": version or "Default", "placement": placement})
            found.append(entry)
            settings_only = {k: v for k, v in policy.items()
                             if k not in ("PolicyId", "PolicyArn", "PolicyUpdateToken", "PolicyStatus")}
            settings_only["SecurityServicePolicyData"] = {**policy["SecurityServicePolicyData"],
                                                          "ManagedServiceData": data}
            text = json.dumps(settings_only, sort_keys=True, default=str)
            fingerprint = hashlib.sha256(text.encode()).hexdigest()[:12]
            out.seen(f"fms-settings|{region}|{entry['id']}|{fingerprint}",
                     f"Firewall Manager policy {entry['name']} ({region}): settings fingerprint {fingerprint}")
            for g in entry["groups"]:
                out.seen(f"fms|{region}|{entry['id']}|{g['vendor']}|{g['name']}|{g['version']}",
                         f"Firewall Manager policy {entry['name']} ({region}): {g['vendor']}/{g['name']} "
                         f"{g['version']} ({g['placement']} rule group)")
    return found


def check_available_versions(ctx, settings, out, usages, policies, expiry):
    """Each pinned version in use must still be in AWS WAF's list of available versions: a version that is no
    longer listed is scheduled to expire. That needs no metric. Returns {(scope, vendor, name, version): state}
    with state "available", "scheduled" or "unknown" (the list couldn't be read)."""
    users = {}   # (scope, vendor, name, version) -> {API Region: who pins it there}
    for u in usages:
        if u["version"] != "Default":
            region = CLOUDFRONT_REGION if u["scope"] == "CLOUDFRONT" else u["region"]
            who = f"web ACL {u['web_acl']} ({u['account']} {u['region']})" + (" (Firewall Manager)" if u["fms"] else "")
            users.setdefault((u["scope"], u["vendor"], u["name"], u["version"]), {}).setdefault(region, set()).add(who)
    for p in policies:
        for g in p["groups"]:
            if g["version"] != "Default":
                region = CLOUDFRONT_REGION if p["scope"] == "CLOUDFRONT" else p["region"]
                users.setdefault((p["scope"], g["vendor"], g["name"], g["version"]), {}).setdefault(region, set()).add(
                    f"Firewall Manager policy {p['name']} ({p['region']})")

    lists, state = {}, {}

    def available(scope, region, vendor, name):
        """(version names, default version) of one rule group in one Region, or None if it can't be read."""
        key = (scope, region, vendor, name)
        if key not in lists:
            try:
                waf = ctx.central.client("wafv2", region_name=region)
                names, default, marker = set(), None, None
                while True:
                    kwargs = {"VendorName": vendor, "Name": name, "Scope": scope, "Limit": 100}
                    if marker:
                        kwargs["NextMarker"] = marker
                    page = waf.list_available_managed_rule_group_versions(**kwargs)
                    names.update(v["Name"] for v in page.get("Versions") or [])
                    default = page.get("CurrentDefaultVersion") or default
                    marker = page.get("NextMarker")
                    if not marker or not page.get("Versions"):
                        break
                lists[key] = (names, default)
            except ClientError as err:
                lists[key] = None
                out.error(f"cannot list the available versions of {vendor}/{name} ({scope}, {region}) ({code(err)})")
        return lists[key]

    for group, by_region in sorted(users.items()):
        scope, vendor, name, version = group
        found = {region: available(scope, region, vendor, name) for region in sorted(by_region)}
        gone = [region for region, lst in found.items() if lst is not None and version not in lst[0]]
        if not gone:
            state[group] = "available" if all(lst is not None for lst in found.values()) else "unknown"
            continue
        state[group] = "scheduled"
        who = sorted(set().union(*by_region.values()))
        default = found[gone[0]][1]
        move = f"Move to {default} or another available version" if default else "Move to an available version"
        where = "in the Firewall Manager policy" if any("Firewall Manager" in w for w in who) else "in the web ACL"
        days = expiry.get(group)
        if days is not None and days <= settings["expiry_warn_days"]:
            continue   # already reported with its days, per account and per Firewall Manager policy
        if days is not None:
            out.note(f"{vendor}/{name} {version} ({scope}) is scheduled to expire in {days:g} days. {move} "
                     f"{where} before then. Pinned by: {', '.join(who)}.")
        else:
            out.issue(f"unavailable|{scope}|{vendor}|{name}|{version}",
                      f"{vendor}/{name} {version} ({scope}) is scheduled to expire: AWS WAF no longer lists it as an "
                      f"available version, and no DaysToExpiry value says when. {move} {where}, then update its IaC.",
                      details=[f"Pinned by: {', '.join(who)}"])
    return state


def expiry_summary(settings, out, scans, expiry, pinned):
    """One line every day on what DaysToExpiry showed, and the pinned versions' state, so a quiet report still
    says that expiry was checked."""
    listed = sum(s.data.get("metrics_listed", 0) for s in scans)
    accounts = len({s.account for s in scans if s.data.get("metrics_listed")})
    if expiry:
        days, (scope, vendor, name, version) = min((d, g) for g, d in expiry.items())
        out.count("nearest_days", days)
        out.note(f"DaysToExpiry: {len(expiry)} version(s) with a value, in {accounts} account(s). The nearest: "
                 f"{vendor}/{name} {version} ({scope}), {days:g} days.")
    elif listed:
        out.note(f"DaysToExpiry: {listed} metric(s) in {accounts} account(s), but none had a value in the last "
                 f"{METRIC_LOOKBACK.days} days. AWS WAF sends it only while a web ACL gets traffic.")
    else:
        out.note(f"DaysToExpiry: no metric in any of the {len({s.account for s in scans})} account(s) scanned. AWS WAF "
                 f"publishes it only for static versions, in the account and Region of a web ACL that gets traffic.")
    if pinned:
        scheduled = sorted(g for g, st in pinned.items() if st == "scheduled")
        unknown = sum(st == "unknown" for st in pinned.values())
        out.count("pinned_versions", len(pinned))
        out.count("scheduled_versions", len(scheduled))
        if scheduled:
            text = (f"Pinned versions in use: {len(pinned)}. Scheduled to expire: {len(scheduled)}, "
                    + ", ".join(f"{v}/{n} {ver} ({sc})" for sc, v, n, ver in scheduled) + ".")
        elif not unknown:
            text = f"Pinned versions in use: {len(pinned)}, all still available: none is scheduled to expire."
        else:
            text = f"Pinned versions in use: {len(pinned)}. None of those checked is scheduled to expire."
        if unknown:
            text += f" Not checked: {unknown} (see COULD NOT CHECK)."
        out.note(text)


def check_member_alarms(ctx, out, scans):
    """alarm_mode "member": in each account and Region, every version row (a rule group version with a DaysToExpiry
    metric) has an alarm on that metric, with its actions enabled, whose SNS topic has a confirmed subscription."""
    subs = {}

    def subscriptions(arn):
        """(confirmed, pending) endpoints of a topic, read in the topic's account; None if it can't be read."""
        if arn not in subs:
            region, account = arn.split(":")[3], arn.split(":")[4]
            try:
                sns = ctx.reader_session(account).client("sns", region_name=region)
                confirmed, pending = [], []
                for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=arn):
                    for sub in page.get("Subscriptions", []):
                        if sub.get("SubscriptionArn") == "PendingConfirmation":
                            pending.append(sub.get("Endpoint", ""))
                        elif sub.get("SubscriptionArn") != "Deleted":
                            confirmed.append(sub.get("Endpoint", ""))
                subs[arn] = (confirmed, pending)
            except ClientError as err:
                subs[arn] = None
                out.error(f"cannot list the subscriptions of {arn} ({code(err)}); the reader role in {account} needs "
                          f"sns:ListSubscriptionsByTopic")
        return subs[arn]

    rows = good = 0
    for s in scans:
        alarms = s.data.get("alarms")
        if alarms is None:                     # no version rows, or the alarms couldn't be read (said above)
            continue
        for group, metric_dims in sorted(s.data.get("rows", {}).items()):
            rows += 1
            scope, vendor, name, version = group
            label = f"{vendor}/{name} {version} ({scope})"
            mine = [a for a in alarms if a["covers"] == "all" or any(d in a["covers"] for d in metric_dims)]
            if not mine:
                out.issue(f"no-alarm|{scope}|{vendor}|{name}|{version}", f"No DaysToExpiry alarm for {label}. Create "
                          f"one on its DaysToExpiry metric, with an SNS topic that emails your team.",
                          account=s.account, region=s.region)
                continue
            problems, ok, unknown = [], False, False
            for alarm in mine:
                if not alarm["enabled"]:
                    problems.append(f"alarm {alarm['name']} has its actions disabled")
                elif not alarm["topics"]:
                    problems.append(f"alarm {alarm['name']} has no SNS action")
                for arn in alarm["topics"] if alarm["enabled"] else ():
                    got = subscriptions(arn)
                    if got is None:
                        unknown = True
                    elif got[0]:
                        ok = True
                    else:
                        problems.append(f"the topic {arn} of alarm {alarm['name']} has no confirmed subscription"
                                        + (f" ({len(got[1])} waiting for confirmation)" if got[1] else ""))
            if ok:
                good += 1
            elif problems:
                out.issue(f"alarm-nobody|{scope}|{vendor}|{name}|{version}", f"The DaysToExpiry alarm for {label} "
                          f"notifies nobody: {'; '.join(problems)}.", account=s.account, region=s.region)
            elif not unknown:
                out.issue(f"alarm-nobody|{scope}|{vendor}|{name}|{version}", f"The DaysToExpiry alarm for {label} "
                          f"notifies nobody.", account=s.account, region=s.region)
    if rows:
        out.note(f"DaysToExpiry alarms: {good} of {rows} version row(s) have an alarm whose SNS topic has a confirmed "
                 f"subscription.")
    else:
        out.note("DaysToExpiry alarms: no version rows (no DaysToExpiry metric in any account), so no alarm to check.")


def check_central_alarm(ctx, settings, out, versioned):
    """alarm_mode "central": one expiry alarm per Region in this account. It sees the other accounts' metrics
    through CloudWatch cross-account observability, so each of them must be linked to this account's sink."""
    name = settings["expiry_alarm_name"]
    for region in sorted({r for _, r in versioned}):
        try:
            cloudwatch = ctx.central.client("cloudwatch", region_name=region)
            if not cloudwatch.describe_alarms(AlarmNames=[name]).get("MetricAlarms"):
                out.issue(f"central-alarm|{region}", f"The expiry alarm {name} is missing in {region}, where "
                          f"versioned rule groups are in use. Create it in the central account.")
        except ClientError as err:
            out.error(f"cannot check the expiry alarm in {region} ({code(err)})")
        sources = sorted(a for a, r in versioned if r == region and a != ctx.account)
        if not sources:
            continue
        try:
            oam = ctx.central.client("oam", region_name=region)
            sinks = list_all(lambda **kw: oam.list_sinks(**kw), "Items")
            if not sinks:
                out.issue(f"oam-sink|{region}", f"The central account isn't a CloudWatch monitoring account in "
                          f"{region}, so its expiry alarm can't see the metrics of {len(sources)} account(s) that "
                          f"use versioned rule groups there. Set up cross-account observability.")
                continue
            links = list_all(lambda **kw: oam.list_attached_links(SinkIdentifier=sinks[0]["Arn"], **kw), "Items")
            # A link belongs to the source account, so its ARN holds that account's ID.
            linked = {link["LinkArn"].split(":")[4] for link in links
                      if METRIC_LINK_TYPE in (link.get("ResourceTypes") or [])
                      and link.get("LinkArn", "").count(":") >= 5}
        except ClientError as err:
            out.error(f"cannot check CloudWatch cross-account observability in {region} ({code(err)})")
            continue
        for account in sources:
            if account not in linked:
                out.issue("oam-link", "Versioned rule groups are in use here, but this account doesn't share its "
                          "CloudWatch metrics with the central account, so the central expiry alarm can't see "
                          "them. Link it to the central account's monitoring sink.", account=account, region=region)


def reconcile_subscriptions(ctx, settings, out, topics, policies=()):
    """Check (and with auto_subscribe, keep) each address subscribed to every rule group topic and alerts topic."""
    emails = list(dict.fromkeys(e.strip() for e in (settings["subscription_emails"] or ctx.cfg["emails"]) if e.strip()))
    used_by_policy = {}
    for p in policies:
        for g in p["groups"]:
            used_by_policy.setdefault((g["vendor"], g["name"]), set()).add(p["name"])
    by_topic = {}
    for (vendor, name), arn in topics.items():
        if arn:
            entry = by_topic.setdefault(arn, {"vendors": set(), "groups": set(), "policies": set(), "alerts": False})
            entry["vendors"].add(vendor)
            entry["groups"].add(name)
            entry["policies"].update(used_by_policy.get((vendor, name), ()))
    for region in dict.fromkeys(settings["alert_regions"]):
        arn = f"arn:{ctx.partition}:sns:{region}:{ctx.account}:{settings['alerts_topic_name']}"
        by_topic.setdefault(arn, {"vendors": set(), "groups": set(), "policies": set(), "alerts": True})

    # SNS is regional: list this account's email subscriptions in every Region that has a topic to check.
    clients, existing, unreadable = {}, {}, set()
    for region in sorted({arn.split(":")[3] for arn in by_topic}):
        clients[region] = ctx.central.client("sns", region_name=region)
        try:
            for page in clients[region].get_paginator("list_subscriptions").paginate():
                for sub in page.get("Subscriptions", []):
                    if sub.get("Protocol") == "email":
                        existing[(sub["TopicArn"], sub.get("Endpoint", "").lower())] = sub["SubscriptionArn"]
        except ClientError as err:
            unreadable.add(region)
            out.error(f"cannot list SNS subscriptions in {region} ({code(err)})")

    for arn, info in sorted(by_topic.items()):
        region = arn.split(":")[3]
        if region in unreadable:
            continue
        sns = clients[region]
        if info["alerts"]:
            what, details = "alarm emails", []
        else:
            what = f"used by {len(info['groups'])} rule group(s)"
            details = [f"Rule groups: {', '.join(sorted(info['groups']))}"]
            if info["policies"]:
                what += f" in {len(info['policies'])} Firewall Manager polic{'y' if len(info['policies']) == 1 else 'ies'}"
                details.append(f"Firewall Manager policies: {', '.join(sorted(info['policies']))}")
        want = None
        if settings["filter_mode"] == "in-use" and not info["alerts"] and info["vendors"] == {"AWS"}:
            want = desired_filter(info["groups"])
        statuses, missing_topic = [], None
        for email in emails:
            sub = existing.get((arn, email.lower()))
            key = f"sub|{arn}|{email.lower()}"
            try:
                if sub is None or sub == "Deleted":
                    if info["alerts"] and missing_topic is None:
                        missing_topic = not topic_exists(sns, arn)
                        if missing_topic:
                            out.issue(f"alerts-topic|{arn}", f"The alerts topic {arn} does not exist. Create it in "
                                      f"{region}, or remove {region} from alert_regions in settings.json.")
                    if info["alerts"] and missing_topic:
                        status = "TOPIC MISSING"
                    elif settings["auto_subscribe"]:
                        kwargs = {"TopicArn": arn, "Protocol": "email", "Endpoint": email, "ReturnSubscriptionArn": True}
                        if want:
                            kwargs["Attributes"] = {"FilterPolicy": json.dumps(want)}
                        sns.subscribe(**kwargs)
                        out.action(f"Created the email subscription for {email} to {arn} ({what}).")
                        out.issue(key, f"Confirm the AWS Notifications email sent to {email} for {arn} ({what}) "
                                  f"within 48 hours.", details=details)
                        status = "created, waiting for confirmation"
                    else:
                        out.issue(key, f"No email subscription for {email} to {arn} ({what}). Subscribe it and "
                                  f"confirm the email (auto_subscribe is off).", details=details)
                        status = "MISSING"
                elif sub == "PendingConfirmation":
                    out.issue(key, f"The email subscription for {email} to {arn} ({what}) is not confirmed yet.",
                              details=details)
                    status = "waiting for confirmation"
                else:
                    status = "confirmed"
                    current = normalize_policy(
                        sns.get_subscription_attributes(SubscriptionArn=sub)["Attributes"].get("FilterPolicy"))
                    if want is not None and current != want and settings["auto_subscribe"]:
                        sns.set_subscription_attributes(SubscriptionArn=sub, AttributeName="FilterPolicy",
                                                        AttributeValue=json.dumps(want))
                        out.action(f"Updated the subscription filter for {email} to: "
                                   f"{', '.join(want['managed_rule_group'])}.")
                    elif want is not None and current != want:
                        out.issue(f"filter|{arn}|{email.lower()}", f"The subscription filter for {email} on {arn} "
                                  f"doesn't match the rule groups in use. Set it to: {json.dumps(want)}")
                    elif want is None and not info["alerts"] and isinstance(current, dict) and current:
                        missing = sorted(info["groups"] - set(current.get("managed_rule_group", [])))
                        if missing:
                            out.issue(f"filter|{arn}|{email.lower()}", f"The subscription for {email} to {arn} has "
                                      f"a filter that leaves out rule groups in use: {', '.join(missing)}. Remove the "
                                      f"filter or set filter_mode to in-use.")
            except ClientError as err:
                if info["alerts"] and code(err) == "NotFound":
                    out.issue(f"alerts-topic|{arn}", f"The alerts topic {arn} does not exist. Create it in {region}, "
                              f"or remove {region} from alert_regions in settings.json.")
                    status = "TOPIC MISSING"
                else:
                    out.error(f"could not check or create the subscription for {email} to {arn} ({code(err)})")
                    status = "ERROR"
            statuses.append(f"{email} {status}")
        out.note(f"Subscriptions to {arn} ({what}): {'; '.join(statuses)}.")


def topic_exists(sns, arn):
    try:
        sns.get_topic_attributes(TopicArn=arn)
        return True
    except ClientError as err:
        if code(err) == "NotFound":
            return False
        raise


def headline(counts, settings):
    text = (f"Web ACLs with managed rule groups: {counts.get('web_acls', 0):,}. Rule group versions in use: "
            f"{counts.get('versions', 0):,}.")
    if settings["fms_regions"]:
        text += (f" Firewall Manager WAF policies: {counts.get('policies', 0):,}, with {counts.get('policy_groups', 0):,}"
                 f" managed rule group(s), {counts.get('pinned', 0):,} of them pinned to a version.")
    if counts.get("pinned_versions"):
        scheduled = counts.get("scheduled_versions", 0)
        text += (f" Pinned versions: {counts['pinned_versions']:,}, "
                 f"{f'{scheduled:,}' if scheduled else 'none'} scheduled to expire.")
    text += (f" DaysToExpiry: nearest {counts['nearest_days']:g} days." if "nearest_days" in counts
             else " DaysToExpiry: no values.")
    return text

"""ebs-unattached: EBS volumes that aren't attached to any instance (status "available").

EC2 doesn't record when a volume was detached, so min_age_days only skips volumes created recently.
Each volume shows what its storage costs a month at monthly_price_per_gib (US East list prices, USD per
GiB-month, by volume type; change them for your Region or your discounts). IOPS and throughput charges and
snapshots aren't included.
"""
from datetime import timedelta

ID = "ebs-unattached"
TITLE = "Unattached EBS volumes"
SHORT = "EBS"
CATEGORY = "FinOps"   # the report's FinOps part (cost)
ADVICE = ("Attach the volume if it's still needed. If not, take a snapshot if the data must be kept, then delete "
          "the volume. To keep one on purpose, add an exception with a reason to settings.json.")
SCOPE = "region"
DEFAULTS = {
    "min_age_days": 7,
    "monthly_price_per_gib": {"gp3": 0.08, "gp2": 0.10, "io1": 0.125, "io2": 0.125, "st1": 0.045, "sc1": 0.015,
                              "standard": 0.05},
}
PERMISSIONS = ["ec2:DescribeVolumes"]


def monthly(cost):
    return f"about ${cost:,.0f} a month" if cost >= 1 else "under $1 a month"


def scan(t, settings, out):
    ec2 = t.client("ec2")
    cutoff = t.now - timedelta(days=settings["min_age_days"])
    prices = settings["monthly_price_per_gib"] or {}
    count = total_gib = 0
    total_cost = 0.0
    for page in ec2.get_paginator("describe_volumes").paginate(Filters=[{"Name": "status", "Values": ["available"]}]):
        for vol in page.get("Volumes", []):
            if vol["CreateTime"] > cutoff:
                continue
            count += 1
            size, kind = vol.get("Size", 0), vol.get("VolumeType", "")
            total_gib += size
            price = prices.get(kind)
            cost = f", {monthly(size * price)}" if price is not None else ""
            total_cost += size * (price or 0)
            out.count("unpriced", 0 if price is not None else 1)
            name = next((tag["Value"] for tag in vol.get("Tags", []) if tag["Key"] == "Name"), "")
            out.issue(f"volume|{vol['VolumeId']}",
                      f"{vol['VolumeId']}{f' ({name})' if name else ''}: {vol.get('Size', '?')} GiB {kind}, "
                      f"not attached, created {vol['CreateTime']:%Y-%m-%d} "
                      f"({(t.now - vol['CreateTime']).days} days ago){cost}.")
    out.count("volumes", count)
    out.count("gib", total_gib)
    out.count("cost", total_cost)
    if count:
        out.note(f"{t.account} {t.region}: {count} unattached volume(s), {total_gib} GiB in total, "
                 f"{monthly(total_cost)}.")


def headline(counts, settings):
    if not counts.get("volumes"):
        return "No unattached volumes."
    text = (f"{counts['volumes']:,} unattached volume(s), {counts.get('gib', 0):,} GiB, "
            f"{monthly(counts.get('cost', 0))} for storage at the prices in settings.json.")
    if counts.get("unpriced"):
        text += f" {counts['unpriced']:,} volume(s) of a type without a price there aren't included."
    return text

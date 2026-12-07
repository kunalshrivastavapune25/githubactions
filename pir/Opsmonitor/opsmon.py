"""ops-monitor: one Lambda that runs daily checks across every account in an AWS organization.

The framework does the shared work; each check (a file in checks/) only says what to look at.

  1. Accounts: AWS Organizations ListAccounts, or the ACCOUNT_IDS variable; never those in EXCLUDE_ACCOUNT_IDS.
  2. Sign-in, two hops: this Lambda's role (hop 1) assumes READER_ROLE_NAME, a read-only role, in each
     account (hop 2). HUB_ROLE_ARN, if set, adds one role in between (role chaining).
     Every client of the run comes from one boto3 Session, with each account's credentials (ClientFactory):
     memory then stays the same however many accounts there are.
  3. Scans: each check's scan() runs once per account and Region ("region" checks) or once per account
     ("account" checks), with several accounts in parallel. finish() then runs once, in this account.
  4. Compare: issues and inventory are compared with the previous run (S3), so the report marks what is new
     and what was resolved. Events, such as a failed backup job, are listed in one report only
     (out.issue(..., once=True)). Issues that match an exception in settings.json are listed as accepted.
  5. Report (report.py): one short email per run, also when nothing is wrong, to every address in NOTIFY_EMAIL:
     the checks in two parts (BAU and FinOps), with up to 3 rows of each list. The full report has every row,
     as a PDF. With EMAIL_SENDER set, an HTML email through Amazon SES with the PDF attached. Without it, a text
     email through SNS (SNS can't attach files) with links to the PDF: the run keeps the topic's email
     subscriptions equal to that list. Every run also saves the full report to S3: text, web page and PDF.
  6. State: saved in S3 after the email is sent, so a run that fails to send is reported again by the retry.

Run event (every field optional), for on-demand runs:
  {"checks": ["iam-unused-policies"], "accounts": ["111111111111"],
   "settings": {"iam-unused-policies": {"min_age_days": 90}}, "email": true, "source": "on-demand"}
A run that limits the accounts, overrides settings or sends no email ("email": false) doesn't update the saved state.
Every run writes the report text to CloudWatch Logs, and returns it as "report" (one list item per line), so
a test in the Lambda console shows it without email.
"""
import json
import logging
import os
import resource
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate

import boto3
from botocore.exceptions import BotoCoreError, ClientError

import checks
import report

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

HOME_REGION = "us-east-1"   # global services (IAM, Organizations) and the list of enabled Regions
TIME_RESERVE = 90            # seconds kept free at the end of a run for finish(), the report and S3
MAX_ATTACHMENT = 7 * 1024 * 1024   # a bigger PDF is linked, not attached (SES takes emails up to 10 MB, encoded)
SETTINGS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


# --------------------------------------------------------------------------- helpers
def env_list(name, default=""):
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


def as_list(value):
    if isinstance(value, str):
        return [v.strip() for v in value.split(",") if v.strip()]
    return list(value or [])


def err_text(err):
    """Short error text for the report: the AWS error code, or the exception type and message."""
    if isinstance(err, ClientError):
        return err.response.get("Error", {}).get("Code", "Error")
    return f"{type(err).__name__}: {err}"


def parse_offset(text):
    sign = -1 if text.strip().startswith("-") else 1
    hours, _, minutes = text.strip().lstrip("+-").partition(":")
    return timezone(sign * timedelta(hours=int(hours), minutes=int(minutes or 0)))


# --------------------------------------------------------------------------- configuration
def load_settings():
    try:
        with open(SETTINGS_FILE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def load_config():
    return {
        "report_topic": os.environ["REPORT_TOPIC_ARN"],
        "emails": env_list("NOTIFY_EMAIL"),                  # every address that gets the report
        "email_sender": os.environ.get("EMAIL_SENDER", ""),  # set = HTML email through Amazon SES, from this address
        "auto_subscribe": os.environ.get("AUTO_SUBSCRIBE", "true").lower() == "true",
        "reader_role": os.environ.get("READER_ROLE_NAME", "OpsMonitorReader"),
        "hub_role_arn": os.environ.get("HUB_ROLE_ARN", ""),
        "account_ids": env_list("ACCOUNT_IDS"),
        "exclude_account_ids": env_list("EXCLUDE_ACCOUNT_IDS"),
        "include_management": os.environ.get("INCLUDE_MANAGEMENT_ACCOUNT", "false").lower() == "true",
        "regions": env_list("REGIONS", "ALL"),
        "enabled_checks": env_list("ENABLED_CHECKS"),
        "state_bucket": os.environ.get("STATE_BUCKET", ""),
        "state_prefix": os.environ.get("STATE_PREFIX", "ops-monitor/"),
        "report_always": os.environ.get("REPORT_ALWAYS", "true").lower() == "true",
        "report_name": os.environ.get("REPORT_NAME", "Ops Monitor"),
        "utc_offset": os.environ.get("REPORT_UTC_OFFSET", "+00:00"),
        "max_workers": int(os.environ.get("MAX_WORKERS", "8")),
        "settings": load_settings(),
    }


def select_checks(cfg, event, errors):
    """(check module, effective settings) for every check this run should do."""
    wanted = as_list(event.get("checks")) or cfg["enabled_checks"] or [
        cid for cid, mod in checks.ALL.items() if not getattr(mod, "ON_DEMAND", False)]
    selected = []
    for cid in wanted:
        mod = checks.ALL.get(cid)
        if not mod:
            errors.append(f"Unknown check '{cid}'. Known checks: {', '.join(sorted(checks.ALL))}.")
            continue
        settings = dict(mod.DEFAULTS)
        for source in (cfg["settings"].get(cid, {}), (event.get("settings") or {}).get(cid, {})):
            for key, value in source.items():
                if key not in mod.DEFAULTS and key not in COMMON_SETTINGS:
                    errors.append(f"Unknown setting '{key}' for check {cid} (ignored).")
                    continue
                settings[key] = value
        settings["exceptions"] = valid_exceptions(cid, settings.get("exceptions") or [], errors)
        selected.append((mod, settings))
    return selected


COMMON_SETTINGS = ("regions", "exceptions", "category")   # settings every check accepts
EXCEPTION_FIELDS = ("account", "region", "match", "reason", "until")


def valid_exceptions(cid, items, errors):
    """The exceptions of one check that are complete. Each needs a reason; until is optional (YYYY-MM-DD).

    {"account": "111111111111", "region": "eu-west-1", "match": "vol-0abc", "reason": "...", "until": "2027-03-31"}
    account, region and match narrow which issues it covers (match: part of the issue's resource ID or text);
    leave them out to cover every issue of the check.
    """
    good = []
    for n, exc in enumerate(items if isinstance(items, list) else [items], 1):
        problem = None
        if not isinstance(exc, dict):
            problem = "is not a {...} object"
        elif set(exc) - set(EXCEPTION_FIELDS):
            problem = f"has unknown field(s) {', '.join(sorted(set(exc) - set(EXCEPTION_FIELDS)))}"
        elif not str(exc.get("reason", "")).strip():
            problem = "has no reason"
        elif exc.get("until"):
            try:
                datetime.strptime(str(exc["until"]), "%Y-%m-%d")
            except ValueError:
                problem = f"has until '{exc['until']}', which isn't a date like 2027-03-31"
        if problem:
            errors.append(f"Exception {n} of {cid} {problem} (ignored).")
        else:
            good.append({k: str(v).strip() for k, v in exc.items()})
    return good


def exception_for(issue, exceptions):
    """The first exception that covers this issue, or None."""
    for exc in exceptions:
        if exc.get("account") and exc["account"] != issue.account:
            continue
        if exc.get("region") and exc["region"] != issue.region:
            continue
        match = exc.get("match", "").lower()
        if match and match not in issue.key.lower() and match not in issue.text.lower():
            continue
        return exc
    return None


# --------------------------------------------------------------------------- results
@dataclass
class Issue:
    key: str
    text: str
    account: str = ""
    region: str = ""
    new: bool = False
    once: bool = False   # an event, such as a failed job: listed in one report only
    details: list = field(default_factory=list)   # extra lines, shown under the issue


class Collector:
    """What one scan (one account and Region) or one finish() of a check found.

    Keys are stored as "account|region|key", so the same resource in two places stays two items.
    """

    def __init__(self, account="", region=""):
        self.account, self.region = account, region
        self.issues, self.inventory = [], {}
        self.actions, self.errors, self.notes = [], [], []
        self.counts = {}
        self.data = {}
        self.ok = True

    def _full(self, key, account, region):
        account = self.account if account is None else account
        region = self.region if region is None else region
        return f"{account}|{region}|{key}", account, region

    def issue(self, key, text, account=None, region=None, once=False, details=None):
        """Something that needs attention. Use a key that stays the same from run to run.

        An issue is listed in every report until it's gone. once=True is for events, such as a failed job:
        listed in the first report that finds it, then only counted ("Not repeated"). details: extra lines
        shown under the issue, for long lists.
        """
        full, account, region = self._full(key, account, region)
        self.issues.append(Issue(full, text, account, region, once=once, details=list(details or [])))

    def count(self, name, value=1):
        """Add to a number the report totals over every account and Region, for the check's headline()."""
        self.counts[name] = self.counts.get(name, 0) + value

    def seen(self, key, label, account=None, region=None):
        """Something that exists (not a problem). The report lists what was added or removed since the last run."""
        full, _, _ = self._full(key, account, region)
        self.inventory[full] = label

    def action(self, text):
        """A change the check made."""
        self.actions.append(text)

    def error(self, text):
        """Something the check could not look at. The scan then counts as incomplete."""
        where = " ".join(p for p in (self.account, self.region) if p)
        self.errors.append(f"{where}: {text}" if where else text)
        self.ok = False

    def note(self, text):
        """A summary line for the report."""
        self.notes.append(text)


def target_of(key):
    account, region, _ = key.split("|", 2)
    return account, region


@dataclass
class CheckRun:
    module: object
    settings: dict
    collectors: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    inventory: dict = field(default_factory=dict)
    added: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    reported: list = field(default_factory=list)   # events already listed in an earlier report
    resolved: list = field(default_factory=list)   # (key, text): issues of the last report that are gone
    accepted: list = field(default_factory=list)   # (issue, exception): covered by an exception in settings.json
    expired: list = field(default_factory=list)    # exceptions whose until date has passed
    first_run: bool = False
    skipped: int = 0

    @property
    def id(self):
        return self.module.ID

    @property
    def errors(self):
        return [e for c in self.collectors for e in c.errors]

    @property
    def counts(self):
        total = {}
        for c in self.collectors:
            for name, value in c.counts.items():
                total[name] = total.get(name, 0) + value
        return total

    @property
    def status(self):
        if self.issues:
            return "ATTENTION"
        return "INCOMPLETE" if self.errors or self.skipped else "OK"

    def compare(self, previous, today=""):
        """Mark new issues, hold back events already reported, set aside accepted issues, and work out what was
        resolved, added or removed since the last run."""
        found = sorted((i for c in self.collectors for i in c.issues), key=lambda i: i.key)
        exceptions = self.settings.get("exceptions") or []
        active = [e for e in exceptions if not e.get("until") or e["until"] >= today]
        self.expired = [e for e in exceptions if e.get("until") and e["until"] < today]
        kept = []
        for issue in found:
            exc = exception_for(issue, active)
            if exc:
                self.accepted.append((issue, exc))
            else:
                kept.append(issue)
        found = kept
        self.inventory = {k: v for c in self.collectors for k, v in c.inventory.items()}
        if previous is None:   # nothing to compare with: list everything
            self.first_run, self.issues = True, found
            return
        ok = {(c.account, c.region) for c in self.collectors if c.ok}
        known = {**previous.get("issues", {}), **previous.get("events", {})}
        for issue in found:
            issue.new = issue.key not in known
        self.issues = [i for i in found if i.new or not i.once]
        self.reported = [i for i in found if not i.new and i.once]
        # Resolved: an issue (not an event) of the last run that is gone from a place scanned without errors.
        # State saved before this version mixes events into "issues", so it can't tell: no resolved list then.
        if previous.get("format") == 2:
            now_keys = {i.key for i in found} | {i.key for i, _ in self.accepted}
            self.resolved = sorted((k, v) for k, v in previous.get("issues", {}).items()
                                   if k not in now_keys and target_of(k) in ok)
        old = previous.get("inventory", {})
        self.added = sorted((k, v) for k, v in self.inventory.items() if k not in old)
        # Only call something removed if the place it was in was scanned without errors this time.
        self.removed = sorted((k, v) for k, v in old.items() if k not in self.inventory and target_of(k) in ok)

    def snapshot(self, previous, now):
        """State to save. Items from places that couldn't be scanned this time are kept from the previous run.
        Accepted issues aren't saved: when their exception ends, they show as NEW."""
        ok = {(c.account, c.region) for c in self.collectors if c.ok}
        previous = previous or {}
        keep = lambda items: {k: v for k, v in items.items() if target_of(k) not in ok}  # noqa: E731
        if previous.get("format") == 2:
            old_issues, old_events = previous.get("issues", {}), previous.get("events", {})
        else:   # older state: events were saved with the issues
            old_issues, old_events = {}, previous.get("issues", {})
        current = self.issues + self.reported
        return {"check": self.id, "run": now.isoformat(), "format": 2,
                "issues": {**keep(old_issues), **{i.key: i.text for i in current if not i.once}},
                "events": {**keep(old_events), **{i.key: i.text for i in current if i.once}},
                "inventory": {**keep(previous.get("inventory", {})), **self.inventory}}


@dataclass
class Target:
    """One place a check scans: an account, a Region, and a session signed in with the reader role."""
    account: str
    account_name: str
    region: str
    session: object
    partition: str
    now: datetime

    def client(self, service, region=None):
        return self.session.client(service, region_name=region or self.region)


@dataclass
class Context:
    """What finish() gets: this account's own session (for changes here) and a way to read other accounts."""
    central: object
    account: str
    partition: str
    now: datetime
    cfg: dict
    accounts: list
    reader_session: object   # function: account ID -> session signed in with the reader role


# --------------------------------------------------------------------------- accounts and sign-in
def list_accounts(base, cfg, event):
    wanted = as_list(event.get("accounts")) or cfg["account_ids"]
    names, management = {}, None
    try:   # also used for account names when the accounts are given explicitly
        org = base.client("organizations", region_name=HOME_REGION)
        for page in org.get_paginator("list_accounts").paginate():
            for acct in page["Accounts"]:
                if (acct.get("State") or acct.get("Status")) == "ACTIVE":
                    names[acct["Id"]] = acct.get("Name", acct["Id"])
        if not cfg.get("include_management"):
            # Service-managed StackSets can't put the reader role in the management account, so skip it
            try:
                management = org.describe_organization()["Organization"].get("MasterAccountId")
            except (ClientError, BotoCoreError):
                management = None
    except (ClientError, BotoCoreError):
        if not wanted:
            raise
    ids = wanted or [a for a in sorted(names) if a != management]
    excluded = set(cfg.get("exclude_account_ids") or [])   # EXCLUDE_ACCOUNT_IDS: never scanned
    return [{"Id": a, "Name": names.get(a, a)} for a in ids if a not in excluded]


class ClientFactory:
    """Makes the clients of every account from ONE boto3 Session, with that account's credentials.

    A boto3 Session keeps its own copy of each AWS service description it has used (EC2's alone is tens
    of MB in memory). One Session per account made memory grow with every account: about 25 MB each, so
    Runtime.OutOfMemory at 512 MB after about 16 accounts. One Session keeps one copy for the whole run.
    Sessions aren't thread-safe, so a lock lets one thread at a time create a client (a few ms);
    the clients themselves are thread-safe and are used without the lock.
    """

    def __init__(self, base):
        self.base, self.lock = base, threading.Lock()

    def client(self, service, region=None, creds=None):
        keys = {} if not creds else {"aws_access_key_id": creds["AccessKeyId"],
                                     "aws_secret_access_key": creds["SecretAccessKey"],
                                     "aws_session_token": creds["SessionToken"]}
        with self.lock:
            return self.base.client(service, region_name=region, **keys)


class AccountSession:
    """Signed in to one account. Use it like a boto3 Session: session.client("ec2", region_name="eu-west-1")."""

    def __init__(self, factory, creds):
        self.factory, self.creds = factory, creds

    def client(self, service, region_name=None):
        return self.factory.client(service, region_name, self.creds)


class SignIn:
    """Hop 1 is this Lambda's role. Hop 2 is the reader role in each account. HUB_ROLE_ARN adds a hop in between."""

    def __init__(self, base, partition, cfg):
        self.partition, self.role = partition, cfg["reader_role"]
        self.factory = ClientFactory(base)
        if cfg["hub_role_arn"]:   # role chaining: sessions are limited to one hour, enough for a 15-minute run
            creds = base.client("sts").assume_role(RoleArn=cfg["hub_role_arn"],
                                                   RoleSessionName="ops-monitor")["Credentials"]
            self.sts = AccountSession(self.factory, creds).client("sts")
        else:
            self.sts = base.client("sts")   # one STS client for all threads: clients are thread-safe

    def session(self, account_id):
        creds = self.sts.assume_role(RoleArn=f"arn:{self.partition}:iam::{account_id}:role/{self.role}",
                                     RoleSessionName="ops-monitor")["Credentials"]
        return AccountSession(self.factory, creds)


def peak_memory_mb():
    """Highest memory use of this Lambda so far (Linux reports ru_maxrss in KB)."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


def enabled_regions(session, cfg):
    if [r.upper() for r in cfg["regions"]] != ["ALL"]:
        return list(cfg["regions"])
    regions = session.client("ec2", region_name=HOME_REGION).describe_regions()["Regions"]
    return sorted(r["RegionName"] for r in regions)


def regions_for(module, settings, regions):
    if module.SCOPE == "account":
        return [HOME_REGION]
    chosen = [r for r in regions if not settings.get("regions") or r in settings["regions"]]
    return chosen + [r for r in getattr(module, "ALWAYS_REGIONS", []) if r not in chosen]


# --------------------------------------------------------------------------- scanning
def scan_account(account, signin, selected, cfg, partition, now, deadline):
    """Runs in a worker thread: every scan of every selected check for one account."""
    started = time.monotonic()
    result = {"account": account, "session": None, "error": None, "collectors": {}, "skipped": {},
              "regions": []}
    try:
        session = signin.session(account["Id"])
        regions = enabled_regions(session, cfg)
    except (ClientError, BotoCoreError) as err:
        result["error"] = f"cannot sign in with {cfg['reader_role']} or list its Regions ({err_text(err)})"
        LOG.warning("Skipped %s (%s): %s", account["Id"], account["Name"], result["error"])
        return result
    result["session"], result["regions"] = session, regions
    for module, settings in selected:
        if module.SCOPE == "central":
            continue
        for region in regions_for(module, settings, regions):
            if deadline and time.monotonic() > deadline:
                result["skipped"][module.ID] = result["skipped"].get(module.ID, 0) + 1
                continue
            out = Collector(account["Id"], "global" if module.SCOPE == "account" else region)
            target = Target(account["Id"], account["Name"], region, session, partition, now)
            try:
                module.scan(target, settings, out)
            except Exception as err:  # noqa: BLE001 - one failing scan must not stop the run
                LOG.error("%s %s %s: %s", module.ID, account["Id"], region, traceback.format_exc())
                out.error(f"scan failed ({err_text(err)})")
            result["collectors"].setdefault(module.ID, []).append(out)
    # One line per account: the log shows how far a run got, and whether memory stays flat
    LOG.info("Scanned %s (%s): %d Region(s) in %.0f s, peak memory so far %d MB", account["Id"],
             account["Name"], len(regions), time.monotonic() - started, peak_memory_mb())
    return result


# --------------------------------------------------------------------------- state (S3)
class StateStore:
    def __init__(self, base, cfg):
        self.s3 = base.client("s3")
        self.bucket, self.prefix = cfg["state_bucket"], cfg["state_prefix"]

    def load(self, check_id):
        try:
            body = self.s3.get_object(Bucket=self.bucket, Key=f"{self.prefix}state/{check_id}.json")["Body"]
            return json.loads(body.read())
        except ClientError as err:
            if err_text(err) in ("NoSuchKey", "404"):
                return None
            raise

    def save(self, check_id, data):
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.prefix}state/{check_id}.json",
                           Body=json.dumps(data, indent=1).encode(), ContentType="application/json")

    def save_report(self, key, body, content_type="text/plain; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode()
        self.s3.put_object(Bucket=self.bucket, Key=f"{self.prefix}{key}", Body=data, ContentType=content_type)
        return f"s3://{self.bucket}/{self.prefix}{key}"


# --------------------------------------------------------------------------- email
def sync_report_subscriptions(base, cfg):
    """Keep the report topic's email subscriptions equal to NOTIFY_EMAIL, the list kept in Git.

    Subscribes each listed address that isn't (with AUTO_SUBSCRIBE; SNS sends it a confirmation email), and
    unsubscribes every confirmed email subscription whose address is no longer listed. An empty list changes
    nothing, so emptying NotifyEmail pauses the emails without losing the confirmed subscriptions.
    Returns ({address: status}, [removed addresses]).
    """
    if not cfg["emails"]:
        return {}, []
    sns = base.client("sns", region_name=cfg["report_topic"].split(":")[3])
    current = {}   # address (lower case) -> (address, subscription ARN or PendingConfirmation)
    for page in sns.get_paginator("list_subscriptions_by_topic").paginate(TopicArn=cfg["report_topic"]):
        for sub in page.get("Subscriptions", []):
            if sub.get("Protocol") == "email" and sub.get("SubscriptionArn") != "Deleted":
                current[sub.get("Endpoint", "").lower()] = (sub.get("Endpoint", ""), sub["SubscriptionArn"])
    status, wanted = {}, {e.lower() for e in cfg["emails"]}
    for email in dict.fromkeys(cfg["emails"]):
        _, arn = current.get(email.lower(), ("", None))
        if arn == "PendingConfirmation":
            status[email] = "waiting for confirmation"
        elif arn:
            status[email] = "confirmed"
        elif not cfg["auto_subscribe"]:
            status[email] = "MISSING (AUTO_SUBSCRIBE is off)"
        else:
            sns.subscribe(TopicArn=cfg["report_topic"], Protocol="email", Endpoint=email, ReturnSubscriptionArn=True)
            status[email] = "subscription created now: confirm the AWS Notifications email, then reports arrive"
    removed = []
    for low, (address, arn) in sorted(current.items()):
        if low not in wanted and arn.startswith("arn:"):   # a pending one has no ARN yet; SNS deletes it after 48 hours
            try:
                sns.unsubscribe(SubscriptionArn=arn)
                removed.append(address)
            except (ClientError, BotoCoreError) as err:   # keep going: the other addresses still get their status
                removed.append(f"{address} NOT removed ({err_text(err)})")
                LOG.error("could not unsubscribe %s: %s", address, err_text(err))
    return status, removed


def send_with_ses(base, cfg, subject, html_body, text_body, attachment=None):
    """The report as an HTML email (with a text part) through Amazon SES, to every NOTIFY_EMAIL address.
    attachment: (file name, PDF bytes), attached to the email."""
    msg = MIMEMultipart("mixed")
    msg["Subject"], msg["From"], msg["To"] = subject, cfg["email_sender"], ", ".join(cfg["emails"])
    msg["Date"] = formatdate(usegmt=True)
    body = MIMEMultipart("alternative")
    body.attach(MIMEText(text_body, "plain", "utf-8"))
    body.attach(MIMEText(html_body, "html", "utf-8"))
    msg.attach(body)
    if attachment:
        name, data = attachment
        part = MIMEApplication(data, _subtype="pdf")
        part.add_header("Content-Disposition", "attachment", filename=name)
        msg.attach(part)
    ses = base.client("sesv2", region_name=cfg["report_topic"].split(":")[3])
    ses.send_email(FromEmailAddress=cfg["email_sender"], Destination={"ToAddresses": list(cfg["emails"])},
                   Content={"Raw": {"Data": msg.as_bytes()}})


# --------------------------------------------------------------------------- the run
def run(cfg, base, event=None, now=None, deadline=None):
    event = event or {}
    now = now or datetime.now(timezone.utc)
    started = time.monotonic()
    identity = base.client("sts").get_caller_identity()
    own_account, partition = identity["Account"], identity["Arn"].split(":")[1]
    errors = []
    selected = select_checks(cfg, event, errors)
    save_state = (bool(cfg["state_bucket"]) and not event.get("accounts") and not event.get("settings")
                  and bool(event.get("email", True)))
    runs = [CheckRun(module, settings) for module, settings in selected]

    accounts, sessions, region_set = [], {}, set()
    try:
        accounts = list_accounts(base, cfg, event)
        signin = SignIn(base, partition, cfg)
    except (ClientError, BotoCoreError) as err:
        errors.append(f"Could not list accounts or sign in to the hub role: {err_text(err)}")
        signin = None
    if signin and any(m.SCOPE != "central" for m, _ in selected):
        LOG.info("Scanning %d account(s), %d at a time. Checks: %s", len(accounts), max(1, cfg["max_workers"]),
                 ", ".join(r.id for r in runs))
        with ThreadPoolExecutor(max_workers=max(1, cfg["max_workers"])) as pool:
            results = list(pool.map(lambda a: scan_account(a, signin, selected, cfg, partition, now, deadline),
                                    accounts))
        for res in results:
            if res["error"]:
                errors.append(f"{res['account']['Id']} ({res['account']['Name']}): {res['error']}")
                for r in runs:   # no check could look at this account, so none of them may say OK
                    if r.module.SCOPE != "central":
                        missed = Collector(res["account"]["Id"])
                        missed.error("not checked, because the run could not sign in to this account")
                        r.collectors.append(missed)
                continue
            sessions[res["account"]["Id"]] = res["session"]
            region_set.update(res["regions"])
            for r in runs:
                r.collectors.extend(res["collectors"].get(r.id, []))
                r.skipped += res["skipped"].get(r.id, 0)
    if any(r.skipped for r in runs):
        errors.append("The run reached the Lambda time limit and skipped some scans. Narrow REGIONS, raise "
                      "MAX_WORKERS, or give some checks their own schedule.")

    def reader_session(account_id):
        if account_id not in sessions:
            sessions[account_id] = signin.session(account_id)
        return sessions[account_id]

    ctx = Context(base, own_account, partition, now, cfg, accounts, reader_session)
    for r in runs:
        if hasattr(r.module, "finish"):
            out = Collector()
            try:
                r.module.finish(ctx, r.settings, out, [c for c in r.collectors if c.ok])
            except Exception as err:  # noqa: BLE001
                LOG.error("%s finish: %s", r.id, traceback.format_exc())
                out.error(f"finish failed ({err_text(err)})")
            r.collectors.append(out)

    store = StateStore(base, cfg) if cfg["state_bucket"] else None
    local = now.astimezone(parse_offset(cfg["utc_offset"]))
    snapshots = {}
    for r in runs:
        previous, loaded = None, False
        if store:
            try:
                previous, loaded = store.load(r.id), True
            except (ClientError, BotoCoreError) as err:
                errors.append(f"Could not read the saved state of {r.id}: {err_text(err)}")
        r.compare(previous, f"{local:%Y-%m-%d}")
        if not loaded or not save_state:
            r.first_run = False   # no "first run" message when this run can't read or doesn't save the state
        if loaded and save_state:   # never overwrite state that couldn't be read
            snapshots[r.id] = r.snapshot(previous, now)

    use_ses = bool(cfg["email_sender"])
    email_status, removed = {}, []
    if use_ses:
        email_status = {e: "HTML email through Amazon SES" for e in cfg["emails"]}
    else:
        try:
            email_status, removed = sync_report_subscriptions(base, cfg)
        except (ClientError, BotoCoreError) as err:
            email_status = {e: f"subscription could not be checked ({err_text(err)})" for e in cfg["emails"]}
    source = event.get("source") or ("daily" if not event else "on-demand")
    meta = {"now": now, "local": local, "names": {a["Id"]: a["Name"] for a in accounts}, "central": own_account,
            "errors": errors, "accounts": len(accounts), "regions": sorted(region_set),
            "duration": time.monotonic() - started, "source": source, "email_status": email_status,
            "removed_emails": removed, "email_mode": "ses" if use_ses else "sns", "save_state": save_state}
    doc = report.Report(cfg, runs, meta)
    subject = doc.subject
    try:
        pdf_body = doc.pdf()
    except Exception as err:  # noqa: BLE001  (the PDF must never stop the email)
        LOG.error("could not make the PDF report: %s", traceback.format_exc())
        errors.append(f"Could not make the PDF report ({err_text(err)}).")
        pdf_body = None
    pdf_name = f"ops-monitor-{local:%Y-%m-%d-%H%M}-{source}.pdf"
    report_s3 = html_url = pdf_url = None
    if store:
        stem = f"reports/{local:%Y/%m/%d}/{local:%H%M%S}-{source}"
        home = cfg["report_topic"].split(":")[3]
        try:
            store.save_report(f"{stem}.html", doc.html(), "text/html; charset=utf-8")
            html_url = report.console_url(cfg["state_bucket"], f"{cfg['state_prefix']}{stem}.html", home)
        except (ClientError, BotoCoreError) as err:
            LOG.error("could not save the HTML report: %s", err_text(err))
        if pdf_body:
            try:
                store.save_report(f"{stem}.pdf", pdf_body, "application/pdf")
                pdf_url = report.console_url(cfg["state_bucket"], f"{cfg['state_prefix']}{stem}.pdf", home)
            except (ClientError, BotoCoreError) as err:
                LOG.error("could not save the PDF report: %s", err_text(err))
        try:
            report_s3 = store.save_report(f"{stem}.txt", doc.text(full=True, html_url=html_url))
        except (ClientError, BotoCoreError) as err:
            LOG.error("could not save the report: %s", err_text(err))

    attention = any(r.issues or r.errors or r.skipped for r in runs) or bool(errors)
    send = bool(event.get("email", True)) and bool(cfg["emails"]) and (cfg["report_always"] or attention)
    attach = send and use_ses and bool(pdf_body)
    if attach and len(pdf_body) > MAX_ATTACHMENT:
        LOG.warning("the PDF is %.1f MB, too big to attach: the email links to it", len(pdf_body) / 1048576)
        attach = False
    attached = pdf_name if attach else None
    links = {"report_s3": report_s3, "html_url": html_url, "pdf_url": pdf_url}
    message = doc.text(attached=attached, **links)
    sent_with = None
    if send and use_ses:
        try:
            send_with_ses(base, cfg, subject, doc.html(full=False, html_url=html_url, pdf_url=pdf_url, attached=attached),
                          message, (pdf_name, pdf_body) if attach else None)
            sent_with = "ses"
        except (ClientError, BotoCoreError) as err:
            errors.append(f"Could not send the HTML email with Amazon SES ({err_text(err)}); sent the text email "
                          f"to the SNS topic instead.")
            LOG.error(errors[-1])
            attached = None
            message = f"NOTE: {errors[-1]}\n\n{doc.text(**links)}"
    if send and sent_with is None:
        base.client("sns", region_name=cfg["report_topic"].split(":")[3]).publish(
            TopicArn=cfg["report_topic"], Subject=subject, Message=report.fit(message, report_s3))
        sent_with = "sns"
    # Save the state only now: if sending failed, the retry still shows today's NEW issues and events.
    state_errors = []
    for check_id, data in snapshots.items():
        try:
            store.save(check_id, data)
        except (ClientError, BotoCoreError) as err:
            state_errors.append(f"Could not save the state of {check_id}: {err_text(err)}")
            LOG.error(state_errors[-1])
    summary = {"subject": subject, "report_sent": send, "sent_with": sent_with, "recipients": email_status,
               "removed_emails": removed, "report_s3": report_s3, "report_html": html_url, "report_pdf": pdf_url,
               "pdf_attached": attached, "accounts": len(accounts),
               "checks": {r.id: {"status": r.status, "issues": len(r.issues), "new": sum(i.new for i in r.issues),
                                 "resolved": len(r.resolved), "accepted": len(r.accepted), "errors": len(r.errors)}
                          for r in runs},
               "errors": errors + state_errors,
               "duration_s": round(time.monotonic() - started), "peak_memory_mb": peak_memory_mb()}
    LOG.info(json.dumps(summary))
    LOG.info("Report text:\n%s", message)
    return {**summary, "report": message.splitlines()}


def handler(event, context):
    deadline = None
    if context is not None and hasattr(context, "get_remaining_time_in_millis"):
        deadline = time.monotonic() + context.get_remaining_time_in_millis() / 1000 - TIME_RESERVE
    return run(load_config(), boto3.Session(), event if isinstance(event, dict) else {}, deadline=deadline)

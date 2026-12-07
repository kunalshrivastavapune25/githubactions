"""The ops-monitor report: a short email, and the full report (every row) saved in S3 as text, a web page and a PDF.

  Report(cfg, runs, meta).subject      the email subject (ASCII, under 100 characters, as SNS requires)
  Report(...).text(...)                the email: totals first, then each check with up to EMAIL_SAMPLES rows of
                                       each list, and where the other rows are (the attached PDF, or links)
  Report(...).text(full=True)          every row (the copy saved in S3)
  Report(...).html(full=False, ...)    the email as HTML (Amazon SES); html() has every row (the page saved in S3)
  Report(...).pdf()                    every row, as a PDF (attached to the SES email, and saved in S3)

The checks are in two parts: BAU (day-to-day operations) and FinOps (cost). A check is in FinOps when its module
sets CATEGORY = "FinOps"; "category" in its settings.json block moves it ("BAU" or "FinOps").

A check can add to its part of the report with these optional module attributes:
  SHORT                       a short name for the subject and the per-account counts, for example "EBS"
  ADVICE                      one line: how to fix what the check reports
  CATEGORY                    "BAU" (the default) or "FinOps"
  headline(counts, settings)  one line of totals, from the numbers its scans counted with out.count()
"""
import html
from urllib.parse import quote

import pdf

MAX_MESSAGE = 250_000    # SNS email messages are limited to 256 KB
EMAIL_SAMPLES = 3        # rows of each list in the email, when every row is also in the PDF or the saved report
TOP_ACCOUNTS = 5
RULE, THIN = "=" * 70, "-" * 70
CATEGORIES = ("BAU", "FinOps")
STATUS_STYLE = {"ATTENTION": "red", "INCOMPLETE": "amber", "OK": "green"}
REPO_FOLDER = "cloudformation/production/security-Infra/us-east-1/ops-monitor"


def plural(n, word, words=None):
    return f"{n:,} {word if n == 1 else (words or word + 's')}"


def console_url(bucket, key, region):
    """The S3 console page of an object; its Open button shows the report in the browser."""
    return (f"https://{region}.console.aws.amazon.com/s3/object/{bucket}?region={region}"
            f"&bucketType=general&prefix={quote(key)}")


def fit(message, report_s3):
    if len(message.encode()) <= MAX_MESSAGE:
        return message
    cut = message.encode()[:MAX_MESSAGE - 300].decode(errors="ignore")
    return cut + f"\n\n... (cut to fit an email; full report: {report_s3 or 'CloudWatch Logs'})\n"


class Report:
    def __init__(self, cfg, runs, meta):
        self.cfg, self.runs, self.meta = cfg, runs, meta
        self.names, self.central = meta["names"], meta["central"]
        self.local = meta["local"]
        self.total = sum(len(r.issues) for r in runs)
        self.new = sum(i.new for r in runs for i in r.issues)
        self.resolved = sum(len(r.resolved) for r in runs)
        self.accepted = sum(len(r.accepted) for r in runs)
        self.incomplete = any(r.status == "INCOMPLETE" for r in runs) or bool(meta["errors"])
        self.name = cfg["report_name"] + ("" if meta["source"] == "daily" else f" ({meta['source']})")

    # ------------------------------------------------------------------ helpers
    def short(self, r):
        return getattr(r.module, "SHORT", r.id)

    def headline(self, r):
        fn = getattr(r.module, "headline", None)
        try:
            return fn(r.counts, r.settings) if fn else ""
        except Exception:  # noqa: BLE001  (a headline must never break the report)
            return ""

    def category(self, r):
        value = str(r.settings.get("category") or getattr(r.module, "CATEGORY", "BAU")).strip().lower()
        return "FinOps" if value == "finops" else "BAU"

    def parts(self):
        """[(category, [check runs])] for the categories this run has, BAU first."""
        found = {}
        for r in self.runs:
            found.setdefault(self.category(r), []).append(r)
        return [(c, found[c]) for c in CATEGORIES if c in found]

    @staticmethod
    def part_line(runs):
        n = sum(len(r.issues) for r in runs)
        what = plural(n, "issue") if n else "nothing needs attention"
        return f"{what} in {plural(len(runs), 'check')}" if n else f"{what} ({plural(len(runs), 'check')})"

    def account_label(self, account):
        if not account:
            account, suffix = self.central, " (central account)"
        else:
            suffix = " (central account)" if account == self.central else ""
        name = self.names.get(account)
        return (f"{account} {name}" if name and name != account else account) + suffix

    def where(self, account, region):
        label = self.account_label(account)
        return f"{label}, {region}" if region else label

    def where_key(self, key):
        account, region, _ = key.split("|", 2)
        return self.where(account, region)

    def place_of_key(self, key):
        account, region, _ = key.split("|", 2)
        return [self.account_label(account), region or "-"]

    def counts_line(self, r):
        if not r.issues:
            text = "nothing needs attention"
        else:
            fresh = sum(i.new for i in r.issues)
            text = plural(len(r.issues), "issue") + (f" ({fresh:,} new)" if fresh else "")
        more = []
        if r.resolved:
            more.append(f"{len(r.resolved):,} resolved since the last report")
        if r.accepted:
            more.append(f"{len(r.accepted):,} accepted (exceptions)")
        if r.errors:
            more.append(f"{plural(len(r.errors), 'place')} could not be checked")
        if r.skipped:
            more.append(f"{plural(r.skipped, 'scan')} skipped (time limit)")
        return text + (f"; {'; '.join(more)}" if more else "")

    def groups(self, issues):
        """Issues grouped by account and Region: [(label, [issues])], central first, new issues first."""
        found = {}
        for i in issues:
            found.setdefault((i.account != "" and i.account != self.central, i.account, i.region), []).append(i)
        return [(self.where(account, region), sorted(items, key=lambda i: (not i.new, i.text)))
                for (_, account, region), items in sorted(found.items())]

    def samples(self, issues):
        """The issues in the order the email shows them: new ones first, then one from each account and Region in
        turn, so that a few rows show how widespread the issues are."""
        ordered = []
        for fresh in (True, False):
            queues = [[i for i in items if i.new == fresh] for _, items in self.groups(issues)]
            while any(queues):
                for q in queues:
                    if q:
                        ordered.append(q.pop(0))
        return ordered

    def by_account(self):
        """[(account label, total, "short n, short n")] for the accounts with the most issues."""
        per = {}
        for r in self.runs:
            for i in r.issues:
                account = i.account or self.central
                per.setdefault(account, {}).setdefault(self.short(r), 0)
                per[account][self.short(r)] += 1
        rows = [(self.account_label(a), sum(c.values()),
                 ", ".join(f"{k} {n}" for k, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))))
                for a, c in per.items()]
        return sorted(rows, key=lambda row: (-row[1], row[0]))

    def notes(self, r, full):
        return [n for c in r.collectors for n in c.notes if full or not c.account]

    def extras(self, r):
        """The lists under a check's issues. Each: text (its heading in the text email), title (in the web page and
        the PDF), column (the PDF's column for the item), mark ("-" or "+"), early (listed before the "Not
        repeated" line in the text email) and rows: (account, region, text), account None when not about one place."""
        def keyed(items):
            return [(*self.place_of_key(k), t) for k, t in items]

        def entry(text, title, column, rows, mark="-", early=False):
            return {"text": text, "title": title, "column": column, "rows": rows, "mark": mark, "early": early}

        return [
            entry("RESOLVED SINCE THE LAST REPORT", "Resolved since the last report", "Issue", keyed(r.resolved),
                  early=True),
            entry("ACCEPTED, BY AN EXCEPTION IN settings.json", "Accepted, by an exception in settings.json", "Issue",
                  [(self.account_label(i.account), i.region or "-", f"{i.text} Reason: {e['reason']}"
                    + (f" (until {e['until']})" if e.get("until") else "")) for i, e in r.accepted], early=True),
            entry("EXCEPTIONS THAT ENDED: their issues are listed again; renew or remove them in settings.json",
                  "Exceptions that ended (their issues are listed again)", "Exception",
                  [(None, None, describe_exception(e)) for e in r.expired], early=True),
            entry("ADDED SINCE LAST RUN", "Added since the last run", "Item", keyed(r.added), mark="+"),
            entry("REMOVED SINCE LAST RUN", "Removed since the last run", "Item", keyed(r.removed)),
            entry("CHANGES MADE", "Changes made", "Change", [(None, None, a) for c in r.collectors for a in c.actions]),
            entry("COULD NOT CHECK", "Could not check", "Problem", [(None, None, e) for e in r.errors]),
        ]

    @staticmethod
    def item_line(mark, account, region, text):
        if account is None:
            return f"{mark} {text}"
        return f"{mark} {account}, {region}: {text}" if region and region != "-" else f"{mark} {account}: {text}"

    def offset(self):
        text = self.cfg["utc_offset"]
        return text if text.startswith(("+", "-")) else "+" + text

    @staticmethod
    def rest(attached, links):
        if attached:
            return "the attached PDF"
        return "the full report (links at the top)" if links else "the full report (link at the end)"

    @staticmethod
    def has_copy(*links):
        return any(links)

    @property
    def subject(self):
        date = f"{self.local:%Y-%m-%d}"
        if self.total:
            head = f"[{self.name}] {date}: {plural(self.total, 'issue')}" + (f" ({self.new} new)" if self.new else "")
            parts = [f"{self.short(r)} {len(r.issues)}" for r in sorted(self.runs, key=lambda r: -len(r.issues))
                     if r.issues]
            subject = f"{head} - {', '.join(parts)}"
            while len(subject) > 99 and parts:
                parts.pop()
                subject = f"{head} - {', '.join(parts)}, ..." if parts else head
        elif self.incomplete:
            subject = f"[{self.name}] {date}: no issues found, but not everything could be checked"
        else:
            subject = f"[{self.name}] {date}: all {len(self.runs)} check(s) OK, nothing needs attention"
        return subject.encode("ascii", "replace").decode()[:99]   # SNS: ASCII, under 100 characters

    def title(self):
        if self.total:
            parts = [f"{self.new:,} new"] if self.new else []
            if self.resolved:
                parts.append(f"{self.resolved:,} resolved")
            return f"{self.name}: {plural(self.total, 'issue')} need attention" + (f", {', '.join(parts)}" if parts else "")
        if self.incomplete:
            return f"{self.name}: no issues found, but not everything could be checked"
        return f"{self.name}: all {len(self.runs)} check(s) OK, nothing needs attention"

    def run_line(self):
        m = self.meta
        regions = f" ({', '.join(m['regions'])})" if 0 < len(m["regions"]) <= 4 else ""
        return (f"Run: {self.local:%Y-%m-%d %H:%M} (UTC{self.offset()}), {m['source']} run, "
                f"{plural(m['accounts'], 'account')}, {plural(len(m['regions']), 'Region')}{regions}, "
                f"{m['duration']:.0f} s.")

    def email_lines(self, attached=None):
        m, lines = self.meta, []
        if m["email_mode"] == "ses" and self.cfg["emails"]:
            lines.append(f"Sent to: {', '.join(self.cfg['emails'])} (HTML email through Amazon SES, "
                         f"from {self.cfg['email_sender']}" + (", with the PDF attached)" if attached else ")"))
        elif m["email_status"]:
            lines.append("Sent to: " + "; ".join(f"{e} ({s})" for e, s in m["email_status"].items()))
        else:
            lines.append("Email: none set (NotifyEmail is empty), so nobody gets this report by email.")
        if m.get("removed_emails"):
            lines.append(f"Removed from the email list: {', '.join(m['removed_emails'])} (no longer in NotifyEmail).")
        return lines

    def about_lines(self, report_s3=None, attached=None):
        lines = self.email_lines(attached)
        if report_s3:
            lines.append(f"Full report: {report_s3}")
        if self.cfg.get("exclude_account_ids"):
            lines.append(f"Left out on purpose (ExcludeAccountIds): {', '.join(self.cfg['exclude_account_ids'])}.")
        if not self.cfg["state_bucket"]:
            lines.append("No STATE_BUCKET set, so the report can't say what is new since the last run.")
        elif not self.meta["save_state"]:
            lines.append("This run limited accounts, changed settings or sent no email, so it didn't update the "
                         "saved state.")
        lines.append(f"Change the recipients, checks, thresholds and exceptions in Git: params.json and "
                     f"lambda/settings.json in {REPO_FOLDER}. The ops-monitor README has every change, step by step.")
        lines.append("Logs: CloudWatch Logs > /aws/lambda/ops-monitor.")
        return lines

    # ------------------------------------------------------------------ text
    def text(self, full=False, report_s3=None, html_url=None, pdf_url=None, attached=None):
        """The email text. It shows up to EMAIL_SAMPLES rows of each list when every row is somewhere else too:
        attached (the PDF's file name) or saved in S3 (the links). full=True: every row (the copy saved in S3)."""
        limit = None if full or not self.has_copy(attached, pdf_url, html_url, report_s3) else EMAIL_SAMPLES
        everything, rest = limit is None, self.rest(attached, pdf_url or html_url)
        out = [self.title(), self.run_line(), "", "AT A GLANCE"]
        width = max((len(r.status) for r in self.runs), default=9)
        for name, runs in self.parts():
            out.append(f"  {name}: {self.part_line(runs)}")
            for r in runs:
                head = self.headline(r)
                out.append(f"    {r.status:<{width}}  {r.module.TITLE}: {self.counts_line(r)}."
                           + (f" {head}" if head else ""))
        top = self.by_account()
        if len(top) > 1:
            out += ["", "MOST ISSUES BY ACCOUNT"]
            out += [f"  {label}: {n} ({parts})" for label, n, parts in top[:TOP_ACCOUNTS]]
        if self.meta["errors"]:
            out += ["", "COULD NOT RUN EVERYTHING"] + self.capped([f"- {e}" for e in self.meta["errors"]], limit, rest)
        if not full and self.has_copy(attached, pdf_url, html_url):
            out += ["", "FULL REPORT, EVERY ROW"]
            if attached:
                out.append(f"  The attached PDF: {attached}")
            elif pdf_url:
                out += ["  As a PDF:", f"  {pdf_url}"]
            if html_url:
                out += ["  As a web page with tables:", f"  {html_url}"]
            if (pdf_url and not attached) or html_url:
                out.append(f"  The links open the S3 console: sign in to the AWS console of account {self.central} "
                           f"first, then choose Open.")

        for name, runs in self.parts():
            out += ["", RULE, f"{name}: {self.part_line(runs)}", RULE]
            for n, r in enumerate(runs):
                line, head = self.counts_line(r), self.headline(r)
                out += ([""] if not n else ["", THIN, ""]) + [f"{r.id}: {r.module.TITLE}  [{r.status}]",
                                                             f"{line[:1].upper()}{line[1:]}." + (f" {head}" if head else "")]
                if r.issues and getattr(r.module, "ADVICE", ""):
                    out.append(f"How to fix: {r.module.ADVICE}")
                if everything:
                    for label, items in self.groups(r.issues):
                        out += ["", f"{label}: {len(items)}"]
                        for i in items:
                            out.append(f"  - {'NEW: ' if i.new else ''}{i.text}")
                            out += [f"      {d}" for d in i.details]
                elif r.issues:
                    issues = self.samples(r.issues)
                    out.append("")
                    for i in issues[:limit]:
                        out.append(f"  - {'NEW: ' if i.new else ''}{self.where(i.account, i.region)}: {i.text}")
                        out += [f"      {d}" for d in i.details]
                    if len(issues) > limit:
                        out.append(f"  ... and {len(issues) - limit:,} more in {rest}.")
                out += self.text_extras(r, everything, limit, rest)
        out += ["", THIN, "ABOUT THIS REPORT"] + [f"  {line}" for line in self.about_lines(report_s3, attached)]
        return "\n".join(out) + "\n"

    @staticmethod
    def capped(lines, limit, rest):
        shown = lines if limit is None else lines[:limit]
        more = [f"  ... and {len(lines) - len(shown):,} more in {rest}."] if len(shown) < len(lines) else []
        return [f"  {line}" for line in shown] + more

    def text_extras(self, r, everything, limit, rest):
        out, lists = [], self.extras(r)

        def section(x):
            if x["rows"]:
                out.extend(["", f"{x['text']} ({len(x['rows']):,})"])
                out.extend(self.capped([self.item_line(x["mark"], *row) for row in x["rows"]], limit, rest))

        for x in lists:
            if x["early"]:
                section(x)
        if r.reported:
            out += ["", f"Not repeated: {plural(len(r.reported), 'item')} already listed in an earlier email."]
        if r.first_run and r.inventory:
            out += ["", f"First run with saved state: {plural(len(r.inventory), 'item')} recorded. From the next run, "
                        f"this report marks NEW issues and lists what was resolved, added or removed."]
        elif r.first_run:
            out += ["", "First run with saved state. From the next run, this report marks NEW issues and lists what "
                        "was resolved."]
        for x in lists:
            if not x["early"]:
                section(x)
        notes, every_note = self.notes(r, everything), self.notes(r, True)
        shown = notes if everything else notes[:limit]
        if shown:
            out += ["", "SUMMARY"] + [f"  {n}" for n in shown]
        if len(every_note) > len(shown):
            out += [f"  ... and {len(every_note) - len(shown):,} more in {rest}."] if shown else [
                "", f"Totals per account and Region are in {rest}."]
        return out

    # ------------------------------------------------------------------ HTML
    def html(self, full=True, html_url=None, pdf_url=None, attached=None):
        """The report as one HTML page: tables only and inline styles, so it reads the same in a browser and in email
        programs (Outlook too), on a desktop or a phone. full=True: every row (the page saved in S3). full=False:
        the email, with up to EMAIL_SAMPLES rows of each list when the PDF is attached or linked."""
        e = html.escape
        limit = None if full or not self.has_copy(attached, pdf_url, html_url) else EMAIL_SAMPLES
        rest = self.rest(attached, True)
        colours = {"ATTENTION": ("#B42318", "#FEF3F2"), "INCOMPLETE": ("#B54708", "#FFFAEB"), "OK": ("#067647", "#ECFDF3")}
        wrap = "word-break:break-word;overflow-wrap:anywhere"
        grey = "color:#667085;font-size:12px"

        def chip(status):
            fg, bg = colours.get(status, ("#344054", "#F2F4F7"))
            return (f'<span style="display:inline-block;padding:2px 8px;border-radius:10px;font-size:11px;'
                    f'font-weight:700;letter-spacing:.3px;color:{fg};background:{bg};white-space:nowrap">{e(status)}</span>')

        new_badge = ('<span style="display:inline-block;padding:1px 6px;margin-right:6px;border-radius:4px;font-size:11px;'
                     'font-weight:700;color:#FFFFFF;background:#B42318">NEW</span>')

        def more(n):
            return f'<span style="{grey}">&hellip; and {n:,} more in {e(rest)}.</span>'

        def rows_table(rows):
            """rows: (html, style) pairs, one cell each, so the table never gets wider than the screen."""
            body = "".join(f'<tr><td style="padding:8px 10px;border-bottom:1px solid #EAECF0;font-size:13px;{wrap};{st}">'
                           f"{cell}</td></tr>" for cell, st in rows)
            return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                    f'style="border-collapse:collapse;margin:8px 0 4px;table-layout:fixed">{body}</table>')

        def listing(title, items):
            if not items:
                return ""
            shown = items if limit is None else items[:limit]
            lis = "".join(f'<li style="margin:3px 0;{wrap}">{x}</li>' for x in shown)
            if len(shown) < len(items):
                lis += f'<li style="margin:3px 0;list-style:none">{more(len(items) - len(shown))}</li>'
            return (f'<div style="margin-top:14px;font-weight:700;font-size:13px">{e(title)} ({len(items):,})</div>'
                    f'<ul style="margin:4px 0 0 18px;padding:0;font-size:13px">{lis}</ul>')

        def bullets(title, items):
            if not items:
                return ""
            lis = "".join(f'<li style="margin:3px 0;{wrap}">{x}</li>' for x in items)
            return (f'<div style="margin-top:14px;font-weight:700;font-size:13px">{e(title)}</div>'
                    f'<ul style="margin:4px 0 0 18px;padding:0;font-size:13px">{lis}</ul>')

        def tile(label, value, colour="#101828"):
            return (f'<td style="padding:10px 12px;border:1px solid #EAECF0;border-radius:6px;vertical-align:top">'
                    f'<div style="{grey}">{e(label)}</div>'
                    f'<div style="font-size:24px;font-weight:700;color:{colour}">{e(value)}</div></td>')

        m = self.meta
        out = ['<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" '
               f'content="width=device-width,initial-scale=1"><title>{e(self.subject)}</title></head>'
               '<body style="margin:0;padding:0;background:#F2F4F7;font-family:-apple-system,Segoe UI,Helvetica,Arial,'
               'sans-serif;color:#101828">'
               '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F2F4F7">'
               '<tr><td align="center" style="padding:16px 8px">'
               '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
               'style="max-width:960px;background:#FFFFFF;border:1px solid #EAECF0;table-layout:fixed">'
               f'<tr><td style="background:#232F3E;color:#FFFFFF;padding:18px 20px;{wrap}">'
               f'<div style="font-size:19px;font-weight:700">{e(self.title())}</div>'
               f'<div style="font-size:12px;color:#D0D5DD;margin-top:4px">{e(self.run_line())}</div></td></tr>'
               '<tr><td style="padding:16px 20px">'
               '<table role="presentation" width="100%" cellpadding="0" cellspacing="6" style="table-layout:fixed"><tr>'
               + tile("Need attention", f"{self.total:,}", "#B42318" if self.total else "#067647")
               + tile("New", f"{self.new:,}") + tile("Resolved", f"{self.resolved:,}", "#067647")
               + tile("Accounts", f"{m['accounts']:,}") + "</tr></table>"]

        rows = []
        for name, runs in self.parts():
            rows.append((f'<b>{e(name)}</b> <span style="{grey}">{e(self.part_line(runs))}</span>', "background:#F2F4F7"))
            for r in runs:
                head = self.headline(r)
                rows.append((f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                             f'style="table-layout:fixed"><tr><td style="width:108px;vertical-align:top">{chip(r.status)}</td>'
                             f'<td style="vertical-align:top;{wrap}"><a href="#{e(r.id)}" style="color:#175CD3;'
                             f'text-decoration:none;font-weight:600">{e(r.module.TITLE)}</a>'
                             f'<div style="font-size:13px;margin-top:2px">{e(self.counts_line(r))}</div>'
                             + (f'<div style="{grey};margin-top:2px">{e(head)}</div>' if head else "")
                             + "</td></tr></table>", ""))
        out.append('<div style="margin-top:12px;font-weight:700;font-size:15px">At a glance</div>' + rows_table(rows))
        top = self.by_account()
        if len(top) > 1:
            out.append('<div style="margin-top:16px;font-weight:700;font-size:15px">Most issues by account</div>'
                       + rows_table([(f"<b>{e(label)}</b>: {n:,} <span style=\"{grey}\">({e(p)})</span>", "")
                                     for label, n, p in top[:TOP_ACCOUNTS * 2]]))
        if m["errors"]:
            out.append(listing("Could not run everything", [e(x) for x in m["errors"]]))
        if not full and self.has_copy(attached, pdf_url, html_url):
            link = 'style="color:#175CD3;font-weight:600"'
            items = []
            if attached:
                items.append(f"<b>The attached PDF</b>: {e(attached)}")
            elif pdf_url:
                items.append(f'<a href="{e(pdf_url)}" {link}>The PDF</a>, in the S3 console')
            if html_url:
                items.append(f'<a href="{e(html_url)}" {link}>The web page with tables</a>, in the S3 console')
            note = (f'<div style="{grey};margin-top:4px">Sign in to the AWS console of account {e(self.central)} first, '
                    f'then choose Open.</div>' if (pdf_url and not attached) or html_url else "")
            out.append(f'<div style="margin-top:14px;padding:10px 12px;background:#EFF8FF;border-left:3px solid #2E90FA;'
                       f'font-size:13px;{wrap}"><b>Full report, every row:</b> ' + "; ".join(items) + "." + note + "</div>")
        out.append("</td></tr>")

        for name, runs in self.parts():
            out.append(f'<tr><td style="background:#232F3E;color:#FFFFFF;padding:10px 20px;{wrap}">'
                       f'<span style="font-size:17px;font-weight:700">{e(name)}</span> '
                       f'<span style="font-size:12px;color:#D0D5DD">{e(self.part_line(runs))}</span></td></tr>')
            for r in runs:
                head = self.headline(r)
                out.append(f'<tr><td style="padding:6px 20px 18px;border-top:6px solid #F2F4F7">'
                           f'<div id="{e(r.id)}" style="font-size:16px;font-weight:700;margin:14px 0 4px;{wrap}">'
                           f'{e(r.module.TITLE)} {chip(r.status)} <span style="{grey};font-weight:400">{e(r.id)}</span></div>'
                           f'<div style="font-size:13px;color:#475467;{wrap}">{e(self.counts_line(r))}.'
                           + (f" {e(head)}" if head else "") + "</div>")
                if r.issues and getattr(r.module, "ADVICE", ""):
                    out.append(f'<div style="margin-top:8px;padding:8px 10px;background:#EFF8FF;border-left:3px solid '
                               f'#2E90FA;font-size:13px;{wrap}"><b>How to fix:</b> {e(r.module.ADVICE)}</div>')
                if r.issues:
                    rows = []
                    if limit is None:
                        for label, items in self.groups(r.issues):
                            rows.append((f"<b>{e(label)}</b> <span style=\"{grey}\">({len(items):,})</span>",
                                         "background:#F9FAFB"))
                            for i in items:
                                details = "".join(f'<div style="{grey};margin-top:3px">{e(d)}</div>' for d in i.details)
                                rows.append(((new_badge if i.new else "") + e(i.text) + details, "padding-left:22px"))
                    else:
                        issues = self.samples(r.issues)
                        for i in issues[:limit]:
                            details = "".join(f'<div style="{grey};margin-top:3px">{e(d)}</div>' for d in i.details)
                            rows.append(((new_badge if i.new else "") + f"<b>{e(self.where(i.account, i.region))}</b>: "
                                         + e(i.text) + details, ""))
                        if len(issues) > limit:
                            rows.append((more(len(issues) - limit), ""))
                    out.append(rows_table(rows))
                for x in self.extras(r):
                    out.append(listing(x["title"], [e(self.item_line("", *row)[1:].strip()) for row in x["rows"]]))
                if r.reported:
                    out.append(f'<div style="{grey};margin-top:10px">Not repeated: {plural(len(r.reported), "item")} '
                               f'already listed in an earlier email.</div>')
                every_note = self.notes(r, True)
                notes = [e(n) for n in (every_note if limit is None else self.notes(r, False)[:limit])]
                if len(every_note) > len(notes) and notes:
                    notes.append(more(len(every_note) - len(notes)))
                elif len(every_note) > len(notes):
                    notes.append(f'<span style="{grey}">Totals per account and Region are in {e(rest)}.</span>')
                out.append(bullets("Summary", notes))
                out.append("</td></tr>")

        about = "".join(f'<div style="{wrap}">{e(line)}</div>' for line in self.about_lines(attached=attached))
        out.append(f'<tr><td style="padding:14px 20px;background:#F9FAFB;border-top:1px solid #EAECF0;{grey}">{about}'
                   "</td></tr></table></td></tr></table></body></html>")
        return "".join(out)

    # ------------------------------------------------------------------ PDF
    def pdf(self):
        """Every row, as a PDF (bytes): a summary page, then BAU, then FinOps, each check with all its rows."""
        doc = pdf.Document(title=self.subject, footer=f"{self.name} report, {self.local:%Y-%m-%d %H:%M} "
                                                      f"(UTC{self.offset()}), {self.meta['source']} run")
        doc.band(self.title(), self.run_line())
        doc.tiles([("Need attention", f"{self.total:,}", "red" if self.total else "green"),
                   ("New", f"{self.new:,}", "bold"), ("Resolved", f"{self.resolved:,}", "green"),
                   ("Accounts", f"{self.meta['accounts']:,}", "bold")])
        doc.heading("At a glance", before=0)
        rows = []
        for name, runs in self.parts():
            rows.append({"span": [(name, "bold"), (f"   {self.part_line(runs)}", "grey")]})
            for r in runs:
                head = self.headline(r)
                rows.append([[(r.status, STATUS_STYLE.get(r.status, "bold"))],
                             [[(r.module.TITLE, "bold")], self.counts_line(r)] + ([[(head, "grey")]] if head else [])])
        doc.table([("Status", 74), ("Check", None)], rows, header=False, zebra=False)
        top = self.by_account()
        if len(top) > 1:
            doc.heading("Most issues by account")
            doc.table([("Account", None), ("Issues", 46), ("By check", 210)],
                      [[label, f"{n:,}", parts] for label, n, parts in top[:TOP_ACCOUNTS * 2]])
        if self.meta["errors"]:
            doc.heading("Could not run everything")
            doc.table([("Problem", None)], [[x] for x in self.meta["errors"]], header=False)
        for name, runs in self.parts():
            doc.add_page()
            doc.banner(name, self.part_line(runs), bookmark=0)
            for n, r in enumerate(runs):
                self.pdf_check(doc, r, first=not n)
        doc.heading("About this report")
        for line in self.about_lines():
            doc.paragraph(line, size=8, after=2)
        return doc.output()

    def pdf_check(self, doc, r, first):
        doc.heading([(r.module.TITLE, "bold"), (f"   {r.status}", STATUS_STYLE.get(r.status, "bold")),
                     (f"   {r.id}", "grey")], size=12, bookmark=1, mark=r.module.TITLE, before=2 if first else 16,
                    keep=150)   # the heading stays with its first rows
        line, head = self.counts_line(r), self.headline(r)
        doc.paragraph(f"{line[:1].upper()}{line[1:]}." + (f" {head}" if head else ""), size=9, after=6)
        if r.issues and getattr(r.module, "ADVICE", ""):
            doc.paragraph([("How to fix: ", "bold"), (r.module.ADVICE, None)], size=8.5, fill=pdf.LIGHT_BLUE,
                          bar=pdf.BLUE, pad=5, after=6)
        place = [("Account", 118), ("Region", 58)]
        if r.issues:
            rows = []
            for _, items in self.groups(r.issues):
                for i in items:
                    text = [("NEW  ", "new"), (i.text, None)] if i.new else [(i.text, None)]
                    rows.append([self.account_label(i.account), i.region or "-",
                                 [text] + [[(d, "grey")] for d in i.details]])
            doc.table(place + [(f"Issue ({len(r.issues):,})", None)], rows)
        for x in self.extras(r):
            items = x["rows"]
            if not items:
                continue
            doc.heading(f"{x['title']} ({len(items):,})", size=9.5, before=4, keep=30)
            if items[0][0] is None:
                doc.table([(x["column"], None)], [[t] for _, _, t in items], header=False)
            else:
                doc.table(place + [(x["column"], None)], [[a, g, t] for a, g, t in items])
        if r.reported:
            doc.paragraph(f"Not repeated: {plural(len(r.reported), 'item')} already listed in an earlier email.",
                          size=8.5, after=4)
        notes = self.notes(r, True)
        if notes:
            doc.heading("Summary", size=9.5, before=4, keep=30)
            for n in notes:
                doc.paragraph([("•  ", "grey"), (n, None)], size=8.5, indent=4, after=2)


def describe_exception(exc):
    where = ", ".join(f"{k} {exc[k]}" for k in ("account", "region", "match") if exc.get(k)) or "every issue"
    return f"{where}: {exc['reason']}" + (f" (until {exc['until']})" if exc.get("until") else "")

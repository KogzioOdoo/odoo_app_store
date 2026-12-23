# Lost Email Recovery & Routing

**Technical name:** `kz_lost_mail_recovery`
**Version:** 19.0.1.3.0
**Odoo:** 19.0 (Community and Enterprise)
**Depends on:** `base`, `mail`
**License:** LGPL-3
**Author:** Kogzio Solutions (info@kogzio.com, https://www.kogzio.com)

> **Status:** development / QA candidate. Not production verified. Test on a dedicated database before any business use.

## Purpose

Some incoming emails reach Odoo but cannot be routed to any record or alias. This module keeps eligible emails in a review queue instead of losing them, and lets authorized users route them into the correct business record's chatter, manually or by rules.

The module does **not** fetch mail that never reached Odoo, and it cannot recover mail permanently deleted from a remote mailbox.

## Installation

1. Copy the `kz_lost_mail_recovery` folder into an Odoo addons path.
2. Restart Odoo, then Apps → Update Apps List.
3. Search for **Lost Email Recovery & Routing** and install it.

No native Odoo files are modified.

## Roles

Assign under Settings → Users → Access Rights → **Lost Email Recovery**. With no role, there is no access.

| Role | Can do |
|---|---|
| **User** | Read-only access to lost messages, attachments and routing history of their allowed companies. |
| **Manager** | Everything a User can, plus route messages, manage them (ignore, restore, assign owner), review automation, and manage routing rules. |
| **Administrator** | Everything a Manager can, plus company settings, manual `.eml` import, quarantine review, attempt reset, retention purge, and access to Bcc and raw MIME data. |

Odoo's Settings administrators automatically receive the Administrator role.

## Configuration

### 1. Company settings (Administrator)

Lost Email Recovery → Configuration → **Company Settings** → New. One configuration per company.

| Setting | Meaning |
|---|---|
| Capture / Capture Recipients | Turn capture on and list the exact mailbox addresses to monitor (comma-separated, full addresses, not domains). Off by default. |
| Quarantine Unknown | Also capture unmatched mail that has no unique company match. It goes to a quarantine visible only to Administrators. |
| Keep Raw | Store the complete original MIME (including confidential headers). Enable only with privacy approval. |
| Allowed Destination Models | Models that can receive recovered emails. Must support chatter and have a company field. **Leave empty to allow every such model** the user can access. |
| Allow Shared Records | Permit destination records with an empty Company field. |
| Auto Route / Automation User | Enable rule-based routing and choose the internal Manager who performs it. A superuser is not allowed. |
| Auto-route Reliable Suggestions | Optional. Also route emails whose reply thread and exact document reference agree on one record. Ambiguous matches never auto-route. |
| Max Attempts | Automatic and manual routing attempts allowed (1–10, default 3). |
| Retry Delay | Minutes between automatic attempts (1–1440, default 5). |
| New Queue Alerts | Generic notice when new unresolved emails arrive. |
| Backlog Reminders / Alert Recipients | Reminder emails for unresolved messages to the chosen internal users. |
| Backlog Digest / Digest Every (Days) | Periodic summary of unresolved messages, sent to the Alert Recipients. |
| Manager Escalation | After the chosen hours, the Escalation Managers are told about unresolved messages; repeated at the same interval. |
| Discuss Channel and options | Internal Discuss channel for generic alerts on new or overdue emails and on routing results. Use a private channel. |
| Reminder Hours | Age before a reminder (default 24). |
| Retention Days | Age after which resolved messages may be purged (default 90). |

### 2. Incoming mail

Configure Odoo's normal incoming mail gateway or fetchmail first and confirm that valid alias delivery works. Then enable Capture and enter the monitored addresses.

### 3. Scheduled actions

Three scheduled actions are installed **inactive**. Activate only what you need (Settings → Technical → Scheduled Actions):

| Action | Interval | Purpose |
|---|---|---|
| Lost Email Recovery: Automatic Routing | 5 minutes | Applies routing rules. |
| Lost Email Recovery: Backlog Alerts | 1 hour | Reminders and digest. |
| Lost Email Recovery: New Queue Alerts | 5 minutes | Alerts for newly queued emails. |

## How capture works

Odoo's native routing is always tried first, and successful alias or reply routing is untouched. A message is queued only when:

- Odoo finds **no possible route** for it, or it was sent directly to the catchall address with no reply reference (the native catchall bounce is still sent, and a review copy is kept);
- capture is enabled and the To/Cc addresses match exactly one company's monitored addresses (or quarantine is enabled);
- it is not a bounce, an automatic message (`Auto-Submitted`), or bulk/junk/list mail.

Alias rejections, mail loops, and downstream processing errors are queued for the same monitored addresses. A processing error is stored on a separate database connection so a fetchmail rollback cannot drop it. Bounces, bulk mail, and successful alias delivery are left alone. Other captures use a savepoint and do not commit the caller's transaction. Repeated delivery of the same Message-ID is deduplicated per company. Messages over 15 MB or with more than 100 MIME parts are not captured. Fetchmail is stored as the gateway label plus the server name and id when Odoo provides them.

## Reply, forward and conversation

On a lost email, managers can **Reply**, **Reply All** or **Forward**. Odoo 19 has no native message drafts, so the module keeps its own. **Save Draft** stores the message without sending it. **Email Drafts** lists open drafts, and **Resume** opens the same one. **Send** queues one outgoing email and records it on the lost email's chatter. Forwarded emails carry their original attachments after an integrity check. The **Conversation** tab lists other lost emails of the same thread (reply headers and the Outlook `Thread-Index`), and a recovered earlier email of the thread is used as evidence for suggestions.

## Manual `.eml` import (Administrator)

Configuration → **Import Original Email**: choose a company and upload an `.eml` file. The company needs a Company Settings record first. This also lets you test the queue without an inbound mail server.

## Working with lost messages

**Lost Messages** shows sender, author, subject, received date, sanitized body, To/Cc, reply references, attachments and history. Statuses: **Pending, In Progress, Recovered, Failed, Ignored**. **My Pending Messages** shows items assigned to you.

### Route Email (Manager)

Select one message, or up to 50 in the list view, then Actions → Route Email:

0. The wizard shows a **preview** of the email. Attachments can be opened there: images, text and PDF files preview in the form, and every file can be downloaded.
1. Pick a **Destination Model**, then a **Destination Record**, or use **Suggest Destination** (single message only); the suggestion shows an evidence level (high, medium, low). The model list is loaded fresh each time the wizard opens from the company's Allowed Destination Models, so no browser refresh is needed after changing the configuration.
2. Optionally create a new record from one email: a contact, a CRM lead, a sales order, a purchase order, a customer invoice, a helpdesk ticket, or a project task. The application must be installed, you need create access, and the model must be allowed for the company. Orders and invoices need a customer or vendor. Tickets need a helpdesk team and tasks need a project. **Extract Details** fills the title, name, email, phone and a unique matching customer for you to confirm. The new record is kept only when routing succeeds.
2b. Optionally tick **Notify Followers** and pick followers of the destination who can read it. They receive a short notice without the email content.
3. **Confirm Routing**, then use **Open Related Document**.

The email is added to the target's chatter as an employee-only note. The original is not resent. Attachments are verified by SHA-256 before and after routing; a missing or altered file fails the recovery and the queue item stays available. Target read/write access and company match are checked at confirmation. If a destination is refused, the wizard names the reason, for example a record with no company when **Allow Shared Records** is off, or a record that belongs to another company.

**Suggestions** come from (in order of strength): reply-thread headers matching an existing record, an exact document reference in the subject or body, and a unique sender-contact match. Sales orders match `name` and the customer reference, purchase orders match `name` and the vendor reference, invoices match the number, payment reference, reference and origin, and helpdesk tickets match the ticket number as well as the title. They are hints only. Ambiguous or multiple matches are never auto-selected.

### Manage (Manager)

Select up to 50 messages → **Manage**:

- **Ignore** (with a reason), **Restore to Pending**, **Assign Owner**, **Delete** (managers may delete unresolved or ignored emails; only administrators delete recovered ones)
- Administrator only: **Assign Quarantined Company**, **Reset Attempts**, **Purge Expired Email** (resolved messages older than the retention period)

**Retry Routing** re-attempts a failed message within the attempt limit.

## Rerouting an existing message (Administrator)

Messages attached to the wrong record can be moved: Configuration → **Reroute Message**, or in developer mode select a message in Settings → Technical → Messages and use Action → **Reroute Message**. The same message moves with its author, date and attachments; nothing is resent, earlier thread content is not shown, and moving across companies is blocked. The move is logged in Routing History.

## Routing rules (Manager)

Configuration → **Routing Rules**. A rule needs at least one condition; all supplied conditions must match:

- Sender email (exact), sender domain (exact, no `@`), subject contains (case-insensitive)
- A fixed destination record, which must be an allowed model in the rule's company
- Sequence (priority), active flag, and a **version** that increases when the conditions or destination change. Automatic routing logs the rule name and version. Each rule also counts how often it matched, was skipped because a higher-priority rule was used, conflicted with another destination, and succeeded. Preview does not change these counts.

**Preview Matches** and **Preview Conflicts** make no changes (up to 500 candidate messages; conflicts need 200 or fewer active rules). When more than one rule points to different destinations for the same email, the email is left unresolved for manual review. **Routing Review** lists failed, conflicting or blocked automatic items.

Automatic routing runs only when Auto Route is enabled, a valid automation user is set, and the Automatic Routing scheduled action is active. The sender address is not authenticated, so review business policy before auto-routing untrusted senders.

## Notifications

Discuss notifications (new or overdue emails, routing success or failure) go to the configured channel with generic text only. Alerts, reminders, escalations and the digest are queued as normal Odoo outgoing emails. The sender is Odoo's default notifications address when configured, otherwise the company email. Delivery needs a working outgoing mail server and the **Mail: Email Queue Manager** scheduled action. Failed emails stay visible under Settings → Technical → Emails.

## Reporting

Reporting → **Recovery Analysis** (pivot, bar graph and list over pending, recovered, failed and ignored emails, with recovery rate, average recovery time and pending age, manual versus automatic recoveries, and grouping by user, company, destination model, failure category and month) and **Routing History** (an append-only audit of captures, routing, retries, ignores, restores and automation decisions with user, time, destination and outcome).

## Security summary

- Company-scoped record rules on messages, attachments and history. Quarantined (company-less) items are visible only to Administrators.
- Destination models are an explicit allowlist. Routing requires access to the target record.
- Original HTML is reduced to a safe subset (no active content, external images or clickable links). Attachments are stored privately.
- Bcc data and raw MIME are Administrator-only. Notifications are generic and never include the message body or Bcc.
- Queue and audit writes happen only through controlled actions.

## Limitations

- The Email tab keeps links, basic formatting and inline images. Scripts, remote images and unsafe attributes are removed before storage. Administrators can read the unrendered HTML source. With Keep Raw, the stored file is the exact received bytes when those bytes are still available; a message that Odoo has already reserialized is not byte-for-byte.
- No attachment antivirus.
- Alerts, reminders and escalations are scheduled batches, not guaranteed immediate email delivery.
- Purge removes only expired resolved queue records. Recovered chatter notes and audit snapshots remain, so this is not full legal deletion. Agree a retention policy with the business.
- Record creation covers contacts, leads, sales orders, purchase orders, customer invoices, helpdesk tickets and tasks when those applications are installed and allowed. It does not create every business model.
- Administrators can move an ordinary chatter message to the trash and restore it. That does not resend the message.

## Module structure

```
kz_lost_mail_recovery/
├── __init__.py
├── __manifest__.py
├── README.md
├── data/cron.xml
├── models/        (settings, lost_message, routing_rule, mail_thread, report)
├── security/      (security.xml, ir.model.access.csv)
├── static/description/   (icon.png, index.html)
├── views/         (menu.xml, recovery_views.xml, wizard_views.xml, report_views.xml)
└── wizard/        (recovery_wizard.py: route, manage, reroute, import)
```

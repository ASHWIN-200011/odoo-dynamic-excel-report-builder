Technical guide
===============

Ashwin P · aswinramesh94@gmail.com

Models and interface
--------------------

The dynamic.excel.report model owns sheet, favorite, history and schedule
records. A sheet owns line, chart and condition records. Style is reusable.
Component and delivery are abstract models. Wizard is transient. Global
settings extend res.config.settings through typed configuration parameters.

views/designer.xml defines report list, form, kanban and worksheet editing.
views/delivery.xml defines the run wizard, styles, schedules, history,
search views and settings. views/menus.xml registers actions and navigation.
The web.assets_backend bundle contains Dashboard, ReportPreview, SourcePicker
and ColumnPicker. Odoo supplies the domain widget and field_selector.
The standard authenticated web/content endpoint serves the current user's
temporary wizard binary. There is no public custom download controller.

Execution
---------

models/delivery.py scopes generation to the selected company and executing
user. services/source.py checks each path, exportability, read access, type,
operator and domain. Literal domains support quoted $user, $company,
$companies and $today values. These are server substitutions. Native widget
counts may differ before substitution or company scoping. Datetime ranges
use inclusive local midnight and exclusive midnight on the following day.
Search batches use an ID tie-breaker. Batch size defaults to 500. Manual
and scheduled limits default to 20,000 and 50,000 source records per sheet.
The expanded limit defaults to 100,000 per sheet.

services/workbook.py streams events to the preview or XlsxWriter.
Aggregates keep incremental state. Distinct values and chart points use
additional memory proportional to cardinality. Chart data is written to
hidden worksheet rows, which count against Excel limits. XlsxWriter uses
temporary storage in constant-memory mode. The final compressed workbook
is held in memory and checked against the configured MB limit. Tune row
limits to worker memory, execution time and temporary disk space. This
application has no separate asynchronous export worker.

The source resolver and read_value are extension points for new field
types. Extend Aggregate, rule validation and tests together when adding
calculations. Native chart rendering belongs in ChartData. Keep the preview
and workbook on the same events iterator.

Access and storage
------------------

Odoo 20 ir.access permissions and global company restrictions are loaded
from security/ir.access.csv. Child permissions use the parent's access
domain. Report users need export rights. Managers can manage reports
within active companies and styles globally. Only the owner can alter an
existing schedule's delivery parameters. Managers can deactivate other
users' schedules. Global configuration requires system administration.

Source records are read without elevation. Privileged operations read
configuration and write audit entries, private attachments and queued
messages. A retained attachment is bound to a system-only binary field.
The history download checks the generating user, current report access,
company and expiration. An archived output reflects permissions and data
at generation time. Revoking a source permission does not redact a
previously generated file. Use short retention for sensitive reports.

Manual downloads use transient storage. Optional retained files default
to seven days. Email needs a temporary attachment even when retention is
off, with a one-day lifetime in that case. Daily cleanup skips queued
messages and deletes expired files in batches, then file-free history
older than 90 days by default. Mail server retention and delivered copies
are separate. The history record tracks generation separately from mail
queue status. Retry uses the original message and workbook.

The five-minute cron locks due schedules with try_lock_for_update, scopes
execution with with_user, and isolates failures using savepoints.
The recurrence calculation anchors to the original start date, clamps
short months and uses zoneinfo. Ambiguous hours use the first occurrence.
A nonexistent wall time moves forward by the transition gap. After a
successful queue operation the next regular future slot is chosen. Missed
periods are skipped. Generation retries default to twice at 30-minute
intervals. Delivery failure is handled in the mail queue.

Validation
----------

Run the tagged Odoo tests in an isolated database as described in
installation.rst. test_reports.py exercises transactions and permissions.
test_engine.py uses small synthetic fixtures and ZIP/XML assertions.
See checklist.rst for executed checks and outstanding runtime validation.

User guide
==========

Ashwin P · aswinramesh94@gmail.com

Your first workbook
-------------------

#. Open Dynamic Excel Reports. Choose New report, enter a name, confirm the
   company and choose Evergreen or Iris. An alternative is Reports / My
   Reports / Create sample templates. Each click creates new private
   templates for available sources. It creates no business records.
#. Add a worksheet named Contacts. Search for res.partner in the model
   field and select the exact match. In Select multiple fields, check
   Name, Email and City and choose Add selected.
#. Add a line with the native field selector. Follow Country to Name.
   Rename the header Country. Drag a handle to reorder columns. Hide an
   unwanted field or set its width to zero for automatic sizing. Open
   optional list columns to set alignment, decimals, wrapping or an Excel
   format such as #,##0.00.
#. Use Filters and dates to add conditions and groups. For example choose
   Email is set. To show recently created contacts, choose Created on
   and This month. Custom ranges include both days. A rolling range is
   resolved at execution time in the user's or schedule's timezone.
#. In Grouping and sorting give City group priority 1 and Name sort
   priority 1. Set Count on Name. Zero disables an ordering priority.
   Use distinct count for unique displayed values. Numeric fields support
   sum and average. Min and max also work for dates. Date fields can be
   grouped by day, week, month, quarter or year.
#. Choose a title, subtitle and footer under Formatting. A worksheet style
   overrides the report style. Managers can duplicate a style in
   Configuration / Report Styles and adjust fonts, colours, logo, grid,
   frozen panes, paper, margins and page numbers. Select it on the sheet,
   save and use Preview for sample colours. Download to inspect printing.
#. Save the worksheet and report. Reopen the worksheet to create rules
   and charts against persisted columns. For a sales workbook, compare
   Total with a threshold, choose the highlight colours and decide whether
   the entire row is affected. Earlier rules take priority. Use ISO dates.
   Add a column chart with Customer as category and Total as measure.
   Choose Sum for a single value per customer. Pie and doughnut use one
   measure. Position charts below or to the right of the data.
#. Add another sheet or duplicate a saved sheet. Give it a unique name,
   choose the source and drag it into position. Names are case-insensitive,
   at most 31 characters, and must avoid Excel's reserved characters.
#. Save, preview, switch tabs and select 10, 20, 50 or 100 sample rows.
   The matching count covers the full filter. Totals cover the preview
   sample only. Download Excel generates the full permitted selection.
   Run with filters accepts sheet selection, extra filters, dates and a
   filename for one run. Leave worksheet selection empty for all sheets.
   Extra filters must be valid on every selected source.
#. Download names accept {report}, {date}, {time}, {company}, {user},
   {date_from} and {date_to}. The first sheet supplies date bounds.

Related data and amounts
------------------------

A relation can show names, joined values, one item per line, separate
rows or a record count. Choose Rows on all columns belonging to one
expanded collection, for example sales line product and quantity.
The second line leaves parent amounts blank. Use another sheet for an
independent collection. Group and sort using stored direct source fields.
Group monetary amounts by currency. Mixed-currency totals are marked and
never converted. A currency-specific format can be set on a column.

Sharing and email
-----------------

Use Share for internal users or groups. Readers generate with their own
rights. Editors can also modify the design. Add favourite puts a report in
your personal list. Duplicate makes a personal copy. Archive unused reports.

Use Send by email for a single delivery. For automatic delivery, first
configure Odoo outgoing mail and ensure its queue and scheduled actions
are running. Choose a report you own without shared editors. Share read
access with each internal recipient and confirm their active company access.
Only managers with external delivery enabled can select external contacts.
Every recipient receives the same workbook generated with the sender's
rights. Check the contents and addresses before delivery.

Open Schedule, choose the report company, timezone, start and optional end
date, frequency and interval. Use weekday for weekly delivery and day of
month for monthly, quarterly or yearly runs. For yearly delivery choose
the month too. Select recipients and write a subject and message. Choosing
a report mail template replaces both. Save and check next execution.
Test email queues a real message to the configured list. Run now also
updates run status. Neither advances the normal calendar. Archive to pause.

Review Reporting / Generation History for record and row counts, file size,
duration and failures. Automation / Email History shows queue state.
The originating user can download an unexpired retained file, regenerate
from the current template or retry a failed queued email before expiry.
If generation failed, correct the design or access rights and rerun.

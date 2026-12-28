Dynamic Excel Report Builder
============================

The technical module name is ``ap_dynamic_excel_report_builder``.

Version 20.0.1.0.0 targets Odoo 20 Community and Enterprise. Runtime
validation on both editions is pending. This LGPL-3 application is free.
Copyright 2026 Ashwin P. Developer and maintainer Ashwin P,
aswinramesh94@gmail.com.

Build one workbook from several accessible business models. Select related
fields, set rolling dates and filters, arrange columns, add subtotals,
formatting and native Excel charts. Review sample data in the browser and
download an XLSX or queue it through Odoo Mail. The dashboard shows recent
runs, favourites, schedules and failures.

Getting started
---------------

#. Verify that your Odoo deployment supports custom Python addons with
   base, web, mail and XlsxWriter. See docs/installation.rst.
#. Extract the module under a custom addons root, include that root in
   the server addons path, restart as needed and update the Apps List.
   Install Dynamic Excel Report Builder in an authorized test database.
#. Assign Dynamic Excel Report User and Odoo export permission to an
   internal user. Managers can also maintain shared styles and company
   templates. System administrators manage global settings.
#. In Dynamic Excel Reports choose New report. Add a Contacts sheet on
   res.partner, choose Name and Email, save the sheet and report,
   then choose Preview and Download Excel.
#. For recurring delivery configure outgoing mail and cron, share a
   personally owned report with internal readers, then choose Schedule.
   Verify addresses before using Test email. It queues a real workbook.

Troubleshooting
---------------

If the app is missing, check the addons path, role and Apps List. If the
file is empty, check the selected company, filters and date field. If a
column is unavailable, check field permissions, related model access and
whether the source app is installed. Generation and delivery have separate
statuses. For queued or failed email, check the mail queue and outgoing
server. Reduce the source range if a row or size limit is reached.

See docs/user_guide.rst for the workflow, docs/technical_guide.rst for
architecture and safeguards and docs/checklist.rst for validation gaps.

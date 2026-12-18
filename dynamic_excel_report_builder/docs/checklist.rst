Development and release checklist
=================================

Ashwin P · aswinramesh94@gmail.com

Checked without PostgreSQL
--------------------------

* Odoo Server 20.0 source and existing XlsxWriter 3.1.9 environment.
* Module import, manifest, dependency class setup using a mocked connection,
  view field and button targets, access model names and operation codes.
* Odoo XML import, list and search schemas, JS transformation, SCSS compilation
  and compilation of five templates with the local OWL library in Chrome.
* An in-memory Odoo contact and worksheet with mocked defaults and SQL
  disabled. A country relationship and a rolling monthly domain resolved
  and the writer produced an XLSX.
* 18 standalone tests using synthetic records. The checks include
  subtotals, mixed currencies, date boundaries, scheduling, formula-like
  text, native charts, empty results, sample formatting and limits.
* Five small workbooks loaded by openpyxl and rendered through LibreOffice.
  The five PNG files are print captures. File 19 combines the two printed
  sheets. It does not show a tab bar.
* A synthetic 5,000-row, six-column workbook took 2.18 seconds with
  tracemalloc enabled, with 1,803,407 peak traced bytes. This excludes ORM,
  server and browser work. Memory use varies with distinct values and charts.
* Local icon, banner, Apps description, guides and LGPL-3 license.

Release gates still open
------------------------

* Clean installation, upgrade, tagged TransactionCase tests, editor and
  browser journeys, download and direct access checks. Repeat for Community
  and Enterprise using an isolated authorized database.
* Exercise grouped date buckets, equal display names, expanded relations,
  deleted custom fields, and multilingual output with real ORM data.
  Ordering uses stored direct fields. Date groups cache sort keys.
  Group labels use display
  values. Use distinct grouping keys for records with identical names.
* Check field restrictions, record rules, cross-company access, direct RPC,
  attachment retention and archive behaviour for all roles in a live registry.
* Verify SMTP through a test sink, concurrent cron locking, execution
  failures, retry timing, queue delivery, expiry and monitoring. A queued
  message is not evidence of delivery.
* Verify Microsoft Excel rendering, mobile and dark themes, translations,
  query counts and peak worker usage. Preview supports common date and
  numeric formats and does not reproduce every Excel custom format, chart
  or page layout. Some engine messages remain English. Templates belong
  to one company. Use a separate copy for another company.
* Complete the captures below and review the Apps listing before publication.

Missing captures
----------------

Use a 1440 by 900 browser viewport, fictional contacts and an isolated
outgoing mail sink. Open each named screen using a test report manager.
Capture only its content area. The permissions and settings screens need
a system administrator. For email output open the test sink. For a view
of worksheet tabs, open the downloaded file in Calc. Replace or extend
the corresponding print capture as appropriate.

* 01_dashboard.png
* 02_model_selection.png
* 03_field_selection.png
* 04_related_fields.png
* 05_domain_filters.png
* 06_date_filters.png
* 07_excel_formatting.png
* 09_grouping_calculation.png
* 11_conditional_formatting.png
* 13_report_preview.png
* 14_report_templates.png
* 15_report_schedule.png
* 16_email_configuration.png
* 17_email_output.png
* 18_multiple_worksheets.png
* 20_chart_configuration.png
* 22_report_history.png
* 23_access_rights.png
* 24_configuration_settings.png

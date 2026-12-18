Installation and validation
===========================

Ashwin P · aswinramesh94@gmail.com

Use an Odoo 20 deployment supporting server-side custom Python addons.
Extract the ZIP once so that the custom addons directory contains
dynamic_excel_report_builder/__manifest__.py. Check that the Odoo Python
interpreter imports xlsxwriter. The manifest depends on base, web and mail.
The server environment also supplies Pillow, dateutil and timezone data.
Optional business applications are discovered when sample templates are
requested. No Enterprise modules are required.

Add the parent directory to the existing addons path. Preserve all other
configured paths. Restart through your normal deployment process when
required. Update the Apps List in developer mode and install the module.
Assign the report user or manager role, export permission and necessary
business roles. Use Settings to adjust limits, formats and retention.

Command line
------------

The following Bash commands require ODOO_ROOT, ODOO_PYTHON, ODOO_CONFIG,
ADDONS_PATH and TEST_DB set for an authorized, existing, isolated test
environment. Keep outbound mail disabled or routed to a test sink.
Choose the appropriate operation. Run installation before upgrades.

::

   server=("${ODOO_PYTHON:?}" "${ODOO_ROOT:?}/odoo-bin" server
           -c "${ODOO_CONFIG:?}" -d "${TEST_DB:?}" --addons-path="${ADDONS_PATH:?}")
   "${server[@]}" -i dynamic_excel_report_builder --stop-after-init
   "${server[@]}" -u dynamic_excel_report_builder --stop-after-init
   "${server[@]}" -u dynamic_excel_report_builder --test-enable --test-tags=/dynamic_excel_report_builder --stop-after-init

Inspect module loading, permissions, mail queue and test logs before
deployment. Do not enable automated delivery until recipients and the
exported data have been reviewed in the intended company.

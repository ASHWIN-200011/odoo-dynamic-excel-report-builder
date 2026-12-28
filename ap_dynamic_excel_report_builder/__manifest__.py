{
    'name': 'Dynamic Excel Report Builder',
    'version': '20.0.1.0.0',
    'category': 'Reporting',
    'summary': (
        'Dynamic Excel Reports, XLSX Export, Custom Report '
        'Builder, Advanced Filters, Excel Charts and '
        'Automated Email Scheduling'
    ),
    'description': """
Dynamic Excel Report Builder
============================

Create professional and customizable Excel reports directly
from Odoo without writing code.

Key Features
------------

* Dynamic model and field selection
* Related field selection
* Advanced domain filters
* Dynamic date filters
* Custom Excel formatting
* Grouping and sorting
* Mathematical calculations
* Conditional formatting
* Interactive report preview
* Reusable report templates
* Multiple Excel worksheets
* Native Excel charts
* Automated report scheduling
* Email report delivery
* Report generation history
* Multi-company support
* Access rights management
* Interactive dashboard

Designed for Odoo 20 Community and Enterprise Editions.

Developed and maintained by Ashwin P.

Support: aswinramesh94@gmail.com
    """,
    'author': 'Ashwin P',
    'maintainer': 'Ashwin P',
    'support': 'aswinramesh94@gmail.com',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'web',
        'mail',
    ],
    'external_dependencies': {
        'python': ['xlsxwriter'],
    },
    'data': [
        'security/groups.xml', 'security/ir.access.csv', 'data/defaults.xml',
        'views/designer.xml', 'views/delivery.xml', 'views/menus.xml',
    ],
    'assets': {'web.assets_backend': [
        'ap_dynamic_excel_report_builder/static/src/builder.js',
        'ap_dynamic_excel_report_builder/static/src/builder.xml',
        'ap_dynamic_excel_report_builder/static/src/builder.scss',
    ]},
    'images': ['static/description/banner.png'],
    'price': 0.0, 'currency': 'EUR',
    'application': True, 'installable': True, 'auto_install': False,
}

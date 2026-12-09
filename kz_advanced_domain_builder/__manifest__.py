# -*- coding: utf-8 -*-
# Kogzio Solutions | Domain Builder
# Copyright (C) 2026-TODAY Kogzio Solutions
# (https://www.kogzio.com)
# License LGPL-3.0 or later
# (https://www.gnu.org/licenses/lgpl-3.0).

{
    'name': 'Domain Builder',
    'version': '19.0.1.1.0',
    'category': 'Extra Tools',
    'summary': 'Advanced visual domain builder with dynamic filters, reusable templates and domain validation',
    'description': """
Domain Builder
==============

Create, validate, manage and reuse advanced domain filters
through a visual interface in Odoo.

Key Features:
* Visual domain builder with nested AND and OR conditions.
* Relational record selection and smart value suggestions.
* Multiple value selection and automatic record ID mapping.
* Dynamic date filters and configurable date periods.
* Dynamic user, company and employee hierarchy filters.
* Matching record counts and record previews.
* Server-side domain validation and readable explanations.
* Saved domain configurations and business categories.
* Ready-made and custom domain templates.
* Private and shared domain configurations.
* Dependent domain evaluation.
* Supported JSON import and export.
* Revision history, domain comparison and version restoration.
* Role-based access control and multi-company support.
* Compatibility with native Odoo access rights and record rules.

Compatible with Odoo 19 Community and Enterprise.

Developed by Kogzio Solutions.
Contact: info@kogzio.com
Website: https://www.kogzio.com
    """,
    'author': 'Kogzio Solutions',
    'maintainer': 'Kogzio Solutions',
    'website': 'https://www.kogzio.com',
    'support': 'info@kogzio.com',
    'license': 'LGPL-3',
    'depends': ['base','web'],

    'data': [
        'security/domain_security.xml',
        'security/ir.model.access.csv',
        'views/domain_category_views.xml',
        'views/domain_configuration_views.xml',
        'views/menu.xml',
    ],

    'assets': {
        'web.assets_backend': [
            'kz_advanced_domain_builder/static/src/js/advanced_date_periods.js',
            'kz_advanced_domain_builder/static/src/js/advanced_date_conversion.js',
            'kz_advanced_domain_builder/static/src/js/advanced_date_editor.js',
            'kz_advanced_domain_builder/static/src/js/smart_value_editor.js',
            'kz_advanced_domain_builder/static/src/js/advanced_tree_editor.js',
            'kz_advanced_domain_builder/static/src/js/advanced_domain_selector.js',
            'kz_advanced_domain_builder/static/src/js/advanced_domain_field.js',
            'kz_advanced_domain_builder/static/src/js/dynamic_value_editor.js',

            'kz_advanced_domain_builder/static/src/xml/advanced_date_editor.xml',
            'kz_advanced_domain_builder/static/src/xml/smart_value_editor.xml',
            'kz_advanced_domain_builder/static/src/xml/advanced_domain_field.xml',
            'kz_advanced_domain_builder/static/src/xml/dynamic_value_editor.xml',
        ],
    },
    'images': ['static/description/banner.png',],
    'application': True,
    'installable': True,
    'auto_install': False,
}

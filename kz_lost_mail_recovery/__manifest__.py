# -*- coding: utf-8 -*-
#  Kogzio Solutions | Lost Email Recovery & Routing
#  Copyright (C) 2026-TODAY Kogzio Solutions (<https://www.kogzio.com>)
#  License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).
{
    'name': 'Lost Email Recovery & Routing',
    'version': '19.0.1.3.0',
    'category': 'Productivity/Discuss',
    'summary': 'Advanced Email Recovery, Intelligent Routing & Role-Based Access Control for Odoo 19',
    'description':"""
    Lost Email Recovery & Routing
    ================================
    An advanced Odoo email recovery solution by Kogzio Solutions to capture, review, recover and route incoming emails that cannot be automatically linked to their intended records.
    
    Key Features:
    - Lost Email Capture and Recovery
    - Manual, Automatic and Bulk Routing
    - Configurable Email Routing Rules
    - Email Draft and Trash Management
    - Recovery Analysis and Routing History
    - Duplicate Message Protection
    - Company-Based Recovery Configuration
    - Role-Based User Access and Permissions
    
    Compatibility:
    - Odoo 19.0
    - Community and Enterprise Editions
    
    Developer: Kogzio Solutions
    Website: https://www.kogzio.com
    Email: info@kogzio.com
    """,
    'author': 'Kogzio Solutions',
    'website': 'https://www.kogzio.com',
    'support': 'info@kogzio.com',
    'license': 'LGPL-3',
    'depends': ['base', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/recovery_views.xml',
        'views/wizard_views.xml',
        'views/report_views.xml',
        'views/menu.xml',
        'data/cron.xml',
    ],
    'application': True,
    'installable': True,
    'auto_install': False,
}

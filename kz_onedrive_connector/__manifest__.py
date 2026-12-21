# -*- coding: utf-8 -*-
# Copyright 2026 Kogzio Solutions
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl-3.0).

{
    'name': 'OneDrive Connector',
    'version': '19.0.1.1.4',
    'category': 'Productivity/Documents',
    'summary': 'Integrate Microsoft OneDrive with Odoo for seamless document synchronization and management',

    'description': """
OneDrive Connector
==================

Connect Odoo with Microsoft OneDrive to synchronize, store,
organize and manage documents seamlessly.

Key Features
------------

* Microsoft OneDrive Authentication
  Connect Odoo with Microsoft OneDrive using secure OAuth authentication.

* Bi-directional Deletion with Deletion Wizard
  Archiving a synchronized document in Odoo Documents also deletes the
  linked OneDrive item. When an item deleted in OneDrive is detected, the
  Deletion Wizard lets you delete the linked Odoo document or keep it in
  Odoo.

* Manage OneDrive from Odoo
  View your OneDrive files and folders in Odoo, create folders and upload
  files directly to OneDrive, and use Refresh to keep Odoo in step with
  OneDrive without opening OneDrive.

* Scheduled Sync with Approval Workflow
  Enable scheduled processing of OneDrive files and directories. New
  OneDrive items create approval requests that responsible users approve or
  reject before anything is created in Odoo Documents.

* Create Directories from Scheduled Approvals
  Scheduled detection creates approval requests for new OneDrive folders
  too, so approved directories are created in Odoo Documents.

* Approval Reminders
  Pending approvals create To-Do activities for the responsible users, and
  each request keeps its status and error details.

* Bi-directional Document Synchronization
  Synchronize files, folders and updates between Odoo and OneDrive in both
  directions.

* Real-time Synchronization Status
  Track Pending, Syncing, Synced and Failed states with last synchronization
  time and synchronization errors.

* Directory Creation and OneDrive Mapping
  Create directories and sub-directories and map them to OneDrive folders.

* Create OneDrive Documents from Odoo
  Create new Odoo documents and upload them directly to their mapped
  OneDrive location.

* OneDrive in Record Chatter
  Upload files, create folders, download and remove OneDrive documents from
  the chatter of Odoo records.

* Automatic Record Attachment Upload
  Attachments added to Odoo records are uploaded to a OneDrive folder named
  after the record.

* Company and Personal Document Scope
  Classify folders and documents as Company or Personal, with owner-based
  access and a OneDrive Responsible security group.

* Document Upload, Preview and Download
  Upload and download documents, and preview images, PDF, audio, video, CSV,
  text and Office files.

* Document and Directory Tags
  Add, edit and manage tags for documents and directories.

* Advanced Search, Filters and Grouping
  Filter by directory, tags, personal documents and synchronization status,
  and group by directory, created date, created by or tags.

* Quick Access to Tags and Directories
  Access document tags, directory tags and document directories directly
  from the Documents menu.

* Document and Directory Sharing
  Share documents and directories with selected users and send sharing
  notifications by email.

* Related Files
  View documents available in sub-directories or linked directories.

* Bulk Actions and Multi-Select Management
  Change directories, change tags and download multiple documents in one
  action.

* Customizable Email Templates
  Use an editable email template for document sharing notifications.

* Portal Document Access and Preview
  Portal users can open Company documents and their own Personal documents
  and preview supported files without downloading them.

Compatible with Odoo 19 Community and Enterprise.

Contact: info@kogzio.com
Website: https://www.kogzio.com/
""",
    'author': 'Kogzio Solutions',
    'maintainer': 'Kogzio Solutions',
    'website': 'https://www.kogzio.com/',
    'support': 'info@kogzio.com',
    'license': 'LGPL-3',

    'depends': [
        'base',
        'web',
        'mail',
        'documents',
        'portal',
    ],

    'data': [
        'security/onedrive_security_groups.xml',
        'security/ir.model.access.csv',
        'security/onedrive_item_rules.xml',
        'data/mail_template.xml',
        'data/documents_access_tracking_cron.xml',
        'data/onedrive_scheduled_actions.xml',
        'views/onedrive_config_views.xml',
        'views/res_config_settings_views.xml',
        'views/onedrive_item_views.xml',
        'views/onedrive_mapping_views.xml',
        'views/document_directory_views.xml',
        'views/documents_document_views.xml',
        'views/document_directory_tag_views.xml',
        'views/document_tag_views.xml',
        'views/document_list_views.xml',
        'views/document_bulk_actions.xml',
        'views/portal_home.xml',
        'views/portal_onedrive_views.xml',
        'views/onedrive_sync_approval_views.xml',
        'views/onedrive_menus.xml',
        'wizard/onedrive_directory_file_upload_wizard_views.xml',
        'wizard/onedrive_document_share_wizard_views.xml',

        'wizard/onedrive_file_preview_wizard_views.xml',
        'wizard/onedrive_deletion_wizard_views.xml',
        'wizard/onedrive_change_directory_wizard_views.xml',
        'wizard/onedrive_change_tags_wizard_views.xml',

    ],

    'assets': {
        'web.assets_backend': [
            'kz_onedrive_connector/static/src/js/onedrive_file_preview.js',
            'kz_onedrive_connector/static/src/components/onedrive_chatter/onedrive_chatter.js',
            'kz_onedrive_connector/static/src/components/onedrive_chatter/onedrive_chatter.xml',
            'kz_onedrive_connector/static/src/components/onedrive_chatter/chatter_integration.xml',

        ],
        'web.assets_frontend': [
            'kz_onedrive_connector/static/src/js/portal_onedrive_preview.js',
        ],
    },

    'images': ['static/description/banner.png'],

    'installable': True,
    'application': True,
    'auto_install': False,
}
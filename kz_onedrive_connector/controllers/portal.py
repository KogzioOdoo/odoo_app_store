
# -*- coding: utf-8 -*-

import base64
import io
import mimetypes
import zipfile

from odoo import http
from odoo.http import request
from odoo.exceptions import AccessError
from urllib.parse import urlencode

class OneDrivePortalController(http.Controller):

    def _check_portal_user(self):
        """Ensure the current user is allowed to access OneDrive documents."""

        user = request.env.user

        if not user.has_group('base.group_portal'):
            raise AccessError(
                "You are not allowed to access OneDrive documents."
            )

    def _get_company_config(self):
        """Return the active OneDrive configuration for the user's company."""

        company = request.env.company

        return request.env['kz.onedrive.config'].sudo().search([
            ('company_id', '=', company.id),
            ('active', '=', True),
        ], limit=1)

    def _check_document_access(self, item):
        """Check whether the current portal user can access the document."""

        if not item:
            raise AccessError("Document not found.")

        if item.item_type != 'file':
            raise AccessError("This item is not a document.")

        if not item.active:
            raise AccessError("This document is no longer available.")

        document = item.document_id.sudo()

        if not document or not document.active:
            raise AccessError(
                "This document is no longer available in Odoo Documents."
            )

        if item.config_id.company_id != request.env.user.company_id:
            raise AccessError(
                "You cannot access this document."
            )

        if item.document_scope == 'company':
            return True

        if (
            item.document_scope == 'personal'
            and item.owner_user_id == request.env.user
        ):
            return True

        raise AccessError(
            "You do not have access to this document."
        )

    def _get_accessible_folders(self, Item, config):
        """Return company folders and the current user's personal folders."""

        if not config:
            return Item.browse(), Item.browse()

        common_domain = [
            ('config_id', '=', config.id),
            ('item_type', '=', 'folder'),
            ('active', '=', True),
            ('document_id', '!=', False),
            ('document_id.active', '=', True),
        ]

        company_folders = Item.search(
            common_domain + [
                ('document_scope', '=', 'company'),
            ],
            order='name',
        )

        personal_folders = Item.search(
            common_domain + [
                ('document_scope', '=', 'personal'),
                ('owner_user_id', '=', request.env.user.id),
            ],
            order='name',
        )

        return company_folders, personal_folders

    def _build_folder_entries(self, folders):
        """Prepare a flat folder tree with indentation levels for the portal."""

        folder_map = {
            folder.item_id: folder
            for folder in folders
            if folder.item_id
        }

        entries = []

        for folder in folders:

            depth = 0
            parent_id = folder.parent_item_id
            visited = set()

            while parent_id and parent_id in folder_map:

                if parent_id in visited:
                    break

                visited.add(parent_id)

                depth += 1

                parent_id = folder_map[parent_id].parent_item_id

            entries.append({
                'folder': folder,
                'depth': depth,
            })

        return entries

    def _build_portal_pagination(
            self, total, page, page_size, page_param, route_params
    ):
        """Build independent pagination data for portal document sections."""

        page_count = max(
            1,
            (total + page_size - 1) // page_size,
        )

        page = max(1, min(page, page_count))

        def page_url(page_number):
            params = dict(route_params)
            params[page_param] = page_number

            return '/my/onedrive?' + urlencode(params)

        start_page = max(1, page - 2)
        end_page = min(page_count, page + 2)

        pages = [
            {
                'number': number,
                'url': page_url(number),
                'current': number == page,
            }
            for number in range(start_page, end_page + 1)
        ]

        return {
            'total': total,
            'current_page': page,
            'page_count': page_count,
            'has_previous': page > 1,
            'has_next': page < page_count,
            'previous_url': page_url(page - 1) if page > 1 else False,
            'next_url': page_url(page + 1) if page < page_count else False,
            'pages': pages,
        }

    @http.route(
        '/my/onedrive',
        type='http',
        auth='user',
        website=True,
        methods=['GET'],
    )
    def portal_onedrive(self, **kwargs):
        """Display OneDrive documents with folder navigation and search."""

        self._check_portal_user()

        config = self._get_company_config()

        Item = request.env['kz.onedrive.item'].sudo()

        # ---------------------------------------------------------
        # SEARCH AND FILTER PARAMETERS
        # ---------------------------------------------------------

        search_query = (kwargs.get('search') or '').strip()

        document_type = (
            kwargs.get('document_type') or ''
        ).strip()
        scope = (kwargs.get('scope') or '').strip()

        if scope not in ('', 'personal', 'company'):
            scope = ''

        sort_by = (
            kwargs.get('sort_by') or 'name'
        ).strip()

        folder_id = kwargs.get('folder_id')

        # ---------------------------------------------------------
        # ACCESSIBLE FOLDERS
        # ---------------------------------------------------------

        company_folders, personal_folders = (
            self._get_accessible_folders(Item, config)
        )

        all_folders = company_folders | personal_folders

        folder_entries = self._build_folder_entries(all_folders)

        # ---------------------------------------------------------
        # SELECTED FOLDER
        # ---------------------------------------------------------

        selected_folder = False

        if folder_id and folder_id.isdigit():

            selected_folder = all_folders.filtered(
                lambda folder: folder.id == int(folder_id)
            )[:1]

        if selected_folder and (
                (scope == 'company' and selected_folder.document_scope != 'company')
                or
                (scope == 'personal' and selected_folder.document_scope != 'personal')
        ):
            selected_folder = False

        if not selected_folder:
            folder_id = False
        # ---------------------------------------------------------
        # DOCUMENT DOMAIN
        # ---------------------------------------------------------

        base_domain = [
            ('config_id', '=', config.id if config else 0),
            ('item_type', '=', 'file'),
            ('active', '=', True),
            ('document_id', '!=', False),
            ('document_id.active', '=', True),
        ]

        if search_query:
            base_domain.append(
                ('name', 'ilike', search_query)
            )

        # Document type filter.
        if document_type == 'pdf':

            base_domain.append(
                ('name', 'ilike', '.pdf')
            )

        elif document_type == 'image':

            base_domain.extend([
                '|',
                ('mime_type', 'ilike', 'image/'),
                ('name', 'ilike', '.png'),
            ])

        elif document_type == 'document':

            base_domain.extend([
                '|',
                ('mime_type', 'ilike', 'word'),
                ('mime_type', 'ilike', 'text'),
            ])

        elif document_type == 'spreadsheet':

            base_domain.append(
                ('mime_type', 'ilike', 'spreadsheet')
            )

        # ---------------------------------------------------------
        # SORTING
        # ---------------------------------------------------------

        sort_options = {
            'name': 'name asc',
            'name_desc': 'name desc',
            'date': 'modified_at desc',
            'date_asc': 'modified_at asc',
            'size': 'size desc',
            'size_asc': 'size asc',
        }

        order = sort_options.get(sort_by, 'name asc')

        # ---------------------------------------------------------
        # COMPANY AND PERSONAL DOMAINS
        # ---------------------------------------------------------

        company_domain = base_domain + [
            ('document_scope', '=', 'company'),
        ]

        personal_domain = base_domain + [
            ('document_scope', '=', 'personal'),
            ('owner_user_id', '=', request.env.user.id),
        ]
        # Apply the selected document-scope filter.
        if scope == 'personal':
            company_domain.append(('id', '=', 0))

        elif scope == 'company':
            personal_domain.append(('id', '=', 0))

        # If a folder is selected, show only its direct contents.
        if selected_folder:

            folder_content_domain = [
                ('parent_item_id', '=', selected_folder.item_id),
            ]

            if selected_folder.document_scope == 'company':

                company_domain += folder_content_domain

                personal_domain.append(
                    ('id', '=', 0)
                )

            else:

                personal_domain += folder_content_domain

                company_domain.append(
                    ('id', '=', 0)
                )

        # ---------------------------------------------------------
        # INDEPENDENT COMPANY AND PERSONAL PAGINATION
        # ---------------------------------------------------------

        page_size = 12

        try:
            company_page = max(1, int(kwargs.get('company_page', 1)))
        except (TypeError, ValueError):
            company_page = 1

        try:
            personal_page = max(1, int(kwargs.get('personal_page', 1)))
        except (TypeError, ValueError):
            personal_page = 1

        # Preserve existing search, filters, sorting and folder selection.
        pagination_params = {
            key: value
            for key, value in kwargs.items()
            if key not in ('company_page', 'personal_page')
               and value not in (None, '')
        }

        # Company pagination
        company_total = Item.search_count(company_domain)

        company_pager = self._build_portal_pagination(
            company_total,
            company_page,
            page_size,
            'company_page',
            pagination_params,
        )

        company_documents = Item.search(
            company_domain,
            order=order,
            limit=page_size,
            offset=(company_pager['current_page'] - 1) * page_size,
        )

        # Personal pagination
        personal_total = Item.search_count(personal_domain)

        personal_pager = self._build_portal_pagination(
            personal_total,
            personal_page,
            page_size,
            'personal_page',
            pagination_params,
        )

        personal_documents = Item.search(
            personal_domain,
            order=order,
            limit=page_size,
            offset=(personal_pager['current_page'] - 1) * page_size,
        )

        # Root-level personal files for the left sidebar.
        # Root-level personal files for the left sidebar.
        personal_sidebar_files = Item.search([
            ('config_id', '=', config.id if config else 0),
            ('item_type', '=', 'file'),
            ('active', '=', True),
            ('document_id', '!=', False),
            ('document_id.active', '=', True),
            ('document_scope', '=', 'personal'),
            ('owner_user_id', '=', request.env.user.id),
            ('parent_item_id', '=', False),
        ], order='name asc') if scope != 'company' else Item.browse()

        # ---------------------------------------------------------
        # VISIBLE FOLDERS
        # ---------------------------------------------------------

        if selected_folder:

            company_visible_folders = company_folders.filtered(
                lambda folder:
                    folder.parent_item_id == selected_folder.item_id
            ) if selected_folder.document_scope == 'company' else Item.browse()

            personal_visible_folders = personal_folders.filtered(
                lambda folder:
                    folder.parent_item_id == selected_folder.item_id
            ) if selected_folder.document_scope == 'personal' else Item.browse()

        else:

            # Root-level folders.
            company_visible_folders = company_folders.filtered(
                lambda folder: not folder.parent_item_id
            )

            personal_visible_folders = personal_folders.filtered(
                lambda folder: not folder.parent_item_id
            )

        values = {
            'config': config,

            'company_documents': company_documents,
            'personal_documents': personal_documents,
            'personal_sidebar_files': personal_sidebar_files,

            'company_folders': company_folders,
            'personal_folders': personal_folders,

            'company_pager': company_pager,
            'personal_pager': personal_pager,

            'company_visible_folders': company_visible_folders,
            'personal_visible_folders': personal_visible_folders,

            'folder_entries': folder_entries,
            'selected_folder': selected_folder,

            'search_query': search_query,
            'document_type': document_type,
            'scope': scope,
            'sort_by': sort_by,
            'folder_id': selected_folder.id if selected_folder else False,
        }

        return request.render(
            'kz_onedrive_connector.portal_onedrive_documents',
            values,
        )

    @http.route(
        '/my/onedrive/document/<int:item_id>',
        type='http',
        auth='user',
        website=True,
        methods=['GET'],
    )
    def portal_document_view(self, item_id, **kwargs):
        """Open a OneDrive document in the portal preview."""

        self._check_portal_user()

        item = request.env['kz.onedrive.item'].sudo().browse(
            item_id
        ).exists()

        self._check_document_access(item)

        if not item.attachment_id:
            raise AccessError(
                "This document is not synchronized yet."
            )

        # ---------------------------------------------------------
        # REUSE EXISTING BACKEND PREVIEW METHODS
        # ---------------------------------------------------------

        mime_type = item._guess_mime_type()

        preview_kind = item._get_preview_kind(mime_type)

        # ---------------------------------------------------------
        # OFFICE PREVIEW
        # ---------------------------------------------------------

        office_preview_url = False

        if preview_kind == 'office':
            office_preview_url = item._get_office_preview_url()

        # ---------------------------------------------------------
        # PREVIEW VALUES
        # ---------------------------------------------------------

        values = {
            'document': item,
            'file_url': (
                    '/my/onedrive/document/%s/content' % item.id
            ),
            'mime_type': mime_type,
            'file_name': item.name,
            'preview_kind': preview_kind,
            'office_preview_url': office_preview_url,
        }

        return request.render(
            'kz_onedrive_connector.portal_onedrive_document_preview',
            values,
        )

    @http.route(
        '/my/onedrive/document/<int:item_id>/download',
        type='http',
        auth='user',
        website=True,
        methods=['GET'],
    )
    def portal_document_download(self, item_id, **kwargs):
        """Download a OneDrive document as a ZIP file."""

        self._check_portal_user()

        item = request.env['kz.onedrive.item'].sudo().browse(
            item_id
        ).exists()

        self._check_document_access(item)

        if not item.attachment_id:
            raise AccessError(
                "This document is not synchronized yet."
            )

        attachment = item.attachment_id.sudo()

        if not attachment.datas:
            raise AccessError(
                "The document has no file content."
            )

        try:
            file_content = base64.b64decode(attachment.datas)
        except Exception:
            raise AccessError(
                "Unable to read the document."
            )

        filename = item.name or attachment.name or 'document'

        zip_buffer = io.BytesIO()

        with zipfile.ZipFile(
            zip_buffer,
            mode='w',
            compression=zipfile.ZIP_DEFLATED,
        ) as zip_file:

            zip_file.writestr(
                filename,
                file_content,
            )

        zip_buffer.seek(0)

        zip_filename = '%s.zip' % filename

        return request.make_response(
            zip_buffer.read(),
            headers=[
                ('Content-Type', 'application/zip'),
                (
                    'Content-Disposition',
                    'attachment; filename="%s"' % (
                        zip_filename.replace('"', '')
                    ),
                ),
            ],
        )

    @http.route(
        '/my/onedrive/document/<int:item_id>/content',
        type='http',
        auth='user',
        website=True,
        methods=['GET'],
    )
    def portal_onedrive_document_content(self, item_id, **kwargs):
        """Serve a OneDrive document to an authorized portal user."""

        self._check_portal_user()

        item = request.env['kz.onedrive.item'].sudo().browse(
            item_id
        ).exists()

        self._check_document_access(item)

        if not item.attachment_id:
            return request.not_found()

        attachment = item.attachment_id.sudo()

        if not attachment.datas:
            return request.not_found()

        try:
            file_content = base64.b64decode(attachment.datas)
        except Exception:
            return request.not_found()

        filename = item.name or attachment.name or 'document'

        # Reuse existing MIME detection.
        mimetype = item._guess_mime_type()

        return request.make_response(
            file_content,
            headers=[
                ('Content-Type', mimetype),
                (
                    'Content-Disposition',
                    'inline; filename="%s"' % (
                        filename.replace('"', '')
                    ),
                ),
                ('X-Content-Type-Options', 'nosniff'),
            ],
        )
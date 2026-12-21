# -*- coding: utf-8 -*-

import requests

from odoo.exceptions import UserError
from .oauth_service import refresh_access_token


GRAPH_API_BASE_URL = 'https://graph.microsoft.com/v1.0'


def _get_access_token(config):
    """Return a valid access token for the OneDrive configuration."""

    config_sudo = config.sudo()

    if not config_sudo.access_token:
        raise UserError(
            "OneDrive is not connected. Please connect OneDrive first."
        )

    return config_sudo.access_token



def _make_graph_request(config, method, endpoint, return_response=False, accept='application/json', **kwargs):
    """Make an authenticated request to Microsoft Graph API."""

    access_token = _get_access_token(config)

    url = f'{GRAPH_API_BASE_URL}{endpoint}'

    headers = kwargs.pop('headers', {})
    headers['Authorization'] = f'Bearer {access_token}'
    headers['Accept'] = accept

    # Prevent Graph API requests from waiting indefinitely.
    kwargs.setdefault('timeout', (15, 60))

    response = requests.request(
        method,
        url,
        headers=headers,
        **kwargs,
    )

    # Access token may have expired.
    if response.status_code == 401:
        token_data = refresh_access_token(config)

        config.sudo()._store_oauth_tokens(token_data)

        access_token = _get_access_token(config)

        headers['Authorization'] = f'Bearer {access_token}'

        response = requests.request(
            method,
            url,
            headers=headers,
            **kwargs,
        )

    if not response.ok:
        raise UserError(
            "Microsoft Graph API request failed: %s"
            % response.text
        )

    if return_response:
        return response

    return response.json()

def get_current_user(config):
    """Return the Microsoft account associated with the access token."""

    return _make_graph_request(
        config,
        'GET',
        '/me',
    )


def get_drive(config):
    """Return the user's OneDrive drive information."""

    return _make_graph_request(
        config,
        'GET',
        '/me/drive',
    )


def list_root_items(config):
    """Return files and folders from the OneDrive root."""

    return _make_graph_request(
        config,
        'GET',
        '/me/drive/root/children',
    )

def find_folder(config, folder_name):
    """Find a folder by name in the OneDrive root."""

    items = list_root_items(config)

    for item in items.get('value', []):
        if (
            item.get('name') == folder_name
            and item.get('folder') is not None
        ):
            return item

    return None

def create_folder(config, folder_name):
    """Create a folder in the OneDrive root."""

    data = {
        'name': folder_name,
        'folder': {},
        '@microsoft.graph.conflictBehavior': 'fail',
    }

    return _make_graph_request(
        config,
        'POST',
        '/me/drive/root/children',
        json=data,
    )
def create_folder_in_folder(config, parent_folder_id, folder_name):
    """Create a folder inside an existing OneDrive folder."""

    data = {
        'name': folder_name,
        'folder': {},
        '@microsoft.graph.conflictBehavior': 'fail',
    }

    return _make_graph_request(
        config,
        'POST',
        f'/me/drive/items/{parent_folder_id}/children',
        json=data,
    )

def list_item_children(config, item_id):
    """Return files and folders inside a OneDrive folder."""

    return _make_graph_request(
        config,
        'GET',
        f'/me/drive/items/{item_id}/children',
    )

def _list_all_graph_pages(config, endpoint):
    """Return all items from a paginated Microsoft Graph endpoint."""

    result = []
    next_endpoint = endpoint

    while next_endpoint:
        response_data = _make_graph_request(
            config,
            'GET',
            next_endpoint,
        )

        result.extend(response_data.get('value', []))

        next_link = response_data.get('@odata.nextLink')

        if next_link:
            if not next_link.startswith(GRAPH_API_BASE_URL):
                raise UserError(
                    "Microsoft Graph returned an unexpected pagination URL."
                )

            next_endpoint = next_link[len(GRAPH_API_BASE_URL):]
        else:
            next_endpoint = False

    return result


def list_all_root_items(config):
    """Return all files and folders from the OneDrive root."""

    return _list_all_graph_pages(
        config,
        '/me/drive/root/children',
    )


def list_all_item_children(config, item_id):
    """Return all files and folders inside a OneDrive folder."""

    return _list_all_graph_pages(
        config,
        f'/me/drive/items/{item_id}/children',
    )


def find_item_in_folder(config, folder_id, file_name):
    """Find a file or folder by name inside a OneDrive folder."""
    items = list_item_children(config, folder_id)

    # First try an exact filename match.
    for item in items.get('value', []):
        if item.get('name') == file_name:
            return item

    # If the exact filename is not found, compare the base filename.
    file_base_name = file_name.rsplit('.', 1)[0]

    for item in items.get('value', []):
        item_name = item.get('name', '')
        item_base_name = item_name.rsplit('.', 1)[0]

        if item_base_name == file_base_name:
            return item

    return None


def get_item_details(config, item_id):
    """Return details of a specific OneDrive file or folder."""

    return _make_graph_request(
        config,
        'GET',
        f'/me/drive/items/{item_id}',
    )
def get_item_content(config, item_id):
    """Fetch the actual content of a OneDrive file."""
    return _make_graph_request(
        config,
        'GET',
        f'/me/drive/items/{item_id}/content',
        return_response=True,
        accept='*/*',
    )


def upload_file(config, folder_id, file_name, content):
    """Upload a file to a OneDrive folder or the OneDrive root."""

    if folder_id:
        endpoint = (
            f'/me/drive/items/{folder_id}:/{file_name}:/content'
            '?@microsoft.graph.conflictBehavior=rename'
        )
    else:
        endpoint = (
            f'/me/drive/root:/{file_name}:/content'
            '?@microsoft.graph.conflictBehavior=rename'
        )

    return _make_graph_request(
        config,
        'PUT',
        endpoint,
        data=content,
    )

def update_file(config, item_id, content, mime_type=None):
    """Update the content of an existing OneDrive file."""

    headers = {
        'Content-Type': mime_type or 'application/octet-stream',
    }


    response = _make_graph_request(
        config,
        'PUT',
        f'/me/drive/items/{item_id}/content',
        data=content,
        headers=headers,
        return_response=True,
        accept='*/*',
    )


    return response


def create_item_preview(config, item_id):
    """Return a short-lived embeddable preview URL for a OneDrive item."""
    return _make_graph_request(
        config,
        'POST',
        f'/me/drive/items/{item_id}/preview',
        json={},
    )

def delete_item(config, item_id):
    """Delete an existing OneDrive item.

    If the item has already been deleted from OneDrive,
    treat it as successfully deleted.
    """

    try:
        return _make_graph_request(
            config,
            'DELETE',
            f'/me/drive/items/{item_id}',
            return_response=True,
            accept='*/*',
        )

    except UserError as error:
        # The item is already deleted from OneDrive.
        # Do not block the Odoo deletion/archive operation.
        if 'itemNotFound' in str(error):
            return False

        raise
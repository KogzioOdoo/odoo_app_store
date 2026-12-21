from odoo import fields, models, _
from odoo.exceptions import AccessError


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'


    scheduled_onedrive_to_odoo = fields.Boolean(
        string='OneDrive to Odoo Documents',
        config_parameter='kz_onedrive_connector.scheduled_onedrive_to_odoo',
    )

    def set_values(self):
        ICP = self.env['ir.config_parameter'].sudo()

        onedrive_key = (
            'kz_onedrive_connector.scheduled_onedrive_to_odoo'
        )

        onedrive_enabled_before = ICP.get_param(onedrive_key) in (
            'True', 'true', '1'
        )

        # Only system administrators can change
        # OneDrive scheduled synchronization settings.
        if not self.env.user.has_group('base.group_system'):
            if (
                    bool(self.scheduled_onedrive_to_odoo)
                    != onedrive_enabled_before
            ):
                raise AccessError(_(
                    "Only system administrators can change "
                    "OneDrive scheduling settings."
                ))

        super().set_values()

        # Record the administrator who enables the option.
        if self.scheduled_onedrive_to_odoo:
            if not onedrive_enabled_before:
                ICP.set_param(
                    'kz_onedrive_connector.scheduled_onedrive_to_odoo_enabled_by',
                    self.env.user.id,
                )
        else:
            ICP.set_param(
                'kz_onedrive_connector.scheduled_onedrive_to_odoo_enabled_by',
                False,
            )

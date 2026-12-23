from odoo import fields, models
from odoo.tools import SQL

class LostReport(models.Model):
    """Read-only statistics over the recovery queue, for native pivot, graph and list reporting."""
    _name = 'kz.lost.report'
    _description = 'Recovery Statistics'
    _auto = False
    _log_access = False
    _order = 'received_at desc'

    company_id = fields.Many2one('res.company', readonly=True)
    owner_id = fields.Many2one('res.users', string='Assigned To', readonly=True)
    routed_by = fields.Many2one('res.users', readonly=True)
    state = fields.Selection([('pending', 'Pending'), ('processing', 'In Progress'), ('recovered', 'Recovered'),
                              ('failed', 'Failed'), ('ignored', 'Ignored')], readonly=True)
    failure_category = fields.Selection([
        ('unrouted', 'No Route'), ('catchall', 'Unmatched Catchall'), ('alias', 'Alias Rejected'),
        ('loop', 'Mail Loop'), ('processing', 'Processing Error'), ('manual', 'Manual Import'),
    ], readonly=True)
    failure_code = fields.Selection([('duplicate', 'Duplicate Message-ID'), ('attachment', 'Attachment Integrity'),
                                     ('access', 'Access Denied'), ('validation', 'Recovery Validation')], readonly=True)
    route_mode = fields.Selection([('manual', 'Manual'), ('bulk', 'Bulk'), ('automatic', 'Automatic')], readonly=True)
    destination_model = fields.Char(readonly=True)
    received_at = fields.Datetime(readonly=True)
    routed_at = fields.Datetime(readonly=True)
    recovery_hours = fields.Float(string='Average Recovery Time (Hours)', readonly=True, aggregator='avg')
    pending_hours = fields.Float(string='Average Pending Age (Hours)', readonly=True, aggregator='avg')
    recovery_rate = fields.Float(string='Recovery Rate (%)', readonly=True, aggregator='avg')
    message_count = fields.Integer(string='Emails', readonly=True)
    pending_count = fields.Integer(string='Pending', readonly=True)
    failed_count = fields.Integer(string='Failed', readonly=True)
    recovered_count = fields.Integer(string='Recovered', readonly=True)
    ignored_count = fields.Integer(string='Ignored', readonly=True)
    manual_count = fields.Integer(string='Manual or Bulk Recoveries', readonly=True)
    automatic_count = fields.Integer(string='Automatic Recoveries', readonly=True)

    @property
    def _table_query(self):
        return SQL("""
            SELECT m.id AS id, m.company_id AS company_id, m.owner_id AS owner_id, m.routed_by AS routed_by,
                   m.state AS state, m.failure_category AS failure_category, m.failure_code AS failure_code,
                   m.route_mode AS route_mode, m.destination_model AS destination_model,
                   m.received_at AS received_at, m.routed_at AS routed_at,
                   m.recovery_hours AS recovery_hours,
                   CASE WHEN m.state IN ('pending', 'failed')
                        THEN EXTRACT(EPOCH FROM ((NOW() AT TIME ZONE 'UTC') - m.received_at)) / 3600.0 END AS pending_hours,
                   CASE WHEN m.state = 'recovered' THEN 100.0 ELSE 0.0 END AS recovery_rate,
                   1 AS message_count,
                   CASE WHEN m.state = 'pending' THEN 1 ELSE 0 END AS pending_count,
                   CASE WHEN m.state = 'failed' THEN 1 ELSE 0 END AS failed_count,
                   CASE WHEN m.state = 'recovered' THEN 1 ELSE 0 END AS recovered_count,
                   CASE WHEN m.state = 'ignored' THEN 1 ELSE 0 END AS ignored_count,
                   CASE WHEN m.state = 'recovered' AND m.route_mode IN ('manual', 'bulk') THEN 1 ELSE 0 END AS manual_count,
                   CASE WHEN m.state = 'recovered' AND m.route_mode = 'automatic' THEN 1 ELSE 0 END AS automatic_count
            FROM kz_lost_message m
        """)

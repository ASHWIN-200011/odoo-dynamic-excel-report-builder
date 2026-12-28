from odoo import fields
from odoo.tests.common import TransactionCase
from odoo.exceptions import AccessError, UserError, ValidationError
from ..services.source import resolve, parse_domain


class TestReports(TransactionCase):
    def setUp(self):
        super().setUp()
        from odoo.tests.common import new_test_user
        owner = new_test_user(self.env, login='excel_owner',
                              groups='ap_dynamic_excel_report_builder.group_user,base.group_allow_export')
        self.owner = owner
        self.report = self.env['dynamic.excel.report'].with_user(owner).create(dict(name='Contacts',sheet_ids=[
            fields.Command.create(dict(name='Contacts',model_name='res.partner',line_ids=[
                fields.Command.create(dict(name='Contact',field_path='name')),
                fields.Command.create(dict(name='Country',field_path='country_id.name')),
            ]))
        ]))

    def test_generation(self):
        self.assertEqual(self.report.preview_data(10)['sheets'][0]['headers'],['Contact','Country'])
        self.assertEqual(self.report.action_download()['type'],'ir.actions.act_url')
        self.assertEqual(self.report.history_ids.status,'success')

    def test_expired_preview_does_not_drop_filters(self):
        wizard = self.env['dynamic.excel.report.wizard'].with_user(self.owner).create({
            'report_id': self.report.id, 'operation': 'preview',
            'additional_domain': "[('name', '=', 'No matching preview contact 84da396d')]",
        })
        action = wizard.action_run()
        self.assertEqual(action['params'], {'id': self.report.id, 'wizard': wizard.id})
        self.assertEqual(self.report.preview_data(10, wizard.id)['sheets'][0]['total'], 0)
        wizard_id = wizard.id
        wizard.unlink()
        with self.assertRaises(UserError):
            self.report.preview_data(10, wizard_id)

    def test_copy(self):
        self.assertNotEqual(self.report.copy().sheet_ids.line_ids,self.report.sheet_ids.line_ids)

    def test_restricted(self):
        with self.assertRaises(AccessError):
            resolve(self.env['res.users'],'password',3)
        with self.assertRaises(ValidationError):
            parse_domain(self.env['res.partner'],"[('name','bogus',1)]",4)

    def test_company(self):
        other = self.env['res.company'].create({'name':'Other'})
        with self.assertRaises(AccessError):
            self.report.with_context(allowed_company_ids=[other.id])._execution()

    def test_access_matrix(self):
        from odoo.tests.common import new_test_user
        group = 'ap_dynamic_excel_report_builder.group_user'
        reader = new_test_user(self.env,login='excel_reader',groups=group+',base.group_allow_export')
        outsider = new_test_user(self.env,login='excel_outsider')
        manager = new_test_user(self.env,login='excel_manager',groups='ap_dynamic_excel_report_builder.group_manager')
        self.assertFalse(self.report.with_user(outsider).has_access('read'))
        self.assertTrue(self.report.with_user(manager).has_access('write'))
        personal = self.report.with_user(reader)
        self.assertFalse(personal.has_access('read'))
        self.report.shared_user_ids = [fields.Command.link(reader.id)]
        self.assertTrue(personal.has_access('read'))
        self.assertFalse(personal.sheet_ids.has_access('write'))
        self.report.editor_ids = [fields.Command.link(reader.id)]
        self.assertTrue(personal.sheet_ids.has_access('write'))
        with self.assertRaises(AccessError):
            personal.write({'editor_ids':[fields.Command.clear()]})

    def test_queue_without_sending(self):
        from unittest.mock import patch
        wizard = self.env['dynamic.excel.report.wizard'].with_user(self.owner).create({
            'report_id': self.report.id, 'operation':'email',
            'recipient_user_ids':[fields.Command.link(self.owner.id)],
        })
        with patch.object(type(self.env['mail.mail']),'send') as send:
            wizard.action_run()
            send.assert_not_called()
        self.assertEqual(self.report.history_ids.email_status,'outgoing')

    def test_nested_domain(self):
        model = self.env['res.partner']
        domain = parse_domain(model,"['|', ('name','ilike','A'), '&', ('city','!=',False), ('id','>',0)]",4)
        self.assertEqual(len(list(domain.iter_conditions())),3)

    def test_invalid_paths(self):
        for key in ['country_id.unknown','password','user_id.password']:
            with self.assertRaises(AccessError):
                resolve(self.env['res.partner'],key,4)

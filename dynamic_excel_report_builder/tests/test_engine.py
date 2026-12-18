"""Small synthetic fixtures also used for inspecting rendered spreadsheets."""
from datetime import date, datetime
from io import BytesIO
from types import SimpleNamespace as Obj
from unittest import TestCase
from zipfile import ZipFile
from xml.etree import ElementTree as ET

from odoo import fields
from odoo.exceptions import ValidationError
from ..models.delivery import next_slot, local_slot
from ..models.settings import DEFAULTS
from ..services.source import period, read_value
from ..services.workbook import Aggregate, events, render, validate_name, preview


class Lines(list):
    @property
    def ids(self):
        return [line.id for line in self]


def job(grouped=False, conditional=False, chart=False, count=8, name='Orders'):
    style = Obj(background='#135E57',foreground='#FFFFFF',alternate='#E9F5F2',body_color='#22344B',
                font='Calibri',header_size=11,body_size=10,header_height=24,row_height=20,
                logo=True,bold=True,italic=False,wrap=True,alignment='left',vertical='vcenter',
                company_details=True,page_numbers=True,autofilter=True,freeze=True,freeze_columns=1,
                gridlines=False,landscape=True,paper='9',scale=0,repeat=True,margin=.35,
                border=False,currency_format='#,##0.00',yes_label='Yes',no_label='No')
    columns = []
    for i,(title,kind,width,calc) in enumerate([
        ('Region','char',16,None),('Order','char',16,None),('Customer','char',26,None),
        ('Order date','date',18,None),('Units','integer',14,'sum'),('Sales (EUR)','monetary',21,'sum'),
    ]):
        line = Obj(id=i+1,precision=2,calculation=calc,width=width,wrap=False,
                   number_format=None,bucket=None,alignment=None)
        columns.append(dict(line=line,kind=kind,title=title))
    measure = columns[-1]['line']
    rule = Obj(line_id=measure,operator='above',value='1800',whole_row=False,
               background='#FCE2A4',foreground='#71430A',bold=True,italic=False)
    graph = Obj(category_id=columns[2]['line'],value_ids=Lines([measure]),aggregation='sum',
                chart_type='column',name='Sales by customer',legend=False,width=680,height=260,
                start_row=0,start_column=0,position='below',color='#644E95',labels=True)
    sheet = Obj(name=name,title='Regional sales overview',subtitle='Northwind Grove   /   Sales operations',
                header='',footer='Sales operations',grand_total=True,subtotal=True,
                condition_ids=[rule] if conditional else [],chart_ids=[graph] if chart else [])
    plan = dict(columns=columns,groups=[0] if grouped else [],period='01 April – 30 April 2026',
                domain=[],total=count,limit=100)
    def records():
        for n in range(count):
            yield n+1, [('East' if n<4 else 'West',None),(f'SO-{2000+n}',None),
                        (['Birch House','Elm Studio','Linden Works','Orchard Co'][n%4],None),
                        (date(2026,4,n%27+1),None),(12+n%10,None),
                        ([980,1340,2650,1720,1590,2380,1230,1940][n%8],1)]
    return sheet,plan,records(),style


META = dict(name='Sales',company='Northwind Grove',details='Portside · Sales division',
            generated='Report team · 1 May 2026 · UTC')


class TestEngine(TestCase):
    def test_monetary_currency(self):
        class Record(dict):
            _fields = {'currency_id': fields.Many2one('res.currency')}

        record = Record(amount_total=42.5, currency_id=Obj(id=1), order_currency_id=Obj(id=2))
        amount = fields.Monetary()
        amount.name = 'amount_total'
        column = dict(line=Obj(display_mode='value'), path=[amount], root='')
        self.assertEqual(read_value([record], column, None), (42.5, 1))
        amount.currency_field = 'order_currency_id'
        self.assertEqual(read_value([record], column, None), (42.5, 2))

    def test_workbook(self):
        jobs = [job(True,True,True),job(name='Contacts')]
        binary = render(jobs,META,DEFAULTS)
        with ZipFile(BytesIO(binary)) as archive:
            self.assertIsNone(archive.testzip())
            for name in archive.namelist():
                if name.endswith('.xml'):
                    ET.fromstring(archive.read(name))
            sheet = archive.read('xl/worksheets/sheet1.xml')
            for key in (b'conditionalFormatting',b'Grand total',b'autoFilter',b'frozen',b'outlineLevel'):
                self.assertIn(key,sheet)
            self.assertIn(b'Orders!',archive.read('xl/charts/chart1.xml'))
            self.assertEqual(jobs[0][1]['exported'],8)

    def test_injection(self):
        sheet,plan,_,style = job()
        data = [(1,[('=2+2',None),('https://example.invalid',None),('{=2+2}',None)])]
        with ZipFile(BytesIO(render([(sheet,plan,data,style)],META,DEFAULTS))) as archive:
            xml = archive.read('xl/worksheets/sheet1.xml')
            self.assertNotIn(b'<f>',xml)
            self.assertNotIn(b'<f ',xml)
            self.assertNotIn(b'<hyperlink',xml)
            self.assertIn(b'=2+2',xml)

    def test_repeated_parent(self):
        sheet,plan,_,_ = job(True)
        rows = [(1,[('A',None)]+[(None,None)]*4+[(12,1)]),(1,[(None,None)]*6)]
        result = list(events(sheet,plan,rows,10))
        self.assertEqual(result[-1][-1][-1],12)
        self.assertEqual(result[-1][2],'Grand total · 1')
        self.assertEqual(sum(e[0]=='heading' for e in result),1)

    def test_currency(self):
        agg = Aggregate('sum')
        agg.add(10,1)
        agg.add(5,2)
        self.assertEqual(agg.result(),'Mixed currencies')

    def test_calculations(self):
        for mode,value in [('count',3),('avg',2),('distinct',2),('min',1),('max',4),('sum',6)]:
            agg = Aggregate(mode)
            for n in [1,None,1,4]:
                agg.add(n,None)
            self.assertEqual(agg.result(),value)

    def test_period(self):
        self.assertEqual(period(date(2024,3,3),'last_month')[1],date(2024,2,29))
        self.assertEqual(period(date(2024,1,1),'last_quarter')[0],date(2023,10,1))
        with self.assertRaises(ValidationError):
            period(date.today(),'custom')

    def test_schedule(self):
        s = Obj(start_date=date(2024,1,31),frequency='monthly',interval_number=1,
                timezone='Asia/Kolkata',hour=8,end_date=False,month_day=31)
        self.assertEqual(next_slot(s,datetime(2024,2,1)),datetime(2024,2,29,2,30))
        self.assertEqual(next_slot(s,datetime(2024,3,1)),datetime(2024,3,31,2,30))

    def test_dst(self):
        values = [local_slot(date(2025,3,n),0,'America/New_York') for n in (9,10)]
        self.assertEqual((values[1]-values[0]).total_seconds(),23*3600)

    def test_names(self):
        for name in ['bad?','x'*32,'History',"'Sales",'']:
            with self.assertRaises(ValidationError):
                validate_name(name)

    def test_preview(self):
        preview_data = preview(*job(True,True))
        self.assertTrue(any(cell[1] for _,_,cells in preview_data['rows'] for cell in cells))
        self.assertEqual(preview_data['rows'][-1][-1][-1][0],'13,830.00')

    def test_limit(self):
        sheet,plan,rows,_ = job()
        with self.assertRaises(ValidationError):
            list(events(sheet,plan,rows,3))

    def test_empty(self):
        self.assertFalse(preview(*job(count=0))['rows'])

    def test_chart_variants(self):
        for kind in ('bar','column','line','pie','doughnut'):
            sheet,plan,data,style = job(chart=True)
            sheet.chart_ids[0].chart_type = kind
            content = render([(sheet,plan,data,style)],META,DEFAULTS)
            with ZipFile(BytesIO(content)) as z:
                xml = z.read('xl/charts/chart1.xml')
                self.assertIn(b'<c:ptCount val="4"',xml)
                self.assertNotIn(b'Grand total',xml)

    def test_recurrences(self):
        s = Obj(start_date=date(2026,1,1),interval_number=1,timezone='UTC',hour=10,
                weekday='0',month_day=1,month=1,end_date=False)
        for freq, day in [('daily',date(2026,1,2)),('weekly',date(2026,1,5)),
                          ('quarterly',date(2026,4,1)),('yearly',date(2027,1,1))]:
            s.frequency = freq
            self.assertEqual(next_slot(s,datetime(2026,1,1,12)).date(),day)
        s.end_date = date(2026,10,31)
        self.assertFalse(next_slot(s,datetime(2026,6,1)))

    def test_period_boundaries(self):
        day = date(2026,1,1)
        for key, expected in [('today',day),('yesterday',date(2025,12,31)),
                              ('this_week',date(2025,12,29)),('last_week',date(2025,12,22)),
                              ('this_month',day),('this_quarter',day),('this_year',day),
                              ('last_year',date(2025,1,1))]:
            self.assertEqual(period(day,key)[0],expected)

    def test_max_text_and_native_boolean(self):
        sheet,plan,_,style = job()
        style.yes_label = style.no_label = False
        rows = [(1,[('z'*34000,None),(True,None)])]
        with ZipFile(BytesIO(render([(sheet,plan,rows,style)],META,DEFAULTS))) as archive:
            content = archive.read('xl/worksheets/sheet1.xml')
            self.assertIn(b't="b"',content)
            self.assertIn(b'z'*32767,content)
            self.assertNotIn(b'z'*32768,content)

    def test_preview_date(self):
        sheet,plan,rows,style = job()
        plan['date_format'] = 'dd/mm/yyyy'
        sample = preview(sheet,plan,rows,style)
        self.assertEqual(sample['rows'][0][2][3][0],'01/04/2026')

    def test_secondary_calendar_group(self):
        from unittest.mock import patch
        from ..services import source
        batch = [Obj(id=i,day=date(2026,4,i),city=city) for i,city in enumerate(['B','A','B'],1)]
        columns = [dict(line=Obj(bucket=unit,descending=False),key=key)
                   for key,unit in [('day','month'),('city',False)]]
        plan = dict(model=Obj(browse=lambda ids:ids),columns=columns,groups=[0,1],sorts=[])
        with patch.object(source,'batches',return_value=[batch]), patch.object(
                source,'read_value',side_effect=lambda r,c,child:(getattr(r,c['key']),None)):
            self.assertEqual(list(source.ordered_batches(plan,3,DEFAULTS)),[[2,1,3]])

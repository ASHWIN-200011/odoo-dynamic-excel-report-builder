"""Streaming row summaries and native XLSX output. No formulas from user input."""
import operator
import re
from datetime import date, datetime
from io import BytesIO
from PIL import Image

import xlsxwriter
from xlsxwriter.utility import xl_col_to_name
from odoo.exceptions import ValidationError

from .source import NUM, bucket


def color(value):
    if not re.fullmatch('#[a-fA-F0-9]{6}',value or ''):
        raise ValidationError("Choose a six-digit hex colour.")
    return value


def validate_name(name):
    if not name or len(name)>31 or name.lower()=='history' or re.search(r"[\[\]:*?/\\\x00-\x1f]|^'|'$",name):
        raise ValidationError("Invalid worksheet name.")


class Aggregate:
    def __init__(self, mode):
        self.mode = mode
        self.n = 0
        self.value = None
        self.currencies = set()
        self.seen = set()

    def add(self, value, currency):
        if value is None or not self.mode:
            return
        self.n += 1
        if currency:
            self.currencies.add(currency)
        if self.mode == 'distinct':
            self.seen.add(value)
        elif self.mode in ('sum','avg'):
            self.value = (self.value or 0) + value
        elif self.mode in ('min','max'):
            if self.value is None or (value < self.value if self.mode=='min' else value > self.value):
                self.value = value

    def result(self):
        if self.mode == 'count':
            return self.n
        if self.mode == 'distinct':
            return len(self.seen)
        if len(self.currencies)>1:
            return 'Mixed currencies'
        if self.mode == 'avg' and self.n:
            return self.value/self.n
        return self.value


def events(sheet, plan, rows, limit):
    columns, groups = plan['columns'], plan['groups']
    stack = []
    def level(label):
        return [label, [Aggregate(c['line'].calculation) for c in columns], 0]
    def totals(item, depth):
        label, stats, count = item
        return ('total',depth,f'{label} · {count}',[s.result() for s in stats])
    grand = level(plan.get('grand_label','Grand total'))
    previous = None
    keys = []
    for n,(rid,cells) in enumerate(rows,1):
        if n > limit:
            raise ValidationError("Expanded row limit exceeded.")
        if rid != previous:
            keys = [bucket(cells[i][0],columns[i]['line'].bucket) if cells[i][0] is not None
                    else plan.get('empty_label','(Empty)') for i in groups]
            same = 0
            while same<len(stack) and keys[same]==stack[same][0]:
                same += 1
            while len(stack)>same:
                item = stack.pop()
                if sheet.subtotal:
                    yield totals(item,len(stack))
            for depth in range(same,len(keys)):
                stack.append(level(keys[depth]))
                yield 'heading',depth,f"{columns[groups[depth]]['title']}  /  {keys[depth]}",[]
            for item in [grand]+stack:
                item[2] += 1
            previous = rid
        for item in [grand]+stack:
            for stat,cell in zip(item[1],cells):
                stat.add(*cell)
        yield 'data',len(groups),'',[cell[0] for cell in cells]
    while stack:
        item = stack.pop()
        if sheet.subtotal:
            yield totals(item,len(stack))
    if sheet.grand_total and grand[2]:
        yield totals(grand,0)


OPS = dict(equal=('=',operator.eq), unequal=('<>',operator.ne), above=('>',operator.gt),
           below=('<',operator.lt), at_least=('>=',operator.ge), at_most=('<=',operator.le),
           before=('<',operator.lt), after=('>',operator.gt))


def condition(rule, col, i, row):
    ref = '$'+xl_col_to_name(i)+str(row+1)
    kind, op = col['kind'], rule.operator
    def operand(value):
        if value is False or value is None:
            raise ValidationError("Enter a rule value.")
        try:
            if kind in NUM:
                return float(value), str(float(value))
            if kind in ('date','datetime'):
                d = date.fromisoformat(value)
                return (d if kind=='date' else datetime.combine(d,datetime.min.time())), f'DATE({d.year},{d.month},{d.day})'
            return value, '"'+value.replace('"','""')+'"'
        except ValueError as exc:
            raise ValidationError("Enter a number or ISO date matching the column.") from exc
    if op in ('empty','filled'):
        return f'{ref}{"=" if op=="empty" else "<>"}""', lambda x:(x in ('',None))==(op=='empty')
    a, left = operand(rule.value)
    if op in ('before','after') and kind not in ('date','datetime'):
        raise ValidationError('Select a date column.')
    if kind == 'boolean':
        raise ValidationError('Use empty or filled for Boolean columns.')
    if op == 'between':
        b,right = operand(rule.second_value)
        return f'AND({ref}<>"",{ref}>={left},{ref}<={right})', lambda x:x is not None and a<=x<=b
    if op == 'contains':
        return f'ISNUMBER(SEARCH({left},{ref}))',lambda x:str(a).lower() in str(x or '').lower()
    symbol,fn = OPS[op]
    return f'AND({ref}<>"",{ref}{symbol}{left})', lambda x:x is not None and fn(x,a)


def rules(sheet,plan,row):
    ids = [c['line'].id for c in plan['columns']]
    for rule in sheet.condition_ids:
        if rule.line_id.id not in ids:
            raise ValidationError("Choose a visible column on this sheet for the rule.")
        i = ids.index(rule.line_id.id)
        formula,check = condition(rule,plan['columns'][i],i,row)
        fmt = dict(bg_color=color(rule.background),font_color=color(rule.foreground),bold=rule.bold,italic=rule.italic)
        yield rule.whole_row,i,formula,check,fmt


def preview_date(value,pattern):
    # Translate common Excel calendar tokens while preserving separators.
    tokens = {'yyyy':'%Y','yy':'%y','mmmm':'%B','mmm':'%b','mm':'%m','dd':'%d',
              'hh':'%H','ss':'%S'}
    pattern = pattern.lower().replace('hh:mm','hh:%M')
    return value.strftime(re.sub('yyyy|mmmm|mmm|mm|yy|dd|hh|ss',lambda m:tokens[m[0]],pattern))


def preview(sheet,plan,rows,style):
    result = []
    checks = list(rules(sheet,plan,0))
    for kind,depth,label,values in events(sheet,plan,rows,plan['limit']):
        cells = []
        for j,(col,val) in enumerate(zip(plan['columns'],values)):
            css = ''
            for whole,i,_,check,fmt in checks:
                if kind=='data' and (whole or i==j) and check(values[i]):
                    css = 'background:'+fmt['bg_color']+';color:'+fmt['font_color']
                    if fmt['bold']:
                        css += ';font-weight:bold'
                    if fmt['italic']:
                        css += ';font-style:italic'
                    break
            if type(val) in (float,int) and col['kind'] in ('float','monetary'):
                val = f"{val:,.{min(12,max(0,col['line'].precision))}f}"
            if isinstance(val,date):
                default = 'yyyy-mm-dd hh:mm' if isinstance(val,datetime) else 'yyyy-mm-dd'
                val = preview_date(val,col['line'].number_format or plan.get(col['kind']+'_format',default))
            if isinstance(val,bool) and style.yes_label and style.no_label:
                val = style.yes_label if val else style.no_label
            cells.append([str(val) if val is not None else '',css])
        result.append([kind,label,cells])
    return dict(name=sheet.name,title=sheet.title or sheet.report_id.name,period=plan['period'],
                total=plan['total'],domain=str(plan['domain']),rows=result,
                headers=[c['title'] for c in plan['columns']],background=color(style.background),
                foreground=color(style.foreground))


class ChartData:
    def __init__(self,chart,columns):
        self.chart = chart
        ids = [c['line'].id for c in columns]
        if chart.category_id.id not in ids or not chart.value_ids or not set(chart.value_ids.ids)<=set(ids):
            raise ValidationError("Charts require visible columns on this worksheet.")
        self.key = ids.index(chart.category_id.id)
        self.indices = [ids.index(i) for i in chart.value_ids.ids]
        if any(columns[i]['kind'] not in NUM for i in self.indices):
            raise ValidationError("Charts require numeric measures.")
        if chart.chart_type in ('pie','doughnut') and len(self.indices)!=1:
            raise ValidationError("Choose one measure for circular charts.")
        self.points = {}
        self.label = ''

    def add(self,values,cells,repeat):
        if not repeat or values[self.key] is not None:
            self.label = str(values[self.key] if values[self.key] is not None else '')
        key = self.label if self.chart.aggregation else len(self.points)
        if key not in self.points:
            self.points[key] = (self.label,[Aggregate(self.chart.aggregation or 'sum') for _ in self.indices])
        for agg,i in zip(self.points[key][1],self.indices):
            agg.add(*cells[i])

    def draw(self,book,ws,columns,row,col,first):
        if not self.points:
            return first
        c = self.chart
        chart = book.add_chart({'type':c.chart_type})
        chart.set_title({'name':c.name.lstrip('=')})
        chart.set_size({'width':max(200,c.width),'height':max(150,c.height)})
        if not c.legend:
            chart.set_legend({'none':True})
        last = first + len(self.points) - 1
        if last >= 1048576:
            raise ValidationError("Insufficient space for chart values.")
        chart.show_hidden_data()
        for offset,(label,stats) in enumerate(self.points.values(),first):
            ws.set_row(offset,None,None,{'hidden':True})
            ws.write_string(offset,0,label)
            for j,stat in enumerate(stats,1):
                ws.write(offset,j,stat.result())
        for j,i in enumerate(self.indices):
            data = [a[j].result() for _,a in self.points.values()]
            if 'Mixed currencies' in data:
                raise ValidationError("Group chart values by currency first.")
            series = dict(name=columns[i]['title'].lstrip('='),
                          categories=[ws.name,first,0,last,0],
                          categories_data=[k for k,_ in self.points.values()],
                          values=[ws.name,first,j+1,last,j+1],values_data=data)
            if not j and c.chart_type not in ('pie','doughnut'):
                series['line' if c.chart_type=='line' else 'fill']={'color':color(c.color)}
            if c.labels:
                series['data_labels']={'value':True}
            chart.add_series(series)
        ws.insert_chart(row,col,chart)
        return last+1


def render(jobs,meta,options):
    stream = BytesIO()
    with xlsxwriter.Workbook(stream,{'constant_memory':True,'strings_to_formulas':False,
                                     'strings_to_urls':False,'strings_to_numbers':False}) as book:
        formats = {}
        def fmt(**kwargs):
            key = tuple(sorted(kwargs.items()))
            if key not in formats:
                formats[key] = book.add_format(kwargs)
            return formats[key]
        for sheet,plan,rows,style in jobs:
            write_sheet(book,fmt,sheet,plan,rows,style,meta,options)
    return stream.getvalue()


def write_sheet(book,fmt,sheet,plan,rows,s,meta,opts):
    validate_name(sheet.name)
    ws = book.add_worksheet(sheet.name)
    if not 1 <= s.row_height <= 409 or not 1 <= s.header_height <= 409:
        raise ValidationError("Check style row heights.")
    cols = plan['columns']
    end = len(cols)-1
    widths = [len(c['title'])+5 for c in cols]
    bg,fg = color(s.background),color(s.foreground)
    ws.set_tab_color(bg)
    ws.hide_gridlines(0 if s.gridlines else 2)
    if s.landscape:
        ws.set_landscape()
    ws.set_paper(int(s.paper or 9))
    ws.set_margins(*([s.margin]*4))
    if s.scale:
        ws.set_print_scale(s.scale)
    else:
        ws.fit_to_pages(1,0)
    ws.set_footer('&L'+(sheet.footer or '').replace('&','&&')+('&R&P / &N' if s.page_numbers else ''))
    header = fmt(bg_color=bg,font_color=fg,font_name=s.font,font_size=s.header_size,bold=s.bold,
                 italic=s.italic,align=s.alignment,valign=s.vertical,text_wrap=s.wrap,border=int(s.border))
    title = fmt(font_name=s.font,font_size=17,bold=True,font_color=bg,valign='vcenter')
    section = fmt(bg_color=color(s.alternate),bold=True,font_color=bg)
    def span(row,text,style,start=0):
        if end>start:
            ws.merge_range(row,start,row,end,'',style)
        ws.write_string(row,start,str(text)[:32767],style)
    logo = meta.get('logo') if s.logo and end>=1 else None
    if logo:
        image = BytesIO(logo)
        with Image.open(image) as src:
            scale = min(85/src.width,45/src.height)
        ws.insert_image(0,0,'company.png',dict(image_data=image,x_scale=scale,y_scale=scale,x_offset=3,y_offset=2))
    ws.set_row(0,38)
    span(0,sheet.title or meta['name'],title,int(bool(logo)))
    row = 1
    for text in (sheet.subtitle,meta['company'],meta['details'] if s.company_details else '',
                 meta['generated'],plan['period'],sheet.header):
        if text:
            span(row,text,section if row==1 else None)
            row += 1
    ws.set_row(row,s.header_height)
    for i,col in enumerate(cols):
        ws.write_string(row,i,col['title'],header)
    if s.repeat:
        ws.repeat_rows(row)
    ws.freeze_panes(row+1 if s.freeze else 0,max(0,s.freeze_columns))
    start = row+1
    row = start
    charts = [ChartData(c,cols) for c in sheet.chart_ids]
    def feed():
        previous = None
        for rid,cells in rows:
            for chart in charts:
                chart.add([v for v,_ in cells],cells,rid == previous)
            previous = rid
            yield rid,cells
    block = None
    def apply_rules(first,last):
        for whole,i,formula,_,style in rules(sheet,plan,first):
            ws.conditional_format(first,0 if whole else i,last,end if whole else i,
                dict(type='formula',criteria='='+formula,format=fmt(**style),stop_if_true=True))
    last_data = start
    plan['exported'] = 0
    for kind,depth,label,values in events(sheet,plan,feed(),opts['rows']):
        if row>=1048576:
            raise ValidationError("Excel row limit exceeded.")
        if kind!='data' and block is not None:
            apply_rules(block,row-1)
            block = None
        ws.set_row(row,s.row_height,None,{'level':min(7,depth)})
        if kind=='heading':
            span(row,label,section)
        else:
            if kind=='data':
                last_data = row
                plan['exported'] += 1
                if block is None:
                    block = row
            elif values[0] is None:
                values[0] = label
            else:
                span(row,label,section)
                row += 1
                if row>=1048576:
                    raise ValidationError('Excel row limit exceeded.')
            for i,(c,v) in enumerate(zip(cols,values)):
                line = c['line']
                if isinstance(v,bool) and s.yes_label and s.no_label:
                    v = s.yes_label if v else s.no_label
                if isinstance(v,str):
                    v = v[:32767]
                widths[i] = max(widths[i],len(str(v or ''))+3)
                digits = min(12,max(0,line.precision))
                number = {'date':opts['date_format'],'datetime':opts['datetime_format'],
                          'monetary':s.currency_format,'float':'#,##0'+('.'+'0'*digits if digits else '')}.get(c['kind'],'General')
                if kind=='total' and line.calculation in ('count','distinct'):
                    number = '0'
                style = fmt(font_name=s.font,font_size=s.body_size,font_color=color(s.body_color),
                            bg_color=color(s.alternate) if row%2 or kind=='total' else '#FFFFFF',
                            bold=kind=='total',text_wrap=line.wrap,align=line.alignment or 'general',
                            border=int(s.border),num_format=line.number_format or number)
                if isinstance(v,str):
                    ws.write_string(row,i,v,style)
                else:
                    ws.write(row,i,v,style)
        row += 1
    if block is not None:
        apply_rules(block,row-1)
    if s.autofilter and plan['exported']:
        ws.autofilter(start-1,0,last_data,end)
    for i,c in enumerate(cols):
        ws.set_column(i,i,min(255,max(1,c['line'].width or min(60,max(14,widths[i])))))
    bottom,right = row+2,start
    first = row+1
    for chart in charts:
        c = chart.chart
        side = c.position=='right'
        r = max(c.start_row,right if side else bottom)
        col = max(c.start_column,end+2 if side else 0)
        if r>=1048576 or col>=16384:
            raise ValidationError("Chart position exceeds Excel limits.")
        first = chart.draw(book,ws,cols,r,col,first)
        if side:
            right = r+c.height//15+5
        else:
            bottom = r+c.height//15+5

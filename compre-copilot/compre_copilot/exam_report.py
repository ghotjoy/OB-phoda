"""Render the exam tables as a single PDF and corresponding PNG pages."""
from xml.sax.saxutils import escape

import pymupdf
from reportlab.lib.colors import HexColor, Color
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph
from reportlab.pdfgen.canvas import Canvas


def render(out, topics, years, weights, trends, frequency, policy, books, total, pending):
    order = sorted(topics, key=lambda name: (-weights[name], name))
    width, height = 960, max(600, 165 + len(order)*36)
    pdf = Canvas(str(out/'summary.pdf'), pagesize=(width,height))
    panels = [('year_topic_marks','Exam marks by year and topic'),
              ('pareto','Cumulative share of exam marks by topic'),
              ('recurrence','Topic recurrence across exam years'),
              ('topic_book_split','Topic marks by book policy')]
    style = ParagraphStyle('label',fontName='Helvetica',fontSize=10,leading=12)
    for key,title in panels:
        pdf.setFillColor(HexColor('#163746'))
        pdf.setFont('Helvetica-Bold',21)
        pdf.drawString(28,height-45,title)
        pdf.setFont('Helvetica',11)
        status = f'{pending} question classifications pending. Topic values unavailable.' if pending else f'Shares use all {total:g} exam marks. Unassigned marks remain outside topic totals.'
        pdf.drawString(28,height-67,status)
        columns = {'year_topic_marks':[str(y) for y in years], 'recurrence':['Years asked / total','Last year asked'],
                   'topic_book_split':['Open','Closed','Unknown'], 'pareto':['Share of total marks','Cumulative share']}[key]
        left, cw = 335, (width-360)/len(columns)
        for j,col in enumerate(columns):
            pdf.drawString(left+j*cw,height-105,col)
        cumulative=0.
        peak=max(trends.values(),default=0)
        for i,t in enumerate(order):
            y=height-135-i*36
            label=Paragraph(escape(t),style)
            _,h=label.wrap(286,60)
            label.drawOn(pdf,28,y+10-h)
            asked=[yr for yr in years if frequency[yr,t]]
            if pending:
                values=['pending']*len(columns)
            elif key=='year_topic_marks':
                values=[f'{trends[yr,t]:.2f}' for yr in years]
            elif key=='topic_book_split':
                values=[f'{policy[t,b]:.2f}' for b in ('open','closed','unknown')]
            elif key=='recurrence':
                values=[f'{len(asked)} / {len(years)}',str(max(asked)) if asked else '—']
            else:
                share=weights[t]/total if total else 0
                cumulative+=share
                values=[f'{100*share:.1f}%',f'{100*cumulative:.1f}%']
            for j,v in enumerate(values):
                x=left+j*cw
                if key=='year_topic_marks' and not pending and peak:
                    amount=trends[years[j],t]/peak
                    pdf.setFillColor(Color(1-.55*amount,1-.22*amount,1-.17*amount))
                    pdf.rect(x,y-5,cw-3,23,stroke=0,fill=1)
                if key=='pareto' and not pending:
                    pdf.setFillColor(HexColor('#93c8cb'))
                    pdf.rect(x,y-4,(cw-42)*(share if j==0 else cumulative),18,stroke=0,fill=1)
                pdf.setFillColor(HexColor('#163746'))
                pdf.setFont('Helvetica',10)
                pdf.drawString(x+4,y+1,v)
        pdf.showPage()
    pdf.setFillColor(HexColor('#163746'))
    pdf.setFont('Helvetica-Bold',21)
    pdf.drawString(28,height-45,'Exam marks by book policy')
    pdf.setFont('Helvetica',11)
    pdf.drawString(28,height-72,f'All {total:g} parsed marks. Percentages use the five-year total.')
    for i, tag in enumerate(('open','closed','unknown')):
        y = height-130-i*42
        fraction = books[tag]/total if total else 0
        pdf.setFillColor(HexColor('#163746'))
        pdf.drawString(28,y,tag.capitalize())
        pdf.setFillColor(HexColor('#93c8cb'))
        pdf.rect(120,y-5,600*fraction,22,stroke=0,fill=1)
        pdf.setFillColor(HexColor('#163746'))
        pdf.drawString(128+600*fraction,y,f'{books[tag]:g} marks ({100*fraction:.1f}%)')
    pdf.showPage()
    panels.append(('book_split','Exam marks by book policy'))
    pdf.save()
    with pymupdf.open(out/'summary.pdf') as doc:
        for page,(key,_) in zip(doc,panels,strict=True):
            page.get_pixmap(matrix=pymupdf.Matrix(1.6,1.6)).save(out/f'{key}.png')

import io
from flask import send_file
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FORMATO_MOEDA = '"R$" #,##0.00'


def enviar(nome, cabecalho, linhas, moedas=(), larguras=None, titulo=None):
    wb = Workbook()
    ws = wb.active
    ws.title = (titulo or nome)[:30]
    ws.append(cabecalho)
    for cel in ws[1]:
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor="0E7490")
    for linha in linhas:
        ws.append(list(linha))
    for idx in moedas:
        for cel in list(ws.columns)[idx][1:]:
            cel.number_format = FORMATO_MOEDA
    for i, col in enumerate(ws.columns):
        if larguras and i < len(larguras):
            largura = larguras[i]
        else:
            largura = min(max(max(len(str(c.value or "")) for c in col) + 2, 9), 60)
        ws.column_dimensions[col[0].column_letter].width = largura
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{nome}.xlsx", mimetype=MIME)

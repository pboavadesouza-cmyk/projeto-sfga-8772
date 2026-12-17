import io
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_RIGHT, TA_CENTER
from PIL import Image as PILImage
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Table, TableStyle, Spacer, KeepTogether, Flowable, Image
)
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing

from db import moeda, numero, percentual, formatar_doc, data_br
import pix

TINTA = colors.HexColor("#0f172a")
SUAVE = colors.HexColor("#64748b")
LINHA = colors.HexColor("#e2e8f0")
FUNDO = colors.HexColor("#f8fafc")

E = {
    "titulo": ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=TINTA),
    "sub": ParagraphStyle("s", fontName="Helvetica", fontSize=9, leading=12, textColor=SUAVE),
    "rot": ParagraphStyle("r", fontName="Helvetica", fontSize=7, leading=9, textColor=SUAVE),
    "val": ParagraphStyle("v", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=TINTA),
    "txt": ParagraphStyle("x", fontName="Helvetica", fontSize=8.5, leading=11, textColor=TINTA),
    "txt_b": ParagraphStyle("xb", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=TINTA),
    "dir": ParagraphStyle("d", fontName="Helvetica", fontSize=8.5, leading=11, textColor=TINTA, alignment=TA_RIGHT),
    "dir_b": ParagraphStyle("db", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=TINTA, alignment=TA_RIGHT),
    "cab": ParagraphStyle("c", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=SUAVE),
    "cab_d": ParagraphStyle("cd", fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=SUAVE, alignment=TA_RIGHT),
    "emp": ParagraphStyle("e", fontName="Helvetica-Bold", fontSize=10.5, leading=13, textColor=colors.white),
    "emp_s": ParagraphStyle("es", fontName="Helvetica", fontSize=8, leading=10, textColor=colors.white),
    "total": ParagraphStyle("tt", fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=TINTA, alignment=TA_RIGHT),
    "centro": ParagraphStyle("ce", fontName="Helvetica", fontSize=7.5, leading=10, textColor=SUAVE, alignment=TA_CENTER),
}


def esc(t):
    return (str(t or "")).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Barra(Flowable):
    def __init__(self, largura, cor, altura=3):
        super().__init__()
        self.largura, self.cor, self.altura = largura, cor, altura

    def wrap(self, *a):
        return self.largura, self.altura

    def draw(self):
        self.canv.setFillColor(self.cor)
        self.canv.roundRect(0, 0, self.largura, self.altura, 1.5, stroke=0, fill=1)


def texto_sobre(cor_hex):
    h = (cor_hex or "#6366f1").lstrip("#")
    try:
        r, g_, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except ValueError:
        return colors.white
    lum = 0.2126 * r + 0.7152 * g_ + 0.0722 * b
    return TINTA if lum > 0.55 else colors.white


def miniatura(caminho, tam=11 * mm):
    if not caminho:
        return ""
    try:
        with PILImage.open(caminho) as im:
            im = im.convert("RGBA")
            fundo = PILImage.new("RGB", im.size, (255, 255, 255))
            fundo.paste(im, mask=im.split()[3])
            b = io.BytesIO()
            fundo.save(b, "JPEG", quality=85)
            b.seek(0)
            w, h = fundo.size
        esc_ = tam / max(w, h)
        return Image(b, width=w * esc_, height=h * esc_)
    except Exception:
        return ""


def desenhar_qr(texto, tamanho=30 * mm):
    w = QrCodeWidget(texto)
    w.barLevel = "M"
    b = w.getBounds()
    d = Drawing(tamanho, tamanho, transform=[tamanho / (b[2] - b[0]), 0, 0, tamanho / (b[3] - b[1]), 0, 0])
    d.add(w)
    return d


def gerar_orcamento(o, cliente, grupos, empresas, qr=True, nome_sistema=""):
    buf = io.BytesIO()
    larg = A4[0] - 30 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm, bottomMargin=16 * mm,
                            title=f"Orçamento {o['numero']}", author=nome_sistema)
    h = []

    total_geral = sum(gr["total"] for gr in grupos)
    topo = Table([[
        [Paragraph(f"Orçamento nº {o['numero']}", E["titulo"]),
         Paragraph(f"Emitido em {data_br(o['criado_em'][:10])}" + (f" · válido até {data_br(o['validade'])}" if o["validade"] else ""), E["sub"])],
        [Paragraph("VALOR TOTAL", ParagraphStyle("x", parent=E["rot"], alignment=TA_RIGHT)), Paragraph(moeda(total_geral), E["total"])],
    ]], colWidths=[larg * 0.62, larg * 0.38])
    topo.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    h += [topo, Spacer(1, 4 * mm), Barra(larg, colors.HexColor("#0891b2")), Spacer(1, 5 * mm)]

    def bloco(rot, val):
        if not rot:
            return [Paragraph("", E["rot"])]
        return [Paragraph(rot, E["rot"]), Paragraph(esc(val) or "—", E["val"])]

    if cliente:
        end = ", ".join(p for p in [cliente["endereco"], cliente["numero"], cliente["bairro"]] if p)
        cid = f"{cliente['cidade'] or ''}{'/' + cliente['uf'] if cliente['uf'] else ''}"
        info = Table([
            [bloco("CLIENTE", cliente["nome"]), bloco("CNPJ / CPF", formatar_doc(cliente["doc"])), bloco("CONTATO", cliente["whatsapp"] or cliente["telefone"])],
            [bloco("ENDEREÇO", end), bloco("CIDADE", cid), bloco("E-MAIL", cliente["email"])],
            [bloco("VENDEDOR", o["vendedor"]), bloco("CONDIÇÃO DE PAGAMENTO", o["condicao"]), bloco("", "")],
        ], colWidths=[larg * 0.46, larg * 0.27, larg * 0.27])
    else:
        info = Table([[bloco("CLIENTE", "Não informado"), bloco("VENDEDOR", o["vendedor"]), bloco("CONDIÇÃO DE PAGAMENTO", o["condicao"])]],
                     colWidths=[larg * 0.46, larg * 0.27, larg * 0.27])
    info.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("BACKGROUND", (0, 0), (-1, -1), FUNDO), ("ROUNDEDCORNERS", [6, 6, 6, 6]),
    ]))
    h += [info, Spacer(1, 6 * mm)]

    varias = len(grupos) > 1
    for gr in grupos:
        emp = empresas[gr["empresa_id"]]
        cor = colors.HexColor(emp["cor"] or "#6366f1")
        tc = texto_sobre(emp["cor"])
        cab = Table([[Paragraph(esc(emp["razao"]), ParagraphStyle("en", parent=E["emp"], textColor=tc)),
                      Paragraph(f"CNPJ {esc(emp['cnpj'])}", ParagraphStyle("x", parent=E["emp_s"], alignment=TA_RIGHT, textColor=tc))]],
                    colWidths=[larg * 0.65, larg * 0.35])
        cab.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), cor), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
                                 ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                                 ("ROUNDEDCORNERS", [6, 6, 0, 0])]))
        com_foto = any(i.get("foto_arquivo") for i in gr["itens"])
        fr = (0.08,) if com_foto else ()
        cw = [larg * f for f in fr + ((0.13, 0.33) if com_foto else (0.13, 0.41)) + (0.09, 0.06, 0.12, 0.07, 0.12)]
        dados = [([Paragraph("", E["cab"])] if com_foto else []) + [Paragraph(t, E["cab"]) for t in ("CÓDIGO", "DESCRIÇÃO")] + [Paragraph(t, E["cab_d"]) for t in ("QTD", "UN", "UNITÁRIO", "DESC.", "TOTAL")]]
        for i in gr["itens"]:
            dados.append(([miniatura(i.get("foto_arquivo"))] if com_foto else []) + [
                Paragraph(esc(i["codigo"]), E["txt"]), Paragraph(esc(i["descricao"]), E["txt"]),
                Paragraph(numero(i["qtd"]), E["dir"]), Paragraph(esc(i["unidade"]), E["dir"]),
                Paragraph(moeda(i["preco"]), E["dir"]),
                Paragraph(percentual(i["desconto_bp"]) if i["desconto_bp"] else "—", E["dir"]),
                Paragraph(moeda(i["total"]), E["dir_b"]),
            ])
        dados.append(([""] if com_foto else []) + ["", Paragraph(f"Subtotal {esc(emp['sigla'])}", E["txt_b"]), "", "", "", "", Paragraph(moeda(gr["total"]), E["dir_b"])])
        t = Table(dados, colWidths=cw, repeatRows=1)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LINEBELOW", (0, 0), (-1, -2), 0.5, LINHA),
            ("BACKGROUND", (0, -1), (-1, -1), FUNDO),
            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ]))
        blocos = [KeepTogether([cab, t])]
        if emp["pix"]:
            payload = pix.payload(emp["pix"], emp["razao"], emp["cidade"], gr["total"], f"ORC{o['numero']}{emp['id']}") if qr else None
            dados_pix = [
                Paragraph("PAGAMENTO VIA PIX", E["rot"]),
                Spacer(1, 2),
                Paragraph(f"<b>Chave PIX:</b> {esc(emp['pix'])}", E["txt"]),
                Paragraph(f"<b>Favorecido:</b> {esc(emp['razao'])}", E["txt"]),
                Spacer(1, 3),
                Paragraph(f"<b>Valor desta empresa: {moeda(gr['total'])}</b>", E["txt"]),
            ]
            if payload:
                pag_t = Table([[dados_pix, [desenhar_qr(payload, 26 * mm), Paragraph("PIX com valor", E["centro"])]]],
                              colWidths=[larg - 34 * mm, 34 * mm])
            else:
                pag_t = Table([[dados_pix]], colWidths=[larg])
            pag_t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BOX", (0, 0), (-1, -1), 0.6, LINHA),
                                       ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                       ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                                       ("ROUNDEDCORNERS", [0, 0, 6, 6])]))
            blocos.append(KeepTogether([pag_t]))
        h += blocos + [Spacer(1, 7 * mm)]

    if varias:
        h.append(Paragraph(
            "Este orçamento reúne produtos de empresas diferentes. Cada empresa emite a sua nota fiscal "
            "e recebe o pagamento da sua parte.", ParagraphStyle("av", parent=E["txt"], textColor=SUAVE)))
        h.append(Spacer(1, 4 * mm))
    if o["obs"]:
        h += [Paragraph("OBSERVAÇÕES", E["rot"]), Paragraph(esc(o["obs"]).replace("\n", "<br/>"), E["txt"]), Spacer(1, 4 * mm)]

    def rodape(canv, d):
        canv.saveState()
        canv.setFont("Helvetica", 7)
        canv.setFillColor(SUAVE)
        canv.drawString(15 * mm, 9 * mm, f"Orçamento nº {o['numero']}" + (f" · Gerado por {nome_sistema}" if nome_sistema else ""))
        canv.drawRightString(A4[0] - 15 * mm, 9 * mm, f"Página {d.page}")
        canv.restoreState()

    doc.build(h, onFirstPage=rodape, onLaterPages=rodape)
    buf.seek(0)
    return buf

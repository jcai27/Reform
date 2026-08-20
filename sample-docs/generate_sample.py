"""One-off script to generate a synthetic sample Bill of Lading / Commercial
Invoice PDF for local testing and demo purposes (no real customer data
available). Run with: python generate_sample.py
"""

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

styles = getSampleStyleSheet()
title_style = ParagraphStyle("title2", parent=styles["Heading1"], fontSize=16)
h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=11)
body = styles["Normal"]

doc = SimpleDocTemplate("sample_bol_invoice.pdf", pagesize=letter, topMargin=0.6 * inch)
story = []

story.append(Paragraph("BILL OF LADING / COMMERCIAL INVOICE", title_style))
story.append(Spacer(1, 12))

story.append(Paragraph(f"Bill of Lading No: <b>MSCUBL4471209</b>", body))
story.append(Paragraph(f"Invoice No: <b>INV-2026-08341</b>", body))
story.append(Spacer(1, 14))

party_table = Table(
    [
        [
            Paragraph("<b>Shipper</b>", h2),
            Paragraph("<b>Consignee</b>", h2),
        ],
        [
            Paragraph(
                "Nordic Timber Exports AB<br/>Hamngatan 14<br/>SE-411 06 Gothenburg, Sweden",
                body,
            ),
            Paragraph(
                "Cascade Building Supply LLC<br/>4820 Industrial Parkway<br/>Portland, OR 97218, USA",
                body,
            ),
        ],
    ],
    colWidths=[3.2 * inch, 3.2 * inch],
)
party_table.setStyle(
    TableStyle(
        [
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]
    )
)
story.append(party_table)
story.append(Spacer(1, 18))

story.append(Paragraph("Goods Description", h2))
story.append(Spacer(1, 6))

items = [
    ["Qty", "Description", "HTS Code", "Value (USD)"],
    ["120", "Pine Lumber, Kiln-Dried, 2x4x8ft", "4407.11.0064", "$18,400.00"],
    ["45", "Birch Plywood Sheets, 3/4in", "4412.32.0565", "$9,875.50"],
    ["300", "Wood Screws, Stainless Steel, Box of 100", "7318.15.5051", "$2,140.00"],
    ["18", "Timber Moisture Meter, Digital", "9025.80.1000", "$1,584.00"],
]
t = Table(items, colWidths=[0.6 * inch, 3.0 * inch, 1.4 * inch, 1.4 * inch])
t.setStyle(
    TableStyle(
        [
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2b3a4a")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("ALIGN", (0, 0), (0, -1), "CENTER"),
            ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ]
    )
)
story.append(t)
story.append(Spacer(1, 14))

story.append(Paragraph("Total Value of Goods: <b>$31,999.50</b>", body))
story.append(Spacer(1, 24))
story.append(
    Paragraph(
        "Freight prepaid. Carrier: OceanLink Shipping Co. Vessel: MV Nordic Star, "
        "Voyage 442E. Port of Loading: Gothenburg, Sweden. Port of Discharge: "
        "Tacoma, WA, USA.",
        body,
    )
)

doc.build(story)
print("Wrote sample_bol_invoice.pdf")

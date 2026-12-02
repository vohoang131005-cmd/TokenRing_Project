
# applications/app_print.py

import os
import time

from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import (
    getSampleStyleSheet,
    ParagraphStyle
)

from reportlab.lib.enums import TA_CENTER
from reportlab.lib.units import cm

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer
)

from applications.app_file import read_node_file
from applications.app_vote import get_vote_history

from utils.logger import log


# ==========================================
# DANG KY FONT TIENG VIET
# ==========================================

def dang_ky_font():

    if "ArialVN" in pdfmetrics.getRegisteredFontNames():

        return "ArialVN"

    cac_font = [
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    ]

    for duong_dan in cac_font:

        if os.path.exists(duong_dan):

            pdfmetrics.registerFont(
                TTFont("ArialVN", duong_dan)
            )

            return "ArialVN"

    return "Helvetica"


# ==========================================
# TAO FILE PDF
# ==========================================

def tao_pdf(
    node_id,
    tieu_de,
    noi_dung,
    ten_file,
    output_dir
):

    output_dir = Path(output_dir)

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    duong_dan = output_dir / ten_file

    font = dang_ky_font()

    tai_lieu = SimpleDocTemplate(
        str(duong_dan),
        pagesize=A4,
        rightMargin=2 * cm,
        leftMargin=2 * cm,
        topMargin=2 * cm,
        bottomMargin=2 * cm
    )

    styles = getSampleStyleSheet()

    style_title = ParagraphStyle(
        "TieuDe",
        parent=styles["Title"],
        fontName=font,
        fontSize=18,
        leading=24,
        alignment=TA_CENTER,
        spaceAfter=20
    )

    style_normal = ParagraphStyle(
        "NoiDung",
        parent=styles["Normal"],
        fontName=font,
        fontSize=11,
        leading=17,
        splitLongWords=True
    )

    story = []

    story.append(
        Paragraph(
            escape(tieu_de),
            style_title
        )
    )

    story.append(
        Paragraph(
            f"Node ID: {node_id}",
            style_normal
        )
    )

    story.append(
        Spacer(1, 15)
    )

    if noi_dung.strip():

        for dong in noi_dung.splitlines():

            if dong.strip():

                story.append(
                    Paragraph(
                        escape(dong),
                        style_normal
                    )
                )

            else:

                story.append(
                    Spacer(1, 8)
                )

    else:

        story.append(
            Paragraph(
                "Chưa có dữ liệu để in.",
                style_normal
            )
        )

    tai_lieu.build(story)

    return str(duong_dan)


# ==========================================
# IN TAI LIEU TU DATA SYNC
# ==========================================

def print_document(
    node_id,
    document_name="DATA",
    data_sync=None
):

    if data_sync is None:

        raise ValueError(
            "Chua cung cap DataSync"
        )

    if data_sync.node_id != node_id:

        raise ValueError(
            "Kho du lieu khong thuoc Node nay"
        )

    document_name = (
        document_name.strip().upper()
    )

    if document_name not in (
        "DATA",
        "VOTE"
    ):

        raise ValueError(
            "Loai tai lieu khong hop le"
        )

    # Moi Node co thu muc PDF rieng
    output_dir = (
        data_sync.data_dir.parent
        / "output"
    )

    log(
        node_id,
        "DANG CHUAN BI TAI LIEU PDF...",
        "WARNING"
    )

    time.sleep(1)

    # ======================================
    # IN LICH SU BO PHIEU
    # ======================================

    if document_name == "VOTE":

        history = get_vote_history(
            data_sync,
            node_id
        )

        ten_pdf = (
            f"VOTE_NODE_{node_id}.pdf"
        )

        tieu_de = (
            f"LỊCH SỬ BỎ PHIẾU - NODE {node_id}"
        )

        noi_dung = ""

        for i, item in enumerate(
            history,
            start=1
        ):

            noi_dung += (
                f"Lần {i}: "
                f"Vote {item['candidate']} "
                f"- Thời gian: {item['time']}\n"
            )

        results = data_sync.get_vote_results()

        noi_dung += (
            "\nKẾT QUẢ BỎ PHIẾU HIỆN CÓ:\n"
            f"Ứng viên A: {results['A']}\n"
            f"Ứng viên B: {results['B']}\n"
        )

    # ======================================
    # IN DU LIEU FILE RIENG CUA NODE
    # ======================================

    else:

        ten_pdf = (
            f"NODE_{node_id}.pdf"
        )

        tieu_de = (
            f"DỮ LIỆU RIÊNG CỦA NODE {node_id}"
        )

        noi_dung = read_node_file(
            data_sync,
            node_id
        )

    # ======================================
    # XUAT FILE PDF
    # ======================================

    try:

        duong_dan = tao_pdf(
            node_id,
            tieu_de,
            noi_dung,
            ten_pdf,
            output_dir
        )

        log(
            node_id,
            f"DA IN PDF THANH CONG: {duong_dan}",
            "SUCCESS"
        )

        return duong_dan

    except Exception as exc:

        log(
            node_id,
            f"Loi tao PDF: {exc}",
            "ERROR"
        )

        return None

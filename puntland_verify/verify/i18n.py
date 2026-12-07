"""Public-page strings. Somali text should be reviewed by a native speaker before official use."""
STRINGS = {
    "en": {
        "site_title": "Document Verification",
        "valid": "VALID DOCUMENT", "expired": "EXPIRED", "revoked": "REVOKED - DO NOT ACCEPT", "invalid": "NOT VERIFIED",
        "issued_by": "Issued by", "document": "Document", "holder": "Holder", "issued": "Issued",
        "expires": "Expires", "no_expiry": "No expiry",
        "check_note": "Check that these details match the paper or card you were given.",
        "invalid_text": "This code is not recognised. The document may be forged or altered. Do not accept it.",
        "file_mismatch": "This file does not match any issued document. It may have been altered or forged.",
        "report_btn": "Report this document as suspicious", "report_title": "Report a suspicious document",
        "report_reason": "What looks wrong?", "report_contact": "Your phone or email (optional)",
        "report_send": "Send report", "report_thanks": "Thank you. Your report was sent to the issuing ministry.",
        "back": "Back",
        "home_title": "Check an official document",
        "home_sub": "Scan the QR code on an ID card or official paper with your phone camera. "
                    "You will see whether it is genuine, expired or cancelled.",
        "home_enter": "QR will not scan? Type the code or paste the link",
        "home_placeholder": "Code or link", "home_find": "Check",
        "home_bad": "That code is not valid. Check it and try again.",
        "home_file": "Have the PDF file? Check the file instead",
        "check_title": "Check a document file",
        "check_intro": "Upload the PDF you received. We confirm whether it is exactly the file the ministry issued.",
        "check_btn": "Check file", "too_large": "File too large (max 10 MB).",
    },
    "so": {
        "site_title": "Hubinta Dukumeentiyada",
        "valid": "DUKUMEENTI SAX AH", "expired": "WUU DHACAY", "revoked": "LA BURIYAY - HA AQBALIN", "invalid": "LAMA XAQIIJIYAY",
        "issued_by": "Waxaa bixiyay", "document": "Dukumeenti", "holder": "Qofka haysta", "issued": "La bixiyay",
        "expires": "Wuu dhacayaa", "no_expiry": "Ma dhaco",
        "check_note": "Hubi in faahfaahintan ay la mid tahay waraaqda ama kaarka aad hayso.",
        "invalid_text": "Koodhkan lama aqoonsan. Dukumeentigan waxaa laga yaabaa inuu been abuur yahay ama wax laga beddelay. Ha aqbalin.",
        "file_mismatch": "Faylkan ma qabsado dukumeenti la bixiyay. Waxaa laga yaabaa inuu been abuur yahay ama wax laga beddelay.",
        "report_btn": "U sheeg dukumeentigan inuu shaki leeyahay", "report_title": "Sheeg dukumeenti shaki leh",
        "report_reason": "Maxaa khaldan?", "report_contact": "Taleefankaaga ama emailkaaga (ikhtiyaari)",
        "report_send": "Dir warbixinta", "report_thanks": "Mahadsanid. Warbixintaada waxaa loo diray wasaaradda bixisay.",
        "back": "Dib u noqo",
        "home_title": "Hubi dukumeenti rasmi ah",
        "home_sub": "Kamarada taleefankaaga ku scan garee QR-ka ku yaal kaarka aqoonsiga ama waraaqda rasmiga ah. "
                    "Waxaad arki doontaa inuu sax yahay, dhacay, ama la buriyay.",
        "home_enter": "QR-ku ma scan gareyn? Qor koodhka ama ku dheji linkiga",
        "home_placeholder": "Koodh ama link", "home_find": "Hubi",
        "home_bad": "Koodhkaas ma saxna. Hubi oo isku day mar kale.",
        "home_file": "Ma haysaa faylka PDF? Faylka hubi",
        "check_title": "Hubi faylka dukumeentiga",
        "check_intro": "Soo geli PDF-ka aad heshay. Waxaan xaqiijinaynaa inuu yahay faylkii saxda ahaa ee wasaaraddu bixisay.",
        "check_btn": "Hubi faylka", "too_large": "Faylku aad buu u weyn yahay (ugu badnaan 10 MB).",
    },
}


def get_lang(request):
    lang = request.GET.get("lang") or request.COOKIES.get("lang") or "en"
    return lang if lang in STRINGS else "en"

"""reads hidden properties out of local pdf/docx files, author, last modified
by, the software that wrote it, timestamps. word docs in particular hang on
to the real name of whoever last edited them. all local, same as exif.
"""

import os
from pypdf import PdfReader
from docx import Document


def _extract_pdf_metadata(filepath):
    try:
        reader = PdfReader(filepath)
        meta = reader.metadata or {}
    except Exception as e:
        return {"error": f"Could not read PDF: {e}"}

    fields = {}
    mapping = {
        "/Author": "Author",
        "/Creator": "Creator",
        "/Producer": "Producer",
        "/Title": "Title",
        "/Subject": "Subject",
        "/CreationDate": "Created",
        "/ModDate": "Modified",
    }
    for pdf_key, label in mapping.items():
        value = meta.get(pdf_key)
        if value:
            fields[label] = str(value)

    return {
        "error": None,
        "file_type": "PDF",
        "pages": len(reader.pages),
        "fields": fields,
    }


def _extract_docx_metadata(filepath):
    try:
        doc = Document(filepath)
        props = doc.core_properties
    except Exception as e:
        return {"error": f"Could not read DOCX: {e}"}

    fields = {}
    candidates = {
        "Author": props.author,
        "Last Modified By": props.last_modified_by,
        "Created": str(props.created) if props.created else None,
        "Modified": str(props.modified) if props.modified else None,
        "Title": props.title,
        "Subject": props.subject,
        "Company": getattr(props, "company", None),
        "Comments": props.comments,
        "Revision": props.revision,
    }
    for label, value in candidates.items():
        if value:
            fields[label] = str(value)

    return {
        "error": None,
        "file_type": "DOCX",
        "paragraphs": len(doc.paragraphs),
        "fields": fields,
    }


def extract_document_metadata(filepath):
    ext = os.path.splitext(filepath)[1].lower()

    if ext == ".pdf":
        return _extract_pdf_metadata(filepath)
    elif ext == ".docx":
        return _extract_docx_metadata(filepath)
    else:
        return {"error": f"Unsupported file type '{ext}' (PDF and DOCX only)"}

import os
import fitz
from docx import Document


ALLOWED_RESUME_EXTENSIONS = {"pdf", "docx"}


def extract_text_from_resume_file(file_path):
    """Safely extract text from a PDF or DOCX file on disk.

    Returns an empty string if the file is missing, unsupported,
    corrupted, or contains no extractable text.
    """
    if not file_path or not os.path.isfile(file_path):
        return ""

    if "." not in file_path:
        return ""

    extension = file_path.rsplit(".", 1)[-1].lower()
    if extension not in ALLOWED_RESUME_EXTENSIONS:
        return ""

    try:
        if extension == "pdf":
            with fitz.open(file_path) as pdf_doc:
                pages_text = [page.get_text() or "" for page in pdf_doc]
            return "\n".join(pages_text).strip()

        if extension == "docx":
            document = Document(file_path)
            parts = [p.text for p in document.paragraphs if p.text]
            for table in document.tables:
                for row in table.rows:
                    for cell in row.cells:
                        if cell.text:
                            parts.append(cell.text)
            return "\n".join(parts).strip()

    except Exception:
        return ""

    return ""

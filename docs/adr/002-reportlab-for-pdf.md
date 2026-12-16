# ADR-002: Build the resume PDF with ReportLab, not HTML-to-PDF

Date: 2026-12-13
Status: Replaced by ADR-011 on 2026-12-13. The owner's LaTeX file is now the only resume template. Kept for history.

## Context

The prompt suggests an HTML template turned into PDF. On Windows the usual tools need extra system libraries (WeasyPrint needs GTK) or a full headless browser. The app must also run from the venv without Docker.

## Decision

Generate the PDF directly with ReportLab (pure Python). One column, standard fonts, real selectable text, no tables, images or text boxes. DOCX is made with python-docx from the same data.

## Consequences

Works the same on Windows and in Docker. Layout is written in Python instead of HTML and CSS, which is less flexible but fully predictable for ATS reading. The ATS check (read text back out with pypdf) proves the result.

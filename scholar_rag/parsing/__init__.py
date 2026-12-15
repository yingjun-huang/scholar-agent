"""Multimodal academic PDF parsing package (probe, Docling/RapidOCR, figure crop, Parent-Child chunking, metadata)."""

from scholar_rag.parsing.chunker import build_parent_child_chunks, split_markdown_table_safe
from scholar_rag.parsing.docling_parser import extract_document
from scholar_rag.parsing.figure_extractor import extract_figures_from_pdf
from scholar_rag.parsing.metadata import compile_paper_profile_offline, extract_citation_edges
from scholar_rag.parsing.probe import PdfProbeReport, probe_pdf_health

__all__ = [
    "PdfProbeReport",
    "probe_pdf_health",
    "extract_document",
    "extract_figures_from_pdf",
    "build_parent_child_chunks",
    "split_markdown_table_safe",
    "compile_paper_profile_offline",
    "extract_citation_edges",
]

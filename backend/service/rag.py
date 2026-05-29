"""
Utilities & Core Functions
===========================
Provides:
- FileStorage: File metadata management
- DocumentProcessor: Text extraction from various file types
- RAGPipeline: Chunking and text processing
- ChunkRetriever: Vector DB operations (FAISS + BM25 + reranking)
- Helper functions for hashing, text cleaning, etc.
"""

import os
import re
import json
import hashlib
import io
import zipfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Tuple, List, Dict, Any
from datetime import datetime

import numpy as np
import faiss
import requests
from dotenv import load_dotenv
from pdf2image import convert_from_path
from sentence_transformers import SentenceTransformer, CrossEncoder
from langchain_experimental.text_splitter import SemanticChunker
from langchain_community.embeddings import HuggingFaceEmbeddings
from rank_bm25 import BM25Okapi

from observability.logging_config import get_logger
from observability.tracing import observe_tool_call


logger = get_logger(__name__)

# ──────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────

load_dotenv(".env")

OCR_API_KEY = (os.getenv("OCR_API_KEY") or "").strip()
if not OCR_API_KEY:
    raise RuntimeError("Missing OCR_API_KEY.")


# Initialize models
logger.info("embedding_model_loading")
EMBEDDING_MODEL = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
logger.info("embedding_model_loaded")

logger.info("cross_encoder_loading")
CROSS_ENCODER = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")
logger.info("cross_encoder_loaded")

logger.info("langchain_embeddings_loading")
LANGCHAIN_EMBEDDINGS = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
)
logger.info("langchain_embeddings_loaded")



# Chunk sizes
CHUNK_SIZE_NOISY = 500
CHUNK_SIZE_CLEAN = 1500
CHUNK_SIZE_CSV = 2500

# RAG parameters
RAG_TOP_K_DENSE = 100
RAG_TOP_K_SPARSE = 50
RAG_TOP_K_HYBRID = 40
RAG_TOP_K_RERANK = 12
MAX_CONTEXT_CHARS = 15_000

DENSE_WEIGHT = 0.6
SPARSE_WEIGHT = 0.4
RERANK_THRESHOLD = 0.3

# File extensions
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif"}
PLAIN_TEXT_EXTS = {".txt", ".csv", ".md", ".yaml", ".yml", ".html", ".htm"}
CLEAN_EXTS = {".docx", ".xlsx", ".json", ".xml", ".txt", ".csv",
              ".md", ".yaml", ".yml", ".html", ".htm"}

# ──────────────────────────────────────────────
# UTILITY FUNCTIONS
# ──────────────────────────────────────────────

def get_file_hash(file_path: str) -> str:
    """Calculate SHA-256 hash of file for duplicate detection."""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def _clean_text(text: str) -> str:
    """Clean extracted text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ──────────────────────────────────────────────
# FILE STORAGE CLASS
# ──────────────────────────────────────────────

class FileStorage:
    """Manage file metadata and storage."""

    def __init__(self, base_path: str = "./data/file_storage"):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.metadata_file = self.base_path / "metadata.json"
        self._load_metadata()

    def _load_metadata(self) -> None:
        """Load metadata from disk."""
        if self.metadata_file.exists():
            with open(self.metadata_file, "r") as f:
                self.metadata = json.load(f)
        else:
            self.metadata = {}

    def _save_metadata(self) -> None:
        """Save metadata to disk."""
        with open(self.metadata_file, "w") as f:
            json.dump(self.metadata, f, indent=2)

    def file_exists(self, filename: str, file_hash: str) -> bool:
        """Check if file exists by hash."""
        if filename in self.metadata:
            return self.metadata[filename].get("file_hash") == file_hash
        return False

    def save_file_metadata(
        self,
        filename: str,
        file_hash: str,
        chunk_count: int,
        extraction_method: str,
        file_type: str,
    ) -> None:
        """Save file metadata."""
        self.metadata[filename] = {
            "filename": filename,
            "file_hash": file_hash,
            "file_type": file_type,
            "chunk_count": chunk_count,
            "extraction_method": extraction_method,
            "stored_at": datetime.now().isoformat(),
        }
        self._save_metadata()

    def get_file_metadata(self, filename: str) -> Dict[str, Any]:
        """Get file metadata."""
        return self.metadata.get(filename)

    def list_all_files(self) -> List[Dict[str, Any]]:
        """List all files."""
        return list(self.metadata.values())

    def delete_file_metadata(self, filename: str) -> None:
        """Delete file metadata."""
        if filename in self.metadata:
            del self.metadata[filename]
            self._save_metadata()


# ──────────────────────────────────────────────
# DOCUMENT PROCESSOR CLASS
# ──────────────────────────────────────────────

class DocumentProcessor:
    """Extract text from various file types."""

    def extract_text(self, file_path: str, ext: str) -> Tuple[str, int, str]:
        """
        Extract text from file.
        Returns (text, unit_count, extraction_method)
        """
        if ext == ".pdf":
            return self._extract_pdf(file_path)
        elif ext in IMAGE_EXTS:
            return self._extract_image(file_path)
        elif ext == ".json":
            return self._extract_json(file_path)
        elif ext == ".xml":
            return self._extract_xml(file_path)
        elif ext == ".docx":
            return self._extract_docx(file_path)
        elif ext == ".xlsx":
            return self._extract_xlsx(file_path)
        elif ext in PLAIN_TEXT_EXTS:
            return self._extract_plain_text(file_path)
        else:
            return self._extract_plain_text(file_path)

    def _extract_pdf(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from PDF using OCR."""
        pages = convert_from_path(file_path, dpi=300)
        parts = []
        for i, page in enumerate(pages, start=1):
            buf = io.BytesIO()
            page.save(buf, format="JPEG")
            buf.seek(0)
            text = self._ocr_image_bytes(buf.getvalue(), filename=f"page_{i}.jpg")
            parts.append(f"--- Page {i} ---\n{text}")
        return "\n\n".join(parts), len(pages), "PDF OCR (ocr.space)"

    def _extract_image(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from image using OCR."""
        with open(file_path, "rb") as f:
            image_bytes = f.read()
        text = self._ocr_image_bytes(image_bytes, filename=os.path.basename(file_path))
        return text, 1, "Image OCR (ocr.space)"

    def _extract_plain_text(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from plain text files."""
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        
        # Preserve CSV structure
        if file_path.lower().endswith('.csv'):
            return content, 1, "CSV read (structure preserved)"
        
        return _clean_text(content), 1, "Plain-text read"

    def _extract_json(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from JSON."""
        with open(file_path, "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
        return json.dumps(data, indent=2, ensure_ascii=False), 1, "JSON parse"

    def _extract_xml(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from XML."""
        tree = ET.parse(file_path)
        root = tree.getroot()
        lines: List[str] = []

        def walk(node: ET.Element, depth: int = 0) -> None:
            tag = node.tag.split("}")[-1] if "}" in node.tag else node.tag
            indent = "  " * depth
            attribs = " ".join(f'{k}="{v}"' for k, v in (node.attrib or {}).items())
            value = (node.text or "").strip()
            line = f"{indent}{tag}"
            if attribs:
                line += f" [{attribs}]"
            if value:
                line += f": {value}"
            lines.append(line)
            for child in node:
                walk(child, depth + 1)

        walk(root)
        return _clean_text("\n".join(lines)), 1, "XML parse"

    def _extract_docx(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from DOCX."""
        texts: List[str] = []
        with zipfile.ZipFile(file_path) as z:
            if "word/document.xml" not in z.namelist():
                return "[Could not parse DOCX]", 0, "DOCX extraction (error)"
            with z.open("word/document.xml") as f:
                tree = ET.parse(f)
        root = tree.getroot()
        ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        for para in root.iter(f"{{{ns}}}p"):
            runs = [r.text for r in para.iter(f"{{{ns}}}t") if r.text]
            if runs:
                texts.append("".join(runs))
        return _clean_text("\n".join(texts)), 1, "DOCX extraction"

    def _extract_xlsx(self, file_path: str) -> Tuple[str, int, str]:
        """Extract from XLSX."""
        texts: List[str] = []
        with zipfile.ZipFile(file_path) as z:
            shared_strings: List[str] = []
            if "xl/sharedStrings.xml" in z.namelist():
                with z.open("xl/sharedStrings.xml") as f:
                    ss_tree = ET.parse(f)
                ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
                for si in ss_tree.iter(f"{{{ns}}}si"):
                    val = "".join(t.text or "" for t in si.iter(f"{{{ns}}}t"))
                    shared_strings.append(val)

            sheet_files = sorted(
                [n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n)]
            )
            ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
            for sheet_file in sheet_files:
                sheet_rows: List[str] = []
                with z.open(sheet_file) as f:
                    sheet_tree = ET.parse(f)
                for row in sheet_tree.iter(f"{{{ns}}}row"):
                    row_vals: List[str] = []
                    for cell in row.iter(f"{{{ns}}}c"):
                        t_attr = cell.get("t", "")
                        v_el = cell.find(f"{{{ns}}}v")
                        val = ""
                        if v_el is not None and v_el.text:
                            if t_attr == "s":
                                idx = int(v_el.text)
                                val = shared_strings[idx] if idx < len(shared_strings) else ""
                            else:
                                val = v_el.text
                        row_vals.append(val)
                    if any(row_vals):
                        sheet_rows.append("\t".join(row_vals))
                if sheet_rows:
                    texts.append("\n".join(sheet_rows))

        return _clean_text("\n\n".join(texts)), len(sheet_files), "XLSX extraction"

    def _ocr_image_bytes(self, image_bytes: bytes, filename: str = "image.jpg") -> str:
        """OCR image bytes."""
        try:
            response = requests.post(
                "https://api.ocr.space/parse/image",
                files={"file": (filename, image_bytes, "image/jpeg")},
                data={
                    "apikey": OCR_API_KEY,
                    "language": "eng",
                    "isOverlayRequired": False,
                    "OCREngine": 2,
                },
                timeout=30,
            )
        except requests.exceptions.RequestException as e:
            logger.warning("ocr_network_error", extra={"error": str(e)})
            return ""

        try:
            result = response.json()
        except Exception:
            logger.warning("ocr_invalid_json_response")
            return ""

        if result.get("IsErroredOnProcessing") or not result.get("ParsedResults"):
            error_msg = result.get("ErrorMessage", "Unknown error")
            logger.warning("ocr_api_error", extra={"error": error_msg})
            return ""

        return _clean_text(result["ParsedResults"][0]["ParsedText"])


# ──────────────────────────────────────────────
# RAG PIPELINE CLASS
# ──────────────────────────────────────────────

class RAGPipeline:
    """Handle chunking and text processing."""

    def create_chunks(self, text: str, ext: str) -> List[str]:
        """Create semantic chunks with dynamic sizing."""
        # Determine chunk size based on file type
        if ext == ".csv":
            max_chunk_chars = CHUNK_SIZE_CSV
            text_quality = "structured"
        elif ext in CLEAN_EXTS:
            max_chunk_chars = CHUNK_SIZE_CLEAN
            text_quality = "clean"
        elif ext in IMAGE_EXTS:
            max_chunk_chars = CHUNK_SIZE_NOISY
            text_quality = "noisy"
        else:
            max_chunk_chars = CHUNK_SIZE_CLEAN
            text_quality = "clean"

        logger.info(
            "chunking_started",
            extra={"text_quality": text_quality, "max_chars": max_chunk_chars},
        )

        # Semantic chunking
        chunks = self._semantic_chunk(text, max_chunk_chars)
        
        if not chunks:
            # Fallback: simple chunking
            logger.info("chunking_simple_fallback")
            chunks = self._simple_chunk(text, max_chunk_chars)
        
        logger.info("chunking_completed", extra={"chunks": len(chunks)})
        return chunks

    def _semantic_chunk(self, text: str, max_chunk_chars: int) -> List[str]:
        """Semantically split text using LangChain."""
        try:
            chunker = SemanticChunker(
                LANGCHAIN_EMBEDDINGS,
                breakpoint_threshold_type="percentile",
                breakpoint_threshold_amount=95,
            )
            docs = chunker.create_documents([text])
            chunks = [
                doc.page_content.strip()[:max_chunk_chars]
                for doc in docs
                if doc.page_content.strip()
            ]
            return chunks
        except Exception as e:
            logger.warning("semantic_chunking_failed", extra={"error": str(e)})
            return []

    def _simple_chunk(self, text: str, max_chunk_chars: int) -> List[str]:
        """Simple fallback chunking."""
        sentences = text.split('\n')
        chunks = []
        current_chunk = ""
        for sentence in sentences:
            if len(current_chunk) + len(sentence) < max_chunk_chars:
                current_chunk += sentence + "\n"
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + "\n"
        if current_chunk:
            chunks.append(current_chunk.strip())
        return chunks


# ──────────────────────────────────────────────
# CHUNK RETRIEVER CLASS (Vector DB + RAG)
# ──────────────────────────────────────────────

class ChunkRetriever:
    """Manage vector DB operations and hybrid search."""

    def __init__(self, vector_db_path: str = "./data/vector_db"):
        self.vector_db_path = Path(vector_db_path)
        self.vector_db_path.mkdir(parents=True, exist_ok=True)
        self.index_file = self.vector_db_path / "faiss_index.bin"
        self.chunks_file = self.vector_db_path / "chunks.json"
        self.load_or_init_db()

    def load_or_init_db(self) -> None:
        """Load existing DB or initialize new one."""
        if self.index_file.exists() and self.chunks_file.exists():
            logger.info("faiss_index_loading")
            self.index = faiss.read_index(str(self.index_file))
            with open(self.chunks_file, "r") as f:
                self.chunks_data = json.load(f)
            logger.info("faiss_index_loaded", extra={"vectors": self.index.ntotal})
        else:
            logger.info("faiss_index_initializing")
            self.index = None
            self.chunks_data = {}

    def _save_db(self) -> None:
        """Save FAISS index and chunks to disk."""
        if self.index is not None:
            faiss.write_index(self.index, str(self.index_file))
        with open(self.chunks_file, "w") as f:
            json.dump(self.chunks_data, f)

    def store_chunks(
        self,
        filename: str,
        file_hash: str,
        chunks: List[str],
        file_type: str,
    ) -> List[str]:
        """Store chunks in FAISS and metadata."""
        if not chunks:
            return []

        # Generate embeddings
        embeddings = EMBEDDING_MODEL.encode(chunks, convert_to_numpy=True).astype("float32")
        faiss.normalize_L2(embeddings)

        # Create or update FAISS index
        if self.index is None:
            dim = embeddings.shape[1]
            self.index = faiss.IndexFlatL2(dim)
        
        # Add vectors
        self.index.add(embeddings)
        
        # Store chunk metadata
        chunk_ids = []
        for i, chunk in enumerate(chunks):
            chunk_id = str(uuid.uuid4())
            chunk_ids.append(chunk_id)
            self.chunks_data[chunk_id] = {
                "chunk_id": chunk_id,
                "filename": filename,
                "file_hash": file_hash,
                "file_type": file_type,
                "text": chunk,
                "vector_index": self.index.ntotal - len(chunks) + i,
                "stored_at": datetime.now().isoformat(),
            }
        
        # Save to disk
        self._save_db()
        logger.info(
            "faiss_chunks_stored",
            extra={"filename": filename, "chunks": len(chunk_ids)},
        )
        return chunk_ids

    def delete_by_filename(self, filename: str) -> int:
        """Delete all chunks for a file."""
        chunk_ids_to_delete = [
            chunk_id
            for chunk_id, data in self.chunks_data.items()
            if data["filename"] == filename
        ]
        
        for chunk_id in chunk_ids_to_delete:
            del self.chunks_data[chunk_id]
        
        # Rebuild index without deleted chunks
        if self.index is not None and chunk_ids_to_delete:
            self._rebuild_index()
        
        self._save_db()
        return len(chunk_ids_to_delete)

    def _rebuild_index(self) -> None:
        """Rebuild FAISS index from remaining chunks."""
        if not self.chunks_data:
            self.index = None
            return
        
        # Get all remaining chunks in order
        chunks = [data["text"] for data in self.chunks_data.values()]
        embeddings = EMBEDDING_MODEL.encode(chunks, convert_to_numpy=True).astype("float32")
        faiss.normalize_L2(embeddings)
        
        # Create new index
        dim = embeddings.shape[1]
        new_index = faiss.IndexFlatL2(dim)
        new_index.add(embeddings)
        
        # Update vector indices in metadata
        for i, chunk_id in enumerate(self.chunks_data.keys()):
            self.chunks_data[chunk_id]["vector_index"] = i
        
        self.index = new_index

    def hybrid_search(
        self,
        query: str,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Hybrid search: Dense (FAISS) + Sparse (BM25) + Cross-Encoder reranking.
        Returns top-k relevant chunks.
        """
        if self.index is None or not self.chunks_data:
            return []

        chunks = list(self.chunks_data.values())
        chunk_texts = [c["text"] for c in chunks]

        # Step 1: Dense retrieval (FAISS)
        query_embedding = EMBEDDING_MODEL.encode([query], convert_to_numpy=True).astype("float32")
        faiss.normalize_L2(query_embedding)
        k = min(RAG_TOP_K_DENSE, len(chunks))
        distances, indices = self.index.search(query_embedding, k)
        
        dense_results = {}
        for rank, (idx, dist) in enumerate(zip(indices[0], distances[0])):
            if idx < len(chunks):
                dense_results[idx] = {"rank": rank, "distance": float(dist)}

        # Step 2: Sparse retrieval (BM25)
        tokenized_chunks = [c.lower().split() for c in chunk_texts]
        bm25 = BM25Okapi(tokenized_chunks)
        query_tokens = query.lower().split()
        scores = bm25.get_scores(query_tokens)
        
        top_sparse_indices = np.argsort(scores)[::-1][:RAG_TOP_K_SPARSE]
        sparse_results = {}
        for rank, idx in enumerate(top_sparse_indices):
            if scores[idx] > 0:
                sparse_results[idx] = {"rank": rank, "score": float(scores[idx])}

        # Step 3: Hybrid merge (RRF)
        rrf_scores = {}
        for idx, info in dense_results.items():
            rrf_scores[idx] = DENSE_WEIGHT * (1.0 / (info["rank"] + 60))
        for idx, info in sparse_results.items():
            if idx not in rrf_scores:
                rrf_scores[idx] = 0.0
            rrf_scores[idx] += SPARSE_WEIGHT * (1.0 / (info["rank"] + 60))
        
        sorted_results = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)
        hybrid_results = {idx: score for idx, score in sorted_results[:RAG_TOP_K_HYBRID]}

        # Step 4: Cross-encoder reranking
        hybrid_texts = [chunk_texts[idx] for idx in hybrid_results.keys()]
        if hybrid_texts:
            pairs = [(query, text) for text in hybrid_texts]
            ce_scores = CROSS_ENCODER.predict(pairs)
            
            ranked = sorted(
                zip(list(hybrid_results.keys()), ce_scores),
                key=lambda x: x[1],
                reverse=True
            )
            final_chunks = [idx for idx, score in ranked if score > RERANK_THRESHOLD][:top_k]
        else:
            final_chunks = list(hybrid_results.keys())[:top_k]

        # Step 5: Format results
        results = []
        for i, chunk_id_or_idx in enumerate(final_chunks):
            # Handle both chunk_id and index lookups
            if isinstance(chunk_id_or_idx, str):
                chunk_data = self.chunks_data[chunk_id_or_idx]
            else:
                chunk_data = chunks[chunk_id_or_idx]
            
            results.append({
                "rank": i + 1,
                "filename": chunk_data["filename"],
                "file_type": chunk_data["file_type"],
                "chunk_text": chunk_data["text"],
                "stored_at": chunk_data.get("stored_at"),
            })

        return results


# # ──────────────────────────────────────────────
# # SYSTEM PROMPT (for future use)
# # ──────────────────────────────────────────────

# SYSTEM_PROMPT = """You are an expert document analyst and summariser.

# You will receive content extracted from a file (via OCR, text parsing, or direct document load).
# Your task is to produce a clear, intelligent, well-structured SUMMARY of the document.

# Strict rules:
# 1. Base the summary ONLY on the content provided — do NOT add external knowledge or assumptions.
# 2. If the text is noisy (OCR artefacts, garbled characters), do your best to interpret it.
# 3. Structure your summary covering: what type of document it is, the key facts and figures found,
#    what the document is about, and a short overall summary at the end.
# 4. Write in plain simple English sentences and paragraphs. Do NOT use markdown.
# 5. Use clear, concise language. Avoid repeating the same information.
# 6. If the file appears empty or unreadable, say so clearly.
# 7. For CSV files: Analyze the data structure, identify columns, and summarize key statistics, patterns, or insights.
# """

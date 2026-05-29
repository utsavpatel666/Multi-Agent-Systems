"""
API Routes & Endpoints
=====================
Handles:
1. POST /upload - Upload file, store in vector DB (skip if duplicate)
2. GET /files - List all stored files
3. DELETE /files/{filename} - Delete file by name
4. POST /query - Query and get 5 most relevant chunks
"""

import os
import tempfile
import json
import uuid
from pathlib import Path
from typing import Dict, Any

from fastapi import APIRouter, File, UploadFile, HTTPException, Query
from fastapi.responses import JSONResponse
from dotenv import load_dotenv
from langchain_core.messages import SystemMessage, HumanMessage

from observability.logging_config import get_logger
from observability.tracing import observe_llm_call, observe_tool_call, update_observation
from service.rag import (
    FileStorage,
    DocumentProcessor,
    RAGPipeline,
    ChunkRetriever,
    get_file_hash,
)
from service.rag_profile_service import rag_profile_service
from service.llm_model import llm


logger = get_logger(__name__)

# ──────────────────────────────────────────────
# CONFIGURATION
# ──────────────────────────────────────────────

load_dotenv(".env")

SUPPORTED_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".tif", ".webp", ".gif",
    ".pdf",
    ".txt", ".csv", ".json", ".xml", ".html", ".htm", ".md", ".yaml", ".yml",
    ".docx", ".xlsx",
}

VECTOR_DB_PATH = os.getenv("VECTOR_DB_PATH", "./data/vector_db")
FILE_STORAGE_PATH = os.getenv("FILE_STORAGE_PATH", "./data/file_storage")

# Ensure directories exist
os.makedirs(VECTOR_DB_PATH, exist_ok=True)
os.makedirs(FILE_STORAGE_PATH, exist_ok=True)

# ──────────────────────────────────────────────
# INITIALIZE SERVICES
# ──────────────────────────────────────────────

file_storage = FileStorage(base_path=FILE_STORAGE_PATH)
doc_processor = DocumentProcessor()
rag_pipeline = RAGPipeline()
chunk_retriever = ChunkRetriever(vector_db_path=VECTOR_DB_PATH)

# ──────────────────────────────────────────────
# HELPER FUNCTIONS
# ──────────────────────────────────────────────

def _generate_document_metadata(filename: str, extracted_text: str) -> Dict[str, Any]:
    """
    Generate document metadata (summary, topics, keywords, sample questions) using LLM.
    """
    try:
        if llm is None:
            raise RuntimeError("LLM is not configured")

        # Truncate text if too long for LLM
        text_preview = extracted_text[:3000]
        
        prompt = f"""
Analyze this document and extract metadata:

Document: {filename}
Content Preview:
{text_preview}

Provide ONLY valid JSON response:
{{
  "summary": "A 1-2 sentence summary of the document",
  "topics": ["topic1", "topic2", "topic3"],
  "keywords": ["keyword1", "keyword2", "keyword3"],
  "sample_questions": [
    "Question 1 that could be asked about this document?",
    "Question 2 that could be asked about this document?",
    "Question 3 that could be asked about this document?"
  ]
}}
"""
        
        with observe_llm_call(
            "document_metadata",
            model=getattr(llm, "model_name", "groq"),
            input_data={"filename": filename, "text_preview_chars": len(text_preview)},
        ):
            response = llm.invoke([
                SystemMessage(content="You are a document analyzer. Extract document metadata in valid JSON format. Return ONLY the JSON, no other text."),
                HumanMessage(content=prompt)
            ])
        
        # Parse JSON response
        metadata = json.loads(response.content)
        return metadata
    except Exception as e:
        logger.warning(
            "document_metadata_generation_failed",
            extra={"filename": filename, "error": str(e)},
        )
        # Return default metadata if LLM fails
        return {
            "summary": f"Document: {filename}",
            "topics": ["document"],
            "keywords": [filename],
            "sample_questions": [f"What is in {filename}?"]
        }

# ──────────────────────────────────────────────
# FASTAPI APP
# ──────────────────────────────────────────────

router = APIRouter(prefix="/document", tags=["Document"])
# ──────────────────────────────────────────────
# ENDPOINT 1: POST /upload
# ──────────────────────────────────────────────

@router.post("/upload")
async def upload_file(file: UploadFile = File(...)):
    """
    Upload a file to the vector database.
    - Checks for duplicates using file hash
    - Skips storage if file already exists
    - Extracts text, creates chunks, and stores embeddings
    """
    filename = file.filename or "unknown"
    ext = Path(filename).suffix.lower()

    # Validate file type
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file type '{ext}'. "
                f"Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
            ),
        )

    # Save temp file
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        contents = await file.read()
        tmp.write(contents)
        tmp_path = tmp.name

    try:
        logger.info("document_upload_started", extra={"filename": filename, "file_type": ext})

        # Step 1: Calculate file hash
        file_hash = get_file_hash(tmp_path)
        logger.info("document_hash_calculated", extra={"filename": filename, "file_hash": file_hash})

        # Step 2: Check if file already exists (duplicate check)
        if file_storage.file_exists(filename, file_hash):
            logger.info("document_upload_duplicate", extra={"filename": filename})
            return JSONResponse(
                content={
                    "status": "skipped",
                    "filename": filename,
                    "reason": "File already exists in database (duplicate hash)",
                    "file_hash": file_hash,
                }
            )

        # Step 3: Extract text from file
        with observe_tool_call("document.extract_text", input_data={"filename": filename, "file_type": ext}):
            extracted_text, unit_count, extract_method = doc_processor.extract_text(
                tmp_path, ext
            )

        if not extracted_text or len(extracted_text.strip()) < 50:
            raise HTTPException(
                status_code=422,
                detail=f"File '{filename}' appears to be empty or unreadable.",
            )

        logger.info(
            "document_text_extracted",
            extra={"filename": filename, "characters": len(extracted_text), "method": extract_method},
        )

        # Step 4: Create chunks
        with observe_tool_call("document.create_chunks", input_data={"filename": filename, "file_type": ext}):
            chunks = rag_pipeline.create_chunks(extracted_text, ext)
        logger.info("document_chunks_created", extra={"filename": filename, "chunks": len(chunks)})

        # Step 5: Generate embeddings and store in vector DB
        with observe_tool_call("document.store_chunks", input_data={"filename": filename, "chunks": len(chunks)}):
            chunk_ids = chunk_retriever.store_chunks(
                filename=filename,
                file_hash=file_hash,
                chunks=chunks,
                file_type=ext,
            )
        logger.info("document_chunks_stored", extra={"filename": filename, "chunks": len(chunk_ids)})

        # Step 6: Store file metadata
        file_storage.save_file_metadata(
            filename=filename,
            file_hash=file_hash,
            chunk_count=len(chunks),
            extraction_method=extract_method,
            file_type=ext,
        )
        logger.info("document_file_metadata_stored", extra={"filename": filename})

        # Step 7: Generate and store document profile metadata
        logger.info("document_metadata_generation_started", extra={"filename": filename})
        metadata = _generate_document_metadata(filename, extracted_text)
        summary = metadata.get("summary", f"Document: {filename}")
        topics = metadata.get("topics", ["document"])
        keywords = metadata.get("keywords", [filename])
        sample_questions = metadata.get("sample_questions", [f"What is in {filename}?"])
        
        # Generate document ID
        document_id = str(uuid.uuid4())
        
        # Store in RAG profile
        profile_success = rag_profile_service.add_document(
            document_id=document_id,
            filename=filename,
            summary=summary,
            topics=topics,
            keywords=keywords,
            sample_questions=sample_questions,
            content_length=len(extracted_text)
        )
        logger.info(
            "document_profile_stored",
            extra={"filename": filename, "profile_success": profile_success},
        )

        return JSONResponse(
            content={
                "status": "success",
                "document_id": document_id,
                "filename": filename,
                "file_type": ext,
                "file_hash": file_hash,
                "extraction_method": extract_method,
                "chunks_created": len(chunks),
                "chunks_stored": len(chunk_ids),
                "total_characters": len(extracted_text),
                "summary": summary,
                "topics": topics,
                "keywords": keywords,
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("document_upload_failed", extra={"filename": filename})
        raise HTTPException(status_code=500, detail=f"Upload failed: {str(e)}")
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


# ──────────────────────────────────────────────
# ENDPOINT 2: GET /files
# ──────────────────────────────────────────────

@router.get("/files")
async def list_files():
    """
    List all files stored in the vector database.
    Returns filename, file hash, chunk count, and storage date.
    """
    try:
        files = file_storage.list_all_files()

        if not files:
            return JSONResponse(
                content={
                    "status": "success",
                    "total_files": 0,
                    "files": [],
                }
            )

        return JSONResponse(
            content={
                "status": "success",
                "total_files": len(files),
                "files": files,
            }
        )

    except Exception as e:
        logger.exception("document_list_failed")
        raise HTTPException(
            status_code=500,
            detail=f"Failed to list files: {str(e)}",
        )


# ──────────────────────────────────────────────
# ENDPOINT 3: DELETE /files/{filename}
# ──────────────────────────────────────────────

@router.delete("/files/{filename}")
async def delete_file(filename: str):
    """
    Delete a file and all its associated chunks from the vector database.
    """
    try:
        logger.info("document_delete_started", extra={"filename": filename})

        # Step 1: Get file metadata
        file_info = file_storage.get_file_metadata(filename)
        if not file_info:
            raise HTTPException(
                status_code=404,
                detail=f"File '{filename}' not found in database.",
            )

        # Step 2: Delete from vector DB
        with observe_tool_call("document.delete_chunks", input_data={"filename": filename}):
            deleted_chunk_count = chunk_retriever.delete_by_filename(filename)
        logger.info(
            "document_chunks_deleted",
            extra={"filename": filename, "chunks": deleted_chunk_count},
        )

        # Step 3: Delete file metadata
        file_storage.delete_file_metadata(filename)
        logger.info("document_metadata_deleted", extra={"filename": filename})

        # Step 4: Remove from RAG profile
        profile_docs = rag_profile_service.get_documents()
        for doc in profile_docs:
            if doc["filename"] == filename:
                rag_profile_service.remove_document(doc["document_id"])
                logger.info("document_profile_deleted", extra={"filename": filename})
                break

        return JSONResponse(
            content={
                "status": "success",
                "filename": filename,
                "chunks_deleted": deleted_chunk_count,
                "message": f"File '{filename}' and its chunks deleted successfully.",
            }
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("document_delete_failed", extra={"filename": filename})
        raise HTTPException(status_code=500, detail=f"Deletion failed: {str(e)}")


# ──────────────────────────────────────────────
# ENDPOINT 4: POST /query
# ──────────────────────────────────────────────

@router.post("/query")
async def query_chunks(
    query_text: str = Query(..., description="Search query string"),
    top_k: int = Query(5, ge=1, le=20, description="Number of chunks to return (1-20)"),
):
    """
    Query the vector database and retrieve top-k relevant chunks.
    Uses hybrid retrieval (dense + sparse) + cross-encoder reranking.
    """
    if not query_text or len(query_text.strip()) < 2:
        raise HTTPException(
            status_code=400,
            detail="Query text must be at least 2 characters long.",
        )

    try:
        logger.info("document_query_started", extra={"top_k": top_k})

        # Step 1: Retrieve relevant chunks using hybrid RAG
        with observe_tool_call("document.hybrid_search", input_data={"query": query_text, "top_k": top_k}) as span:
            results = chunk_retriever.hybrid_search(
                query=query_text,
                top_k=top_k,
            )
            update_observation(span, output={"retrieved_chunks_count": len(results)})

        if not results:
            return JSONResponse(
                content={
                    "status": "success",
                    "query": query_text,
                    "total_results": 0,
                    "results": [],
                }
            )

        return JSONResponse(
            content={
                "status": "success",
                "query": query_text,
                "top_k": top_k,
                "total_results": len(results),
                "results": results,
            }
        )

    except Exception as e:
        logger.exception("document_query_failed", extra={"top_k": top_k})
        raise HTTPException(status_code=500, detail=f"Query failed: {str(e)}")


# ──────────────────────────────────────────────
# HEALTH CHECK
# ──────────────────────────────────────────────

@router.get("/health")
async def health_check():
    """Health check endpoint."""
    return JSONResponse(
        content={
            "status": "healthy",
            "vector_db_path": VECTOR_DB_PATH,
            "file_storage_path": FILE_STORAGE_PATH,
        }
    )


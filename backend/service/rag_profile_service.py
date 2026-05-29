"""
RAG Profile Service

Manages metadata about uploaded documents:
- Summaries
- Topics
- Keywords
- Sample questions

This helps the router make intelligent decisions about routing queries.
"""

import json
import os
import re
from typing import Dict, List, Optional, Any
from datetime import datetime
import logging

logger = logging.getLogger(__name__)
def safe_json_parse(text: str, default: dict):
    if not text or not str(text).strip():
        return default

    try:
        cleaned = str(text).strip()
        cleaned = re.sub(r"^```json", "", cleaned, flags=re.IGNORECASE).strip()
        cleaned = re.sub(r"^```", "", cleaned).strip()
        cleaned = re.sub(r"```$", "", cleaned).strip()

        return json.loads(cleaned)

    except Exception:
        try:
            match = re.search(r"\{.*\}", str(text), flags=re.DOTALL)
            if match:
                return json.loads(match.group(0))
        except Exception:
            pass

    return default

# Profile storage path
RAG_PROFILE_PATH = os.getenv("RAG_PROFILE_PATH", "./data/rag_profile.json")


class RAGProfileService:
    """
    Service to manage RAG knowledge profile.
    
    Profile structure:
    {
        "documents": [
            {
                "document_id": "string",
                "filename": "string",
                "summary": "short summary",
                "topics": ["topic1", "topic2"],
                "keywords": ["keyword1", "keyword2"],
                "sample_questions": ["question1", "question2"],
                "uploaded_at": "ISO timestamp",
                "content_length": 0
            }
        ],
        "last_updated": "ISO timestamp",
        "total_documents": 0
    }
    """

    def __init__(self, profile_path: str = RAG_PROFILE_PATH):
        self.profile_path = profile_path
        self._ensure_profile_exists()

    def _ensure_profile_exists(self):
        """Create profile file if it doesn't exist."""
        os.makedirs(os.path.dirname(self.profile_path) or ".", exist_ok=True)
        
        if not os.path.exists(self.profile_path):
            initial_profile = {
                "documents": [],
                "last_updated": datetime.utcnow().isoformat(),
                "total_documents": 0
            }
            self._save_profile(initial_profile)
            logger.info(f"Created new RAG profile at {self.profile_path}")

    def _load_profile(self) -> Dict[str, Any]:
        """Load profile from disk."""
        try:
            with open(self.profile_path, "r") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load RAG profile: {e}. Using empty profile.")
            return {
                "documents": [],
                "last_updated": datetime.utcnow().isoformat(),
                "total_documents": 0
            }

    def _save_profile(self, profile: Dict[str, Any]):
        """Save profile to disk."""
        try:
            with open(self.profile_path, "w") as f:
                json.dump(profile, f, indent=2)
            logger.info(f"RAG profile saved to {self.profile_path}")
        except Exception as e:
            logger.error(f"Failed to save RAG profile: {e}")

    def add_document(
        self,
        document_id: str,
        filename: str,
        summary: str,
        topics: List[str],
        keywords: List[str],
        sample_questions: List[str],
        content_length: int = 0
    ) -> bool:
        """Add or update a document in the profile."""
        try:
            profile = self._load_profile()
            
            # Remove existing document with same ID
            profile["documents"] = [
                doc for doc in profile["documents"]
                if doc["document_id"] != document_id
            ]
            
            # Add new document
            new_doc = {
                "document_id": document_id,
                "filename": filename,
                "summary": summary,
                "topics": topics,
                "keywords": keywords,
                "sample_questions": sample_questions,
                "uploaded_at": datetime.utcnow().isoformat(),
                "content_length": content_length
            }
            
            profile["documents"].append(new_doc)
            profile["last_updated"] = datetime.utcnow().isoformat()
            profile["total_documents"] = len(profile["documents"])
            
            self._save_profile(profile)
            logger.info(f"Added document '{filename}' to RAG profile")
            return True
        except Exception as e:
            logger.error(f"Failed to add document to profile: {e}")
            return False

    def remove_document(self, document_id: str) -> bool:
        """Remove a document from the profile."""
        try:
            profile = self._load_profile()
            original_count = len(profile["documents"])
            
            profile["documents"] = [
                doc for doc in profile["documents"]
                if doc["document_id"] != document_id
            ]
            
            if len(profile["documents"]) < original_count:
                profile["last_updated"] = datetime.utcnow().isoformat()
                profile["total_documents"] = len(profile["documents"])
                self._save_profile(profile)
                logger.info(f"Removed document {document_id} from RAG profile")
                return True
            
            return False
        except Exception as e:
            logger.error(f"Failed to remove document from profile: {e}")
            return False

    def get_profile(self) -> Dict[str, Any]:
        """Get the full RAG profile."""
        return self._load_profile()

    def get_documents(self) -> List[Dict[str, Any]]:
        """Get list of all documents in profile."""
        profile = self._load_profile()
        return profile.get("documents", [])

    def get_document(self, document_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific document by ID."""
        profile = self._load_profile()
        for doc in profile.get("documents", []):
            if doc["document_id"] == document_id:
                return doc
        return None

    def get_profile_summary(self) -> str:
        """
        Get a formatted summary of RAG profile for use in LLM prompts.
        
        Returns:
            String representation of known documents and their topics.
        """
        profile = self._load_profile()
        documents = profile.get("documents", [])
        
        if not documents:
            return "No documents uploaded yet."
        
        summary_lines = ["Known RAG Documents:"]
        for doc in documents:
            topics = ", ".join(doc.get("topics", []))
            summary_lines.append(
                f"- {doc['filename']}: {doc['summary'][:100]}... "
                f"[Topics: {topics}]"
            )
        
        return "\n".join(summary_lines)

    def matches_profile(self, query: str, threshold: float = 0.3) -> tuple[bool, float]:
        """
        Check if query semantically matches any document in profile.
        
        Returns:
            (matches: bool, relevance_score: float)
        """
        from service.llm_model import llm
        from langchain_core.messages import SystemMessage, HumanMessage
        
        profile = self._load_profile()
        documents = profile.get("documents", [])
        
        if not documents:
            return False, 0.0
        
        try:
            doc_keywords = []
            doc_topics = []
            
            for doc in documents:
                doc_keywords.extend(doc.get("keywords", []))
                doc_topics.extend(doc.get("topics", []))
            
            doc_keywords = list(set(doc_keywords))
            doc_topics = list(set(doc_topics))
            
            prompt = f"""
Query: "{query}"

Available document topics: {", ".join(doc_topics)}
Available keywords: {", ".join(doc_keywords)}

Does this query match any of the uploaded documents?
Respond ONLY with JSON:
{{
  "matches": true/false,
  "relevance_score": 0.0-1.0,
  "reason": "brief explanation"
}}
"""
            
            response = llm.invoke([
                SystemMessage(content="You are a semantic matching expert. Analyze if user query matches document topics/keywords."),
                HumanMessage(content=prompt)
            ])
            
            content = getattr(response, "content", "")

            data = safe_json_parse(
                content,
                {
                    "matches": False,
                    "relevance_score": 0.0,
                    "reason": "Invalid or empty LLM response"
                }
            )
                        
            matches = bool(data.get("matches", False))

            try:
                score = float(data.get("relevance_score", 0.0))
            except (TypeError, ValueError):
                score = 0.0
            
            return matches and score >= threshold, score
        except Exception as e:
            logger.warning(f"Error matching profile: {e}")
            return False, 0.0

    def clear_profile(self) -> bool:
        """Clear all documents from profile."""
        try:
            empty_profile = {
                "documents": [],
                "last_updated": datetime.utcnow().isoformat(),
                "total_documents": 0
            }
            self._save_profile(empty_profile)
            logger.info("Cleared RAG profile")
            return True
        except Exception as e:
            logger.error(f"Failed to clear profile: {e}")
            return False


# Global instance
rag_profile_service = RAGProfileService()
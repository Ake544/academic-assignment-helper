import os
import json
import math
import numpy as np
import httpx
import fitz  
from docx import Document
from groq import Groq
from sqlalchemy.orm import Session
from sqlalchemy import text
import database
import models

class RAGService:
    def __init__(self):
        # Initialize Groq for LLM (Free/Generous tier)
        self.groq_client = Groq(api_key=database.GROQ_API_KEY)
        self.llm_model = "llama-3.3-70b-versatile"
        
        # Hugging Face Inference API details for embeddings
        self.hf_api_url = "https://router.huggingface.co/hf-inference/models/sentence-transformers/all-MiniLM-L6-v2/pipeline/feature-extraction"
        self.hf_headers = {"Authorization": f"Bearer {database.HF_TOKEN}"}

    def extract_text(self, file_path: str) -> str:
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".pdf":
            text_content = ""
            with fitz.open(file_path) as doc:
                for page in doc:
                    text_content += page.get_text()
            return text_content
        elif ext in [".docx", ".doc"]:
            doc = Document(file_path)
            return "\n".join([para.text for para in doc.paragraphs])
        else:
            raise ValueError("Unsupported file format")

    def get_embedding(self, text_input: str):
        # Call Hugging Face Inference API instead of local model
        try:
            with httpx.Client() as client:
                response = client.post(
                    self.hf_api_url,
                    headers=self.hf_headers,
                    json={"inputs": text_input},
                    timeout=30.0
                )
                
                if response.status_code == 400:
                    print(f"HF 400 Error: {response.text}")
                
                response.raise_for_status()
                result = response.json()
                
                # The pipeline might return a list of embeddings or a single one
                # We need to ensure we return a flat list of 384 floats
                if isinstance(result, list) and len(result) > 0:
                    if isinstance(result[0], list): # Nested list [[...]]
                        return result[0]
                    return result # Flat list [...]
                return result
        except Exception as e:
            print(f"Hugging Face embedding failed: {e}")
            return [0.0] * 384

    def find_relevant_sources(self, query_text: str, db: Session, top_k: int = 3):
        query_embedding = self.get_embedding(query_text)
        
        # Use pgvector cosine similarity
        sources = db.query(
            models.AcademicSource,
            (1 - models.AcademicSource.embedding.cosine_distance(query_embedding)).label("similarity")
        ).order_by(text("similarity DESC")).limit(top_k).all()

        results = []
        for source, similarity in sources:
            # Handle NaN similarity scores which can break JSON serialization in PostgreSQL
            safe_similarity = float(similarity)
            if math.isnan(safe_similarity):
                safe_similarity = 0.0
                
            results.append({
                "id": source.id,
                "title": source.title,
                "similarity": safe_similarity,
                "abstract": source.abstract
            })
        
        return results

    def check_plagiarism(self, text_input: str, db: Session, threshold: float = 0.85):
        """
        Semantic similarity detection using local embeddings and pgvector.
        """
        chunks = [text_input[i:i+800] for i in range(0, len(text_input), 800)]
        flagged_sections = []
        max_sim = 0.0
        
        for i, chunk in enumerate(chunks):
            chunk_embedding = self.get_embedding(chunk)
            
            # Find the most similar source for this chunk
            best_match = db.query(
                models.AcademicSource.title,
                (1 - models.AcademicSource.embedding.cosine_distance(chunk_embedding)).label("similarity")
            ).order_by(text("similarity DESC")).first()

            if best_match:
                sim = float(best_match.similarity)
                if math.isnan(sim):
                    sim = 0.0
                    
                if sim > max_sim:
                    max_sim = sim
                if sim > threshold:
                    flagged_sections.append({
                        "chunk_id": i,
                        "text_preview": chunk[:100] + "...",
                        "similarity": sim,
                        "source_title": best_match.title
                    })
        
        final_max_sim = float(max_sim)
        if math.isnan(final_max_sim):
            final_max_sim = 0.0
            
        return final_max_sim, flagged_sections

    async def get_ai_analysis(self, text_input: str, sources: list):
        """
        Generate topics, research suggestions, citations, and metadata using Groq (Llama 3).
        """
        source_context = "\n".join([f"- {s['title']}: {s['abstract']}" for s in sources])
        
        prompt = f"""
        You are an Academic Assistant. Analyze the following assignment text and provide:
        1. Main topic (short string).
        2. Academic level (e.g., 'Undergraduate', 'Postgraduate', 'PhD').
        3. Estimated word count (integer).
        4. 3 Research suggestions.
        5. Citation recommendations based on the provided academic sources.
        6. A confidence score for this analysis (0.0 to 1.0).

        Assignment Text: {text_input[:2000]}
        
        Available Sources:
        {source_context}

        Return the response in structured JSON format with keys:
        "topic", "academic_level", "word_count", "research_suggestions", "citation_recommendations", "confidence_score"
        """

        try:
            response = self.groq_client.chat.completions.create(
                model=self.llm_model,
                messages=[
                    {"role": "system", "content": "You are a helpful academic research assistant. Always respond in valid JSON format."},
                    {"role": "user", "content": prompt}
                ],
                response_format={ "type": "json_object" }
            )
            return json.loads(response.choices[0].message.content)
        except Exception as e:
            print(f"Groq analysis failed: {e}")
            # Mock fallback if Groq fails
            return {
                "topic": "Analysis Error",
                "academic_level": "N/A",
                "word_count": len(text_input.split()),
                "research_suggestions": f"Error: {str(e)}",
                "citation_recommendations": "Check Groq API key and connection.",
                "confidence_score": 0.0
            }

    async def trigger_n8n(self, assignment_id: int, student_id: int, student_email: str, text_content: str, analysis_results: dict):
        # n8n sometimes struggles with nested JSON in email fields. 
        # We will send a flat structure and ensure the student_email is at the top level.
        payload = {
            "assignment_id": int(assignment_id),
            "student_id": int(student_id),
            "student_email": str(student_email).strip(),
            "extracted_text": str(text_content),
            "plagiarism_score": float(analysis_results.get("plagiarism_score", 0)),
            "research_suggestions": str(analysis_results.get("research_suggestions", "")),
            "citation_recommendations": str(analysis_results.get("citation_recommendations", ""))
        }
        
        # USE PRODUCTION URL (Webhook node in n8n UI shows two URLs, we want the one without /test/)
        # The environment variable N8N_WEBHOOK_URL should point to http://n8n:5678/webhook/assignment-analysis
        url = database.N8N_WEBHOOK_URL
        
        print(f"DEBUG: Triggering n8n at {url}")
        print(f"DEBUG: Payload: {json.dumps(payload, indent=2)}")
        
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(url, json=payload, timeout=60.0)
                print(f"DEBUG: n8n response: {response.status_code} - {response.text}")
                return response.json()
            except Exception as e:
                print(f"n8n trigger failed: {e}")
                return None

rag_service = RAGService()

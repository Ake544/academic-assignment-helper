import os
import json
from typing import List, Any
from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from sqlalchemy import text
from datetime import timedelta

import database
import models
import schemas
import auth
from rag_service import rag_service

# Initialize Database
# Create pgvector extension first
with database.engine.connect() as conn:
    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    conn.commit()

models.Base.metadata.create_all(bind=database.engine)

app = FastAPI(title="Academic Assignment Helper & Plagiarism Detector")

@app.on_event("startup")
def seed_data():
    print("Startup event triggered: Checking for academic sources...")
    db = next(database.get_db())
    count = db.query(models.AcademicSource).count()
    print(f"Current academic sources count: {count}")
    if count == 0:
        data_path = os.path.join("data", "sample_academic_sources.json")
        print(f"Checking for data file at: {os.path.abspath(data_path)}")
        if os.path.exists(data_path):
            print("Data file found! Starting seeding...")
            with open(data_path, "r") as f:
                sources = json.load(f)
                for s in sources:
                    # Combine title and abstract for a better embedding
                    content_to_embed = f"{s['title']} {s['abstract']}"
                    embedding = rag_service.get_embedding(content_to_embed)
                    new_source = models.AcademicSource(
                        title=s['title'],
                        authors=s.get('authors', 'Unknown'),
                        publication_year=s.get('publication_year', 2023),
                        abstract=s['abstract'],
                        full_text=s.get('full_text', s['abstract']),
                        source_type=s.get('source_type', 'paper'),
                        embedding=embedding
                    )
                    db.add(new_source)
            db.commit()

@app.post("/auth/register", response_model=schemas.Student)
def register(student_in: schemas.StudentCreate, db: Session = Depends(database.get_db)):
    user = db.query(models.Student).filter(models.Student.email == student_in.email).first()
    if user:
        raise HTTPException(status_code=400, detail="Email already registered")
    
    new_student = models.Student(
        email=student_in.email,
        password_hash=auth.get_password_hash(student_in.password),
        full_name=student_in.full_name,
        student_id=student_in.student_id
    )
    db.add(new_student)
    db.commit()
    db.refresh(new_student)
    return new_student

@app.post("/auth/login", response_model=schemas.Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(database.get_db)):
    user = db.query(models.Student).filter(models.Student.email == form_data.username).first()
    if not user or not auth.verify_password(form_data.password, user.password_hash):
        raise HTTPException(status_code=400, detail="Incorrect email or password")
    
    access_token = auth.create_access_token(user.id)
    return {"access_token": access_token, "token_type": "bearer"}

@app.post("/upload", response_model=Any)
async def upload_assignment(
    file: UploadFile = File(...), 
    db: Session = Depends(database.get_db),
    current_user: models.Student = Depends(auth.get_current_user)
):
    # 1. Save file locally
    file_path = os.path.join(database.UPLOAD_DIR, f"user_{current_user.id}_{file.filename}")
    with open(file_path, "wb") as buffer:
        content = await file.read()
        buffer.write(content)

    # 2. Extract text
    try:
        text = rag_service.extract_text(file_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Text extraction failed: {str(e)}")

    # 3. Create assignment record
    assignment = models.Assignment(
        student_id=current_user.id,
        filename=file.filename,
        original_text=text
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)

    # 4. Perform Local RAG & Plagiarism Check
    relevant_sources = rag_service.find_relevant_sources(text, db)
    plagiarism_score, flagged_sections = rag_service.check_plagiarism(text, db)

    # 5. Get AI Analysis from OpenAI (GPT)
    ai_data = await rag_service.get_ai_analysis(text, relevant_sources)
    
    # 6. Update Assignment metadata from AI analysis
    if ai_data:
        assignment.topic = ai_data.get("topic")
        assignment.academic_level = ai_data.get("academic_level")
        assignment.word_count = ai_data.get("word_count")
        db.commit()

    # 7. Store analysis results
    confidence = ai_data.get("confidence_score", 0.0) if ai_data else 0.0
    import math
    if math.isnan(confidence):
        confidence = 0.0

    analysis = models.AnalysisResult(
        assignment_id=assignment.id,
        plagiarism_score=plagiarism_score,
        flagged_sections=flagged_sections,
        suggested_sources=relevant_sources,
        research_suggestions=ai_data.get("research_suggestions") if ai_data else "Failed to generate suggestions",
        citation_recommendations=ai_data.get("citation_recommendations") if ai_data else "Failed to generate citations",
        confidence_score=confidence
    )
    db.add(analysis)
    db.commit()

    # 8. Optional: Trigger n8n for additional workflows
    analysis_data = {
        "plagiarism_score": plagiarism_score,
        "research_suggestions": ai_data.get("research_suggestions") if ai_data else "Failed",
        "citation_recommendations": ai_data.get("citation_recommendations") if ai_data else "Failed"
    }
    await rag_service.trigger_n8n(assignment.id, current_user.id, current_user.email, text, analysis_data)

    return {"analysis_id": analysis.id, "assignment_id": assignment.id}

@app.get("/analysis/{id}", response_model=schemas.AnalysisResult)
def get_analysis(
    id: int, 
    db: Session = Depends(database.get_db),
    current_user: models.Student = Depends(auth.get_current_user)
):
    analysis = db.query(models.AnalysisResult).filter(models.AnalysisResult.id == id).first()
    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis result not found")
    
    # Check ownership
    assignment = db.query(models.Assignment).filter(models.Assignment.id == analysis.assignment_id).first()
    if assignment.student_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized to access this analysis")
    
    return analysis

@app.get("/sources", response_model=List[schemas.AcademicSource])
def get_sources(
    db: Session = Depends(database.get_db),
    current_user: models.Student = Depends(auth.get_current_user)
):
    return db.query(models.AcademicSource).all()

@app.get("/")
def root():
    return {"message": "Academic Assignment Helper API is running"}

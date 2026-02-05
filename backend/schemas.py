from pydantic import BaseModel, EmailStr
from typing import Optional, List, Any
from datetime import datetime

class Token(BaseModel):
    access_token: str
    token_type: str

class StudentBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None
    student_id: Optional[str] = None

class StudentCreate(StudentBase):
    password: str

class Student(StudentBase):
    id: int
    created_at: datetime

    class Config:
        from_attributes = True

class AssignmentBase(BaseModel):
    filename: str
    topic: Optional[str] = None
    academic_level: Optional[str] = None
    word_count: Optional[int] = None

class Assignment(AssignmentBase):
    id: int
    student_id: int
    uploaded_at: datetime

    class Config:
        from_attributes = True

class AnalysisResultBase(BaseModel):
    plagiarism_score: float
    flagged_sections: List[Any]
    suggested_sources: List[Any]
    research_suggestions: str
    citation_recommendations: str
    confidence_score: float

class AnalysisResult(AnalysisResultBase):
    id: int
    assignment_id: int
    analyzed_at: datetime

    class Config:
        from_attributes = True

class AcademicSourceBase(BaseModel):
    title: str
    abstract: str
    full_text: str

class AcademicSource(AcademicSourceBase):
    id: int

    class Config:
        from_attributes = True

#  Academic Assignment Helper & Plagiarism Detector (RAG-Powered)

A high-performance, cost-effective academic assistant built with **FastAPI**, **pgvector**, **Groq (Llama 3)**, and **Hugging Face Inference API**. This project demonstrates a production-ready Retrieval-Augmented Generation (RAG) pipeline designed to help students improve their research and identify potential plagiarism.

---

## Design Decisions: Groq & Hugging Face Instead of OpenAI

This system is built on a cost-efficient and high-performance AI stack optimized for real-world academic workloads.

- **Cost Efficiency**: Groq and Hugging Face provide strong performance without high per-token costs, making the system suitable for continuous use.
- **Low Latency (Groq)**: Groq’s LPU architecture enables near-real-time inference, reaching hundreds of tokens per second.
- **Modularity & Vendor Independence**: Embeddings and generation are decoupled, allowing models to be swapped without architectural changes.

Although OpenAI models can be integrated with minimal effort, this architecture prioritizes long-term cost control and flexibility.


##  Architecture: RAG Pipeline
The system implements a modern Retrieval-Augmented Generation (RAG) pattern:

1. **Ingestion**: Academic papers are chunked and transformed into 384-dimensional vectors using the `all-MiniLM-L6-v2` model via **Hugging Face** (high-quota, development-friendly).
2. **Storage**: Vectors are stored in **PostgreSQL** using the `pgvector` extension for high-performance similarity search.
3. **Retrieval**: When an assignment is uploaded, its text is converted into a vector, and a **cosine similarity** search retrieves the top-k (k=5) most relevant academic sources.
4. **Generation**: The assignment text and retrieved context are passed to **Groq (Llama-3.3-70B)** to generate research suggestions and citation recommendations.

##  AI Prompting Strategy
The system uses a **System-Instruction & Structured-JSON** prompting strategy:
- **System Role**: Defined as an "Academic Research Assistant" to ensure formal tone and factual accuracy.
- **Context Injection**: Retrieved academic snippets are injected into the prompt to ground the LLM's response, reducing hallucinations.
- **Output Enforcement**: Uses Groq's `json_object` mode to guarantee that the output can be parsed directly into the database without manual cleanup.

---

##  Security Implementation
- **JWT Authentication**: Secure stateless authentication using JSON Web Tokens.
- **Role-Based Access Control (RBAC)**: JWTs include a `role: "student"` claim, ensuring that only authenticated students can upload files and access analysis reports.
- **Bcrypt Hashing**: Passwords are never stored in plain text; they are hashed using the industry-standard Bcrypt algorithm.
- **Data Isolation**: Students can only access their own assignment analyses (`GET /analysis/{id}`), preventing unauthorized data access.
- **File Security**: Strict enforcement of file extensions (.pdf, .docx) and text extraction handling to prevent malicious script execution.

---

##  Database Schema Reasoning
- **pgvector**: Chosen for its seamless integration with PostgreSQL, allowing us to perform relational queries (joining student data) and vector searches (plagiarism) in a single database transaction. This eliminates the need for a separate vector database (like Pinecone) and reduces infrastructure complexity.
- **Normalized Tables**:
    - `students`: Centralized user identity and secure credential storage.
    - `assignments`: Tracks file metadata, original extracted text, and upload timestamps.
    - `analysis_results`: Stores the AI-generated insights, research suggestions, and plagiarism scores.
    - `academic_sources`: The "knowledge base" for the RAG engine, containing pre-indexed academic papers.

---

##  n8n Automation & Notifications
The backend triggers a sophisticated **n8n workflow** to handle asynchronous notifications and reporting:
- **Direct Webhook Integration**: FastAPI triggers the workflow immediately after analysis is complete.
- **Automated Email Summaries**: Students receive a professional HTML email via **SMTP** containing their plagiarism score and research suggestions.
- **Instructor Slack Alerts**: If the system detects a high plagiarism score (>85%), it automatically sends a detailed alert to the `#just`(which I created for test only) Slack channel.
- **Bulletproof Variable Resolution**: Uses absolute node referencing in n8n to ensure 100% reliability in data delivery.

---

##  Tech Stack
- **Backend**: FastAPI (Python 3.11)
- **Database**: PostgreSQL + pgvector
- **LLM**: Groq (Llama-3.3-70b-versatile)
- **Embeddings**: Hugging Face Inference API (`all-MiniLM-L6-v2`)
- **Workflow**: n8n (Automation Orchestrator)
- **Containerization**: Docker & Docker Compose

---

## Getting Started

### Prerequisites
- Docker & Docker Compose
- Groq API key
- Hugging Face API token

### Environment Setup
```bash
cp .env.example .env
```

### Sample Test Data

A sample academic document is provided in: data/The_Future_of_RAG_in_Universities.pdf


**Launch the Environment**:
   ```bash
   docker-compose up -d
   ```


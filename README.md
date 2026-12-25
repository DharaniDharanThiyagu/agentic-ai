# Enterprise Agentic AI Knowledge & Automation Platform

A production-grade, multi-agent AI platform built with **FastAPI**, **LangGraph**, **PostgreSQL + pgvector**, **Hugging Face embeddings**, **Redis**, **RabbitMQ**, and **React + TypeScript**.

Designed as a modular monolith that progressively extracts compute-heavy components (`embedding-service`, async `worker`) into standalone Dockerized services.

## Key Features
- **Hybrid RAG Pipeline:** Combines PostgreSQL full-text search (`tsvector` + GIN) and `pgvector` HNSW cosine similarity merged via **Reciprocal Rank Fusion (RRF)** with inline `[1]` source citations.
- **Multi-Agent Orchestration (LangGraph):**
  - **Guardrail Node:** Deterministic PII redaction (email, phone, SSN, credit card) + layered prompt-injection detection (regex + optional `meta-llama/llama-prompt-guard-2-86m`).
  - **Supervisor Node:** Structured-output routing (`with_structured_output`) across `rag_worker`, `sql_worker` (strict read-only SQL), and `summary_worker`.
  - **Validation Node:** Checks grounding/clarity with a bounded retry cap (`revision_count <= 1`).
- **Async Event-Driven Ingestion:** Document uploads (PDF, DOCX, TXT, MD) publish to **RabbitMQ** with **idempotent chunking** and a **Dead-Letter Queue (DLQ)** so HTTP returns `202 Accepted` immediately.
- **Real-Time Streaming & HITL:** WebSocket streaming (`astream` updates) for live agent step visualization + LangGraph `interrupt()` / `Command(resume=...)` human-in-the-loop approval flows.
- **Durable State & Observability:** `AsyncPostgresSaver` checkpointing, **Redis** response caching, **LangSmith** tracing/evaluations, **Prometheus** `/metrics`, and `X-Request-ID` correlation headers.

## Architecture
```text
React + TypeScript (:3000) ──► Nginx API Gateway (:8080)
                                    │
                                    ▼
                        FastAPI Core API (:8000)
                        ├── Guardrails & PII Masking
                        ├── LangGraph Supervisor & HITL
                        └── Hybrid RAG (RRF)
                                    │
         ┌──────────────────────────┼──────────────────────────┐
         ▼                          ▼                          ▼
PostgreSQL + pgvector         Redis (:6379)            RabbitMQ (:5672)
(HNSW + GIN + Checkpoints)    (Cache / Rate Limit)     (Ingestion + DLQ)
                                                               │
                                                               ▼
                                                    Background Worker
                                                               │
                                                               ▼
                                                    Embedding Service (:8001)
                                                    (BAAI/bge-small-en-v1.5)
```

## Tech Stack
- **Frontend:** React, TypeScript, Vite, Tailwind CSS, Axios, TanStack React Query, WebSockets
- **Backend:** Python 3.11+, FastAPI, Pydantic, SQLAlchemy 2.0 (Async), Alembic, `httpx`
- **AI / Agents:** LangChain, LangGraph, LangSmith, Hugging Face (`sentence-transformers`), `openai/gpt-oss-120b`
- **Infra & Ops:** PostgreSQL 16 (`pgvector`), Redis 7, RabbitMQ 3, Docker Compose, Nginx, Prometheus, GitHub Actions, Pytest

## Quick Start (Docker Compose)
1. Clone the repository and copy environment variables:
   ```bash
   cp .env.example .env
   ```
2. Add your `LLM_API_KEY` and optional `LANGSMITH_API_KEY` to `.env`.
3. Launch all 7 services:
   ```bash
   docker compose -f infra/docker-compose.yml up --build -d
   docker exec -it agentic_ai_api alembic upgrade head
   ```
4. Access the platform:
   - **Frontend UI:** `http://localhost:3000`
   - **API Swagger Docs:** `http://localhost:8000/docs`
   - **Embedding Service:** `http://localhost:8001/health`
   - **RabbitMQ Management:** `http://localhost:15672` (`guest` / `guest`)
   - **Prometheus Metrics:** `http://localhost:8000/metrics`

## Running Tests
```bash
cd backend
pytest -v
```

## Engineering Highlights
- **Zero-downtime safety:** Database-enforced read-only validation on `sql_worker` (`SELECT`-only, DDL regex block, statement cap, `LIMIT 50`).
- **CI/CD:** GitHub Actions runs `pytest`, TypeScript compilation (`tsc --noEmit`), Vite build, and full Docker Compose image builds on every push.
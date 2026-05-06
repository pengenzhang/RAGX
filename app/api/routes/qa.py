from __future__ import annotations
from fastapi import APIRouter, HTTPException

from app.models.schemas import AskRequest, AskResponse, QALogListResponse, QAMetricsResponse
from app.services.dependencies import qa_metrics_service, qa_service, repository

router = APIRouter()


@router.post("/ask", response_model=AskResponse)
def ask_question(payload: AskRequest) -> AskResponse:
    doc_ids = payload.doc_ids

    if payload.mode == "single":
        if not doc_ids:
            raise HTTPException(status_code=422, detail="single 模式需要指定一个 doc_id。")
        doc_id = doc_ids[0]
        document = repository.get_document(doc_id)
        if not document:
            raise HTTPException(status_code=404, detail="Document not found.")
        if document.status != "indexed":
            raise HTTPException(status_code=409, detail="Document is not ready for question answering.")
    elif payload.mode == "multi":
        if not doc_ids:
            raise HTTPException(status_code=422, detail="multi 模式需要至少指定一个 doc_id。")
        for did in doc_ids:
            document = repository.get_document(did)
            if not document:
                raise HTTPException(status_code=404, detail=f"Document {did} not found.")
            if document.status != "indexed":
                raise HTTPException(status_code=409, detail=f"Document {did} is not ready.")

    return qa_service.answer_question(payload.mode, doc_ids, payload.question)


@router.get("/logs", response_model=QALogListResponse)
def list_qa_logs(limit: int = 50) -> QALogListResponse:
    logs = repository.list_qa_logs(limit=max(1, min(limit, 500)))
    return QALogListResponse(items=logs, total=len(logs))


@router.get("/metrics", response_model=QAMetricsResponse)
def get_qa_metrics() -> QAMetricsResponse:
    logs = repository.list_qa_logs(limit=None)
    return qa_metrics_service.build_metrics(logs)

from __future__ import annotations
from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.models.schemas import DocumentDetailResponse, DocumentListResponse, DocumentSummary, UploadResponse
from app.services.dependencies import ingestion_service, repository

router = APIRouter()

# 这里显式限制支持的格式，避免无法解析的文件进入后续入库链路产生脏数据。
SUPPORTED_UPLOAD_SUFFIXES = {".pdf", ".txt", ".md", ".docx"}


@router.get("", response_model=DocumentListResponse)
def list_documents() -> DocumentListResponse:
    # 列表接口只返回摘要信息，不返回所有 chunk 文本，避免响应过大。
    documents = [
        DocumentSummary(
            doc_id=document.doc_id,
            file_name=document.file_name,
            status=document.status,
            page_count=document.page_count,
            chunk_count=document.chunk_count,
            source_type=document.source_type,
        )
        for document in repository.list_documents()
    ]
    return DocumentListResponse(items=documents)


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(file: UploadFile = File(...)) -> UploadResponse:
    # 上传接口只做轻量校验，真正的解析、chunk、索引构建交给 IngestionService。
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing file name.")

    suffix = f".{file.filename.rsplit('.', 1)[-1].lower()}" if "." in file.filename else ""
    if suffix not in SUPPORTED_UPLOAD_SUFFIXES:
        supported = ", ".join(sorted(SUPPORTED_UPLOAD_SUFFIXES))
        raise HTTPException(status_code=400, detail=f"Unsupported file format. Supported: {supported}")

    try:
        # ingest_upload 是文档入库主入口：保存文件 -> 解析 -> 清洗 -> chunk -> 写 metadata 和向量索引。
        document = await ingestion_service.ingest_upload(file)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return UploadResponse(
        doc_id=document.doc_id,
        status=document.status,
        file_name=document.file_name,
        source_type=document.source_type,
        page_count=document.page_count,
        chunk_count=document.chunk_count,
    )


@router.get("/{doc_id}", response_model=DocumentDetailResponse)
def get_document(doc_id: str) -> DocumentDetailResponse:
    # 详情接口通过 doc_id 查询文档 metadata；如果不存在，返回标准 404。
    document = repository.get_document(doc_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found.")

    # chunk_count 以当前持久化里的 chunk 数为准，避免文档记录和实际 chunk 文件不一致。
    chunks = repository.list_chunks(doc_id)
    return DocumentDetailResponse(
        doc_id=document.doc_id,
        file_name=document.file_name,
        status=document.status,
        page_count=document.page_count,
        chunk_count=len(chunks),
        source_type=document.source_type,
    )

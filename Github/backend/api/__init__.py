from fastapi import APIRouter, HTTPException, BackgroundTasks, Depends, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from pathlib import Path
import structlog
import time
import httpx
import fitz
import os
import re
from datetime import datetime

from core.database import get_db, async_session_maker
from core.security import encryption_service
from core.config import settings
from schemas import (
    ModelConfigCreate, ModelConfigResponse, ModelConfigUpdate,
    ModelConfigTest, ModelConfigTestResponse,
    ConversationCreate, ConversationResponse, ConversationUpdate, ConversationDetail,
    DocumentResponse, MessageResponse, ChatRequest, ChatResponse, ChatStreamChunk,
    ProcessingJobResponse, ProcessingStats, UploadResponse, ErrorResponse,
    ProviderType, EmbeddingProviderType
)
from repositories import (
    ModelConfigRepository, ConversationRepository, DocumentRepository,
    MessageRepository, ProcessingJobRepository, DocumentChunkRepository
)

logger = structlog.get_logger(__name__)

router = APIRouter()

UPLOAD_DIR = Path("data/uploads")
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

CHUNK_SIZE = 800
CHUNK_OVERLAP = 100


def extract_name(text: str) -> str:
    text = text.strip()
    
    patterns = [
        r'(?:me\s+chame\s+de|pode\s+me\s+chamar\s+de|chamo[-\s]me\s+de|sou\s+o|sou\s+a|meu\s+nome\s+(?:é|e)|meu\s+apelido\s+(?:é|e))\s+(.+?)(?:\s*[!.,;]?\s*$)',
        r'^(?:meu\s+nome\s+(?:é|e)|chamo[-\s]me\s+de)\s+(.+?)(?:\s*[!.,;]?\s*$)',
        r'^(?:ola|olá|oi|bom\s+dia|boa\s+tarde|boa\s+noite)[!,.\s]*(.+?)(?:\s*[!.,;]?\s*$)',
        r'^([A-ZÁÉÍÓÚÀÈÌÒÛÃÕÂÊÎÔÛÇ][a-záéíóúàèìòûãõâêîôûç]+(?:\s+[A-ZÁÉÍÓÚÀÈÌÒÛÃÕÂÊÎÔÛÇ][a-záéíóúàèìòûãõâêîôûç]+)*)',
    ]
    
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            name = match.group(1).strip()
            name = re.sub(r'[!.,;?]+$', '', name).strip()
            if len(name) >= 2 and len(name) <= 50:
                return name
    
    return text


CHUNK_SIZE = 800
CHUNK_OVERLAP = 100


def format_api_error(status_code: int, provider: str) -> str:
    friendly = {
        400: "Requisição inválida. Verifique a configuração do modelo.",
        401: "Chave API inválida ou expirada. Verifique suas credenciais.",
        403: "Acesso negado. Sua chave API não tem permissão para este modelo.",
        429: "API indisponível no momento. Tente novamente mais tarde ou troque o modelo da conversa.",
        500: f"Erro interno do servidor {provider}. Tente novamente mais tarde.",
        502: f"Serviço {provider} temporariamente indisponível. Tente novamente.",
        503: f"Serviço {provider} em manutenção. Tente novamente mais tarde.",
    }
    if status_code in friendly:
        return friendly[status_code]
    if 400 <= status_code < 500:
        return "API indisponível no momento. Tente novamente mais tarde ou troque o modelo da conversa."
    if status_code >= 500:
        return f"Erro no servidor {provider}. Tente novamente mais tarde."
    return f"Erro ao comunicar com a API ({status_code})."


class ServiceFactory:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.model_config_repo = ModelConfigRepository(db)
        self.conversation_repo = ConversationRepository(db)
        self.document_repo = DocumentRepository(db)
        self.message_repo = MessageRepository(db)
        self.processing_job_repo = ProcessingJobRepository(db)
        self.chunk_repo = DocumentChunkRepository(db)


async def get_service_factory(db: AsyncSession = Depends(get_db)):
    return ServiceFactory(db)


def split_text_into_chunks(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    sentences = re.split(r'(?<=[.!?])\s+', text)
    chunks = []
    current_chunk = ""
    
    for sentence in sentences:
        if len(current_chunk) + len(sentence) > chunk_size and current_chunk:
            chunks.append(current_chunk.strip())
            words = current_chunk.split()
            overlap_words = words[-overlap // 5:] if len(words) > overlap // 5 else []
            current_chunk = " ".join(overlap_words) + " " + sentence
        else:
            current_chunk += " " + sentence if current_chunk else sentence
    
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks if chunks else [text[:chunk_size]]


async def process_document_background(conversation_id: int, document_id: int, file_path: str):
    async with async_session_maker() as db:
        repo = DocumentChunkRepository(db)
        doc_repo = DocumentRepository(db)
        conv_repo = ConversationRepository(db)
        job_repo = ProcessingJobRepository(db)
        
        job = await job_repo.create({
            "conversation_id": conversation_id,
            "status": "processing",
            "current_step": "upload",
            "total_steps": 5,
            "completed_steps": 0,
            "progress": 0.0,
        })
        await db.commit()
        
        try:
            await job_repo.update(job.id, {"current_step": "ocr", "completed_steps": 1, "progress": 0.2})
            await db.commit()
            
            pdf_document = fitz.open(file_path)
            total_pages = pdf_document.page_count
            full_text = ""
            page_texts = []
            
            for page_num in range(total_pages):
                page = pdf_document.load_page(page_num)
                page_text = page.get_text()
                page_texts.append(page_text)
                full_text += page_text + "\n"
            
            pdf_document.close()
            total_chars = len(full_text)
            
            await job_repo.update(job.id, {"current_step": "chunking", "completed_steps": 2, "progress": 0.4})
            await db.commit()
            
            chunks = split_text_into_chunks(full_text)
            
            chunks_data = []
            char_pos = 0
            for i, chunk_text in enumerate(chunks):
                page_num = 1
                for p_idx, p_text in enumerate(page_texts):
                    if chunk_text[:50] in p_text:
                        page_num = p_idx + 1
                        break
                
                chunks_data.append({
                    "document_id": document_id,
                    "conversation_id": conversation_id,
                    "chunk_index": i,
                    "content": chunk_text,
                    "page_number": page_num,
                    "char_start": char_pos,
                    "char_end": char_pos + len(chunk_text),
                })
                char_pos += len(chunk_text)
            
            await repo.create_many(chunks_data)
            
            await job_repo.update(job.id, {"current_step": "indexing", "completed_steps": 3, "progress": 0.7})
            await db.commit()
            
            await doc_repo.update(document_id, {
                "page_count": total_pages,
                "char_count": total_chars,
                "chunk_count": len(chunks),
                "processing_status": "completed",
            })
            
            stats = await repo.count_by_conversation(conversation_id)
            await conv_repo.update(conversation_id, {
                "total_pages": total_pages,
                "total_chars": total_chars,
                "chunk_count": stats,
                "status": "completed",
            })
            
            await job_repo.update(job.id, {
                "current_step": "done",
                "completed_steps": 5,
                "progress": 1.0,
                "status": "completed",
                "completed_at": datetime.utcnow(),
            })
            await db.commit()
            
            logger.info("Documento processado", doc_id=document_id, pages=total_pages, chunks=len(chunks), chars=total_chars)
        
        except Exception as e:
            logger.error("Erro ao processar documento", doc_id=document_id, error=str(e), exc_info=True)
            error_msg = "Erro ao processar o documento"
            if "FileNotFoundError" in type(e).__name__:
                error_msg = "Arquivo não encontrado no servidor"
            elif "fitz" in type(e).__name__.lower() or "mupdf" in str(e).lower():
                error_msg = "Erro ao ler o PDF. O arquivo pode estar corrompido ou protegido"
            elif "sqlite" in str(e).lower():
                error_msg = "Erro ao salvar no banco de dados"
            elif "memory" in str(e).lower():
                error_msg = "Memória insuficiente para processar o documento"
            
            await doc_repo.update(document_id, {
                "processing_status": "failed",
                "processing_error": f"{error_msg}: {str(e)[:300]}",
            })
            await job_repo.update(job.id, {
                "status": "failed",
                "error": error_msg,
                "completed_at": datetime.utcnow(),
            })
            await db.commit()


@router.get("/", tags=["Health Check"])
async def health_check():
    return {"status": "ok", "version": "1.0.0"}


# ===== PROVIDER MODELS =====

ANTHROPIC_MODELS = [
    "claude-opus-4-20250514",
    "claude-sonnet-4-20250514",
    "claude-3-5-sonnet-20241022",
    "claude-3-5-haiku-20241022",
    "claude-3-haiku-20240307",
    "claude-3-opus-20240229",
    "claude-3-sonnet-20240229",
]

GEMINI_FREE_MODELS = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.5-flash",
    "gemini-2.5-pro",
    "gemini-1.5-flash",
    "gemini-1.5-pro",
]


@router.get("/providers/{provider}/models", tags=["Providers"])
async def list_provider_models(
    provider: str,
    api_key: str,
    base_url: Optional[str] = None,
):
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            if provider == "gemini":
                resp = await client.get(
                    f"https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": api_key},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw = [m.get("name", "").replace("models/", "") for m in data.get("models", [])]
                    
                    free_models = [m for m in raw if m in GEMINI_FREE_MODELS]
                    
                    if not free_models:
                        free_models = [m for m in GEMINI_FREE_MODELS if m in raw]
                    
                    if not free_models:
                        free_models = GEMINI_FREE_MODELS[:3]
                    
                    free_models = sorted(set(free_models))
                    return {"models": free_models, "single_model": len(free_models) == 1}
                else:
                    return {"models": GEMINI_FREE_MODELS[:3], "single_model": False, "error": f"HTTP {resp.status_code}"}

            elif provider == "anthropic":
                return {"models": ANTHROPIC_MODELS, "single_model": len(ANTHROPIC_MODELS) == 1}

            else:
                base_urls = {
                    "openai": "https://api.openai.com/v1",
                    "groq": "https://api.groq.com/openai/v1",
                    "deepseek": "https://api.deepseek.com/v1",
                    "mistral": "https://api.mistral.ai/v1",
                    "openrouter": "https://openrouter.ai/api/v1",
                    "openai_compatible": (base_url or "").rstrip("/"),
                }
                base_url = base_urls.get(provider)
                if not base_url:
                    return {"models": [], "single_model": False, "error": f"Provedor '{provider}' não suportado"}

                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                if resp.status_code == 200:
                    data = resp.json()
                    models = [m.get("id", "") for m in data.get("data", [])]
                    models = [m for m in models if m]
                    return {"models": sorted(models), "single_model": len(models) == 1}
                else:
                    error_detail = ""
                    try:
                        err = resp.json()
                        error_detail = err.get("error", {}).get("message", "")[:200]
                    except Exception:
                        error_detail = resp.text[:200]
                    logger.error("Erro ao listar modelos", provider=provider, status=resp.status_code, detail=error_detail)
                    return {"models": [], "single_model": False, "error": format_api_error(resp.status_code, provider)}

    except httpx.ConnectTimeout:
        logger.error("Timeout ao listar modelos", provider=provider)
        return {"models": [], "single_model": False, "error": "Tempo limite excedido. Verifique sua conexão com a internet."}
    except httpx.ConnectError as e:
        logger.error("Erro de conexão ao listar modelos", provider=provider, error=str(e))
        return {"models": [], "single_model": False, "error": f"Não foi possível conectar ao servidor do {provider}. Verifique sua conexão."}
    except Exception as e:
        logger.error("Erro inesperado ao listar modelos", provider=provider, error=str(e))
        return {"models": [], "single_model": False, "error": f"Erro inesperado: {str(e)[:150]}"}


# ===== MODEL CONFIGS =====

@router.post("/model-configs", response_model=ModelConfigResponse, status_code=201, tags=["Model Configs"])
async def create_model_config(
    config: ModelConfigCreate,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    logger.info("Criando configuração de modelo", name=config.name)
    
    encrypted_api_key = encryption_service.encrypt(config.api_key)
    
    config_data = config.dict()
    config_data["api_key_encrypted"] = encrypted_api_key
    del config_data["api_key"]
    
    if config.is_default:
        await service_factory.model_config_repo.update_all_default()
    
    model_config = await service_factory.model_config_repo.create(config_data)
    
    logger.info("Configuração de modelo criada com sucesso", id=model_config.id)
    return model_config


@router.get("/model-configs", response_model=List[ModelConfigResponse], tags=["Model Configs"])
async def list_model_configs(
    active_only: bool = False,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    configs = await service_factory.model_config_repo.get_all(active_only=active_only)
    return configs


@router.get("/model-configs/{id}", response_model=ModelConfigResponse, tags=["Model Configs"])
async def get_model_config(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    config = await service_factory.model_config_repo.get_by_id(id)
    if not config:
        raise HTTPException(status_code=404, detail="Configuração não encontrada")
    
    response = ModelConfigResponse.from_orm(config)
    response.api_key = encryption_service.decrypt(config.api_key_encrypted)
    
    return response


@router.put("/model-configs/{id}", response_model=ModelConfigResponse, tags=["Model Configs"])
async def update_model_config(
    id: int,
    config_update: ModelConfigUpdate,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    config_data = config_update.dict(exclude_unset=True)
    
    if "api_key" in config_data:
        if config_data["api_key"]:
            config_data["api_key_encrypted"] = encryption_service.encrypt(config_data.pop("api_key"))
        else:
            del config_data["api_key"]
    
    if config_data.get("is_default"):
        await service_factory.model_config_repo.update_all_default()
    
    config = await service_factory.model_config_repo.update(id, config_data)
    if not config:
        raise HTTPException(status_code=404, detail="Configuração não encontrada")
    return config


@router.delete("/model-configs/{id}", status_code=204, tags=["Model Configs"])
async def delete_model_config(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    success = await service_factory.model_config_repo.delete(id)
    if not success:
        raise HTTPException(status_code=404, detail="Configuração não encontrada")


@router.post("/model-configs/test", response_model=ModelConfigTestResponse, tags=["Model Configs"])
async def test_model_config_raw(config: ModelConfigTest):
    start_time = time.time()
    
    base_urls = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com/v1",
        "groq": "https://api.groq.com/openai/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "mistral": "https://api.mistral.ai/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta",
        "openrouter": "https://openrouter.ai/api/v1",
        "openai_compatible": (config.base_url or "").rstrip("/"),
    }
    
    base_url = base_urls.get(config.provider)
    if not base_url:
        return ModelConfigTestResponse(
            success=False,
            message=f"Provedor '{config.provider}' não suportado para teste",
            latency=0.0,
        )
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if config.provider == "anthropic":
                resp = await client.post(
                    f"{base_url}/messages",
                    headers={
                        "x-api-key": config.api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": config.model_name,
                        "max_tokens": 5,
                        "messages": [{"role": "user", "content": "Hi"}],
                    },
                )
            elif config.provider == "gemini":
                resp = await client.get(
                    f"{base_url}/models?key={config.api_key}",
                )
            else:
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {config.api_key}"},
                )
            
            latency = time.time() - start_time
            
            if resp.status_code == 200:
                data = resp.json()
                models = []
                if config.provider == "gemini":
                    raw = [m.get("name", "").replace("models/", "") for m in data.get("models", [])]
                    models = [m for m in raw if m in GEMINI_FREE_MODELS][:5]
                elif "data" in data:
                    models = [m.get("id", "") for m in data.get("data", [])[:5]]
                
                model_list = ", ".join(models) if models else "Conexão OK"
                return ModelConfigTestResponse(
                    success=True,
                    message=f"Conexão válida ({config.provider}). Modelos: {model_list}",
                    latency=latency,
                )
            else:
                error_detail = ""
                try:
                    err = resp.json()
                    error_detail = err.get("error", {}).get("message", "")[:200]
                except Exception:
                    error_detail = resp.text[:200]
                logger.error("Erro no teste de API", provider=config.provider, status=resp.status_code, detail=error_detail)
                return ModelConfigTestResponse(
                    success=False,
                    message=format_api_error(resp.status_code, config.provider) + (f"\n{error_detail}" if error_detail else ""),
                    latency=latency,
                )
    
    except httpx.ConnectTimeout:
        logger.error("Timeout no teste de API", provider=config.provider)
        return ModelConfigTestResponse(
            success=False,
            message="Tempo limite excedido. Verifique sua conexão com a internet.",
            latency=30.0,
        )
    except httpx.ConnectError as e:
        logger.error("Erro de conexão no teste", provider=config.provider, error=str(e))
        return ModelConfigTestResponse(
            success=False,
            message=f"Não foi possível conectar ao servidor do {config.provider}. Verifique sua conexão.",
            latency=time.time() - start_time,
        )
    except Exception as e:
        logger.error("Erro inesperado no teste", provider=config.provider, error=str(e))
        return ModelConfigTestResponse(
            success=False,
            message=f"Erro inesperado: {str(e)[:150]}",
            latency=time.time() - start_time,
        )


@router.post("/model-configs/{id}/test", response_model=ModelConfigTestResponse, tags=["Model Configs"])
async def test_model_config(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    model_config = await service_factory.model_config_repo.get_by_id(id)
    if not model_config:
        raise HTTPException(status_code=404, detail="Configuração não encontrada")
    
    api_key = encryption_service.decrypt(model_config.api_key_encrypted)
    provider = model_config.provider
    
    base_urls = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com/v1",
        "groq": "https://api.groq.com/openai/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "mistral": "https://api.mistral.ai/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta",
        "openrouter": "https://openrouter.ai/api/v1",
        "openai_compatible": (model_config.base_url or "").rstrip("/"),
    }
    
    base_url = base_urls.get(provider)
    if not base_url:
        return ModelConfigTestResponse(
            success=False,
            message=f"Provedor '{provider}' não suportado para teste",
            latency=0.0,
        )
    
    start_time = time.time()
    
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            if provider == "anthropic":
                resp = await client.post(
                    f"{base_url}/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": model_config.model_name,
                        "max_tokens": 5,
                        "messages": [{"role": "user", "content": "Hi"}],
                    },
                )
            elif provider == "gemini":
                resp = await client.get(
                    f"{base_url}/models?key={api_key}",
                )
            else:
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            
            latency = time.time() - start_time
            
            if resp.status_code == 200:
                data = resp.json()
                models = []
                if provider == "gemini":
                    raw = [m.get("name", "").replace("models/", "") for m in data.get("models", [])]
                    models = [m for m in raw if m in GEMINI_FREE_MODELS][:5]
                elif "data" in data:
                    models = [m.get("id", "") for m in data.get("data", [])[:5]]
                
                model_list = ", ".join(models) if models else "Conexão OK"
                return ModelConfigTestResponse(
                    success=True,
                    message=f"Conexão válida com {model_config.name} ({provider}). Modelos: {model_list}",
                    latency=latency,
                )
            else:
                error_detail = ""
                try:
                    err = resp.json()
                    error_detail = err.get("error", {}).get("message", "")[:200]
                except Exception:
                    error_detail = resp.text[:200]
                logger.error("Erro no teste de API", provider=provider, config_id=id, status=resp.status_code, detail=error_detail)
                return ModelConfigTestResponse(
                    success=False,
                    message=format_api_error(resp.status_code, provider) + (f"\n{error_detail}" if error_detail else ""),
                    latency=latency,
                )
    
    except httpx.ConnectTimeout:
        logger.error("Timeout no teste de API", provider=provider, config_id=id)
        return ModelConfigTestResponse(
            success=False,
            message="Tempo limite excedido. Verifique sua conexão com a internet.",
            latency=30.0,
        )
    except httpx.ConnectError as e:
        logger.error("Erro de conexão no teste", provider=provider, config_id=id, error=str(e))
        return ModelConfigTestResponse(
            success=False,
            message=f"Não foi possível conectar ao servidor do {provider}. Verifique sua conexão.",
            latency=time.time() - start_time,
        )
    except Exception as e:
        logger.error("Erro inesperado no teste", provider=provider, config_id=id, error=str(e))
        return ModelConfigTestResponse(
            success=False,
            message=f"Erro inesperado: {str(e)[:150]}",
            latency=time.time() - start_time,
        )


# ===== CONVERSATIONS =====

@router.post("/conversations", response_model=ConversationResponse, status_code=201, tags=["Conversations"])
async def create_conversation(
    conversation: ConversationCreate,
    background_tasks: BackgroundTasks,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    model_config = await service_factory.model_config_repo.get_by_id(conversation.model_config_id)
    if not model_config:
        raise HTTPException(status_code=404, detail="Configuração de modelo não encontrada")
    
    collection_name = f"conversation_{conversation.model_config_id}_{int(time.time())}"
    
    conversation_data = {
        "name": conversation.name,
        "collection_name": collection_name,
        "model_config_id": conversation.model_config_id,
        "embedding_model_used": model_config.embedding_model or "default",
        "status": "processing",
        "pdf_count": len(conversation.pdf_files) if conversation.pdf_files else 0,
    }
    
    conv = await service_factory.conversation_repo.create(conversation_data)
    return conv


@router.get("/conversations", response_model=List[ConversationResponse], tags=["Conversations"])
async def list_conversations(
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversations = await service_factory.conversation_repo.get_all()
    return conversations


@router.get("/conversations/{id}", response_model=ConversationDetail, tags=["Conversations"])
async def get_conversation(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.get_with_details(id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return conversation


@router.put("/conversations/{id}", response_model=ConversationResponse, tags=["Conversations"])
async def update_conversation(
    id: int,
    conversation_update: ConversationUpdate,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.update(id, conversation_update.dict(exclude_unset=True))
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return conversation


@router.delete("/conversations/{id}", status_code=204, tags=["Conversations"])
async def delete_conversation(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    success = await service_factory.conversation_repo.delete(id)
    if not success:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")


@router.get("/conversations/{id}/processing-job", response_model=ProcessingJobResponse, tags=["Conversations"])
async def get_processing_job(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    job = await service_factory.processing_job_repo.get_by_conversation(id)
    if not job:
        raise HTTPException(status_code=404, detail="Job não encontrado")
    return job


@router.get("/conversations/{id}/stats", response_model=ProcessingStats, tags=["Conversations"])
async def get_conversation_stats(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.get_by_id(id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    
    return ProcessingStats(
        files_count=conversation.pdf_count,
        total_pages=conversation.total_pages,
        total_chars=conversation.total_chars,
        total_chunks=conversation.chunk_count,
        processing_time=conversation.processing_time,
        embedding_model=conversation.embedding_model_used,
        collection_name=conversation.collection_name,
    )


# ===== CHAT =====

@router.post("/conversations/{id}/chat", response_model=ChatResponse, tags=["Chat"])
async def chat(
    id: int,
    chat_request: ChatRequest,
    background_tasks: BackgroundTasks,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.get_by_id(id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    
    model_config = await service_factory.model_config_repo.get_by_id(conversation.model_config_id)
    if not model_config:
        raise HTTPException(status_code=404, detail="Configuração de modelo não encontrada")
    
    api_key = encryption_service.decrypt(model_config.api_key_encrypted)
    
    message_count = await service_factory.message_repo.get_count(id)
    user_msg = await service_factory.message_repo.create({
        "conversation_id": id,
        "role": "user",
        "content": chat_request.message,
        "sources": [],
        "model_used": model_config.model_name or model_config.provider,
        "tokens_used": len(chat_request.message.split()),
        "response_time": 0.0,
    })
    await service_factory.db.commit()
    
    if message_count == 0:
        user_name = extract_name(chat_request.message)
        
        docs = await service_factory.document_repo.get_by_conversation(id)
        doc_topics = ""
        if docs:
            doc_names = [d.original_filename.replace('.pdf', '') for d in docs[:3]]
            doc_topics = " sobre " + ", ".join(doc_names) if len(doc_names) > 1 else " sobre " + doc_names[0]
        
        assistant_content = f"Seja bem-vindo(a), {user_name}! Esse agente irá te ajudar a entender{doc_topics}. Você pode começar fazendo suas perguntas quando quiser. Fique à vontade."
        
        assistant_msg = await service_factory.message_repo.create({
            "conversation_id": id,
            "role": "assistant",
            "content": assistant_content,
            "sources": [],
            "confidence_score": 1.0,
            "model_used": model_config.model_name or model_config.provider,
            "tokens_used": len(assistant_content.split()),
            "response_time": 0.0,
        })
        await service_factory.db.commit()
        
        return ChatResponse(
            message=assistant_content,
            follow_up="",
            sources=[],
            confidence_score=1.0,
            model_used=model_config.model_name or model_config.provider,
            tokens_used=assistant_msg.tokens_used,
            response_time=0.0,
            response_delay=model_config.response_delay or 0,
        )
    
    relevant_chunks = await service_factory.chunk_repo.search_by_content(id, chat_request.message, limit=5)
    
    document_keywords = ['página', 'paginas', 'documento', 'pdf', 'capítulo', 'capitulo', 'seção', 'secao', 'tópico', 'topico', 'assunto', 'conteúdo', 'conteudo', 'texto', 'informação', 'informacao', 'dados', 'lista', 'tabela', 'gráfico', 'grafico', 'imagem', 'figura', 'exemplo', 'definição', 'definicao', 'conceito', 'regra', 'norma', 'lei', 'artigo', 'cláusula', 'clausula', 'parágrafo', 'paragrafo', 'alínea', 'alinea', 'inciso']
    
    is_document_question = any(kw in chat_request.message.lower() for kw in document_keywords)
    
    sources = []
    if relevant_chunks and is_document_question:
        for chunk in relevant_chunks:
            doc = await service_factory.document_repo.get_by_id(chunk.document_id)
            filename = doc.original_filename if doc else "documento"
            sources.append({
                "document_id": chunk.document_id,
                "filename": filename,
                "page_number": chunk.page_number,
                "chunk_id": chunk.id,
                "excerpt": chunk.content[:200],
            })
    
    first_message = await service_factory.message_repo.get_first_user_message(id)
    user_name = extract_name(first_message.content) if first_message else ""
    
    system_prompt = f"""Você é um assistente inteligente que responde perguntas com base nos documentos fornecidos.

INSTRUÇÕES OBRIGATÓRIAS:
1. Responda APENAS com a resposta da pergunta. NÃO inclua perguntas na sua resposta.
2. Seja direto, claro e objetivo. Respostas completas e úteis.
3. APÓS a resposta, gere UMA pergunta curta de follow-up em seção separada para continuar a conversa.
4. SE HOUVER UM NOME NA PRIMEIRA MENSAGEM DA CONVERSA, use-o para se referir ao usuário de forma personalizada."""
    
    if user_name:
        system_prompt += f"\n\nO usuário se chama {user_name}. Use esse nome de forma natural nas respostas quando apropriado."
    
    system_prompt += """

Formato obrigatório da resposta:
[RESPOSTA]
Sua resposta completa e direta aqui. Sem perguntas no final.

[FOLLOW_UP]
Uma pergunta curta e relevante para continuar a conversa..."""
    context_text = ""
    
    if relevant_chunks and is_document_question:
        context_parts = []
        for chunk in relevant_chunks:
            doc = await service_factory.document_repo.get_by_id(chunk.document_id)
            filename = doc.original_filename if doc else "documento"
            context_parts.append(f"[Fonte: {filename}, Página {chunk.page_number or '?'}]\n{chunk.content}")
        
        context_text = "\n\n---\n\n".join(context_parts)
        system_prompt += f"\n\nUse as seguintes informações dos documentos para responder:\n\n{context_text}"
    
    base_urls = {
        "openai": "https://api.openai.com/v1",
        "anthropic": "https://api.anthropic.com/v1",
        "groq": "https://api.groq.com/openai/v1",
        "deepseek": "https://api.deepseek.com/v1",
        "mistral": "https://api.mistral.ai/v1",
        "openrouter": "https://openrouter.ai/api/v1",
        "gemini": "https://generativelanguage.googleapis.com/v1beta",
        "openai_compatible": (model_config.base_url or "").rstrip("/"),
    }
    
    base_url = base_urls.get(model_config.provider)
    
    default_models = {
        "openai": "gpt-3.5-turbo",
        "anthropic": "claude-3-haiku-20240307",
        "groq": "llama-3.3-70b-versatile",
        "deepseek": "deepseek-chat",
        "mistral": "mistral-small-latest",
        "openrouter": "openai/gpt-3.5-turbo",
        "openai_compatible": "gpt-3.5-turbo",
        "gemini": "gemini-2.0-flash",
    }
    model_name = model_config.model_name or default_models.get(model_config.provider, "gpt-3.5-turbo")
    
    start_time = time.time()
    assistant_content = ""
    
    messages_for_api = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": chat_request.message},
    ]
    
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            if model_config.provider == "anthropic":
                system_msg = messages_for_api[0]["content"]
                user_msgs = [m for m in messages_for_api if m["role"] == "user"]
                resp = await client.post(
                    f"{base_url}/messages",
                    headers={
                        "x-api-key": api_key,
                        "anthropic-version": "2023-06-01",
                        "content-type": "application/json",
                    },
                    json={
                        "model": model_name,
                        "max_tokens": 1024,
                        "system": system_msg,
                        "messages": user_msgs,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    assistant_content = data.get("content", [{}])[0].get("text", "")
                else:
                    error_detail = ""
                    try:
                        err = resp.json()
                        error_detail = err.get("error", {}).get("message", "")[:200]
                    except Exception:
                        error_detail = resp.text[:200]
                    logger.error("Erro na API", provider="Anthropic", status=resp.status_code, detail=error_detail, model=model_name)
                    assistant_content = format_api_error(resp.status_code, "Anthropic")
                    if error_detail:
                        assistant_content += f"\n\nDetalhes: {error_detail}"

            elif model_config.provider == "gemini":
                contents = []
                for m in messages_for_api:
                    role = "user" if m["role"] in ("user", "system") else "model"
                    contents.append({"role": role, "parts": [{"text": m["content"]}]})
                
                resp = await client.post(
                    f"{base_url}/models/{model_name}:generateContent?key={api_key}",
                    headers={"Content-Type": "application/json"},
                    json={
                        "contents": contents,
                        "generationConfig": {
                            "maxOutputTokens": 1024,
                        },
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates:
                        parts = candidates[0].get("content", {}).get("parts", [])
                        assistant_content = parts[0].get("text", "") if parts else ""
                else:
                    error_detail = ""
                    try:
                        err = resp.json()
                        error_detail = err.get("error", {}).get("message", "")[:200]
                    except Exception:
                        error_detail = resp.text[:200]
                    logger.error("Erro na API", provider="Gemini", status=resp.status_code, detail=error_detail, model=model_name)
                    assistant_content = format_api_error(resp.status_code, "Gemini")
                    if error_detail:
                        assistant_content += f"\n\nDetalhes: {error_detail}"

            else:
                headers = {"Authorization": f"Bearer {api_key}"}
                if model_config.provider == "openrouter":
                    headers["HTTP-Referer"] = "http://localhost:8000"
                    headers["X-Title"] = "RAG Agent Studios"
                
                resp = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model_name,
                        "messages": messages_for_api,
                        "max_tokens": 1024,
                    },
                )
                if resp.status_code == 200:
                    data = resp.json()
                    assistant_content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                else:
                    error_detail = ""
                    try:
                        err = resp.json()
                        error_detail = err.get("error", {}).get("message", "")[:200]
                    except Exception:
                        error_detail = resp.text[:200]
                    logger.error("Erro na API", provider=model_config.provider, status=resp.status_code, detail=error_detail, model=model_name)
                    assistant_content = format_api_error(resp.status_code, model_config.provider)
                    if error_detail:
                        assistant_content += f"\n\nDetalhes: {error_detail}"
    
    except httpx.TimeoutException:
        assistant_content = "Tempo limite excedido. A API está demorando para responder. Tente novamente."
    except httpx.ConnectError:
        assistant_content = "API indisponível no momento. Verifique sua conexão com a internet."
    except Exception as e:
        logger.error("Erro inesperado no chat", error=str(e))
        assistant_content = "API indisponível no momento. Tente novamente mais tarde ou troque o modelo da conversa."
    
    if not assistant_content:
        assistant_content = "Não foi possível obter resposta do modelo."
    
    message = assistant_content
    follow_up = ""
    
    if "[RESPOSTA]" in assistant_content and "[FOLLOW_UP]" in assistant_content:
        try:
            parts = assistant_content.split("[FOLLOW_UP]")
            message = parts[0].replace("[RESPOSTA]", "").strip()
            follow_up = parts[1].strip()
        except Exception:
            pass
    elif "[FOLLOW_UP]" in assistant_content:
        try:
            parts = assistant_content.split("[FOLLOW_UP]")
            message = parts[0].strip()
            follow_up = parts[1].strip()
        except Exception:
            pass
    
    response_time = time.time() - start_time
    
    confidence = 0.6
    if relevant_chunks:
        confidence = min(0.6 + len(relevant_chunks) * 0.08, 0.95)
    
    assistant_msg = await service_factory.message_repo.create({
        "conversation_id": id,
        "role": "assistant",
        "content": message,
        "sources": sources,
        "confidence_score": confidence,
        "model_used": model_name,
        "tokens_used": len(message.split()),
        "response_time": response_time,
    })
    await service_factory.db.commit()
    
    return ChatResponse(
        message=message,
        follow_up=follow_up,
        sources=sources,
        confidence_score=confidence,
        model_used=model_name,
        tokens_used=assistant_msg.tokens_used,
        response_time=response_time,
        response_delay=model_config.response_delay or 0,
    )


@router.get("/conversations/{id}/messages", response_model=List[MessageResponse], tags=["Chat"])
async def get_messages(
    id: int,
    limit: int = 50,
    offset: int = 0,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    messages = await service_factory.message_repo.get_by_conversation(id, limit, offset)
    return messages


# ===== DOCUMENT UPLOAD & PROCESSING =====

@router.post("/conversations/{id}/upload", response_model=UploadResponse, tags=["Documents"])
async def upload_documents(
    id: int,
    background_tasks: BackgroundTasks,
    files: List[UploadFile] = File(...),
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.get_by_id(id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    
    conv_dir = UPLOAD_DIR / str(id)
    conv_dir.mkdir(parents=True, exist_ok=True)
    
    documents = []
    for upload_file in files:
        file_path = conv_dir / upload_file.filename
        content = await upload_file.read()
        
        with open(file_path, "wb") as f:
            f.write(content)
        
        file_size = len(content)
        
        document = await service_factory.document_repo.create({
            "conversation_id": id,
            "filename": upload_file.filename,
            "original_filename": upload_file.filename,
            "file_path": str(file_path),
            "file_size": file_size,
            "mime_type": upload_file.content_type or "application/pdf",
            "processing_status": "pending",
        })
        
        background_tasks.add_task(process_document_background, id, document.id, str(file_path))
        
        documents.append(document)
    
    await service_factory.conversation_repo.update(id, {
        "pdf_count": len(documents),
        "status": "processing",
    })
    await service_factory.db.commit()
    
    return UploadResponse(
        success=True,
        files=documents,
        message=f"{len(documents)} documentos enviados. Processamento iniciado."
    )


# ===== HISTORY =====

@router.get("/history", response_model=List[ConversationResponse], tags=["History"])
async def get_history(
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversations = await service_factory.conversation_repo.get_all()
    return conversations


@router.get("/history/stats", tags=["History"])
async def get_history_stats(
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversations = await service_factory.conversation_repo.get_all()
    
    total_pdfs = sum(c.pdf_count for c in conversations)
    total_chunks = sum(c.chunk_count for c in conversations)
    total_messages = 0
    
    for conv in conversations:
        msg_count = await service_factory.message_repo.get_count(conv.id)
        total_messages += msg_count
    
    return {
        "total_conversations": len(conversations),
        "total_pdfs": total_pdfs,
        "total_chunks": total_chunks,
        "total_messages": total_messages,
    }


@router.delete("/history/{id}", status_code=204, tags=["History"])
async def delete_history_entry(
    id: int,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    success = await service_factory.conversation_repo.delete(id)
    if not success:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")


@router.post("/history/{id}/reprocess", tags=["History"])
async def reprocess_history_entry(
    id: int,
    background_tasks: BackgroundTasks,
    service_factory: ServiceFactory = Depends(get_service_factory),
):
    conversation = await service_factory.conversation_repo.get_by_id(id)
    if not conversation:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    
    docs = await service_factory.document_repo.get_by_conversation(id)
    
    await service_factory.chunk_repo.delete_by_conversation(id)
    
    await service_factory.conversation_repo.update(id, {"status": "processing"})
    await service_factory.db.commit()
    
    for doc in docs:
        await service_factory.document_repo.update(doc.id, {
            "processing_status": "pending",
            "page_count": 0,
            "char_count": 0,
            "chunk_count": 0,
        })
        background_tasks.add_task(process_document_background, id, doc.id, doc.file_path)
    
    return {"status": "processing", "message": f"Reprocessamento de {len(docs)} documentos iniciado"}

from pydantic import BaseModel, Field, HttpUrl
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class ProviderType(str, Enum):
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    GROQ = "groq"
    DEEPSEEK = "deepseek"
    MISTRAL = "mistral"
    OPENROUTER = "openrouter"
    OPENAI_COMPATIBLE = "openai_compatible"


class EmbeddingProviderType(str, Enum):
    VOYAGEAI = "voyageai"
    OPENAI = "openai"
    BGE_LOCAL = "bge_local"


class ModelConfigBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    provider: ProviderType
    api_key: str = Field(..., min_length=1)
    model_name: str = Field(default="", max_length=100)
    embedding_model: str = Field(default="", max_length=100)
    embedding_provider: EmbeddingProviderType = EmbeddingProviderType.BGE_LOCAL
    base_url: Optional[str] = Field(default=None, max_length=500)
    is_default: bool = False
    response_delay: int = Field(default=1000, ge=0)


class ModelConfigCreate(ModelConfigBase):
    pass


class ModelConfigUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    api_key: Optional[str] = None
    model_name: Optional[str] = Field(default=None, max_length=100)
    embedding_model: Optional[str] = Field(default=None, max_length=100)
    embedding_provider: Optional[EmbeddingProviderType] = None
    base_url: Optional[str] = Field(default=None, max_length=500)
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None
    response_delay: Optional[int] = Field(default=None, ge=0)


class ModelConfigResponse(BaseModel):
    id: int
    name: str
    provider: ProviderType
    api_key: Optional[str] = None
    model_name: str
    embedding_model: str
    embedding_provider: EmbeddingProviderType
    base_url: Optional[str] = None
    is_active: bool
    is_default: bool
    response_delay: int
    config_metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class ModelConfigTest(BaseModel):
    provider: ProviderType
    api_key: str
    model_name: str = ""
    base_url: Optional[str] = None


class ModelConfigTestResponse(BaseModel):
    success: bool
    message: str
    latency: Optional[float] = None


class ConversationBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)


class ConversationCreate(ConversationBase):
    model_config_id: int
    pdf_files: List[str] = []


class ConversationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    model_config_id: Optional[int] = None


class ConversationResponse(ConversationBase):
    id: int
    collection_name: str
    model_config_id: int
    pdf_count: int
    chunk_count: int
    total_chars: int
    total_pages: int
    processing_time: float
    embedding_model_used: str
    status: str
    created_at: datetime
    updated_at: datetime
    
    class Config:
        from_attributes = True


class ConversationDetail(ConversationResponse):
    model_config_info: Optional[ModelConfigResponse] = None
    documents: List["DocumentResponse"] = []
    message_count: int = 0


class DocumentBase(BaseModel):
    filename: str
    original_filename: str
    file_path: str
    page_count: int = 0
    char_count: int = 0
    chunk_count: int = 0
    file_size: int = 0
    mime_type: str


class DocumentCreate(DocumentBase):
    conversation_id: int


class DocumentResponse(DocumentBase):
    id: int
    conversation_id: int
    markdown_path: Optional[str] = None
    processing_status: str
    processing_error: Optional[str] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


class MessageBase(BaseModel):
    role: str
    content: str


class MessageCreate(MessageBase):
    conversation_id: int


class MessageResponse(MessageBase):
    id: int
    conversation_id: int
    sources: List[Dict[str, Any]] = []
    confidence_score: Optional[float] = None
    model_used: str
    tokens_used: int
    response_time: float
    created_at: datetime
    
    class Config:
        from_attributes = True


class ChatRequest(BaseModel):
    conversation_id: int
    message: str = Field(..., min_length=1)
    stream: bool = True


class ChatResponse(BaseModel):
    message: str
    follow_up: str = ""
    sources: List[Dict[str, Any]] = []
    confidence_score: Optional[float] = None
    model_used: str
    tokens_used: int
    response_time: float
    response_delay: int = 0


class ChatStreamChunk(BaseModel):
    type: str
    content: str = ""
    sources: List[Dict[str, Any]] = []
    confidence_score: Optional[float] = None
    done: bool = False


class ProcessingJobResponse(BaseModel):
    id: int
    conversation_id: int
    status: str
    current_step: str
    total_steps: int
    completed_steps: int
    progress: float
    error: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


class ProcessingStats(BaseModel):
    files_count: int
    total_pages: int
    total_chars: int
    total_chunks: int
    processing_time: float
    embedding_model: str
    collection_name: str


class UploadResponse(BaseModel):
    success: bool
    files: List[DocumentResponse]
    message: str


class ErrorResponse(BaseModel):
    detail: str
    code: Optional[str] = None
import os
from pathlib import Path
from pydantic_settings import BaseSettings
from pydantic import Field
from typing import Optional
import secrets


class Settings(BaseSettings):
    # App
    APP_NAME: str = "RAG Agent Studios"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    
    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/rag_agent.db"
    
    # ChromaDB
    CHROMA_PERSIST_DIR: str = "./data/chroma"
    
    # Storage
    STORAGE_DIR: str = "./data/storage"
    UPLOAD_DIR: str = "./data/uploads"
    MARKDOWN_DIR: str = "./data/markdown"
    
    # Encryption
    ENCRYPTION_KEY: str = Field(default="rag-agent-studios-default-key-2024")
    
    # OCR
    TESSERACT_CMD: Optional[str] = None
    PADDLE_OCR_LANG: str = "pt"
    
    # Celery
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/0"
    
    # Default Models
    DEFAULT_EMBEDDING_MODEL: str = "bge-local"
    DEFAULT_RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"
    
    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


settings = Settings()

# Create directories
for dir_path in [
    settings.STORAGE_DIR,
    settings.UPLOAD_DIR,
    settings.MARKDOWN_DIR,
    settings.CHROMA_PERSIST_DIR,
    os.path.dirname(settings.DATABASE_URL.replace("sqlite+aiosqlite:///", "")),
]:
    Path(dir_path).mkdir(parents=True, exist_ok=True)
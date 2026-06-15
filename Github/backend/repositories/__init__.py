from sqlalchemy import select, update, delete, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from typing import Optional, List
from models import ModelConfig, Conversation, Document, Message, ProcessingJob, DocumentChunk
from schemas import ProviderType, EmbeddingProviderType
from datetime import datetime


class ModelConfigRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> ModelConfig:
        config = ModelConfig(**data)
        self.db.add(config)
        await self.db.commit()
        await self.db.refresh(config)
        return config
    
    async def get_by_id(self, id: int) -> Optional[ModelConfig]:
        result = await self.db.execute(
            select(ModelConfig).where(ModelConfig.id == id)
        )
        return result.scalar_one_or_none()
    
    async def get_by_name(self, name: str) -> Optional[ModelConfig]:
        result = await self.db.execute(
            select(ModelConfig).where(ModelConfig.name == name)
        )
        return result.scalar_one_or_none()
    
    async def get_all(self, active_only: bool = False) -> List[ModelConfig]:
        query = select(ModelConfig).order_by(ModelConfig.created_at.desc())
        if active_only:
            query = query.where(ModelConfig.is_active == True)
        result = await self.db.execute(query)
        return result.scalars().all()
    
    async def get_default(self) -> Optional[ModelConfig]:
        result = await self.db.execute(
            select(ModelConfig).where(ModelConfig.is_default == True)
        )
        return result.scalar_one_or_none()
    
    async def update(self, id: int, data: dict) -> Optional[ModelConfig]:
        config = await self.get_by_id(id)
        if config:
            for key, value in data.items():
                setattr(config, key, value)
            config.updated_at = datetime.utcnow()
            await self.db.commit()
            await self.db.refresh(config)
        return config
    
    async def delete(self, id: int) -> bool:
        config = await self.get_by_id(id)
        if config:
            await self.db.delete(config)
            await self.db.commit()
            return True
        return False
    
    async def set_default(self, id: int) -> bool:
        await self.db.execute(
            update(ModelConfig).values(is_default=False)
        )
        config = await self.get_by_id(id)
        if config:
            config.is_default = True
            await self.db.commit()
            return True
        return False
    
    async def update_all_default(self):
        await self.db.execute(
            update(ModelConfig).values(is_default=False)
        )
        await self.db.commit()


class ConversationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> Conversation:
        conv = Conversation(**data)
        self.db.add(conv)
        await self.db.commit()
        await self.db.refresh(conv)
        return conv
    
    async def get_by_id(self, id: int) -> Optional[Conversation]:
        result = await self.db.execute(
            select(Conversation)
            .options(selectinload(Conversation.model_config))
            .where(Conversation.id == id)
        )
        return result.scalar_one_or_none()
    
    async def get_by_collection_name(self, collection_name: str) -> Optional[Conversation]:
        result = await self.db.execute(
            select(Conversation).where(Conversation.collection_name == collection_name)
        )
        return result.scalar_one_or_none()
    
    async def get_all(self) -> List[Conversation]:
        result = await self.db.execute(
            select(Conversation)
            .options(selectinload(Conversation.model_config))
            .order_by(Conversation.created_at.desc())
        )
        return result.scalars().all()
    
    async def get_with_details(self, id: int) -> Optional[Conversation]:
        result = await self.db.execute(
            select(Conversation)
            .options(
                selectinload(Conversation.model_config),
                selectinload(Conversation.documents),
                selectinload(Conversation.messages)
            )
            .where(Conversation.id == id)
        )
        return result.scalar_one_or_none()
    
    async def update(self, id: int, data: dict) -> Optional[Conversation]:
        conv = await self.get_by_id(id)
        if conv:
            for key, value in data.items():
                setattr(conv, key, value)
            conv.updated_at = datetime.utcnow()
            await self.db.commit()
            await self.db.refresh(conv)
        return conv
    
    async def delete(self, id: int) -> bool:
        conv = await self.get_by_id(id)
        if conv:
            await self.db.delete(conv)
            await self.db.commit()
            return True
        return False
    
    async def update_stats(self, id: int, stats: dict) -> Optional[Conversation]:
        return await self.update(id, stats)


class DocumentRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> Document:
        doc = Document(**data)
        self.db.add(doc)
        await self.db.commit()
        await self.db.refresh(doc)
        return doc
    
    async def get_by_id(self, id: int) -> Optional[Document]:
        result = await self.db.execute(
            select(Document).where(Document.id == id)
        )
        return result.scalar_one_or_none()
    
    async def get_by_conversation(self, conversation_id: int) -> List[Document]:
        result = await self.db.execute(
            select(Document).where(Document.conversation_id == conversation_id)
        )
        return result.scalars().all()
    
    async def update(self, id: int, data: dict) -> Optional[Document]:
        doc = await self.get_by_id(id)
        if doc:
            for key, value in data.items():
                setattr(doc, key, value)
            await self.db.commit()
            await self.db.refresh(doc)
        return doc
    
    async def delete(self, id: int) -> bool:
        doc = await self.get_by_id(id)
        if doc:
            await self.db.delete(doc)
            await self.db.commit()
            return True
        return False


class MessageRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> Message:
        msg = Message(**data)
        self.db.add(msg)
        await self.db.commit()
        await self.db.refresh(msg)
        return msg
    
    async def get_by_conversation(
        self, 
        conversation_id: int, 
        limit: int = 50, 
        offset: int = 0
    ) -> List[Message]:
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
            .offset(offset)
            .limit(limit)
        )
        return result.scalars().all()
    
    async def get_count(self, conversation_id: int) -> int:
        result = await self.db.execute(
            select(func.count(Message.id)).where(Message.conversation_id == conversation_id)
        )
        return result.scalar() or 0
    
    async def get_first_user_message(self, conversation_id: int) -> Optional[Message]:
        result = await self.db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.role == "user")
            .order_by(Message.created_at.asc())
            .limit(1)
        )
        return result.scalar_one_or_none()
    
    async def delete_by_conversation(self, conversation_id: int) -> int:
        result = await self.db.execute(
            delete(Message).where(Message.conversation_id == conversation_id)
        )
        await self.db.commit()
        return result.rowcount


class ProcessingJobRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> ProcessingJob:
        job = ProcessingJob(**data)
        self.db.add(job)
        await self.db.commit()
        await self.db.refresh(job)
        return job
    
    async def get_by_id(self, id: int) -> Optional[ProcessingJob]:
        result = await self.db.execute(
            select(ProcessingJob).where(ProcessingJob.id == id)
        )
        return result.scalar_one_or_none()
    
    async def get_by_conversation(self, conversation_id: int) -> Optional[ProcessingJob]:
        result = await self.db.execute(
            select(ProcessingJob)
            .where(ProcessingJob.conversation_id == conversation_id)
            .order_by(ProcessingJob.started_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()
    
    async def update(self, id: int, data: dict) -> Optional[ProcessingJob]:
        job = await self.get_by_id(id)
        if job:
            for key, value in data.items():
                setattr(job, key, value)
            await self.db.commit()
            await self.db.refresh(job)
        return job


class DocumentChunkRepository:
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def create(self, data: dict) -> DocumentChunk:
        chunk = DocumentChunk(**data)
        self.db.add(chunk)
        return chunk
    
    async def create_many(self, chunks_data: List[dict]) -> int:
        for data in chunks_data:
            chunk = DocumentChunk(**data)
            self.db.add(chunk)
        await self.db.flush()
        return len(chunks_data)
    
    async def get_by_conversation(self, conversation_id: int) -> List[DocumentChunk]:
        result = await self.db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.conversation_id == conversation_id)
            .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
        )
        return result.scalars().all()
    
    async def search_by_content(self, conversation_id: int, query: str, limit: int = 5) -> List[DocumentChunk]:
        words = [w.strip() for w in query.lower().split() if len(w.strip()) > 2]
        if not words:
            return []
        
        conditions = []
        for word in words:
            conditions.append(DocumentChunk.content.ilike(f"%{word}%"))
        
        from sqlalchemy import or_
        result = await self.db.execute(
            select(DocumentChunk)
            .where(
                DocumentChunk.conversation_id == conversation_id,
                or_(*conditions)
            )
            .limit(limit)
        )
        return result.scalars().all()
    
    async def count_by_conversation(self, conversation_id: int) -> int:
        result = await self.db.execute(
            select(func.count(DocumentChunk.id))
            .where(DocumentChunk.conversation_id == conversation_id)
        )
        return result.scalar() or 0
    
    async def delete_by_conversation(self, conversation_id: int) -> int:
        result = await self.db.execute(
            delete(DocumentChunk).where(DocumentChunk.conversation_id == conversation_id)
        )
        await self.db.commit()
        return result.rowcount
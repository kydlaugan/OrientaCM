"""Conteneur d'exécution thread-safe (singleton) des moteurs IA/RAG/XAI pour Django."""

from __future__ import annotations

import threading
import time
from typing import Any

from services.agent_service import OrientationAgent
from services.ipes_service import IPESKnowledgeTools
from services.recommendation_engine import AcademicRecommendationEngine


class ScoGuideRuntime:
    """Initialise paresseusement et partage les services RAG, Agent LangGraph et XAI."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tools: IPESKnowledgeTools | None = None
        self._agent: OrientationAgent | None = None
        self._recommendation_engine: AcademicRecommendationEngine | None = None
        self.server_boot_ms: int = int(time.time() * 1000)

    def configure(
        self,
        *,
        tools: IPESKnowledgeTools | None = None,
        agent: OrientationAgent | None = None,
        recommendation_engine: AcademicRecommendationEngine | None = None,
    ) -> None:
        """Permet l'injection de dépendances (ex. tests hors-ligne sans ChromaDB ni LLM)."""
        with self._lock:
            self._tools = tools
            self._agent = agent
            self._recommendation_engine = recommendation_engine
            self.server_boot_ms = int(time.time() * 1000)

    def reset(self) -> None:
        with self._lock:
            self._tools = None
            self._agent = None
            self._recommendation_engine = None

    @property
    def rag_tools(self) -> IPESKnowledgeTools:
        if self._tools is None:
            with self._lock:
                if self._tools is None:
                    self._tools = IPESKnowledgeTools()
        return self._tools

    @property
    def tools(self) -> IPESKnowledgeTools:
        return self.rag_tools

    def reload_knowledge_base(self) -> dict[str, int | str]:
        """Recharge à chaud les index BM25+, ChromaDB, IPES et le moteur XAI sans interruption."""
        with self._lock:
            use_chroma = (
                self._tools.retriever.use_chromadb
                if self._tools is not None
                else None
            )
            from services.retriever_service import HybridRetriever

            new_retriever = HybridRetriever(use_chromadb=use_chroma)
            new_tools = IPESKnowledgeTools(retriever=new_retriever)
            new_engine = AcademicRecommendationEngine(tools=new_tools)
            self._tools = new_tools
            self._recommendation_engine = new_engine
            if self._agent is not None:
                self._agent.tools = new_tools
                if hasattr(self._agent, "retriever"):
                    self._agent.retriever = new_retriever
                if getattr(self._agent, "web_search", None) is not None:
                    self._agent.web_search.embed_fn = new_retriever.embed_fn
            return {
                "total_chunks": len(new_retriever.chunks),
                "vector_count": int(new_retriever.vector_count),
                "ipes_count": len(new_tools.ipes_list),
                "embedding_backend": new_retriever.embedding_backend,
            }

    @property
    def rag_agent(self) -> OrientationAgent:
        if self._agent is None:
            with self._lock:
                if self._agent is None:
                    self._agent = OrientationAgent(tools=self.rag_tools)
        return self._agent

    @property
    def recommendation_engine(self) -> AcademicRecommendationEngine:
        if self._recommendation_engine is None:
            with self._lock:
                if self._recommendation_engine is None:
                    self._recommendation_engine = AcademicRecommendationEngine(tools=self.rag_tools)
        return self._recommendation_engine


runtime = ScoGuideRuntime()


def configure_runtime(**kwargs: Any) -> None:
    runtime.configure(**kwargs)

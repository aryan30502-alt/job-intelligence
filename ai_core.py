"""
ai_core.py — Centralized, resilient LLM Provider Abstraction.
Implements observability, retries, exponential backoff, and graceful degradation.
"""

import os
import json
import time
import logging
from typing import Optional, List, Dict, Any
from abc import ABC, abstractmethod
import requests
from requests.exceptions import RequestException

logger = logging.getLogger(__name__)

# ── Abstract Provider Interface ────────────────────────────────────────────────

class LLMProvider(ABC):
    """Abstract base class for all LLM providers."""
    
    @abstractmethod
    def get_name(self) -> str:
        pass

    @abstractmethod
    def is_configured(self) -> bool:
        pass

    @abstractmethod
    def check_health(self) -> tuple[bool, str]:
        """Returns (is_healthy, status_message)"""
        pass

    @abstractmethod
    def chat_completion(
        self, 
        messages: List[Dict[str, Any]], 
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.2,
        max_tokens: int = 1024
    ) -> Dict[str, Any]:
        """
        Executes a chat completion.
        Must handle its own retries, timeouts, and JSON parsing.
        Raises an exception if all retries fail.
        """
        pass


# ── NVIDIA NIM Provider ────────────────────────────────────────────────────────

class NvidiaProvider(LLMProvider):
    def __init__(self):
        self.api_key = os.environ.get("NVIDIA_NIM_API_KEY", "").strip()
        self.url = "https://integrate.api.nvidia.com/v1/chat/completions"
        self.model = "meta/llama-3.1-70b-instruct"
        self.timeout = 20  # strict 20s timeout
        self.max_retries = 3

    def get_name(self) -> str:
        return "NVIDIA NIM (Llama 3.1 70B)"

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def check_health(self) -> tuple[bool, str]:
        if not self.is_configured():
            return False, "Missing API Key"
        try:
            # Minimal health check prompt
            res = self.chat_completion([{"role": "user", "content": "Ping"}], max_tokens=5)
            return True, "OK"
        except Exception as e:
            return False, f"Unreachable: {str(e)}"

    def _execute_with_retries(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        for attempt in range(1, self.max_retries + 1):
            start_time = time.time()
            try:
                response = requests.post(self.url, headers=headers, json=payload, timeout=self.timeout)
                latency = round(time.time() - start_time, 2)
                
                if response.status_code == 429:
                    logger.warning(f"[{self.get_name()}] Rate limited (429) on attempt {attempt}. Latency: {latency}s")
                    if attempt == self.max_retries:
                        response.raise_for_status()
                    time.sleep(2 ** attempt)  # Exponential backoff: 2s, 4s, 8s
                    continue
                    
                response.raise_for_status()
                
                # Log success for observability
                logger.info(f"[{self.get_name()}] Request succeeded on attempt {attempt}. Latency: {latency}s")
                return response.json()
                
            except RequestException as e:
                latency = round(time.time() - start_time, 2)
                logger.error(f"[{self.get_name()}] Network/API Error on attempt {attempt}: {e}. Latency: {latency}s")
                if attempt == self.max_retries:
                    raise Exception(f"Provider failed after {self.max_retries} retries: {e}")
                time.sleep(2 ** attempt)

    def chat_completion(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None, temperature: float = 0.2, max_tokens: int = 1024) -> Dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
            
        return self._execute_with_retries(payload)


# ── Provider Manager ───────────────────────────────────────────────────────────

class AILayerManager:
    """Manages LLM providers with automatic fallback routing."""
    def __init__(self):
        self.providers: List[LLMProvider] = []
        
        # Register providers in order of preference
        nvidia = NvidiaProvider()
        if nvidia.is_configured():
            self.providers.append(nvidia)
            
    def check_system_health(self):
        logger.info("=== AI LAYER HEALTH CHECK ===")
        if not self.providers:
            logger.error("❌ CRITICAL: No AI providers are configured. Features requiring LLMs will fail.")
            return
            
        for p in self.providers:
            is_healthy, msg = p.check_health()
            if is_healthy:
                logger.info(f"✅ {p.get_name()} -> {msg}")
            else:
                logger.error(f"❌ {p.get_name()} -> {msg}")
        logger.info("=============================")

    def chat(self, messages: List[Dict[str, Any]], tools: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
        """Executes chat against the first healthy provider."""
        if not self.providers:
            raise Exception("No AI providers configured. Please set API keys.")
            
        last_error = None
        for provider in self.providers:
            try:
                logger.info(f"Routing request to {provider.get_name()}...")
                return provider.chat_completion(messages, tools)
            except Exception as e:
                logger.error(f"Provider {provider.get_name()} failed completely: {e}")
                last_error = e
                # Fallback to next provider in the list
                
        raise Exception(f"All AI providers failed. Last error: {last_error}")

# Global singleton manager
ai_manager = AILayerManager()

"""Config-selected model transports. Caching and run planning live above this layer."""
from dataclasses import dataclass
import hashlib
import json
import math
import os
import re
import time
from typing import Protocol

from openai import OpenAI, RateLimitError


class LLMProvider(Protocol):
    def complete(self, messages: list[dict], schema: dict) -> dict: ...


class EmbeddingProvider(Protocol):
    def embed(self, text: str) -> list[float]: ...


@dataclass(frozen=True)
class Model:
    backend: str
    model: str
    base_url: str = ''
    api_key_env: str = ''
    driver: str = ''

    def identity(self):
        return dict(backend=self.backend, model=self.model, base_url=self.base_url, driver=self.driver)


class Transport:
    def __init__(self, config, interval, retries):
        self.config = config
        key = os.getenv(config.api_key_env) if config.api_key_env else None
        if not key and config.backend != 'local':
            raise RuntimeError(f'Missing {config.api_key_env} for {config.model}')
        self.client = OpenAI(base_url=config.base_url, api_key=key or 'ollama', max_retries=0, timeout=90)
        self.interval = interval
        self.retries = retries
        self.last = 0.

    def request(self, fn):
        for attempt in range(self.retries + 1):
            time.sleep(max(0., self.last + self.interval - time.monotonic()))
            self.last = time.monotonic()
            try:
                return fn()
            except RateLimitError as exc:
                if attempt == self.retries:
                    raise
                retry = exc.response.headers.get('retry-after','')
                delay = float(retry) if re.fullmatch(r'\d+(?:\.\d+)?',retry) else 0.
                error = exc.body if isinstance(exc.body, dict) else {}
                error = error.get('error', error)
                for detail in error.get('details', []):
                    if detail.get('@type') == 'type.googleapis.com/google.rpc.RetryInfo':
                        match = re.fullmatch(r'(\d+(?:\.\d+)?)s', detail.get('retryDelay', ''))
                        if match:
                            delay = max(delay, float(match[1]) + 1)
                wait = max(delay, 2**attempt)
                if wait > 60:
                    # Release the cache transaction instead of sleeping until quota resets.
                    raise
                time.sleep(wait)

    def embed(self, text):
        return self.embed_many([text])[0]

    def embed_many(self, texts):
        response = self.request(lambda: self.client.embeddings.create(
            model=self.config.model, input=texts[0] if len(texts) == 1 else texts, encoding_format='float'))
        # The Gemini compatibility endpoint can omit the default index of zero.
        data = sorted(((item.index if item.index is not None else 0, item.embedding)
                       for item in response.data), key=lambda item: item[0])
        if [index for index, _ in data] != list(range(len(texts))):
            raise ValueError('Embedding response indices do not match the input batch')
        return [vector for _, vector in data]

    def complete(self, messages, schema):
        response = self.request(lambda: self.client.chat.completions.create(
            model=self.config.model, messages=messages, temperature=0,
            response_format={'type':'json_schema','json_schema':{'name':'labels','schema':schema,'strict':True}}))
        return json.loads(response.choices[0].message.content or '{}')


class LocalEncoder:
    def __init__(self, model):
        from sentence_transformers import SentenceTransformer
        self.encoder = SentenceTransformer(model, local_files_only=True)

    def embed(self, text):
        return self.encoder.encode(text,normalize_embeddings=True).tolist()


class Fake:
    """Stable token features and deterministic schema-bound labels for tests."""
    def embed(self, text):
        values = [0.] * 128
        for token in re.findall(r'\w+', text.casefold()) or [text]:
            bucket = int.from_bytes(hashlib.sha256(token.encode()).digest()[:2],'big') % len(values)
            values[bucket] += 1.
        length = math.hypot(*values)
        return [v/length for v in values]

    def complete(self, messages, schema):
        names = schema['properties']['candidates']['items']['properties']['topic']['enum']
        text = messages[-1]['content'].casefold()
        ranked = sorted(names,key=lambda t:(-text.count(t.casefold()),t))
        return {'needs_review':False,'candidates':[{'topic':t,'confidence':v,'applies':i==0}
                for i,(t,v) in enumerate(zip(ranked,(.9,.5,.1)))]}


def backend(config, role, settings):
    if config.backend=='fake':
        return Fake()
    if config.backend=='local' and config.driver=='sentence-transformers' and role=='embedding':
        return LocalEncoder(config.model)
    if config.backend=='openai_compat' or (config.backend=='local' and config.driver in ('','ollama')):
        interval = settings.get(f'{role}_min_interval_seconds', settings['min_interval_seconds'])
        return Transport(config, interval, settings['max_retries'])
    raise ValueError(f'Unsupported {role} provider: {config.backend}/{config.driver}')

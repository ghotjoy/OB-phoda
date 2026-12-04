"""Score all unique inputs before issuing the first fallback request."""
import hashlib
import json
import math

import chromadb
from chromadb.config import Settings

from .cache import cache_contains, cached_call, cached_batch
from .classification import classification_prompt, validate_candidates
from .providers import Model, backend


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class LabelPlan:
    def __init__(self, state, settings, topics):
        self.state = state
        self.cache = state/'calls.sqlite'
        self.settings = settings
        self.embedding = Model(**settings['embedding'])
        self.llm = Model(**settings['llm'])
        self.threshold = float(settings['confidence_threshold'])
        if not 0 <= self.threshold <= 1:
            raise ValueError('Expected a cosine similarity threshold in [0,1]')
        self.descriptions = {t:f'{t}. {entry[1]}' for t,entry in sorted(topics.items())}
        self.embedding_client = self.llm_client = None
        self.labels = {}
        self.fallback = {}
        self.summary = {}

    def vectors(self, texts):
        def compute(requests):
            if self.embedding_client is None:
                self.embedding_client = backend(self.embedding, 'embedding', self.settings)
            inputs = [request['text'] for request in requests]
            embed_many = getattr(self.embedding_client, 'embed_many', None)
            vectors = embed_many(inputs) if embed_many else [self.embedding_client.embed(text) for text in inputs]
            for vector in vectors:
                if not vector or not all(math.isfinite(v) for v in vector) or not any(vector):
                    raise ValueError('Invalid embedding')
            return vectors

        size = int(self.settings.get('embedding_batch_size', 1))
        if size < 1:
            raise ValueError('Embedding batch size must be positive')
        identity = self.embedding.identity()
        for start in range(0, len(texts), size):
            batch = texts[start:start + size]
            requests = [dict(provider=identity, text=text) for text in batch]
            yield from cached_batch(self.cache, 'embedding', requests, compute,
                                    embedding_model=self.embedding.model)

    def topic_index(self):
        vectors = list(self.vectors(list(self.descriptions.values())))
        space = self.embedding.identity()
        metadata = {'model':self.embedding.model,'space':fingerprint(space),
                    'taxonomy':fingerprint(self.descriptions),'hnsw:space':'cosine'}
        client = chromadb.PersistentClient(path=str(self.state/'vectors'/metadata['space']),
                                          settings=Settings(anonymized_telemetry=False))
        collection = client.get_or_create_collection(name='topics-'+metadata['taxonomy'][:32],
                                                      embedding_function=None,metadata=metadata)
        if any(collection.metadata.get(k)!=v for k,v in metadata.items()):
            raise ValueError('Vector index identity mismatch')
        collection.upsert(ids=list(self.descriptions),embeddings=vectors)
        return collection

    def prompt_key(self, text):
        messages, schema = classification_prompt(text,self.descriptions)
        messages[0]['content'] += '\nTopic descriptions: '+json.dumps(self.descriptions,sort_keys=True)
        return dict(messages=messages,schema=schema,model=self.llm.identity(),
                    embedding_space=self.embedding.identity())

    def provenance(self, model, method):
        return dict(provider=model.backend, model=model.model, endpoint=model.base_url, method=method)

    def prepare(self, texts):
        unique = list(dict.fromkeys(texts))
        self.state.mkdir(parents=True, exist_ok=True)
        status = self.state/'label_plan.json'
        initial = dict(status='awaiting_embedding_scores',unique_inputs=len(unique),
                       nonempty_inputs=sum(bool(t.strip()) for t in unique),
                       topic_descriptions=len(self.descriptions),llm_calls_needed=None,
                       embedding=self.embedding.identity(),llm=self.llm.identity())
        status.write_text(json.dumps(initial,indent=2)+'\n')
        index = self.topic_index()
        needed = 0
        nonempty = [text for text in unique if text.strip()]
        for text in unique:
            if not text.strip():
                self.labels[text] = ([], 'No readable text', dict(provider=None, model=None, method='unclassified'))
        for count, (text, vector) in enumerate(zip(nonempty, self.vectors(nonempty), strict=True), 1):
            if count % 128 == 0:
                print(f'Embedding scores available for {count}/{len(nonempty)} inputs.', flush=True)
            result = index.query(query_embeddings=[vector], n_results=3, include=['distances'])
            pairs=sorted(zip(result['ids'][0],result['distances'][0]),key=lambda p:(p[1],p[0]))
            candidates=[dict(topic=name,confidence=max(0.,min(1.,1-distance)),applies=(1-distance>=self.threshold))
                        for name,distance in pairs]
            if candidates[0]['confidence'] >= self.threshold:
                self.labels[text] = (candidates,None,self.provenance(self.embedding,'embedding'))
                continue
            self.fallback[text] = self.prompt_key(text)
            needed += not cache_contains(self.cache,'topic-llm',self.fallback[text],self.embedding.model)
        self.summary = dict(status='planned', unique_inputs=len(unique), below_threshold=len(self.fallback),llm_calls_needed=needed,
                            threshold=self.threshold,embedding=self.embedding.identity(),llm=self.llm.identity())
        (self.state/'label_plan.json').write_text(json.dumps(self.summary,indent=2)+'\n')
        print(f'{len(self.fallback)} unique inputs below threshold; {needed} uncached LLM requests required.',flush=True)

    def execute(self):
        for text,request in self.fallback.items():
            def compute():
                if self.llm_client is None:
                    self.llm_client = backend(self.llm,'llm',self.settings)
                result = self.llm_client.complete(request['messages'],request['schema'])
                validate_candidates(result,self.descriptions)
                return result
            response=cached_call(self.cache,'topic-llm',request,compute,embedding_model=self.embedding.model)
            reason='classifier requests review' if response['needs_review'] else None
            self.labels[text]=(response['candidates'],reason,self.provenance(self.llm,'llm'))

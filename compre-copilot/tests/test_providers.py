import json
from unittest.mock import Mock

import httpx
from openai import RateLimitError
import pytest

from compre_copilot.label_plan import LabelPlan
from compre_copilot.providers import Fake, Transport


TOPICS = {name: ('module',name,'course.pdf',1,['chapter']) for name in ('Red','Blue','Green')}


def settings(model='fake-embed-v1'):
    return dict(embedding=dict(backend='fake',model=model),llm=dict(backend='fake',model='fake-llm'),
                confidence_threshold=.99,min_interval_seconds=0,max_retries=1)


def test_plan_before_calls_and_resume(tmp_path, monkeypatch):
    real_complete = Fake.complete
    def forbidden(*args):
        pytest.fail('Unexpected provider call')
    monkeypatch.setattr(Fake,'complete', forbidden)
    plan = LabelPlan(tmp_path,settings(),TOPICS)
    plan.prepare(['Red. Red','xyz','xyz',''])
    assert plan.summary['llm_calls_needed']==1
    monkeypatch.setattr(Fake,'complete',real_complete)
    plan.execute()
    assert plan.labels['Red. Red'][2]['method']=='embedding'
    assert plan.labels['xyz'][2]['method']=='llm'
    assert plan.labels[''][0]==[]
    monkeypatch.setattr(Fake,'complete',forbidden)
    monkeypatch.setattr(Fake,'embed',forbidden)
    resumed = LabelPlan(tmp_path,settings(),TOPICS)
    resumed.prepare(['Red. Red','xyz'])
    assert resumed.summary['llm_calls_needed']==0
    resumed.execute()
    assert resumed.labels['xyz']==plan.labels['xyz']


def test_changed_embedding_model_has_own_index_and_llm_cache(tmp_path):
    for model in ('v1','v2'):
        plan=LabelPlan(tmp_path,settings(model),TOPICS)
        plan.prepare(['xyz'])
        assert plan.summary['llm_calls_needed']==1
        plan.execute()
    assert len(list((tmp_path/'vectors').iterdir()))==2


def test_transport_retries_with_backoff_and_retry_after(monkeypatch):
    transport = object.__new__(Transport)
    transport.last, transport.interval, transport.retries = 0, 0, 2
    response = httpx.Response(429,headers={'Retry-After':'3'},request=httpx.Request('POST','https://example.test'))
    exc = RateLimitError('Rate limited',response=response,body=None)
    waits=[]
    monkeypatch.setattr('compre_copilot.providers.time.sleep',waits.append)
    send=Mock(side_effect=[exc,exc,'done'])
    assert transport.request(send)=='done'
    assert waits==[0,3,0,3,0]


def test_batch_preserves_individual_cache_keys(tmp_path):
    from compre_copilot.cache import cached_batch, cached_call
    database = tmp_path / 'batch.sqlite'
    first = {'text': 'first'}
    second = {'text': 'second'}
    cached_call(database, 'embedding', first, lambda: [1], embedding_model='fake')
    compute = Mock(return_value=[[2]])
    assert cached_batch(database, 'embedding', [first, second], compute,
                        embedding_model='fake') == [[1], [2]]
    compute.assert_called_once_with([second])
    assert cached_call(database, 'embedding', second, lambda: pytest.fail('Cache miss'),
                       embedding_model='fake') == [2]


def test_gemini_batch_accepts_omitted_zero_index():
    from types import SimpleNamespace
    transport = object.__new__(Transport)
    transport.config = SimpleNamespace(model='fixture')
    transport.client = Mock()
    transport.request = lambda fn: fn()
    transport.client.embeddings.create.return_value = SimpleNamespace(data=[
        SimpleNamespace(index=1, embedding=[2]),
        SimpleNamespace(index=None, embedding=[1]),
    ])
    assert transport.embed_many(['first', 'second']) == [[1], [2]]


def test_daily_quota_releases_batch_without_sleeping(monkeypatch):
    transport = object.__new__(Transport)
    transport.last, transport.interval, transport.retries = 0, 0, 2
    response = httpx.Response(429, request=httpx.Request('POST', 'https://example.test'))
    error = RateLimitError(
        'Daily quota exhausted', response=response,
        body={'details': [{'@type': 'type.googleapis.com/google.rpc.RetryInfo',
                           'retryDelay': '79772s'}]},
    )
    waits = []
    monkeypatch.setattr('compre_copilot.providers.time.sleep', waits.append)
    send = Mock(side_effect=error)
    with pytest.raises(RateLimitError, match='Daily quota'):
        transport.request(send)
    send.assert_called_once()
    assert waits == [0]

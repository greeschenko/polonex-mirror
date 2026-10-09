from unittest.mock import patch
from aiohttp import ClientSession
from elasticmock.fake_elasticsearch import FakeElasticsearch

from mirror_clients.sync_session import connection
from mirror_clients.clients.elasticsearch_client import ElasticSearchClient


async def init_db_elastic(self):
    self.db = FakeElasticsearch()


async def close_db_elastic(self):
    ...


class TestClient:
    async def test_connection(self):
        assert isinstance(connection(), ClientSession)

    async def test_elastic(self):
        with patch('mirror_clients.clients.elasticsearch_client.ElasticSearchClient._ElasticSearchClient__init_db',
                   new=init_db_elastic):
            with patch('mirror_clients.clients.elasticsearch_client.ElasticSearchClient.close',
                       new=close_db_elastic):
                async with ElasticSearchClient('', '') as client:
                    await client.get_initial_point()

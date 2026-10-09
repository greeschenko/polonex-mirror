import logging
import os
import ujson

from elasticsearch import AsyncElasticsearch
from elasticsearch.serializer import Serializer
from elasticsearch.exceptions import SerializationError
from elasticsearch.compat import string_types

from mirror_clients.base import FullMirrorClient
from mirror_clients.utils import (get_dict_values_common_string, elasticsearch_error_wrapper,
                                  get_elasticsearch_index_name)

LOG = logging.getLogger('elasticsearch_client')
elasticsearch_logger = logging.getLogger("elasticsearch")
elasticsearch_logger.setLevel(logging.WARNING)

ISO_DATETIME = '%Y-%m-%dT%H:%M:%S.%f'
INITIAL_SYNC = bool(os.environ.get('INITIAL_SYNC', False))


class UJSONSerializer(Serializer):
    mimetype = "application/json"

    def loads(self, string_data):
        try:
            return ujson.loads(string_data)
        except (ValueError, TypeError) as e:
            raise SerializationError(string_data, e)

    def dumps(self, data):
        if isinstance(data, string_types):
            return data
        try:
            return ujson.dumps(data, ensure_ascii=False)
        except (ValueError, TypeError) as e:
            raise SerializationError(data, e)


class ElasticSearchClient(FullMirrorClient):
    __slots__ = ['db', 'client_url', 'client_namespace', 'index_ts', 'env_namespace', 'mirror_namespace',
                 'index_alias', 'client_login', 'client_password']
    client_name = 'elasticsearch'

    def __init__(self, client_url, client_namespace, mirror_namespace=None, env_namespace='',
                 client_login=None, client_password=None):
        self.db = None
        self.client_url = client_url
        self.client_login = client_login
        self.client_password = client_password
        self.client_namespace = client_namespace
        self.mirror_namespace = mirror_namespace
        self.env_namespace = env_namespace
        self.index_alias = get_elasticsearch_index_name(self.client_namespace, env_namespace)
        self.index_ts = f'{self.index_alias}_ts'

    @elasticsearch_error_wrapper
    async def __init_db(self):
        http_auth = None
        if self.client_login and self.client_password:
            http_auth = (self.client_login, self.client_password)
        self.db = AsyncElasticsearch(
            hosts=[self.client_url],
            http_compress=True,
            max_retries=3,
            retry_on_timeout=True,
            timeout=30,
            http_auth=http_auth,
            serializer=UJSONSerializer()
        )

    async def _save_timestamp(self, _id, ts):
        if not ts:
            return
        ts = {'time': ts[0], 'inc': ts[1]}
        await self.db.index(index=self.index_ts, id=_id, body=ts)

    @staticmethod
    async def get_index_kwargs(data):
        index_kwargs = {}
        if selling_method := data.get('sellingMethod', '').split('-')[0]:
            index_kwargs['sellingMethod'] = selling_method
        return index_kwargs

    @staticmethod
    async def is_full_doc(data):
        match_keys = ('$set', '$v', '$unset')
        if any(k in match_keys for k in data):
            return False
        return True

    async def get_index_name(self, data):
        index_kwargs = await self.get_index_kwargs(data)
        return get_elasticsearch_index_name(self.client_namespace, self.env_namespace, **index_kwargs)

    @elasticsearch_error_wrapper
    async def get_initial_point(self, **kwargs):
        if INITIAL_SYNC is True:
            return None

        response = await self.db.search(
            index=self.index_alias,
            filter_path=['hits.hits._source.dateModified'],
            body={
                "size": 1,
                "sort": {
                    "dateModified": {
                        "order": "desc"
                    }
                }
            })
        if not response:
            return None

        return response['hits']['hits'][0]['_source']['dateModified']

    async def get_mirror_namespace(self):
        return self.mirror_namespace

    @elasticsearch_error_wrapper
    async def upsert(self, data, ts):
        _id = data.pop('_id', None)
        index = await self.get_index_name(data)
        full_doc = await self.is_full_doc(data)
        if index and _id and full_doc:
            data['full_text_search'] = await get_dict_values_common_string(data)
            await self.db.index(index=index, id=_id, body=data)
            await self._save_timestamp(_id, ts)

    @elasticsearch_error_wrapper
    async def delete(self, data, ts):
        _id = data.pop('_id', None)
        index = await self.get_index_name(data)
        full_doc = await self.is_full_doc(data)
        if index and _id and full_doc:
            await self.db.delete(index=index, id=_id)
            await self._save_timestamp(_id, ts)

    @elasticsearch_error_wrapper
    async def update(self, data, ts):
        _id = data.pop('_id', None)
        index = await self.get_index_name(data)
        full_doc = await self.is_full_doc(data)
        if index and _id and full_doc:
            data['full_text_search'] = await get_dict_values_common_string(data)
            await self.db.update(index=index, id=_id, body={'doc': data['$set']})
            await self._save_timestamp(_id, ts)

    @elasticsearch_error_wrapper
    async def noop(self, data, ts):
        LOG.info(f'data - {data}, ts - {ts}')
        await self._save_timestamp('noop', ts)

    @elasticsearch_error_wrapper
    async def get_timestamp(self, **kwargs):
        if INITIAL_SYNC is True:
            return None
        response = await self.db.search(
            index=self.index_ts,
            filter_path=['hits.hits._source'],
            body={
                "size": 1,
                "sort": {
                    "time": {
                        "order": "desc"
                    }
                }
            })
        if not response:
            return None

        ts = response['hits']['hits'][0]['_source']
        return [ts['time'], ts['inc']]

    async def get_ids_since_timestamp(self, data, ts):
        return []

    @elasticsearch_error_wrapper
    async def close(self):
        if self.db:
            await self.db.close()

    async def __aenter__(self):
        await self.__init_db()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

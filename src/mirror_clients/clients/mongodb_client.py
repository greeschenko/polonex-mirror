import asyncio
import logging

from bson import timestamp, ObjectId
from motor import motor_asyncio

from mirror_clients.base import FullMirrorClient
from mirror_clients.utils import mongodb_error_wrapper, namespace_to_db_collection

LOG = logging.getLogger('mongodb_client')


class MongoClient(FullMirrorClient):
    __slots__ = ['db', 'client', 'client_url', 'collection', 'collection_ts', 'client_namespace', 'mirror_namespace',
                 'env_namespace', 'client_login', 'client_password']
    client_name = 'mongodb'

    def __init__(self, client_url, client_namespace, mirror_namespace=None, env_namespace='',
                 client_login=None, client_password=None):
        self.db = None
        self.client = None
        self.client_url = client_url
        self.client_login = client_login
        self.client_password = client_password
        self.client_namespace = client_namespace
        self.mirror_namespace = mirror_namespace
        self.env_namespace = env_namespace

    @mongodb_error_wrapper
    async def __init_db(self):
        client_db, collection = namespace_to_db_collection(self.client_namespace)
        if self.client_login and self.client_password and '@' not in self.client_url:
            client_url = self.client_url.replace("mongodb://", "")
            self.client_url = f'mongodb://{self.client_login}:{self.client_password}@{client_url}'
        self.client = motor_asyncio.AsyncIOMotorClient(self.client_url)
        self.db = self.client[client_db]
        self.collection = self.db[collection]
        self.collection_ts = self.db[f'{collection}_ts']
        asyncio.create_task(self.__create_index())

    async def __create_index(self):
        try:
            # Motor 2.4 виконує create_index через run_on_executor (окремий
            # потік) навіть без background=True — на prod це падає з
            # "can't start new thread". Використовуємо underlying PyMongo
            # collection: вона переюзує вже наявний клієнт і не створює потік.
            delegate = getattr(self.collection_ts, 'delegate', None)
            if delegate is not None:
                delegate.create_index('ts', sparse=True)
            else:
                await self.collection_ts.create_index('ts', sparse=True)
        except Exception:
            LOG.exception('failed to create ts index')

    async def _save_timestamp(self, _id, ts):
        if not ts:
            return
        ts = timestamp.Timestamp(*ts)
        await self.collection_ts.replace_one(
            {'_id': _id},
            {'_id': _id, 'ts': ts},
            upsert=True
        )

    @mongodb_error_wrapper
    async def get_initial_point(self, **kwargs):
        doc = await self.collection.find_one(
            {},
            {'dateModified': 1, '_id': 0},
            sort=[('dateModified', -1)]
        )
        return doc['dateModified'] if doc else None

    async def get_mirror_namespace(self):
        return self.mirror_namespace

    @mongodb_error_wrapper
    async def upsert(self, data, ts, **kwargs):
        data['_id'] = ObjectId(data['_id'])
        await self.collection.replace_one(
            {'_id': data['_id']},
            data,
            upsert=True
        )
        await self._save_timestamp(data['_id'], ts)

    @mongodb_error_wrapper
    async def delete(self, data, ts, **kwargs):
        data['_id'] = ObjectId(data['_id'])
        await self.collection.delete_one(data)
        await self._save_timestamp(data['_id'], ts)

    @mongodb_error_wrapper
    async def update(self, data, ts, **kwargs):
        _id = ObjectId(data.pop('_id'))
        await self.collection.update_one({'_id': _id}, {'$set': data['$set']})
        await self._save_timestamp(_id, ts)

    @mongodb_error_wrapper
    async def noop(self, data, ts, **kwargs):
        LOG.info(f'data - {data}, ts - {ts}')
        await self._save_timestamp('noop', ts)

    @mongodb_error_wrapper
    async def get_timestamp(self, **kwargs):
        doc = await self.collection_ts.find_one(
            {},
            {'ts': 1, '_id': 0},
            hint=[('ts', 1)],
            sort=[('ts', -1)]
        )
        return [doc['ts'].time, doc['ts'].inc] if doc and doc['ts'] else None

    async def get_ids_since_timestamp(self, data, ts):
        ts = timestamp.Timestamp(*ts)
        return [str(doc['_id']) async for doc in self.collection_ts.find({'ts': {'$gt': ts}}, {'ts': 0})]

    async def close(self):
        if self.client:
            self.client.close()

    async def __aenter__(self):
        await self.__init_db()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        await self.close()

import asyncio
import logging
import os

from bson import timestamp, ObjectId
from motor import motor_asyncio
from datetime import datetime
from mirror_clients.base import FullMirrorClient
from mirror_clients.utils import mongodb_error_wrapper, namespace_to_db_collection

LOG = logging.getLogger('mongodb_client')

INITIAL_TS = os.getenv("INITIAL_TS")
INITIAL_DT = os.getenv("INITIAL_DT")


class MemoryClient(FullMirrorClient):
    """
    Mock client to test mirror without real storage connection. It saves data in memory
    env_var INITIAL_TS - override latest timestamp
    env_var INITIAL_TS - override latest object dateModified
    """
    __slots__ = ['db', 'db_ts', 'mirror_namespace', 'env_namespace']
    client_name = 'memory'

    def __init__(self, client_url, client_namespace, mirror_namespace=None, env_namespace='',
                 client_login=None, client_password=None):
        self.mirror_namespace = mirror_namespace
        self.env_namespace = env_namespace

    async def __init_db(self):
        LOG.debug(f"Initialize DB")
        self.db = {}
        self.db_ts = [int(INITIAL_TS), 0] if INITIAL_TS else None

    async def _save_timestamp(self, _id, ts):
        if not ts:
            return
        LOG.debug(f"update timestamp with {ts} (was {self.db_ts})")
        self.db_ts = ts

    async def get_initial_point(self, **kwargs):
        LOG.debug(f"OPERATION: get_initial_point. INITIAL_DT: {INITIAL_DT or 'not defined'}")
        return INITIAL_DT

    async def get_mirror_namespace(self):
        return self.mirror_namespace

    async def upsert(self, data, ts):
        _id = data.pop('_id')
        LOG.debug(f"OPERATION: upsert. ID: {_id}")
        self.db[_id] = data
        await self._save_timestamp(_id, ts)

    async def delete(self, data, ts):
        LOG.debug(f"OPERATION: delete. ID: {data['_id']}")
        if data['_id'] in self.db:
            del self.db[data['_id']]
        await self._save_timestamp(data['_id'], ts)

    async def update(self, data, ts):
        _id = data.pop('_id')
        LOG.debug(f"OPERATION: update. ID: {_id}")
        self.db[_id] = data
        await self._save_timestamp(_id, ts)

    async def noop(self, data, ts):
        LOG.debug("OPERATION: noop")
        LOG.info(f'data - {data}, ts - {ts}')
        await self._save_timestamp('noop', ts)

    async def get_timestamp(self, **kwargs):
        LOG.debug(f"OPERATION: get_timestamp. TS: {self.db_ts or 'not defined'}")
        return self.db_ts

    async def get_ids_since_timestamp(self, data, ts):
        raise NotImplementedError

    async def __aenter__(self):
        await self.__init_db()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        pass

import logging
import re
from functools import wraps
from string import Formatter

import prometheus_client
from aiohttp.client_exceptions import ClientOSError, ClientConnectionError
from elasticsearch.exceptions import NotFoundError, ConnectionTimeout, ConnectionError
from pymongo.errors import OperationFailure, ConnectionFailure

from mirror_clients.errors import BrokenClientConnection

ELASTIC_LOG = logging.getLogger('elasticsearch_client')
MONGODB_LOG = logging.getLogger('mongodb_client')
REQUIRED_FIELDS = ['uk_UA', 'en_US']

elasticsearch_update_document_latency = prometheus_client.Summary(
    'elasticsearch_update_document_latency', 'Update elastic document request time'
)
elasticsearch_fail_update = prometheus_client.Counter('elasticsearch_fail_update', 'Fail update elastic document ')
elasticsearch_update = prometheus_client.Counter('elasticsearch_update', 'Update elastic document ')
mongo_update_document_latency = prometheus_client.Summary(
    'mongo_update_document_latency', 'Update mongo document request time'
)
mongo_fail_update = prometheus_client.Counter('mongo_fail_update', 'Fail update mongo document ')
mongo_update = prometheus_client.Counter('mongo_update', 'Update mongo document ')


def namespace_to_db_collection(namespace):
    return namespace.split('.', 1)


def elasticsearch_error_wrapper(method):
    @wraps(method)
    async def _impl(self, *method_args, **method_kwargs):
        result = None
        with elasticsearch_update_document_latency.time():
            try:
                result = await method(self, *method_args, **method_kwargs)
            except NotFoundError as ex:
                ELASTIC_LOG.warning(ex)
            except (ConnectionTimeout, ConnectionError, ClientOSError, ClientConnectionError) as ex:
                ELASTIC_LOG.warning(ex)
                elasticsearch_fail_update.inc()
                raise BrokenClientConnection('elasticsearch', ex)
            else:
                elasticsearch_update.inc()
        return result

    return _impl


def mongodb_error_wrapper(method):
    @wraps(method)
    async def _impl(self, *method_args, **method_kwargs):
        result = None
        with mongo_update_document_latency.time():
            try:
                result = await method(self, *method_args, **method_kwargs)
            except OperationFailure as ex:
                MONGODB_LOG.warning(ex)
                mongo_fail_update.inc()
            except ConnectionFailure as ex:
                MONGODB_LOG.warning(ex)
                mongo_fail_update.inc()
                raise BrokenClientConnection('mongodb', ex)
            else:
                mongo_update.inc()
        return result

    return _impl


async def get_dict_values_common_string(_dict):
    common_string = ''
    if isinstance(_dict, dict):
        for key, value in _dict.items():
            if isinstance(value, dict):
                common_string += await get_dict_values_common_string(value)
            elif key in REQUIRED_FIELDS and isinstance(value, str):
                common_string += f'{value} '
            elif isinstance(value, list):
                for el in value:
                    if isinstance(el, dict):
                        common_string += await get_dict_values_common_string(el)
    return common_string


class UnseenFormatter(Formatter):
    def get_value(self, key, args, kwargs):
        if isinstance(key, str):
            try:
                return kwargs[key]
            except KeyError:
                return ''
        else:
            return super().get_value(key, args, kwargs)


def get_elasticsearch_index_name(index, namespace='', **kwargs):
    replacements = {
        "#": "_",
        "\\": "_",
        "/": "_",
        "?": "_",
        "\"": "_",
        "<": "_",
        ">": "_",
        "|": "_",
        ",": "_",
        ".": "_",
        "+": "_",
        "-": "_",
        ":": "_",
        " ": "_",
    }
    fmt = UnseenFormatter()
    index_name = fmt.format(index, **kwargs)
    index_name = index_name.strip()
    index_name = ' '.join(index_name.split())
    if namespace:
        index_name = f'{namespace}_{index_name}'
    index_name = index_name.strip()
    index_name = "".join([replacements.get(c, c) for c in index_name])
    index_name = re.sub('_+', '_', index_name)
    index_name = re.sub('^_*', '', index_name, 1)
    index_name = re.sub('_$', '', index_name, 1)
    index_name = index_name.lower()
    return index_name

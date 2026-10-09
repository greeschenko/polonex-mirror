import argparse
import asyncio
import logging
import os
from datetime import datetime
from enum import Enum
from typing import Union

import prometheus_client
import ujson
from aiohttp import WSMsgType, ClientSession, TCPConnector, ClientTimeout
from aiohttp.client_exceptions import WSServerHandshakeError, ClientConnectorError
from prozorro_sale import metrics
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential, retry_never, RetryError
try:
    from uvloop import EventLoopPolicy
except ImportError:
    EventLoopPolicy = asyncio.DefaultEventLoopPolicy

from mirror_clients import errors
from mirror_clients.base import SimpleMirrorClient, FullMirrorClient
from mirror_clients.clients import *  # noqa

CLIENT_REQUEST_MAX_SIZE = 1024 ** 2 * 16  # 16mb - max size of mongo doc
CLIENTS = {}
CLIENT_AUTH_TOKEN = os.environ.get('AUTH_TOKEN')
CLIENT_LOGIN = os.getenv('CLIENT_LOGIN')
CLIENT_PASSWORD = os.getenv('CLIENT_PASSWORD')
MAX_FAIL = int(os.environ.get('MAX_FAIL', 1))
DELTA_TIMEOUT_DURATION = int(os.environ.get('DELTA_TIMEOUT_DURATION', 1))
LOG = logging.getLogger('sync_session')
INITIAL_SYNC = bool(os.environ.get('INITIAL_SYNC', False))
STARTUP_DELAY = int(os.environ.get('STARTUP_DELAY', 0))
ENABLE_PROMETHEUS = bool(os.getenv('ENABLE_PROMETHEUS', False))
mirror_fail_data_transaction = prometheus_client.Counter(
    'mirror_fail_data_transaction', 'Fail connection to mirror service'
)


def _update_client_mapping():
    global CLIENTS
    client_list = SimpleMirrorClient.__subclasses__() + FullMirrorClient.__subclasses__()
    for sub_cls in client_list:
        CLIENTS[sub_cls.client_name] = sub_cls


class MongoMirrorOperation(Enum):
    UPSERT = 'upsert'
    UPDATE = 'update'
    DELETE = 'delete'
    NOOP = 'noop'
    ERROR = 'error'


class MongoMirrorRequest(Enum):
    PROTOCOL = 'protocol-request'
    TIMESTAMP = 'timestamp-request'
    INIT_POINT = 'init-point-request'
    IDS_SINCE_TIMESTAMP = 'ids-since-timestamp-request'


async def processing(ws, client):
    operation_mapping = {
        MongoMirrorRequest.PROTOCOL: client.get_protocol,
        MongoMirrorRequest.INIT_POINT: client.get_initial_point,
        MongoMirrorRequest.TIMESTAMP: client.get_timestamp,
        MongoMirrorRequest.IDS_SINCE_TIMESTAMP: client.get_ids_since_timestamp,
        MongoMirrorOperation.UPSERT: client.upsert,
        MongoMirrorOperation.UPDATE: client.update,
        MongoMirrorOperation.DELETE: client.delete,
        MongoMirrorOperation.NOOP: client.noop,
        MongoMirrorOperation.ERROR: client.error,
    }
    mirror_namespace = await client.get_mirror_namespace()
    start_time = datetime.now()
    count = 0
    close_code = 1000
    close_msg = ''
    while not ws.closed:
        msg = await ws.receive()
        if any([
            ws.closed,
            msg.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR),
            msg.type != WSMsgType.TEXT
        ]):
            close_code = ws.close_code
            if msg.type == WSMsgType.ERROR:
                close_msg = msg.data
            else:
                close_msg = msg.extra
            continue

        data = ujson.loads(msg.data)
        count += 1
        # save original data to resend it back in response
        request = data.copy()

        operation_type = data.pop('type', None)

        op_type = get_operation_type(operation_type)
        if op_type is None:
            LOG.warning(f'Unexpected operation type skipped - {operation_type}')
            continue

        result = await operation_mapping[op_type](**data)
        if op_type in MongoMirrorRequest:
            if op_type == MongoMirrorRequest.PROTOCOL and mirror_namespace:
                request['ns'] = mirror_namespace
            request['data'] = result
            LOG.debug(f"--> SEND DATA TO MIRROR: {request}")
            await ws.send_json(request)

        if (datetime.now() - start_time).seconds >= 1:
            LOG.info(f'Object per second - {count}')
            count = 0
            start_time = datetime.now()
    else:
        LOG.debug(f"Loop exit with error message {close_msg}. "
                  f"LAST SUCCESS TS: {await client.get_timestamp()}")
        # codes are described in WebSocketCloseCodes.md; if you're changing this list please update readme file
        if close_code in (1000, 1001, 1002, 1006, 1012):
            raise errors.MirrorRestarting(code=close_code, msg=close_msg)
        elif close_code in (1003, 1011, 4000, 4001, 4002):
            mirror_fail_data_transaction.inc()
            raise errors.MirrorError(code=close_code, msg=close_msg)
        else:
            mirror_fail_data_transaction.inc()
            raise errors.WSMsgTypeClosedException(code=close_code, msg=close_msg)


def get_operation_type(op_type: str) -> Union[MongoMirrorOperation, MongoMirrorRequest, None]:
    try:
        return MongoMirrorOperation(op_type)
    except ValueError:
        try:
            return MongoMirrorRequest(op_type)
        except ValueError:
            pass


def connection():
    return ClientSession(
        connector=TCPConnector(
            limit=1,
            force_close=True,
            enable_cleanup_closed=True
        ),
        timeout=ClientTimeout(
            total=None,
            connect=None,
            sock_connect=2 * 60,
            sock_read=10 * 60
        )
    )


async def sync(mirror_url, client):
    try:
        async with connection() as session:
            ## async with session.ws_connect(mirror_url, headers={'Authorization': CLIENT_AUTH_TOKEN}) as ws:
            async with session.ws_connect(
                    mirror_url,
                    headers={'Authorization': CLIENT_AUTH_TOKEN},
                    max_msg_size=CLIENT_REQUEST_MAX_SIZE
            ) as ws:
                await processing(ws, client)
    except WSServerHandshakeError as error:
        if error.status == 403:
            LOG.warning('Not authorized')
        else:
            LOG.exception(error.message)
    except ClientConnectorError as error:
        raise errors.BrokenClientConnection(mirror_url, error)


class SyncRetry(retry_if_exception_type):
    def __call__(self, retry_state):
        if INITIAL_SYNC:
            return retry_never(retry_state)
        return super().__call__(retry_state)


@retry(retry=SyncRetry((errors.MirrorError,
                        errors.WSMsgTypeClosedException,
                        errors.BrokenClientConnection)),
       wait=wait_exponential(multiplier=DELTA_TIMEOUT_DURATION, exp_base=1),
       stop=stop_after_attempt(MAX_FAIL),
       reraise=True)
async def sync_session(args):
    if args.client_name not in CLIENTS:
        raise errors.ImproperlyConfigured(
            f"Wrong client name. Client name should be one of {', '.join(CLIENTS.keys())}"
        )
    async with CLIENTS[args.client_name](client_url=args.client_url, client_namespace=args.client_namespace,
                                         env_namespace=args.env_namespace,
                                         mirror_namespace=args.mirror_namespace,
                                         client_login=CLIENT_LOGIN,
                                         client_password=CLIENT_PASSWORD) as async_client:
        task = asyncio.create_task(sync(mirror_url=args.mirror_url, client=async_client))
        if await task:
            task.result()


async def main(args):
    if STARTUP_DELAY:
        await asyncio.sleep(STARTUP_DELAY)
    try:
        await sync_session(args)
    except (errors.MirrorClientException, RetryError) as ex:
        LOG.warning(f'Failed {args.client_name} - {ex}')
    except Exception as ex:
        LOG.error(f'Failed {args.client_name} client initialisation - {ex}', exc_info=True)
    finally:
        for task in asyncio.all_tasks():
            task.cancel()


def _handle_args():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mirror_url', '-m', help="Mirror server url", type=str, required=True)
    parser.add_argument('--client_url', '-u', help="Client db url", type=str, required=True)
    parser.add_argument('--client_name', '-n',
                        help=f"Client name [{'|'.join(CLIENTS.keys())}]", type=str, required=True)
    parser.add_argument('--client_namespace', '-ns',
                        help="Client namespace [db.collection||index]", type=str, required=True)
    parser.add_argument('--env_namespace', '-rns',
                        help="Environment namespace [RELEASE_NAME]", default='', type=str)
    parser.add_argument('--mirror_namespace', '-mns',
                        help="mirror namespace", default=None, type=str)
    parser.add_argument('--debug', dest='debug_log', action='store_true')
    return parser.parse_args()


if __name__ == '__main__':
    prometheus = None
    if ENABLE_PROMETHEUS:
        prometheus = {
            '_port': 9091,
            'tcp_params': {
                'reuse_address': True,
                'reuse_port': True
            }
        }
    log_level = os.getenv('LOGGING_LEVEL', 'INFO')
    LOG.info("Starting client")
    _update_client_mapping()
    arguments = _handle_args()
    logging.basicConfig(level="DEBUG" if arguments.debug_log else log_level)
    asyncio.set_event_loop_policy(EventLoopPolicy())
    loop = asyncio.get_event_loop()
    if arguments.debug_log:
        loop.set_debug(True)
    app_wrapper = metrics.ApplicationWrapper(_loop=loop, prometheus=prometheus)
    app_wrapper.add_coroutine(main(arguments))
    app_wrapper.run_all()

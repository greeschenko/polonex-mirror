import pytest

from mirror_clients.sync_session import get_operation_type, MongoMirrorOperation, MongoMirrorRequest


@pytest.mark.parametrize(
    ('op_type', 'expected'),
    [
        ('upsert', MongoMirrorOperation.UPSERT),
        ('timestamp-request', MongoMirrorRequest.TIMESTAMP),
        ('unknown_type', None)
    ]
)
def test_get_operation_type(op_type, expected):
    res = get_operation_type(op_type)
    assert res == expected

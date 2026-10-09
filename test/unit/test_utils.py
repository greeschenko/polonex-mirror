import pytest
from mirror_clients import sync_session
from mirror_clients.utils import get_elasticsearch_index_name


class TestUtils:

    async def test_update_client_mapping(self):
        assert len(sync_session.CLIENTS) == 0
        sync_session._update_client_mapping()
        assert len(sync_session.CLIENTS) > 0

    @pytest.mark.parametrize("namespace", [
        None,
        '',
        '__asdsad',
        '__asdsad',
        '#_asdsad',
        '\\_asdsad',
        'asdsa:sadsa',
        'asdsa#sadsa',
        'SsdsaSadsa',
        'Ssd.saSa*dsa',
    ])
    @pytest.mark.parametrize("index", [
        '_asdsad',
        '__asdsad',
        '__asdsad',
        '#_asdsad',
        '\\_asdsad',
        'asdsa:sadsa',
        'asdsa#sadsa',
        'SsdsaSadsa',
    ])
    def test_get_index_name(self, index, namespace):
        index_name = get_elasticsearch_index_name(index, namespace)
        assert not index_name.startswith('_')
        assert not index_name.startswith('#')
        assert not index_name.startswith("\\")
        assert "\\" not in index_name
        assert "#" not in index_name
        assert "." not in index_name
        if namespace and "*" in namespace:
            assert "*" in index_name
        assert index_name.islower()

    @pytest.mark.parametrize("index, namespace, kwargs, result", [
        ('a', 'a', {}, 'a_a'),
        ('a{b}', 'a', {}, 'a_a'),
        ('a {b} ', 'a', {}, 'a_a'),
        ('a{b}', 'a', {'b': 'b'}, 'a_ab'),
        ('a {b}', 'a', {'b': 'b'}, 'a_a_b'),
        ('procedures {sellingMethod}', 'prozorro-demo', {}, 'prozorro_demo_procedures'),
        ('procedures {sellingMethod}', 'prozorro-demo', {'sellingMethod': 'renewables'},
         'prozorro_demo_procedures_renewables'),
        ('procedures_{sellingMethod}', 'prozorro-demo', {'sellingMethod': 'renewables'},
         'prozorro_demo_procedures_renewables'),
        ('procedures_{sellingMethod}', '_prozorro-demo', {'sellingMethod': 'renewables'},
         'prozorro_demo_procedures_renewables'),
        ('procedures_{sellingMethod}', '_+prozorro-demo', {'sellingMethod': 'renewables'},
         'prozorro_demo_procedures_renewables'),
        ('procedures_{sellingMethod}', 'prozorro-demo', {'selling': 'renewables'},
         'prozorro_demo_procedures'),
        ('procedures__{sellingMethod}', 'prozorro-demo', {'selling': 'renewables'},
         'prozorro_demo_procedures'),
        ('procedures_{sellingMethod}_*', 'prozorro-demo', {}, 'prozorro_demo_procedures_*'),
    ])
    def test_get_formatted_index_name(self, index, namespace, kwargs, result):
        index_name = get_elasticsearch_index_name(index, namespace, **kwargs)
        assert index_name == result

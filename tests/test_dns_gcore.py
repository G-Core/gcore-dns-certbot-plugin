import json
import pytest
import responses

from certbot_dns_gcore.dns_gcore import _GCoreClient
from tests.conftest import txt_data_expected1, txt_data_expected2


@pytest.mark.parametrize('kwargs', ({'token': None}, {'login': 'user'}, {'password': 'test'}))
def test_gcoreclient_fail(kwargs):
    # check
    with pytest.raises(ValueError):
        _GCoreClient(**kwargs)


@responses.activate
@pytest.mark.parametrize('kwargs', ({'token': '123'}, {'login': 'user', 'password': 'test'}))
def test_add_txt_record_success(kwargs, record_payload, mock_auth, mock_get_zones, mock_post_record):
    # act # check
    assert _GCoreClient(**kwargs).add_txt_record(**record_payload) is None


@responses.activate
def test_update_txt_record_no_duplicates(record_payload, mock_auth, mock_dns_api, rrset_exists_two_records, kwargs={'token': '123'}):
    _GCoreClient(**kwargs).add_txt_record(**record_payload)
    # post
    assert mock_dns_api.calls[1].request.body == b'{"resource_records": [{"content": ["123456790"], "enabled": true}], "ttl": 300}'
    # post: should get conflict on post
    assert mock_dns_api.calls[1].response.status_code == 409
    # get: should get 2 records
    assert mock_dns_api.calls[2].response._content == b'{"resource_records": [{"content": ["coexisting content"], "enabled": true}, {"content": ["123456790"], "enabled": true}], "ttl": 300}'
    # put: expect the original payload (no duplicate) in put request not to cause _two or more records have same content_ dnsapi error
    # could have checked count only, but comparing original content with payload
    assert sorted(json.loads(mock_dns_api.calls[3].request.body).items()) == sorted(json.loads(rrset_exists_two_records).items())


@responses.activate
@pytest.mark.parametrize('kwargs', ({'token': '123'}, {'login': 'user', 'password': 'test'}))
def test_del_txt_record_success(kwargs, record_payload, mock_auth, mock_get_zones, mock_get_record, mock_del_record):
    # init
    record_payload.pop('record_content')
    record_payload.pop('record_ttl')

    # act # check
    assert _GCoreClient(**kwargs).del_txt_record(**record_payload) is None


@pytest.mark.parametrize('in_data, out_data', (
    (['text'], txt_data_expected1()), (['text1', 'text2'], txt_data_expected2()),
))
def test_data_for_txt(in_data, out_data):
    # check
    assert _GCoreClient._data_for_txt(300, in_data) == out_data


@responses.activate
@pytest.mark.parametrize('subdomain', ('test1.example.com', 'test2.test1.example.com', 'test3.test2.test1.example.com'))
def test_find_zone_name_success(record_payload, subdomain, mock_auth, mock_get_zones):
    # check
    assert _GCoreClient(token='test')._find_zone_name(subdomain) == record_payload['domain']


def _rrset_url(record_payload):
    from certbot_dns_gcore.api_gcore import GCoreClient
    return (f'{GCoreClient._dns_api_url}/{GCoreClient._root_zones}/'
            f'{record_payload["domain"]}/{record_payload["record_name"]}/TXT')


@responses.activate
def test_del_txt_record_keeps_other_values(record_payload, rrset_exists_two_records, mock_auth, mock_get_zones):
    url = _rrset_url(record_payload)
    responses.add(responses.GET, url, json=json.loads(rrset_exists_two_records), status=200)
    responses.add(responses.PUT, url, json={}, status=200)

    _GCoreClient(token='123').del_txt_record(
        record_payload['domain'], record_payload['record_name'], record_payload['record_content'])

    methods = [c.request.method for c in responses.calls]
    assert 'DELETE' not in methods
    put = [c for c in responses.calls if c.request.method == 'PUT'][0]
    assert json.loads(put.request.body) == {
        'resource_records': [{'content': ['coexisting content'], 'enabled': True}], 'ttl': 300}


@responses.activate
def test_del_txt_record_deletes_rrset_when_last_value(record_payload, mock_auth, mock_get_zones, mock_del_record):
    url = _rrset_url(record_payload)
    responses.add(responses.GET, url, status=200, json={
        'resource_records': [{'content': [record_payload['record_content']], 'enabled': True}], 'ttl': 300})

    _GCoreClient(token='123').del_txt_record(
        record_payload['domain'], record_payload['record_name'], record_payload['record_content'])

    methods = [c.request.method for c in responses.calls]
    assert 'DELETE' in methods and 'PUT' not in methods


@responses.activate
def test_del_txt_record_value_absent_is_noop(record_payload, mock_auth, mock_get_zones):
    url = _rrset_url(record_payload)
    responses.add(responses.GET, url, status=200, json={
        'resource_records': [{'content': ['someone else'], 'enabled': True}], 'ttl': 300})

    _GCoreClient(token='123').del_txt_record(
        record_payload['domain'], record_payload['record_name'], record_payload['record_content'])

    methods = [c.request.method for c in responses.calls]
    assert 'DELETE' not in methods and 'PUT' not in methods


def test_cleanup_passes_validation_value():
    from unittest import mock
    from certbot_dns_gcore.dns_gcore import Authenticator
    auth = Authenticator.__new__(Authenticator)
    client = mock.Mock()
    with mock.patch.object(Authenticator, '_get_client', return_value=client):
        auth._cleanup('example.com', '_acme-challenge.example.com', 'my-challenge')
    client.del_txt_record.assert_called_once_with('example.com', '_acme-challenge.example.com', 'my-challenge')

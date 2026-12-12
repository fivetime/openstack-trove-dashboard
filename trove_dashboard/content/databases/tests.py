# Copyright 2013 Mirantis Inc.
# Copyright 2013 Rackspace Hosting.
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import logging
import unittest
from unittest import mock

import django
from django import http
from django.test.utils import override_settings
from django.urls import reverse
from horizon import exceptions
from openstack_auth import policy
from openstack_dashboard import api as dash_api
from troveclient import common
from troveclient.v1 import datastores
from troveclient.v1 import instances

from trove_dashboard import api
from trove_dashboard.content.databases import forms
from trove_dashboard.content.databases import tables
from trove_dashboard.content.databases import views
from trove_dashboard.content.databases.upgrade import versions
from trove_dashboard.content.databases.workflows import create_instance
from trove_dashboard.test import helpers as test
from trove_dashboard.test.test_data import trove_data
from trove_dashboard.utils import common as common_utils

INDEX_URL = reverse('horizon:project:databases:index')
LAUNCH_URL = reverse('horizon:project:databases:launch')
DETAILS_URL = reverse('horizon:project:databases:detail', args=['id'])


def _instance(datastore='mysql', version='8.4', **data):
    return instances.Instance(instances.Instances(None), dict(
        trove_data.DATABASE_DATA_ONE,
        datastore={'type': datastore, 'version': version}, **data),
        loaded=True)


def _dual_stack(**data):
    return _instance(
        ip=['10.0.0.3', '2001:db8::3'],
        addresses=[{'type': 'private', 'address': '10.0.0.3'},
                   {'type': 'private', 'address': '2001:db8::3'}], **data)


def _version(name, number=None):
    return datastores.DatastoreVersion(
        datastores.DatastoreVersions(None),
        {'id': 'id-' + name, 'name': name, 'version': number or name},
        loaded=True)


class DatabaseTests(test.TestCase):
    @test.create_mocks(
        {api.trove: ('instance_get', 'instance_list', 'flavor_list')})
    def test_index(self):
        # Mock database instances
        databases = common.Paginated(self.databases.list())
        self.mock_instance_list.return_value = databases
        # Mock flavors
        self.mock_flavor_list.return_value = self.flavors.list()

        res = self.client.get(INDEX_URL)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        replica_id = databases[-1].replicas[0]['id']
        self.mock_instance_get.assert_called_once_with(test.IsHttpRequest(),
                                                       replica_id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/index.html')
        # Check the Host column displaying ip or hostname
        self.assertContains(res, '10.0.0.3')
        self.assertContains(res, 'trove.instance-2.com')

    @test.create_mocks(
        {api.trove: ('instance_get', 'instance_list', 'flavor_list')})
    def test_index_flavor_exception(self):
        # Mock database instances
        databases = common.Paginated(self.databases.list())
        self.mock_instance_list.return_value = databases
        # Mock flavors
        self.mock_flavor_list.side_effect = self.exceptions.trove

        res = self.client.get(INDEX_URL)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        replica_id = databases[-1].replicas[0]['id']
        self.mock_instance_get.assert_called_once_with(test.IsHttpRequest(),
                                                       replica_id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/index.html')
        self.assertMessageCount(res, error=1)

    @test.create_mocks(
        {api.trove: ('instance_get', 'instance_list',)})
    def test_index_list_exception(self):
        # Mock database instances
        self.mock_instance_list.side_effect = self.exceptions.trove

        res = self.client.get(INDEX_URL)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        self.assertTemplateUsed(res, 'project/databases/index.html')
        self.assertMessageCount(res, error=1)

    @test.create_mocks(
        {api.trove: ('instance_get', 'instance_list', 'flavor_list')})
    def test_index_pagination(self):
        # Mock database instances
        databases = self.databases.list()
        last_record = databases[-1]
        databases = common.Paginated(databases, next_marker="foo")
        self.mock_instance_list.return_value = databases
        # Mock flavors
        self.mock_flavor_list.return_value = self.flavors.list()

        res = self.client.get(INDEX_URL)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        replica_id = databases[-1].replicas[0]['id']
        self.mock_instance_get.assert_called_once_with(test.IsHttpRequest(),
                                                       replica_id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/index.html')
        self.assertContains(
            res, 'marker=' + last_record.id)

    @test.create_mocks(
        {api.trove: ('instance_get', 'instance_list', 'flavor_list')})
    def test_index_flavor_list_exception(self):
        # Mocking instances.
        databases = common.Paginated(self.databases.list())
        self.mock_instance_list.return_value = databases
        # Mocking flavor list with raising an exception.
        self.mock_flavor_list.side_effect = self.exceptions.trove

        res = self.client.get(INDEX_URL)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        replica_id = databases[-1].replicas[0]['id']
        self.mock_instance_get.assert_called_once_with(test.IsHttpRequest(),
                                                       replica_id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/index.html')
        self.assertMessageCount(res, error=1)

    @test.create_mocks({
        api.trove: ('backup_list', 'configuration_list', 'datastore_flavors',
                    'datastore_list', 'datastore_version_list', 'flavor_list',
                    'instance_list'),
        dash_api.cinder: ('volume_type_list',),
        dash_api.neutron: ('network_list_for_tenant',),
        dash_api.nova: ('availability_zone_list',),
        policy: ('check',),
    })
    def test_launch_instance(self):
        self.mock_check.return_value = True
        self.mock_datastore_flavors.return_value = self.flavors.list()
        self.mock_backup_list.return_value = self.database_backups.list()
        self.mock_configuration_list.return_value = []
        self.mock_instance_list.return_value = self.databases.list()
        # Mock datastores
        self.mock_datastore_list.return_value = self.datastores.list()
        # Mock datastore versions
        self.mock_datastore_version_list.return_value = (
            self.datastore_versions.list())

        self.mock_volume_type_list.return_value = []

        self.mock_network_list_for_tenant.return_value = self.networks.list()

        self.mock_availability_zone_list.return_value = (
            self.availability_zones.list())

        res = self.client.get(LAUNCH_URL)
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_check, 5, mock.call((), test.IsHttpRequest()))
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_flavors, 20,
            mock.call(test.IsHttpRequest(),
                      test.IsA(str),
                      test.IsA(str)))
        self.mock_backup_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_configuration_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_datastore_list.assert_called_once_with(test.IsHttpRequest())
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_version_list, 4,
            mock.call(test.IsHttpRequest(), test.IsA(str)))
        self.mock_volume_type_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_network_list_for_tenant.assert_called_once_with(
            test.IsHttpRequest(), self.tenant.id,
            include_pre_auto_allocate=True)
        self.mock_availability_zone_list.assert_called_once_with(
            test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/launch.html')

    # django 1.7 and later does not handle the thrown Http302
    # exception well enough.
    # TODO(mrunge): re-check when django-1.8 is stable
    @unittest.skipIf(django.VERSION >= (1, 7, 0),
                     'Currently skipped with Django >= 1.7')
    @test.create_mocks({api.trove: ('flavor_list',)})
    def test_launch_instance_exception_on_flavors(self):
        trove_exception = self.exceptions.nova
        self.mock_flavor_list.side_effect = trove_exception

        toSuppress = ["trove_dashboard.content.databases."
                      "workflows.create_instance",
                      "horizon.workflows.base"]

        # Suppress expected log messages in the test output
        loggers = []
        for cls in toSuppress:
            logger = logging.getLogger(cls)
            loggers.append((logger, logger.getEffectiveLevel()))
            logger.setLevel(logging.CRITICAL)

        try:
            with self.assertRaises(exceptions.Http302):
                self.client.get(LAUNCH_URL)
                self.mock_datastore_flavors.assert_called_once_with(
                    test.IsHttpRequest(), mock.ANY, mock.ANY)

        finally:
            # Restore the previous log levels
            for (log, level) in loggers:
                log.setLevel(level)

    @test.create_mocks({
        api.trove: ('backup_list', 'configuration_list', 'datastore_flavors',
                    'datastore_list', 'datastore_version_list', 'flavor_list',
                    'instance_create', 'instance_list'),
        dash_api.cinder: ('volume_type_list',),
        dash_api.neutron: ('network_list_for_tenant',),
        dash_api.nova: ('availability_zone_list',),
        policy: ('check',),
    })
    def test_create_simple_instance(self):
        self.mock_check.return_value = True
        self.mock_datastore_flavors.return_value = self.flavors.list()
        self.mock_backup_list.return_value = self.database_backups.list()
        self.mock_instance_list.return_value = self.databases.list()
        # Mock datastores
        self.mock_datastore_list.return_value = self.datastores.list()
        # Mock datastore versions
        self.mock_datastore_version_list.return_value = (
            self.datastore_versions.list())

        self.mock_volume_type_list.return_value = []

        self.mock_network_list_for_tenant.return_value = self.networks.list()

        nics = [{"network_id": self.networks.first().id}]

        datastore = 'mysql'
        datastore_version = '5.5'
        field_name = self._build_flavor_widget_name(datastore,
                                                    datastore_version)
        self.mock_availability_zone_list.return_value = (
            self.availability_zones.list())

        # Mock create database call
        self.mock_instance_create.return_value = self.databases.first()

        post = {
            'name': "MyDB",
            'volume': '1',
            'flavor': 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'datastore': field_name,
            field_name: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'network': self.networks.first().id,
            'volume_type': 'no_type'
        }

        res = self.client.post(LAUNCH_URL, post)
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_check, 5, mock.call((), test.IsHttpRequest()))
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_flavors, 20,
            mock.call(test.IsHttpRequest(),
                      test.IsA(str),
                      test.IsA(str)))
        self.mock_backup_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_datastore_list.assert_called_once_with(test.IsHttpRequest())
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_version_list, 4,
            mock.call(test.IsHttpRequest(), test.IsA(str)))
        self.mock_volume_type_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_network_list_for_tenant.assert_called_once_with(
            test.IsHttpRequest(), self.tenant.id,
            include_pre_auto_allocate=True)
        self.mock_availability_zone_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_create.assert_called_once_with(
            test.IsHttpRequest(),
            test.IsA(str),
            test.IsA(int),
            test.IsA(str),
            databases=None,
            datastore=datastore,
            datastore_version=datastore_version,
            restore_point=None,
            replica_of=None,
            configuration=None,
            users=None,
            nics=nics,
            replica_count=None,
            volume_type=None,
            locality=None,
            availability_zone=test.IsA(str),
            access=None,
            modules=None)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('backup_list', 'configuration_list', 'datastore_flavors',
                    'datastore_list', 'datastore_version_list', 'flavor_list',
                    'instance_create', 'instance_list'),
        dash_api.cinder: ('volume_type_list',),
        dash_api.neutron: ('network_list_for_tenant',),
        dash_api.nova: ('availability_zone_list',),
        policy: ('check',),
    })
    def test_create_simple_instance_exception(self):
        self.mock_check.return_value = True
        trove_exception = self.exceptions.nova
        self.mock_datastore_flavors.return_value = self.flavors.list()
        self.mock_backup_list.return_value = self.database_backups.list()
        self.mock_instance_list.return_value = self.databases.list()
        # Mock datastores
        self.mock_datastore_list.return_value = self.datastores.list()
        # Mock datastore versions
        self.mock_datastore_version_list.return_value = (
            self.datastore_versions.list())

        self.mock_volume_type_list.return_value = []

        self.mock_network_list_for_tenant.return_value = self.networks.list()

        nics = [{"network_id": self.networks.first().id}]

        datastore = 'mysql'
        datastore_version = '5.5'
        field_name = self._build_flavor_widget_name(datastore,
                                                    datastore_version)
        self.mock_availability_zone_list.return_value = (
            self.availability_zones.list())

        # Mock create database call
        self.mock_instance_create.side_effect = trove_exception

        post = {
            'name': "MyDB",
            'volume': '1',
            'flavor': 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'datastore': field_name,
            field_name: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'network': self.networks.first().id,
            'volume_type': 'no_type'
        }

        res = self.client.post(LAUNCH_URL, post)
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_check, 5, mock.call((), test.IsHttpRequest()))
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_flavors, 20,
            mock.call(test.IsHttpRequest(),
                      test.IsA(str),
                      test.IsA(str)))
        self.mock_backup_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_datastore_list.assert_called_once_with(test.IsHttpRequest())
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_version_list, 4,
            mock.call(test.IsHttpRequest(), test.IsA(str)))
        self.mock_volume_type_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_network_list_for_tenant.assert_called_once_with(
            test.IsHttpRequest(), self.tenant.id,
            include_pre_auto_allocate=True)
        self.mock_availability_zone_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_create.assert_called_once_with(
            test.IsHttpRequest(),
            test.IsA(str),
            test.IsA(int),
            test.IsA(str),
            databases=None,
            datastore=datastore,
            datastore_version=datastore_version,
            restore_point=None,
            replica_of=None,
            configuration=None,
            users=None,
            nics=nics,
            replica_count=None,
            volume_type=None,
            locality=None,
            availability_zone=test.IsA(str),
            access=None,
            modules=None)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_get', 'flavor_get', 'root_show')
    })
    def _test_details(self, database, test_text, assert_contains=True):
        self.mock_instance_get.return_value = database
        self.mock_flavor_get.return_value = self.flavors.first()
        self.mock_root_show.return_value = self.database_user_roots.first()

        # Suppress expected log messages in the test output
        loggers = []
        toSuppress = ["trove_dashboard.content.databases.tabs",
                      "horizon.tables"]
        for cls in toSuppress:
            logger = logging.getLogger(cls)
            loggers.append((logger, logger.getEffectiveLevel()))
            logger.setLevel(logging.CRITICAL)
        try:
            res = self.client.get(DETAILS_URL)
            self.mock_instance_get.assert_called_once_with(
                test.IsHttpRequest(), test.IsA(str))
            self.mock_flavor_get.assert_called_once_with(
                test.IsHttpRequest(), test.IsA(str))
            self.mock_root_show.assert_called_once_with(
                test.IsHttpRequest(), test.IsA(str))
            self.assertTemplateUsed(res, 'project/databases/'
                                         '_detail_overview.html')
            if assert_contains:
                self.assertContains(res, test_text)
            else:
                self.assertNotContains(res, test_text)
        finally:
            # Restore the previous log levels
            for (log, level) in loggers:
                log.setLevel(level)

    def test_details_with_ip(self):
        database = self.databases.first()
        self._test_details(database, database.ip[0])

    def test_details_with_both_address_families(self):
        for datastore, examples in (
                ('mysql', ('mysql -h 2001:db8::3 -u',
                           '@10.0.0.3:3306/', '@[2001:db8::3]:3306/')),
                ('postgresql', ('psql -h 10.0.0.3 -p', 'psql -h 2001:db8::3 ',
                                '@[2001:db8::3]:5432/')),
                ('redis', ('redis-cli -c -h 10.0.0.3<',
                           'redis-cli -c -h 2001:db8::3<')),
                ('mongodb', ('mongo --host 10.0.0.3<',
                             'mongo --host [2001:db8::3] --ipv6<',
                             '@][2001:db8::3]:27017/')),
                ('cassandra', ('cqlsh 10.0.0.3 9042',
                               'cqlsh 2001:db8::3 9042')),
                ('couchbase', ('http://10.0.0.3:8091',
                               'http://[2001:db8::3]:8091'))):
            database = _dual_stack(datastore=datastore)
            for example in examples:
                with self.subTest(datastore=datastore, example=example):
                    self._test_details(database, example)

    def test_details_of_a_frozen_instance(self):
        database = _instance(frozen=True, status='FROZEN',
                             frozen_at='2026-12-09T14:00:00',
                             frozen_reason='subscription ended')
        self._test_details(database, 'subscription ended')

    def test_details_of_an_instance_not_frozen(self):
        database = _instance(frozen=False, frozen_at=None, frozen_reason=None)
        self._test_details(database, 'Frozen', assert_contains=False)

    def test_details_with_hostname(self):
        database = self.databases.list()[1]
        self._test_details(database, database.hostname)

    def test_details_without_locality(self):
        database = self.databases.list()[1]
        self._test_details(database, "Location Policy", assert_contains=False)

    def test_details_with_locality(self):
        database = self.databases.first()
        self._test_details(database, "Location Policy")

    def test_create_database(self):
        database = self.databases.first()

        url = reverse('horizon:project:databases:create_database',
                      args=[database.id])
        res = self.client.get(url)
        self.assertTemplateUsed(res, 'project/databases/create_database.html')

    @test.create_mocks({api.trove: ('database_create',)})
    def test_create_new_database(self):
        new_database = {
            "status": "ACTIVE",
            "updated": "2013-08-12T22:00:09",
            "name": "NewDB",
            "links": [],
            "created": "2013-08-12T22:00:03",
            "ip": [
                "10.0.0.3",
            ],
            "volume": {
                "used": 0.13,
                "size": 1,
            },
            "flavor": {
                "id": "1",
                "links": [],
            },
            "datastore": {
                "type": "mysql",
                "version": "5.5"
            },
            "id": "12345678-73db-4e23-b52e-368937d72719",
        }

        self.mock_database_create.return_value = new_database

        url = reverse('horizon:project:databases:create_database',
                      args=['id'])
        post = {
            'method': 'CreateDatabaseForm',
            'instance_id': 'id',
            'name': 'NewDB'}

        res = self.client.post(url, post)
        self.mock_database_create.assert_called_once_with(
            test.IsHttpRequest(), 'id', 'NewDB', character_set='',
            collation='')
        self.assertNoFormErrors(res)
        self.assertMessageCount(success=1)

    @test.create_mocks({api.trove: ('database_create',)})
    def test_create_new_database_exception(self):
        self.mock_database_create.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:create_database',
                      args=['id'])
        post = {
            'method': 'CreateDatabaseForm',
            'instance_id': 'id',
            'name': 'NewDB'}

        res = self.client.post(url, post)
        self.mock_database_create.assert_called_once_with(
            test.IsHttpRequest(), 'id', 'NewDB', character_set='',
            collation='')
        self.assertEqual(res.status_code, 302)

    @test.create_mocks({api.trove: ('instance_get', 'root_show')})
    def test_show_root(self):
        database = self.databases.first()
        database.id = 'id'
        user = self.database_user_roots.first()

        self.mock_instance_get.return_value = database
        self.mock_root_show.return_value = user

        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        res = self.client.get(url)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_root_show, 2,
            mock.call(test.IsHttpRequest(), database.id))
        self.assertTemplateUsed(
            res, 'project/databases/manage_root.html')

    @test.create_mocks({api.trove: ('instance_get', 'root_show')})
    def test_show_root_exception(self):
        database = self.databases.first()

        self.mock_instance_get.return_value = database
        self.mock_root_show.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        res = self.client.get(url)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_root_show.assert_called_once_with(
            test.IsHttpRequest(), 'id')
        self.assertRedirectsNoFollow(res, DETAILS_URL)

    @test.create_mocks({api.trove: ('root_enable',)})
    def test_enable_root(self):
        self.mock_root_enable.return_value = ("root", "password")

        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        form_data = {"action": "manage_root__enable_root_action__%s" % 'id'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id'}

        enable_root_info_list = []
        enable_root_info = views.EnableRootInfo('id', 'inst1', False, '')
        enable_root_info_list.append(enable_root_info)

        table = tables.ManageRootTable(req, enable_root_info_list, **kwargs)
        table.maybe_handle()

        self.mock_root_enable.assert_called_once_with(
            test.IsHttpRequest(), ['id'])
        self.assertEqual(table.data[0].enabled, True)
        self.assertEqual(table.data[0].password, "password")

    @test.create_mocks({api.trove: ('root_enable',)})
    def test_enable_root_exception(self):
        self.mock_root_enable.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        form_data = {"action": "manage_root__enable_root_action__%s" % 'id'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id'}

        enable_root_info_list = []
        enable_root_info = views.EnableRootInfo('id', 'inst1', False, '')
        enable_root_info_list.append(enable_root_info)

        table = tables.ManageRootTable(req, enable_root_info_list, **kwargs)
        table.maybe_handle()

        self.mock_root_enable.assert_called_once_with(
            test.IsHttpRequest(), ['id'])
        self.assertNotEqual(table.data[0].enabled, True)
        self.assertNotEqual(table.data[0].password, "password")

    @test.create_mocks({api.trove: ('root_disable',)})
    def test_disable_root(self):
        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        form_data = {"action": "manage_root__disable_root_action__%s" % 'id'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id'}

        enable_root_info_list = []
        enable_root_info = views.EnableRootInfo(
            'id', 'inst1', True, 'password')
        enable_root_info_list.append(enable_root_info)

        table = tables.ManageRootTable(req, enable_root_info_list, **kwargs)
        table.maybe_handle()

        self.mock_root_disable.assert_called_once_with(
            test.IsHttpRequest(), 'id')
        self.assertEqual(table.data[0].enabled, True)
        self.assertIsNone(table.data[0].password)

    @test.create_mocks({api.trove: ('root_disable',)})
    def test_disable_root_exception(self):
        self.mock_root_disable.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:manage_root',
                      args=['id'])
        form_data = {"action": "manage_root__disable_root_action__%s" % 'id'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id'}

        enable_root_info_list = []
        enable_root_info = views.EnableRootInfo(
            'id', 'inst1', True, 'password')
        enable_root_info_list.append(enable_root_info)

        table = tables.ManageRootTable(req, enable_root_info_list, **kwargs)
        table.maybe_handle()

        self.mock_root_disable.assert_called_once_with(
            test.IsHttpRequest(), 'id')
        self.assertEqual(table.data[0].enabled, True)
        self.assertEqual(table.data[0].password, "password")

    @test.create_mocks({
        api.trove: ('instance_get', 'flavor_get', 'user_delete', 'users_list',
                    'user_list_access')
    })
    def test_user_delete(self):
        database = self.databases.first()
        user = self.database_users.first()
        user_db = self.database_user_dbs.first()

        database_id = database.id
        # Instead of using the user's ID, the api uses the user's name. BOOO!
        user_id = user.name + "@" + user.host

        # views.py: DetailView.get_data
        self.mock_instance_get.return_value = database
        self.mock_flavor_get.return_value = self.flavors.first()

        # tabs.py: UserTab.get_user_data
        self.mock_users_list.return_value = [user]
        self.mock_user_list_access.return_value = [user_db]

        # tables.py: DeleteUser.delete
        self.mock_user_delete.return_value = None

        details_url = reverse('horizon:project:databases:detail',
                              args=[database_id])
        url = details_url + '?tab=instance_details__users_tab'
        action_string = "users__delete__%s" % user_id
        form_data = {'action': action_string}
        res = self.client.post(url, form_data)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_flavor_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_users_list.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_user_list_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str), test.IsA(str),
            host=test.IsA(str))
        self.mock_user_delete.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str),
            test.IsA(str), host=test.IsA(str))
        self.assertRedirectsNoFollow(res, url)

    def test_create_user(self):
        user = self.users.first()

        url = reverse('horizon:project:databases:create_user',
                      args=[user.id])
        res = self.client.get(url)
        self.assertTemplateUsed(res, 'project/databases/create_user.html')

    @test.create_mocks({api.trove: ('user_create',)})
    def test_create_new_user(self):
        database = self.databases.first()
        user = self.users.first()

        new_user = {
            "name": "Test_User2",
            "host": "%",
            "databases": ["TestDB"],
        }

        self.mock_user_create.return_value = new_user

        url = reverse('horizon:project:databases:create_user',
                      args=[database.id])
        post = {
            'method': 'CreateUserForm',
            'instance_id': database.id,
            'name': user.name,
            'password': 'password'}

        res = self.client.post(url, post)
        self.mock_user_create.assert_called_once_with(
            test.IsHttpRequest(), database.id, user.name, 'password',
            host='', databases=[])
        self.assertNoFormErrors(res)
        self.assertMessageCount(success=1)

    @test.create_mocks({api.trove: ('user_create',)})
    def test_create_new_user_exception(self):
        self.mock_user_create.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:create_user',
                      args=['id'])
        post = {
            'method': 'CreateUserForm',
            'instance_id': 'id',
            'name': 'name',
            'password': 'password'}

        res = self.client.post(url, post)
        self.mock_user_create.assert_called_once_with(
            test.IsHttpRequest(), 'id', 'name', 'password',
            host='', databases=[])
        self.assertEqual(res.status_code, 302)

    @test.create_mocks({api.trove: ('user_update_attributes',)})
    def test_edit_user(self):
        database = self.databases.first()
        user = self.users.first()

        url = reverse('horizon:project:databases:edit_user',
                      args=[database.id, user.name, '%'])
        post = {
            'method': 'EditUserForm',
            'instance_id': database.id,
            'user_name': user.name,
            'user_host': '%',
            'new_name': 'new_name',
            'new_password': 'new_password',
            'new_host': '127.0.0.1'}

        res = self.client.post(url, post)
        self.mock_user_update_attributes.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str),
            test.IsA(str), host=test.IsA(str),
            new_name=test.IsA(str),
            new_password=test.IsA(str),
            new_host=test.IsA(str))
        self.assertNoFormErrors(res)
        self.assertMessageCount(success=1)

    @test.create_mocks({api.trove: ('user_update_attributes',)})
    def test_edit_user_exception(self):
        database = self.databases.first()
        user = self.users.first()

        url = reverse('horizon:project:databases:edit_user',
                      args=[database.id, user.name, '%'])
        post = {
            'method': 'EditUserForm',
            'instance_id': database.id,
            'user_name': user.name,
            'new_name': 'new_name',
            'user_host': '%',
            'new_password': 'new_password',
            'new_host': '127.0.0.1'}

        res = self.client.post(url, post)
        self.mock_user_update_attributes.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str),
            test.IsA(str), host=test.IsA(str),
            new_name=test.IsA(str),
            new_password=test.IsA(str),
            new_host=test.IsA(str))
        self.assertEqual(res.status_code, 302)

    def test_edit_user_no_values(self):
        database = self.databases.first()
        user = self.users.first()

        url = reverse('horizon:project:databases:edit_user',
                      args=[database.id, user.name, '%'])
        post = {
            'method': 'EditUserForm',
            'instance_id': database.id,
            'user_name': user.name,
            'user_host': '%'}
        res = self.client.post(url, post)

        msg = forms.EditUserForm.validation_error_message
        self.assertFormError(res.context["form"], None, [msg])

    @test.create_mocks({api.trove: ('database_list', 'user_show_access')})
    def test_access_detail_get(self):
        self.mock_database_list.return_value = self.databases.list()
        self.mock_user_show_access.return_value = self.databases.list()

        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        res = self.client.get(url)
        self.mock_database_list.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_user_show_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str),
            test.IsA(str), host=test.IsA(str))
        self.assertTemplateUsed(
            res, 'project/databases/access_detail.html')

    @test.create_mocks({api.trove: ('database_list', 'user_show_access')})
    def test_access_detail_get_exception(self):
        self.mock_database_list.return_value = self.databases.list()
        self.mock_user_show_access.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        res = self.client.get(url)
        self.mock_database_list.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_user_show_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str),
            test.IsA(str), host=test.IsA(str))
        self.assertRedirectsNoFollow(res, DETAILS_URL)

    @test.create_mocks({api.trove: ('user_grant_access',)})
    def test_detail_grant_access(self):
        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        form_data = {"action": "access__grant_access__%s" % 'db1'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id', 'user_name': 'name', 'user_host': '%'}

        db_access_list = []
        db_access = views.DBAccess('db1', False)
        db_access_list.append(db_access)

        table = tables.AccessTable(req, db_access_list, **kwargs)
        handled = table.maybe_handle()

        self.mock_user_grant_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str), test.IsA(str),
            [test.IsA(str)], host=test.IsA(str))
        handled_url = handled['location']
        self.assertEqual(handled_url, url)

    @test.create_mocks({api.trove: ('user_grant_access',)})
    def test_detail_grant_access_exception(self):
        self.mock_user_grant_access.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        form_data = {"action": "access__grant_access__%s" % 'db1'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id', 'user_name': 'name', 'user_host': '%'}

        db_access_list = []
        db_access = views.DBAccess('db1', False)
        db_access_list.append(db_access)

        table = tables.AccessTable(req, db_access_list, **kwargs)
        handled = table.maybe_handle()

        self.mock_user_grant_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str), test.IsA(str),
            [test.IsA(str)], host=test.IsA(str))
        handled_url = handled['location']
        self.assertEqual(handled_url, url)

    @test.create_mocks({api.trove: ('user_revoke_access',)})
    def test_detail_revoke_access(self):
        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        form_data = {"action": "access__revoke_access__%s" % 'db1'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id', 'user_name': 'name', 'user_host': '%'}

        db_access_list = []
        db_access = views.DBAccess('db1', True)
        db_access_list.append(db_access)

        table = tables.AccessTable(req, db_access_list, **kwargs)
        handled = table.maybe_handle()

        self.mock_user_revoke_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str), test.IsA(str),
            test.IsA(str), host=test.IsA(str))
        handled_url = handled['location']
        self.assertEqual(handled_url, url)

    @test.create_mocks({api.trove: ('user_revoke_access',)})
    def test_detail_revoke_access_exception(self):
        self.mock_user_revoke_access.side_effect = self.exceptions.trove

        url = reverse('horizon:project:databases:access_detail',
                      args=['id', 'name', 'host'])
        form_data = {"action": "access__revoke_access__%s" % 'db1'}
        req = self.factory.post(url, form_data)

        kwargs = {'instance_id': 'id', 'user_name': 'name', 'user_host': '%'}

        db_access_list = []
        db_access = views.DBAccess('db1', True)
        db_access_list.append(db_access)

        table = tables.AccessTable(req, db_access_list, **kwargs)
        handled = table.maybe_handle()

        self.mock_user_revoke_access.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str), test.IsA(str),
            test.IsA(str), host=test.IsA(str))
        handled_url = handled['location']
        self.assertEqual(handled_url, url)

    @test.create_mocks({
        api.trove: ('instance_get', 'instance_resize_volume')})
    def test_resize_volume(self):
        database = self.databases.first()
        database_id = database.id
        database_size = database.volume.get('size')

        # views.py: DetailView.get_data
        self.mock_instance_get.return_value = database

        # forms.py: ResizeVolumeForm.handle
        self.mock_instance_resize_volume.return_value = None

        url = reverse('horizon:project:databases:resize_volume',
                      args=[database_id])
        post = {
            'instance_id': database_id,
            'orig_size': database_size,
            'new_size': database_size + 1,
        }
        res = self.client.post(url, post)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_instance_resize_volume.assert_called_once_with(
            test.IsHttpRequest(), database_id, test.IsA(int))
        self.assertNoFormErrors(res)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({api.trove: ('instance_get', )})
    def test_resize_volume_bad_value(self):
        database = self.databases.first()
        database_id = database.id
        database_size = database.volume.get('size')

        # views.py: DetailView.get_data
        self.mock_instance_get.return_value = database

        url = reverse('horizon:project:databases:resize_volume',
                      args=[database_id])
        post = {
            'instance_id': database_id,
            'orig_size': database_size,
            'new_size': database_size - 1,
        }
        res = self.client.post(url, post)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.assertContains(
            res, "The new volume size must not be smaller than the current "
                 "size.")

    @test.create_mocks({
        api.trove: ('instance_get', 'instance_resize_volume')})
    def test_resize_volume_to_the_current_size(self):
        # Trove grows the filesystem again: the retry of a failed resize.
        database = self.databases.first()
        database_size = database.volume.get('size')
        self.mock_instance_get.return_value = database
        self.mock_instance_resize_volume.return_value = None

        url = reverse('horizon:project:databases:resize_volume',
                      args=[database.id])
        res = self.client.post(url, {
            'instance_id': database.id,
            'orig_size': database_size,
            'new_size': database_size,
        })

        self.assertNoFormErrors(res)
        self.mock_instance_resize_volume.assert_called_once_with(
            test.IsHttpRequest(), database.id, database_size)

    @test.create_mocks(
        {api.trove: ('instance_get',
                     'flavor_list')})
    def test_resize_instance_get(self):
        database = self.databases.first()

        # views.py: DetailView.get_data
        self.mock_instance_get.return_value = database
        self.mock_flavor_list.return_value = self.database_flavors.list()

        url = reverse('horizon:project:databases:resize_instance',
                      args=[database.id])

        res = self.client.get(url)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertTemplateUsed(res, 'project/databases/resize_instance.html')
        option = '<option value="%s">%s</option>'
        for flavor in self.database_flavors.list():
            if flavor.id == database.flavor['id']:
                self.assertNotContains(res, option % (flavor.id, flavor.name))
            else:
                self.assertContains(res, option % (flavor.id, flavor.name))

    @test.create_mocks(
        {api.trove: ('instance_get',
                     'flavor_list',
                     'instance_resize')})
    def test_resize_instance(self):
        database = self.databases.first()

        # views.py: DetailView.get_data
        self.mock_instance_get.return_value = database
        self.mock_flavor_list.return_value = self.database_flavors.list()

        old_flavor = self.database_flavors.list()[0]
        new_flavor = self.database_flavors.list()[1]

        self.mock_instance_resize.return_value = None

        url = reverse('horizon:project:databases:resize_instance',
                      args=[database.id])
        post = {
            'instance_id': database.id,
            'old_flavor_name': old_flavor.name,
            'old_flavor_id': old_flavor.id,
            'new_flavor': new_flavor.id
        }
        res = self.client.post(url, post)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_resize.assert_called_once_with(
            test.IsHttpRequest(), database.id, new_flavor.id)
        self.assertNoFormErrors(res)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('backup_list', 'configuration_list', 'datastore_flavors',
                    'datastore_list', 'datastore_version_list', 'flavor_list',
                    'instance_create', 'instance_get', 'instance_list_all'),
        dash_api.cinder: ('volume_type_list',),
        dash_api.neutron: ('network_list_for_tenant',),
        dash_api.nova: ('availability_zone_list',),
        policy: ('check',),
    })
    def test_replica_count_shows_only_for_a_replica(self):
        # Restoring a backup or starting empty creates one instance; the
        # count field must switch with the initial state like master does.
        attrs = create_instance.AdvancedAction.base_fields[
            'replica_count'].widget.attrs
        self.assertEqual('switched', attrs.get('class'))
        self.assertEqual('initial_state', attrs.get('data-switch-on'))
        self.assertIn('data-initial_state-master', attrs)
        self.assertNotIn('data-initial_state-backup', attrs)
        self.assertNotIn('data-initial_state-none', attrs)

    def test_create_replica_instance(self):
        self.mock_check.return_value = True
        self.mock_datastore_flavors.return_value = self.flavors.list()
        self.mock_backup_list.return_value = self.database_backups.list()
        self.mock_instance_list_all.return_value = self.databases.list()
        self.mock_datastore_list.return_value = self.datastores.list()
        self.mock_datastore_version_list.return_value = (
            self.datastore_versions.list())

        self.mock_volume_type_list.return_value = []

        self.mock_network_list_for_tenant.return_value = self.networks.list()

        nics = [{"network_id": self.networks.first().id}]

        self.mock_availability_zone_list.return_value = (
            self.availability_zones.list())

        self.mock_instance_get.return_value = self.databases.first()

        datastore = 'mysql'
        datastore_version = '5.5'
        field_name = self._build_flavor_widget_name(datastore,
                                                    datastore_version)
        # Mock create database call
        self.mock_instance_create.return_value = self.databases.first()

        post = {
            'name': "MyDB",
            'volume': '1',
            'flavor': 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'datastore': field_name,
            field_name: 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
            'network': self.networks.first().id,
            'initial_state': 'master',
            'master': self.databases.first().id,
            'replica_count': 2,
            'volume_type': 'no_type'
        }

        res = self.client.post(LAUNCH_URL, post)
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_check, 5, mock.call((), test.IsHttpRequest()))
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_flavors, 20,
            mock.call(test.IsHttpRequest(),
                      test.IsA(str),
                      test.IsA(str)))
        self.mock_backup_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_list_all.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_datastore_list.assert_called_once_with(test.IsHttpRequest())
        self.assert_mock_multiple_calls_with_same_arguments(
            self.mock_datastore_version_list, 4,
            mock.call(test.IsHttpRequest(), test.IsA(str)))
        self.mock_volume_type_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_network_list_for_tenant.assert_called_once_with(
            test.IsHttpRequest(), self.tenant.id,
            include_pre_auto_allocate=True)
        self.mock_availability_zone_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_instance_create.assert_called_once_with(
            test.IsHttpRequest(),
            test.IsA(str),
            test.IsA(int),
            test.IsA(str),
            databases=None,
            datastore=datastore,
            datastore_version=datastore_version,
            restore_point=None,
            replica_of=self.databases.first().id,
            configuration=None,
            users=None,
            nics=nics,
            replica_count=2,
            volume_type=None,
            locality=None,
            availability_zone=test.IsA(str),
            access=None,
            modules=None)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('promote_to_replica_source',),
        views.PromoteToReplicaSourceView: ('get_initial',)})
    def test_promote_replica_instance(self):
        replica_source = self.databases.first()
        replica = self.databases.list()[1]

        initial = {'instance_id': replica_source.id,
                   'replica': replica,
                   'replica_source': replica_source}
        self.mock_get_initial.return_value = initial

        url = reverse('horizon:project:databases:promote_to_replica_source',
                      args=[replica_source.id])
        form = {
            'instance_id': replica_source.id
        }
        res = self.client.post(url, form)
        self.mock_get_initial.assert_called_once()
        self.mock_promote_to_replica_source.assert_called_once_with(
            test.IsHttpRequest(), replica_source.id)
        self.assertNoFormErrors(res)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('promote_to_replica_source',),
        views.PromoteToReplicaSourceView: ('get_initial',)})
    def test_promote_replica_instance_exception(self):
        replica_source = self.databases.first()
        replica = self.databases.list()[1]

        initial = {'instance_id': replica_source.id,
                   'replica': replica,
                   'replica_source': replica_source}
        self.mock_get_initial.return_value = initial

        self.mock_promote_to_replica_source.side_effect = (
            self.exceptions.trove)

        url = reverse('horizon:project:databases:promote_to_replica_source',
                      args=[replica_source.id])
        form = {
            'instance_id': replica_source.id
        }
        res = self.client.post(url, form)
        self.mock_get_initial.assert_called_once()
        self.mock_promote_to_replica_source.assert_called_once_with(
            test.IsHttpRequest(), replica_source.id)
        self.assertEqual(res.status_code, 302)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('flavor_list', 'instance_list',
                    'eject_replica_source',),
    })
    def test_eject_replica_source(self):
        databases = common.Paginated(self.databases.list())
        database = databases[2]

        databases = common.Paginated(self.databases.list())
        self.mock_instance_list.return_value = databases
        self.mock_flavor_list.return_value = self.flavors.list()

        res = self.client.post(
            INDEX_URL,
            {'action': 'databases__eject_replica_source__%s' % database.id})

        self.mock_eject_replica_source.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('flavor_list', 'instance_list',
                    'eject_replica_source',),
    })
    def test_eject_replica_source_exception(self):
        databases = common.Paginated(self.databases.list())
        database = databases[2]

        self.mock_eject_replica_source.side_effect = self.exceptions.trove

        databases = common.Paginated(self.databases.list())
        self.mock_instance_list.return_value = databases
        self.mock_flavor_list.return_value = self.flavors.list()

        res = self.client.post(
            INDEX_URL,
            {'action': 'databases__eject_replica_source__%s' % database.id})

        self.mock_eject_replica_source.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_list',)
    })
    def test_master_list_pagination(self):
        request = http.HttpRequest()

        first_part = common.Paginated(items=self.databases.list()[:1],
                                      next_marker='marker')
        second_part = common.Paginated(items=self.databases.list()[1:])

        self.mock_instance_list.side_effect = [
            first_part, second_part, first_part]

        advanced_page = create_instance.AdvancedAction(request, None)
        choices = advanced_page.populate_master_choices(request, None)
        expected_calls = [
            mock.call(request),
            mock.call(request, marker='marker'),
            mock.call(request)]
        self.assertEqual(expected_calls,
                         self.mock_instance_list.call_args_list)
        self.assertEqual(len(choices), len(self.databases.list()) + 1)

    def _build_datastore_display_text(self, datastore, datastore_version):
        return datastore + ' - ' + datastore_version

    def _build_flavor_widget_name(self, datastore, datastore_version):
        return common_utils.hexlify(self._build_datastore_display_text(
            datastore, datastore_version))

    @test.create_mocks({
        api.trove: ('instance_get',
                    'configuration_list',
                    'instance_attach_configuration'),
    })
    def test_attach_configuration(self):
        database = self.databases.first()
        configuration = self.database_configurations.first()

        self.mock_instance_get.return_value = database
        self.mock_configuration_list.return_value = (
            self.database_configurations.list())
        self.mock_instance_attach_configuration.return_value = None

        url = reverse('horizon:project:databases:attach_config',
                      args=[database.id])
        form = {
            'instance_id': database.id,
            'configuration': configuration.id,
        }
        res = self.client.post(url, form)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_configuration_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_attach_configuration.assert_called_once_with(
            test.IsHttpRequest(), database.id, configuration.id)
        self.assertNoFormErrors(res)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_get',
                    'configuration_list',
                    'instance_attach_configuration'),
    })
    def test_attach_configuration_exception(self):
        database = self.databases.first()
        configuration = self.database_configurations.first()

        self.mock_instance_get.return_value = database
        self.mock_configuration_list.return_value = (
            self.database_configurations.list())
        self.mock_instance_attach_configuration.side_effect = (
            self.exceptions.trove)

        url = reverse('horizon:project:databases:attach_config',
                      args=[database.id])
        form = {
            'instance_id': database.id,
            'configuration': configuration.id,
        }
        res = self.client.post(url, form)
        self.mock_instance_get.assert_called_once_with(
            test.IsHttpRequest(), test.IsA(str))
        self.mock_configuration_list.assert_called_once_with(
            test.IsHttpRequest())
        self.mock_instance_attach_configuration.assert_called_once_with(
            test.IsHttpRequest(), database.id, configuration.id)
        self.assertEqual(res.status_code, 302)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_list',
                    'flavor_list',
                    'instance_detach_configuration',),
    })
    def test_detach_configuration(self):
        databases = common.Paginated(self.databases.list())
        database = databases[2]

        self.mock_instance_list.return_value = databases
        self.mock_flavor_list.return_value = self.flavors.list()
        self.mock_instance_detach_configuration.return_value = None

        res = self.client.post(
            INDEX_URL,
            {'action': 'databases__detach_configuration__%s' % database.id})

        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_detach_configuration.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_list',
                    'flavor_list',
                    'instance_detach_configuration',),
    })
    def test_detach_configuration_exception(self):
        databases = common.Paginated(self.databases.list())
        database = databases[2]

        self.mock_instance_list.return_value = databases
        self.mock_flavor_list.return_value = self.flavors.list()
        self.mock_instance_detach_configuration.side_effect = (
            self.exceptions.trove)

        res = self.client.post(
            INDEX_URL,
            {'action': 'databases__detach_configuration__%s' % database.id})

        self.mock_instance_list.assert_called_once_with(
            test.IsHttpRequest(), marker=None)
        self.mock_flavor_list.assert_called_once_with(test.IsHttpRequest())
        self.mock_instance_detach_configuration.assert_called_once_with(
            test.IsHttpRequest(), database.id)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_get', 'license_list',
                    'instance_module_apply'),
    })
    def test_apply_license(self):
        database = self.db2_database
        self.mock_instance_get.return_value = database
        self.mock_license_list.return_value = [
            m for m in self.database_modules.list() if m.type != 'ping']
        url = reverse('horizon:project:databases:apply_license',
                      args=[database.id])
        res = self.client.get(url)
        choices = dict(res.context['form'].fields['license'].choices)
        # Only the licenses for the instance's datastore and version.
        self.assertIn('e3b4cd2e-12ba-499a-9ade-37572cb07373', choices)
        self.assertNotIn('0ab24e70-c7d5-49bf-851c-99e9ebfbd1a5', choices)

        self.mock_instance_module_apply.return_value = list(
            self.applied_licenses.list())
        res = self.client.post(url, {
            'instance_id': database.id,
            'instance_name': database.name,
            'license': 'e3b4cd2e-12ba-499a-9ade-37572cb07373'})
        self.assertNoFormErrors(res)
        self.mock_instance_module_apply.assert_called_once_with(
            test.IsHttpRequest(), database.id,
            ['e3b4cd2e-12ba-499a-9ade-37572cb07373'])
        self.assertMessageCount(success=1, error=0)
        self.assertRedirectsNoFollow(res, INDEX_URL)

    @test.create_mocks({
        api.trove: ('instance_get', 'license_list',
                    'instance_module_apply'),
    })
    def test_apply_license_the_database_refuses(self):
        # The guest answers for the database: a license it will not take
        # comes back as an error, and saying "applied" would be a lie.
        database = self.db2_database
        self.mock_instance_get.return_value = database
        self.mock_license_list.return_value = [
            m for m in self.database_modules.list() if m.type != 'ping']
        self.mock_instance_module_apply.return_value = [
            mock.Mock(status='ERROR',
                      message='SQL8002N  The license file is invalid.')]
        url = reverse('horizon:project:databases:apply_license',
                      args=[database.id])
        res = self.client.post(url, {
            'instance_id': database.id,
            'instance_name': database.name,
            'license': 'e3b4cd2e-12ba-499a-9ade-37572cb07373'})
        # The form stays open, and the page it renders shows the refusal.
        self.assertEqual(200, res.status_code)
        self.assertContains(res, 'SQL8002N')

    def test_apply_license_action_only_for_licensed_datastores(self):
        action = tables.ApplyLicense()
        self.assertTrue(action.allowed(None, self.db2_database))
        self.assertFalse(action.allowed(None, self.databases.first()))

    def test_launch_passes_the_license_as_a_module(self):
        workflow = create_instance.LaunchInstance.__new__(
            create_instance.LaunchInstance)
        self.assertEqual(['e3b4cd2e'],
                         workflow._get_modules({'license': 'e3b4cd2e'}))
        self.assertIsNone(workflow._get_modules({'license': None}))
        self.assertIsNone(workflow._get_modules({}))

    @test.create_mocks({api.trove: ('license_list',)})
    def test_launch_license_field_per_version(self):
        # A Db2 or Vertica version gets a license field next to its flavor,
        # with only the licenses for that version; other datastores none.
        self.mock_license_list.return_value = [
            m for m in self.database_modules.list() if m.type != 'ping']
        action = create_instance.SetInstanceDetailsAction.__new__(
            create_instance.SetInstanceDetailsAction)
        action.fields = {}
        action._add_datastore_license_field(self.request, 'db2', '12.1')
        action._add_datastore_license_field(self.request, 'db2', '11.5')
        action._add_datastore_license_field(self.request, 'mysql', '8.4')
        db2 = action.fields[action._build_license_field_name('db2', '12.1')]
        self.assertEqual(['', 'e3b4cd2e-12ba-499a-9ade-37572cb07373'],
                         [c[0] for c in db2.choices])
        self.assertIn('data-datastore-' + action._build_widget_field_name(
            'db2', '12.1'), db2.widget.attrs)
        other = action.fields[action._build_license_field_name('db2',
                                                               '11.5')]
        self.assertEqual([''], [c[0] for c in other.choices])
        self.assertEqual(2, len(action.fields))

    def test_launch_license_comes_from_the_chosen_version(self):
        action = create_instance.SetInstanceDetailsAction.__new__(
            create_instance.SetInstanceDetailsAction)
        field = action._build_license_field_name('db2', '12.1')
        db2 = action._build_widget_field_name('db2', '12.1')
        action.data = {'datastore': db2, db2: 'flavor-1'}
        action._errors = {}
        action.cleaned_data = {field: 'lic-1', 'locality': None}
        self.assertEqual('lic-1', action.clean()['license'])
        mysql = action._build_widget_field_name('mysql', '8.4')
        action.data = {'datastore': mysql, mysql: 'flavor-1'}
        action.cleaned_data = {field: 'lic-1', 'locality': None}
        self.assertIsNone(action.clean()['license'])


GUESTS = [{'label': 'Virtual machine', 'suffix': ''},
          {'label': 'Container', 'suffix': '-lxc'}]


class InstanceRowTests(test.TestCase):
    """The rows of the instances table."""

    @test.create_mocks({api.trove: ('instance_list', 'flavor_list')})
    def _row(self, instance):
        self.mock_instance_list.return_value = common.Paginated([instance])
        self.mock_flavor_list.return_value = self.flavors.list()
        table = self.client.get(INDEX_URL).context['table']
        row, = table.get_rows()
        return row, [a.name for a in table.get_row_actions(row.datum)]

    def test_both_address_families_are_shown(self):
        row, _actions = self._row(_dual_stack())
        self.assertIn('10.0.0.3, 2001:db8::3', str(row.cells['host'].value))

    def test_a_frozen_instance(self):
        row, actions = self._row(_instance(status='FROZEN', frozen=True,
                                           replicas=[]))
        self.assertEqual('Frozen', str(row.cells['status'].value))
        self.assertEqual('status_down', row.status_class)
        self.assertEqual(['delete'], actions)

    def test_an_instance_not_frozen(self):
        _row, actions = self._row(_instance(frozen=False))
        self.assertIn('restart', actions)
        self.assertIn('upgrade_instance_action', actions)

    def test_upgrade_is_offered_where_trove_has_one(self):
        for data in ({'datastore': 'mongodb'}, {'cluster_id': 'c1'},
                     {'replicas': [{'id': 'r1'}]}):
            with self.subTest(**data), mock.patch.object(
                    api.trove, 'instance_get'):
                _row, actions = self._row(_instance(**data))
                self.assertIn('restart', actions)
                self.assertNotIn('upgrade_instance_action', actions)


class UpgradeVersionTests(test.TestCase):
    def _targets(self, datastore, current, *names):
        listed = [_version(name, name.split('-')[0]) for name in names]
        return [v.name for v in versions.targets(datastore, current, listed)]

    def test_inside_a_major_version(self):
        self.assertEqual(
            ['17.1', '17.5'],
            self._targets('postgresql', '17.2',
                          '17.1', '17.2', '17.5', '18', '16'))

    def test_up_to_any_newer_version(self):
        self.assertEqual(
            ['11.8', '12.3'],
            self._targets('mariadb', '11.4', '10.11', '11.4', '11.8', '12.3'))

    @override_settings(TROVE_DATASTORE_VERSION_GUESTS=GUESTS)
    def test_the_same_kind_of_guest(self):
        names = ('11.4', '11.4-lxc', '11.8', '11.8-lxc')
        self.assertEqual(['11.8'], self._targets('mariadb', '11.4', *names))
        self.assertEqual(['11.8-lxc'],
                         self._targets('mariadb', '11.4-lxc', *names))

    def test_a_datastore_without_upgrade(self):
        self.assertEqual([], self._targets('mongodb', '7.0', '7.0', '8.0'))

    def test_the_number_is_the_versions_not_its_names(self):
        listed = [_version('old', '8.4.1'), _version('new', '8.4.3'),
                  _version('next', '9.0'), _version('odd', 'latest')]
        self.assertEqual(
            ['new', 'odd'],
            [v.name for v in versions.targets('mysql', 'old', listed)])

    @test.create_mocks({api.trove: ('instance_get',
                                    'datastore_version_list')})
    def test_form(self):
        self.mock_instance_get.return_value = _instance(
            datastore='mariadb', version='11.4')
        url = reverse('horizon:project:databases:upgrade:upgrade_instance',
                      args=['an-instance'])
        self.mock_datastore_version_list.return_value = [
            _version('10.11'), _version('11.4'), _version('12.3')]
        form = self.client.get(url).context['form']
        self.assertEqual([('id-12.3', '12.3')],
                         form.fields['new_datastore_version'].choices)

        self.mock_datastore_version_list.return_value = [_version('11.4')]
        form = self.client.get(url).context['form']
        self.assertEqual([('', 'No version to upgrade to')],
                         form.fields['new_datastore_version'].choices)

# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

from unittest import mock

from django.test.utils import override_settings
from django.urls import reverse
from troveclient.v1 import datastores

from trove_dashboard import api
from trove_dashboard.test import helpers as test

INDEX_URL = reverse('horizon:admin:database_versions:index')
CREATE_URL = reverse('horizon:admin:database_versions:create')

GUESTS = [
    {'label': 'Virtual machine', 'suffix': '', 'image_tags': ['trove']},
    {'label': 'Container', 'suffix': '-lxc', 'image_tags': ['trove-lxc']},
]


def _version(uuid, datastore, name, number=None, active=True,
             default=False, tags=('trove',)):
    return datastores.DatastoreVersion(None, {
        'id': uuid, 'name': name, 'version': number or name,
        'datastore_name': datastore, 'datastore_manager': datastore,
        'image': None, 'image_tags': list(tags), 'active': active,
        'default': default})


def _versions():
    return [
        _version('v-3', 'postgresql', '18', active=False),
        _version('v-1', 'mariadb', '11.4', default=True),
        _version('v-2', 'mariadb', '11.4-lxc', number='11.4',
                 tags=('trove-lxc',)),
    ]


class DatabaseVersionsTests(test.BaseAdminViewTests):

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',)})
    def test_index(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.get(INDEX_URL)
        self.assertTemplateUsed(res, 'admin/database_versions/index.html')
        rows = res.context['table'].data
        self.assertEqual(['v-1', 'v-2', 'v-3'], [v.id for v in rows])
        self.assertContains(res, 'tagged trove-lxc')
        # Nothing is said about a deployment that manages none.
        self.assertNotIn('managed', res.context['table'].columns)
        self.assertNotContains(res, 'managed by the deployment')

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',)})
    def test_index_exception(self):
        self.mock_mgmt_datastore_version_list.side_effect = (
            self.exceptions.trove)
        res = self.client.get(INDEX_URL)
        self.assertEqual(res.status_code, 200)
        self.assertMessageCount(res, error=1)

    @override_settings(
        TROVE_MANAGED_DATASTORE_VERSIONS={'mariadb': ['11.4']})
    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',)})
    def test_a_managed_version_can_only_be_looked_at(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.get(INDEX_URL)
        table = res.context['table']
        actions = {
            row.datum.id: [a.name for a in
                           table.get_row_actions(row.datum)]
            for row in table.get_rows()}
        self.assertEqual([], actions['v-1'])
        # Its datastore's default is the deployment's to say.
        self.assertEqual(['toggle_active', 'delete'], actions['v-2'])
        self.assertEqual(['toggle_active', 'delete'], actions['v-3'])
        self.assertContains(res, 'managed by the deployment')

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',)})
    def test_actions_of_a_version(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.get(INDEX_URL)
        table = res.context['table']
        actions = {
            row.datum.id: [a.name for a in
                           table.get_row_actions(row.datum)]
            for row in table.get_rows()}
        self.assertEqual(['toggle_active', 'delete'], actions['v-1'])
        self.assertEqual(['toggle_active', 'make_default', 'delete'],
                         actions['v-2'])
        # A disabled version is not made the default.
        self.assertEqual(['toggle_active', 'delete'], actions['v-3'])

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_update')})
    def test_disable_and_enable(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        self.client.post(INDEX_URL,
                         {'action': 'versions__toggle_active__v-1'})
        self.client.post(INDEX_URL,
                         {'action': 'versions__toggle_active__v-3'})
        self.mock_mgmt_datastore_version_update.assert_has_calls([
            mock.call(test.IsHttpRequest(), 'v-1', active=False),
            mock.call(test.IsHttpRequest(), 'v-3', active=True)])

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_update')})
    def test_make_default(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        self.client.post(INDEX_URL,
                         {'action': 'versions__make_default__v-2'})
        self.mock_mgmt_datastore_version_update.assert_called_once_with(
            test.IsHttpRequest(), 'v-2', default=True)

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_delete')})
    def test_delete(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        self.client.post(INDEX_URL, {'action': 'versions__delete__v-2'})
        self.mock_mgmt_datastore_version_delete.assert_called_once_with(
            test.IsHttpRequest(), 'v-2')

    @override_settings(
        TROVE_MANAGED_DATASTORE_VERSIONS={'mariadb': ['11.4']})
    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_delete',
                                    'mgmt_datastore_version_update')})
    def test_a_managed_version_is_not_changed(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        self.client.post(INDEX_URL, {'action': 'versions__delete__v-1'})
        self.client.post(INDEX_URL,
                         {'action': 'versions__toggle_active__v-1'})
        self.mock_mgmt_datastore_version_delete.assert_not_called()
        self.mock_mgmt_datastore_version_update.assert_not_called()

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_create')})
    def test_add_a_version(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.get(CREATE_URL)
        self.assertTemplateUsed(res, 'admin/database_versions/create.html')
        fields = res.context['form'].fields
        self.assertNotIn('guests', fields)
        self.assertEqual(['', 'mariadb', 'postgresql'],
                         [c[0] for c in fields['datastore'].choices])

        res = self.client.post(CREATE_URL, {
            'datastore': 'mariadb', 'number': '11.8',
            'image_tags': 'trove, mine', 'active': 'on'})
        self.assertNoFormErrors(res)
        self.assertRedirectsNoFollow(res, INDEX_URL)
        self.mock_mgmt_datastore_version_create.assert_called_once_with(
            test.IsHttpRequest(), '11.8', 'mariadb', 'mariadb',
            image_tags=['trove', 'mine'], version='11.8', active=True)

    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_create')})
    def test_a_version_needs_its_image_tags(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.post(CREATE_URL, {
            'datastore': 'mariadb', 'number': '11.8'})
        self.assertFormErrors(res, 1)
        self.mock_mgmt_datastore_version_create.assert_not_called()

    @override_settings(TROVE_DATASTORE_VERSION_GUESTS=GUESTS)
    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_create')})
    def test_add_a_version_for_each_kind_of_guest(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.get(CREATE_URL)
        fields = res.context['form'].fields
        self.assertNotIn('image_tags', fields)
        self.assertEqual([('0', 'Virtual machine'), ('1', 'Container')],
                         list(fields['guests'].choices))

        res = self.client.post(CREATE_URL, {
            'datastore': 'mariadb', 'number': '11.8',
            'guests': ['0', '1']})
        self.assertNoFormErrors(res)
        self.mock_mgmt_datastore_version_create.assert_has_calls([
            mock.call(test.IsHttpRequest(), '11.8', 'mariadb', 'mariadb',
                      image_tags=['trove'], version='11.8', active=False),
            mock.call(test.IsHttpRequest(), '11.8-lxc', 'mariadb',
                      'mariadb', image_tags=['trove-lxc'], version='11.8',
                      active=False)])

    @override_settings(TROVE_DATASTORE_VERSION_GUESTS=GUESTS)
    @test.create_mocks({api.trove: ('mgmt_datastore_version_list',
                                    'mgmt_datastore_version_create')})
    def test_a_version_needs_a_kind_of_guest(self):
        self.mock_mgmt_datastore_version_list.return_value = _versions()
        res = self.client.post(CREATE_URL, {
            'datastore': 'mariadb', 'number': '11.8'})
        self.assertFormErrors(res, 1)
        self.mock_mgmt_datastore_version_create.assert_not_called()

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

from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from horizon import exceptions
from horizon import forms as horizon_forms
from horizon import tables as horizon_tables

from trove_dashboard import api
from trove_dashboard.content.database_versions import forms
from trove_dashboard.content.database_versions import tables


class IndexView(horizon_tables.DataTableView):
    table_class = tables.VersionsTable
    template_name = 'admin/database_versions/index.html'
    page_title = _("Database Versions")

    def get_data(self):
        try:
            versions = api.trove.mgmt_datastore_version_list(self.request)
        except Exception:
            exceptions.handle(self.request,
                              _('Unable to retrieve datastore versions.'))
            return []
        return sorted(versions, key=lambda v: (v.datastore_name, v.name))

    def get_context_data(self, **kwargs):
        context = super(IndexView, self).get_context_data(**kwargs)
        context['managed'] = bool(tables.managed_versions())
        return context


class CreateVersionView(horizon_forms.ModalFormView):
    form_class = forms.CreateVersionForm
    form_id = "create_database_version_form"
    modal_header = _("Add Version")
    modal_id = "create_database_version_modal"
    template_name = 'admin/database_versions/create.html'
    submit_label = _("Add Version")
    submit_url = reverse_lazy('horizon:admin:database_versions:create')
    success_url = reverse_lazy('horizon:admin:database_versions:index')
    page_title = _("Add Version")

    def get_context_data(self, **kwargs):
        context = super(CreateVersionView, self).get_context_data(**kwargs)
        context['guests'] = forms.guest_kinds()
        return context

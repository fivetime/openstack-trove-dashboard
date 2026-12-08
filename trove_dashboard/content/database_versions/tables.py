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

from django.conf import settings
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext_lazy

from horizon import tables

from trove_dashboard import api


def managed_versions():
    """The versions the deployment keeps registered, by datastore.

    TROVE_MANAGED_DATASTORE_VERSIONS = {'mysql': ['8.4', ...], ...}: what
    is changed here on one of them would be undone by the deployment, so
    they can only be looked at.
    """
    return getattr(settings, 'TROVE_MANAGED_DATASTORE_VERSIONS', None) or {}


def is_managed(version):
    return version.name in managed_versions().get(version.datastore_name, ())


class CreateVersion(tables.LinkAction):
    name = "create"
    verbose_name = _("Add Version")
    url = "horizon:admin:database_versions:create"
    classes = ("ajax-modal",)
    icon = "plus"


class ToggleActive(tables.BatchAction):
    name = "toggle_active"

    @staticmethod
    def action_present(count):
        return (
            ngettext_lazy("Enable Version", "Enable Versions", count),
            ngettext_lazy("Disable Version", "Disable Versions", count),
        )

    @staticmethod
    def action_past(count):
        return (
            ngettext_lazy("Enabled Version", "Enabled Versions", count),
            ngettext_lazy("Disabled Version", "Disabled Versions", count),
        )

    def allowed(self, request, version=None):
        if version is None:
            return False
        self.active = bool(version.active)
        self.current_present_action = 1 if self.active else 0
        return not is_managed(version)

    def action(self, request, obj_id):
        version = self.table.get_object_by_id(obj_id)
        active = bool(version.active)
        api.trove.mgmt_datastore_version_update(request, obj_id,
                                                active=not active)
        self.current_past_action = 1 if active else 0


class MakeDefault(tables.BatchAction):
    name = "make_default"

    @staticmethod
    def action_present(count):
        return ngettext_lazy("Make Default", "Make Default", count)

    @staticmethod
    def action_past(count):
        return ngettext_lazy("Made Version the Default",
                             "Made Versions the Default", count)

    def allowed(self, request, version=None):
        if version is None:
            return False
        if managed_versions().get(version.datastore_name):
            # The deployment says which of its versions is the default.
            return False
        return bool(version.active) and not version.default

    def action(self, request, obj_id):
        api.trove.mgmt_datastore_version_update(request, obj_id,
                                                default=True)


class DeleteVersion(tables.DeleteAction):
    help_text = _("A version in use by an instance, a backup or a "
                  "configuration group cannot be deleted; disable it "
                  "instead.")

    @staticmethod
    def action_present(count):
        return ngettext_lazy("Delete Version", "Delete Versions", count)

    @staticmethod
    def action_past(count):
        return ngettext_lazy("Deleted Version", "Deleted Versions", count)

    def allowed(self, request, version=None):
        return version is None or not is_managed(version)

    def delete(self, request, obj_id):
        api.trove.mgmt_datastore_version_delete(request, obj_id)


def get_image(version):
    tags = [tag for tag in (getattr(version, 'image_tags', None) or [])
            if tag]
    if tags:
        return _("tagged %s") % ", ".join(tags)
    return getattr(version, 'image', None) or "-"


def get_managed(version):
    return _("Deployment") if is_managed(version) else _("This page")


class VersionsFilterAction(tables.FilterAction):

    def filter(self, table, versions, filter_string):
        q = filter_string.lower()
        return [version for version in versions
                if q in version.datastore_name.lower() or
                q in version.name.lower()]


class VersionsTable(tables.DataTable):
    datastore = tables.Column("datastore_name", verbose_name=_("Datastore"))
    name = tables.Column("name", verbose_name=_("Version"))
    number = tables.Column(
        "version", verbose_name=_("Database Image Tag"),
        help_text=_("The version number: the tag of the database image an "
                    "instance of this version runs."))
    image = tables.Column(get_image, verbose_name=_("Guest Image"))
    active = tables.Column("active", verbose_name=_("Enabled"),
                           filters=(lambda v: _("Yes") if v else _("No"),))
    default = tables.Column("default", verbose_name=_("Default"),
                            filters=(lambda v: _("Yes") if v else "",))
    managed = tables.Column(get_managed, verbose_name=_("Managed By"))

    class Meta(object):
        name = "versions"
        verbose_name = _("Database Versions")
        table_actions = (VersionsFilterAction, CreateVersion, DeleteVersion)
        row_actions = (ToggleActive, MakeDefault, DeleteVersion)

    def __init__(self, request, *args, **kwargs):
        super(VersionsTable, self).__init__(request, *args, **kwargs)
        if not managed_versions():
            del self.columns['managed']

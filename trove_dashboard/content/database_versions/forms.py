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
from django.urls import reverse
from django.utils.translation import gettext_lazy as _

from horizon import exceptions
from horizon import forms
from horizon import messages

from trove_dashboard import api


def guest_kinds():
    """The kinds of guest a version is registered for.

    TROVE_DATASTORE_VERSION_GUESTS = [
        {'label': 'Virtual machine', 'suffix': '', 'image_tags': ['trove']},
        {'label': 'Container', 'suffix': '-lxc', 'image_tags': ['trove-lxc']},
    ]
    One version is added for each kind chosen, named by the version number
    and the suffix, its guest image found by the tags. Without the setting
    one version is added, of the name and image tags the form asks for.
    """
    return getattr(settings, 'TROVE_DATASTORE_VERSION_GUESTS', None) or []


class CreateVersionForm(forms.SelfHandlingForm):
    datastore = forms.ChoiceField(
        label=_("Datastore"),
        help_text=_("The database the version is of."))
    number = forms.CharField(
        label=_("Version Number"), max_length=255,
        help_text=_("The tag of the database image an instance of this "
                    "version runs, for example 11.8."))
    guests = forms.MultipleChoiceField(
        label=_("Guests"), required=False,
        widget=forms.CheckboxSelectMultiple(),
        help_text=_("The kinds of guest to offer the version on; one "
                    "version is added for each."))
    name = forms.CharField(
        label=_("Name"), max_length=255, required=False,
        help_text=_("The name users see. The version number when left "
                    "empty."))
    image_tags = forms.CharField(
        label=_("Guest Image Tags"), max_length=255, required=False,
        help_text=_("Tags of the guest image in the image service, "
                    "separated by commas. The newest image that has all "
                    "of them is used."))
    active = forms.BooleanField(
        label=_("Enabled"), required=False, initial=True,
        help_text=_("Users can launch instances of an enabled version."))

    def __init__(self, request, *args, **kwargs):
        super(CreateVersionForm, self).__init__(request, *args, **kwargs)
        self.managers = self._managers(request)
        choices = [(name, name) for name in sorted(self.managers)]
        choices.insert(0, ("", _("Select a datastore") if choices
                           else _("No datastore available")))
        self.fields['datastore'].choices = choices
        kinds = guest_kinds()
        if kinds:
            self.fields['guests'].choices = [
                (str(index), kind.get('label') or kind.get('suffix') or
                 _("Default"))
                for index, kind in enumerate(kinds)]
            self.fields['guests'].initial = [
                str(index) for index in range(len(kinds))]
            del self.fields['name']
            del self.fields['image_tags']
        else:
            del self.fields['guests']

    @staticmethod
    def _managers(request):
        """The manager of each datastore, from the versions it has."""
        managers = {}
        try:
            for version in api.trove.mgmt_datastore_version_list(request):
                managers.setdefault(version.datastore_name,
                                    version.datastore_manager)
        except Exception:
            exceptions.handle(request,
                              _('Unable to retrieve datastore versions.'))
        return managers

    def clean(self):
        cleaned_data = super(CreateVersionForm, self).clean()
        number = (cleaned_data.get('number') or '').strip()
        cleaned_data['number'] = number
        kinds = guest_kinds()
        versions = []
        if kinds:
            for index in cleaned_data.get('guests') or []:
                kind = kinds[int(index)]
                versions.append((number + (kind.get('suffix') or ''),
                                 list(kind.get('image_tags') or [])))
            if not versions:
                raise forms.ValidationError(
                    _("Choose at least one kind of guest."))
        else:
            tags = [tag.strip() for tag in
                    (cleaned_data.get('image_tags') or '').split(',')
                    if tag.strip()]
            if not tags:
                raise forms.ValidationError(
                    _("Give the tags of the guest image."))
            versions.append(
                ((cleaned_data.get('name') or '').strip() or number, tags))
        cleaned_data['versions'] = versions
        return cleaned_data

    def handle(self, request, data):
        datastore = data['datastore']
        added = []
        try:
            for name, tags in data['versions']:
                api.trove.mgmt_datastore_version_create(
                    request, name, datastore, self.managers[datastore],
                    image_tags=tags, version=data['number'],
                    active=bool(data.get('active')))
                added.append(name)
            messages.success(
                request, _('Added %(datastore)s %(versions)s.')
                % {'datastore': datastore, 'versions': ", ".join(added)})
        except Exception:
            if added:
                messages.warning(
                    request, _('Added %(datastore)s %(versions)s only.')
                    % {'datastore': datastore, 'versions': ", ".join(added)})
            redirect = reverse("horizon:admin:database_versions:index")
            exceptions.handle(request, _('Unable to add the version.'),
                              redirect=redirect)
        return True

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

import re

from trove_dashboard.content.database_versions.forms import guest_kinds
from trove_dashboard.content.databases import db_capability


def _guest_suffix(name):
    """The suffix that tells the kind of guest the version is for, where
    the deployment names its versions so ("-lxc" of "8.4-lxc").
    """
    suffixes = [kind.get('suffix') or '' for kind in guest_kinds()]
    return max((s for s in suffixes if name.endswith(s)),
               key=len, default='')


def _number(version):
    """11.8.2 as (11, 8, 2); None when it does not start with a number."""
    match = re.match(r'\d+(?:\.\d+){0,2}', str(version or ''))
    if not match:
        return None
    parts = [int(part) for part in match.group().split('.')]
    return tuple(parts + [0] * (3 - len(parts)))


def targets(datastore, current, versions):
    """The versions an instance at version ``current`` (its name) can be
    upgraded to in place, of all the ``versions`` of its datastore.

    Trove decides; this leaves out what it is known to refuse. It tells
    only an administrator the guest image of a version, so the kind of
    guest is told by the name. A version whose number says nothing stays.
    """
    if not db_capability.can_upgrade(datastore):
        return []
    suffix = _guest_suffix(current)
    number = current
    for version in versions:
        if version.name == current:
            number = getattr(version, 'version', None) or current
    old = _number(number)

    def possible(version):
        if version.name == current or _guest_suffix(version.name) != suffix:
            return False
        new = _number(getattr(version, 'version', None) or version.name)
        if old is None or new is None:
            return True
        if db_capability.upgrades_across_majors(datastore):
            return new >= old
        return new[0] == old[0]

    return [version for version in versions if possible(version)]

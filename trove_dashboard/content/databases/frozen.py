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


# What Trove still takes, of the actions of a row, for what is frozen.
_ACTIONS = ('delete',)


def is_frozen(datum):
    """Whether an administrator froze the instance or the cluster; a Trove
    without the freeze says nothing of it.
    """
    return bool(getattr(datum, 'frozen', False))


class FrozenTableMixin(object):
    """Offers no action Trove refuses on a frozen row."""

    def _filter_action(self, action, request, datum=None):
        if (datum is not None and is_frozen(datum) and
                action.name not in _ACTIONS):
            return False
        return super()._filter_action(action, request, datum)

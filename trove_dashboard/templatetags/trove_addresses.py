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

from django import template

from trove_dashboard.utils import addresses

register = template.Library()


@register.filter
def url_host(host):
    """The host as a URL, or a host:port, takes it."""
    return addresses.url_host(host)


@register.filter
def is_ipv6(host):
    return addresses.is_ipv6(host)

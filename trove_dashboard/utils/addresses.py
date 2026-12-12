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

import ipaddress


def plain(entries):
    """The addresses of an instance or a cluster as strings.

    Trove gives those of a cluster and of its members as it gives an
    instance's "addresses", each with its type; it gave strings before.
    """
    return [entry.get('address') if isinstance(entry, dict) else entry
            for entry in entries or []]


def is_ipv6(host):
    try:
        return ipaddress.ip_address(str(host)).version == 6
    except ValueError:
        return False


def url_host(host):
    """An IPv6 address goes in brackets where a port may follow it."""
    return '[%s]' % host if is_ipv6(host) else host

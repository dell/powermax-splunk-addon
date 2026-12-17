"""bin/powermax_splunk_core/driver/unisphere_client.py"""
# Copyright (c) 2021 Dell Inc. or its subsidiaries.
#
# Licensed under the Splunk End User License Agreement for Third-Party Content
# (the "License"); you may not use this file except in compliance with the
# License. You may obtain a copy of the License at
#
#        https://github.com/dell/powermax-splunk-addon/blob/main/LICENSE
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Thin Unisphere for PowerMax REST client.

This module replaces the PyU4V dependency with a purpose built REST client
built on the ``requests`` library. Only the endpoints required by PowerMax
for Splunk are implemented.

Two Unisphere APIs are used:

* The legacy versioned API rooted at ``/univmax/restapi``.
* The enhanced bulk API rooted at ``/univmax/rest``, used to retrieve
  configuration and performance data for every instance of an object type
  in a single request.
"""

import json
import math
import platform
import re
import time

import requests
import urllib3

from requests.auth import HTTPBasicAuth

from .utils import powermax_constants as pc

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

GET = 'GET'
POST = 'POST'

# Enhanced (bulk) API version prefix.
ENHANCED_API_VERSION = 'v1'

# Performance categories which use 'systemId' instead of 'symmetrixId' as the
# array identifier key in performance request bodies.
SYSTEM_ID_CATEGORIES = frozenset({
    'EMDirector', 'Endpoint', 'Volume', 'SDNASFileSystem', 'SDNASInterface',
    'SDNASNode', 'SDNASServer'})

# Minimum uCode level for a V4 array.
V4_UCODE_LEVEL = '6079'

USER_AGENT = (
    'PowerMax-Splunk-TA/{v} ({platform}; version {release}) '
    'Python {python}'.format(
        v=pc.VERSION, platform=platform.system(),
        release=platform.release(), python=platform.python_version()))


class UnisphereApiError(Exception):
    """Base Unisphere REST API exception."""

    status_code = None

    def __init__(self, message, status_code=None):
        """__init__.

        :param message: error message -- str
        :param status_code: HTTP status code -- int
        """
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        super().__init__(message)


class UnisphereNotFoundError(UnisphereApiError):
    """Requested Unisphere resource could not be found."""

    status_code = 404


class UnisphereInvalidInputError(UnisphereApiError):
    """Invalid input supplied to Unisphere or to the client."""

    status_code = 400


class UnisphereClient:
    """Unisphere for PowerMax REST client."""

    def __init__(self, ip_address, port, username, password, array_id,
                 ssl_verify=True, timeout=None, app_type=None):
        """__init__.

        :param ip_address: Unisphere server IP address or FQDN -- str
        :param port: Unisphere server port -- str/int
        :param username: Unisphere username -- str
        :param password: Unisphere password -- str
        :param array_id: 12 digit PowerMax array ID -- str
        :param ssl_verify: verify SSL certificates, may also be the path to
                           a CA bundle -- bool/str
        :param timeout: REST request timeout in seconds -- float
        :param app_type: application type reported to Unisphere -- str
        """
        self.array_id = array_id
        self.base_url = 'https://{ip}:{port}/univmax/restapi'.format(
            ip=ip_address, port=port)
        self.enhanced_base_url = 'https://{ip}:{port}/univmax/rest'.format(
            ip=ip_address, port=port)
        self.timeout = timeout or 120

        self.session = requests.Session()
        self.session.auth = HTTPBasicAuth(username, password)
        self.session.verify = ssl_verify
        self.session.headers.update({
            'content-type': 'application/json',
            'accept': 'application/json',
            'user-agent': USER_AGENT,
            'application-type': app_type})

        self._uni_version = None
        self._major_version = None
        self._api_version = None
        self._is_v4 = None
        # Cached category metrics lists, avoids repeated help/metrics lookups
        # for every performance request (~600 REST calls per collection run).
        self._categories_cache = dict()
        self._metrics_cache = dict()

    # ------------------------------------------------------------------ #
    # Transport                                                          #
    # ------------------------------------------------------------------ #

    def _build_uri(self, category, resource_level=None, resource_level_id=None,
                   resource_type=None, resource_type_id=None, resource=None,
                   resource_id=None, object_type=None, object_type_id=None,
                   no_version=False):
        """Build a legacy API target URI.

        :param category: resource category e.g. sloprovisioning -- str
        :param resource_level: resource level e.g. symmetrix -- str
        :param resource_level_id: resource level id -- str
        :param resource_type: resource type e.g. storagegroup -- str
        :param resource_type_id: resource type id -- str
        :param resource: resource e.g. port -- str
        :param resource_id: resource id -- str
        :param object_type: object type e.g. ipinterface -- str
        :param object_type_id: object type id -- str
        :param no_version: if the URI should be versionless -- bool
        :returns: target URI -- str
        """
        target_uri = str()
        # The performance and common categories are not versioned.
        if category not in ('performance', 'common') and not no_version:
            target_uri += '/{v}'.format(v=self.get_api_version())

        target_uri += '/{c}'.format(c=category)

        for level, level_id in ((resource_level, resource_level_id),
                                (resource_type, resource_type_id),
                                (resource, resource_id),
                                (object_type, object_type_id)):
            if level:
                target_uri += '/{lvl}'.format(lvl=level)
                if level_id is not None:
                    target_uri += '/{lvl_id}'.format(lvl_id=level_id)

        return target_uri

    def _request(self, target_url, method, params=None, payload=None):
        """Send a request to Unisphere and return the decoded response.

        :param target_url: fully qualified target URL -- str
        :param method: HTTP method -- str
        :param params: query parameters -- dict
        :param payload: request body -- dict
        :returns: response, status code -- dict/list/None, int
        :raises: UnisphereApiError
        """
        try:
            if payload is not None:
                response = self.session.request(
                    method=method, url=target_url, timeout=self.timeout,
                    data=json.dumps(payload, sort_keys=True, indent=4))
            elif params:
                response = self.session.request(
                    method=method, url=target_url, params=params,
                    timeout=self.timeout)
            else:
                response = self.session.request(
                    method=method, url=target_url, timeout=self.timeout)
        except requests.exceptions.SSLError as error:
            raise UnisphereApiError(
                'The connection to {url} encountered an SSL error. Please '
                'check the Unisphere server certificate configuration and '
                'the PowerMax for Splunk SSL settings. Error: {e}'.format(
                    url=target_url, e=error)) from error
        except requests.exceptions.Timeout as error:
            raise UnisphereApiError(
                'The {m} request to {url} timed out after {t} seconds, please '
                'check the Unisphere server connection. Error: {e}'.format(
                    m=method, url=target_url, t=self.timeout,
                    e=error)) from error
        except requests.exceptions.RequestException as error:
            raise UnisphereApiError(
                'The {m} request to {url} failed. Please check the Unisphere '
                'server connection and availability. Error: {e}'.format(
                    m=method, url=target_url, e=error)) from error

        status_code = response.status_code
        try:
            content = response.json()
        except ValueError:
            content = None

        return self._handle(content, status_code, method, target_url)

    @staticmethod
    def _handle(content, status_code, method, target_url):
        """Validate a REST response status code.

        :param content: decoded response body -- dict/list/None
        :param status_code: HTTP status code -- int
        :param method: HTTP method -- str
        :param target_url: target URL -- str
        :returns: response content -- dict/list/None
        :raises: UnisphereNotFoundError, UnisphereInvalidInputError,
                 UnisphereApiError
        """
        if status_code and 200 <= status_code < 300:
            return content

        message = 'Error {m} {url}. Status code: {sc}. Response: {r}'.format(
            m=method, url=target_url, sc=status_code, r=content)

        if status_code == 404:
            raise UnisphereNotFoundError(message)
        if status_code == 400:
            raise UnisphereInvalidInputError(message)
        raise UnisphereApiError(message, status_code=status_code)

    def _get(self, params=None, **kwargs):
        """Send a GET request to the legacy API.

        :param params: query parameters -- dict
        :returns: response -- dict/list/None
        """
        target_uri = self._build_uri(**kwargs)
        return self._request(
            self.base_url + target_uri, GET, params=params)

    def _get_uri(self, target_uri, params=None):
        """Send a GET request to a pre-built legacy API URI.

        :param target_uri: target URI -- str
        :param params: query parameters -- dict
        :returns: response -- dict/list/None
        """
        return self._request(
            self.base_url + target_uri, GET, params=params)

    def _post(self, payload=None, **kwargs):
        """Send a POST request to the legacy API.

        :param payload: request body -- dict
        :returns: response -- dict/list/None
        """
        target_uri = self._build_uri(**kwargs)
        return self._request(
            self.base_url + target_uri, POST,
            payload=payload if payload is not None else dict())

    def _get_enhanced(self, path, params=None):
        """Send a GET request to the enhanced bulk API.

        :param path: target path below the enhanced API root -- str
        :param params: query parameters -- dict
        :returns: response -- dict/list/None
        """
        target_url = '{base}/{ver}/{path}'.format(
            base=self.enhanced_base_url, ver=ENHANCED_API_VERSION,
            path=path.lstrip('/'))
        return self._request(target_url, GET, params=params)

    def close_session(self):
        """Close the REST session."""
        self.session.close()

    @staticmethod
    def convert_to_snake_case(camel_case_string):
        """Convert a string from camel case to snake case.

        :param camel_case_string: string for formatting -- str
        :returns: snake case variant -- str
        """
        s1 = re.sub('(.)([A-Z][a-z]+)', r'\1_\2', camel_case_string)
        s2 = re.sub('([a-z0-9])([A-Z])', r'\1_\2', s1).lower()
        return s2.replace('__', '_')

    # ------------------------------------------------------------------ #
    # Pagination                                                         #
    # ------------------------------------------------------------------ #

    def get_iterator_page_list(self, iterator_id, start, end):
        """Get a page of results from an iterator instance.

        :param iterator_id: iterator id -- str
        :param start: the start number -- int
        :param end: the end number -- int
        :returns: iterator page results -- list
        """
        response = self._get(
            no_version=True, category='common', resource_level='Iterator',
            resource_level_id=iterator_id, resource_type='page',
            params={'from': start, 'to': end})
        return response.get('result', list()) if response else list()

    def get_iterator_results(self, rest_response):
        """Get all results from all pages of an iterator.

        :param rest_response: response JSON from REST API -- dict
        :returns: all results -- list
        """
        if not rest_response:
            return list()

        full_response = list()
        full_response += rest_response.get(
            'resultList', dict()).get('result', list()) or list()

        count = rest_response.get('count')
        max_page_size = rest_response.get('maxPageSize')
        if count and max_page_size and int(count) > int(max_page_size):
            total_iterations = int(math.ceil(count / float(max_page_size)))
            iterator_id = rest_response.get('id')
            # Skip to the second page, the first page is already in the
            # supplied response.
            for x in range(1, total_iterations):
                start = x * max_page_size + 1
                end = (x + 1) * max_page_size
                if end > count:
                    end = count
                full_response += self.get_iterator_page_list(
                    iterator_id, start, end)

        return full_response

    # ------------------------------------------------------------------ #
    # Version & validation                                               #
    # ------------------------------------------------------------------ #

    def _load_version_info(self):
        """Load and cache the Unisphere version information.

        Unisphere reports three distinct values which must not be confused:

        * ``version`` -- the product version e.g. ``X10.6.0.1``, used to
          determine which product features are available.
        * ``api_version`` -- the highest REST API version implemented by the
          server e.g. ``105``. This is the value which must be used as the
          URI version prefix; it lags the product version, so a Unisphere
          10.6 server still serves its endpoints under ``/105/``.
        * ``supported_api_versions`` -- the API versions still served,
          normally the current version and the two preceding it.

        :returns: version response -- dict
        """
        response = self._get(category='version', no_version=True) or dict()

        if response.get('version'):
            self._uni_version = response.get('version')
            version_list = self._uni_version.split('.')
            # Strip the leading product letter e.g. 'V10' or 'X10' -> '10'
            self._major_version = version_list[0][1:] + version_list[1]

        # Prefer the API version advertised by the server for URI building.
        api_version = response.get('api_version')
        if not api_version:
            supported = response.get('supported_api_versions') or list()
            if supported:
                api_version = max(supported, key=lambda v: int(v))
        self._api_version = str(api_version) if api_version else (
            self._major_version)

        return response

    def get_uni_version(self):
        """Get the Unisphere version from the server.

        :returns: version and major version e.g. "X10.6.0.1", "106"
                  -- str, str
        """
        if not self._uni_version:
            self._load_version_info()
        return self._uni_version, self._major_version

    def get_api_version(self):
        """Get the REST API version used as the URI version prefix.

        :returns: API version e.g. "105" -- str
        """
        if not self._api_version:
            self._load_version_info()
        return self._api_version

    def get_v3_or_newer_array_list(self):
        """Return a list of V3 or newer arrays in the environment.

        :returns: array IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix')
        return response.get('symmetrixId', list()) if response else list()

    @property
    def is_v4(self):
        """Check if the target array is a V4 array.

        :returns: is V4 array -- bool
        """
        if self._is_v4 is None:
            array_details = self.get_array_system_info() or dict()
            ucode = array_details.get('ucode') or array_details.get(
                'microcode') or ''
            self._is_v4 = bool(
                ucode and ucode.split('.')[0] >= V4_UCODE_LEVEL)
        return self._is_v4

    def is_array_diagnostic_performance_registered(self):
        """Check if the array is registered for diagnostic performance data.

        :returns: is registered -- bool
        """
        response = self._get(
            category='performance', resource_level='Array',
            resource_type='registration', resource_type_id=self.array_id)
        return response.get('isRegistered', False) if response else False

    def get_last_available_timestamp(self):
        """Get the last available performance timestamp for the array.

        :returns: timestamp in milliseconds since epoch -- int
        :raises: UnisphereNotFoundError
        """
        response = self._get(
            category='performance', resource_level='Array',
            resource_type='keys')
        for key in (response or dict()).get('arrayInfo', list()):
            if key.get('symmetrixId') == self.array_id:
                return key.get('lastAvailableDate')

        raise UnisphereNotFoundError(
            'Array {a} performance timestamp could not be found, please '
            'check that the array is performance registered and local to '
            'Unisphere.'.format(a=self.array_id))

    @staticmethod
    def is_timestamp_current(timestamp, minutes):
        """Check if a timestamp is within a given number of minutes of now.

        :param timestamp: timestamp in milliseconds since epoch -- int
        :param minutes: window in minutes -- int
        :returns: is timestamp current -- bool
        """
        return (int(time.time()) * 1000) - timestamp < minutes * 60000

    # ------------------------------------------------------------------ #
    # Performance helpers                                                #
    # ------------------------------------------------------------------ #

    def get_performance_categories_list(self):
        """Get the list of diagnostic performance categories.

        The result is cached, the category list is static for the lifetime of
        a collection run.

        :returns: categories -- list
        """
        if 'categories' not in self._categories_cache:
            response = self._get(
                category='performance', resource_level='Array',
                resource_type='help', resource_type_id=self.array_id,
                resource='categories')
            self._categories_cache['categories'] = (
                response.get('categoryName', list()) if response else list())
        return self._categories_cache['categories']

    def get_performance_metrics_list(self, category, kpi_only=False):
        """Get the list of performance metrics for a category.

        The result is cached per category and metric mode.

        :param category: Unisphere performance category -- str
        :param kpi_only: only return KPI metrics -- bool
        :returns: metrics -- list
        """
        mode = 'Kpi' if kpi_only else 'All'
        cache_key = (category, mode)
        if cache_key not in self._metrics_cache:
            response = self._get(
                category='performance', resource_level='Array',
                resource_type='help', resource_type_id=self.array_id,
                resource=category, object_type='metrics',
                object_type_id=mode)
            self._metrics_cache[cache_key] = (
                response.get('metricName', list()) if response else list())
        return self._metrics_cache[cache_key]

    def _get_array_id_key(self, category):
        """Get the array identifier body key for a performance category.

        :param category: Unisphere performance category -- str
        :returns: array id key -- str
        """
        return 'systemId' if category in SYSTEM_ID_CATEGORIES else (
            'symmetrixId')

    def _resolve_metrics(self, category, metrics):
        """Resolve a metrics setting into a list of metric names.

        :param category: Unisphere performance category -- str
        :param metrics: metrics setting, a list, 'KPI', 'ALL' or a single
                        metric name -- list/str
        :returns: metrics -- list
        """
        if isinstance(metrics, list):
            return metrics
        if isinstance(metrics, str):
            if metrics.upper() == 'KPI':
                return self.get_performance_metrics_list(
                    category, kpi_only=True)
            if metrics.upper() == 'ALL':
                return self.get_performance_metrics_list(category)
            return [metrics]
        return list()

    def get_performance_stats(self, category, metrics, start_time, end_time,
                              request_body=None, data_format='Average'):
        """Retrieve performance statistics for a category and object.

        The response format is intentionally identical to the format
        previously returned by PyU4V so that Splunk event fields are
        unchanged.

        :param category: Unisphere performance category -- str
        :param metrics: metrics setting -- list/str
        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :param request_body: object identifier keys -- dict
        :param data_format: 'Average' or 'Maximum' -- str
        :returns: performance metrics -- dict
        """
        request_body = dict(request_body) if request_body else dict()
        performance_details = dict()

        start_time, end_time = str(start_time), str(end_time)
        metrics_list = self._resolve_metrics(category, metrics)

        if data_format.upper() not in ('AVERAGE', 'MAXIMUM'):
            raise UnisphereInvalidInputError(
                'Invalid data format "{f}" specified, please use one of '
                'Average or Maximum'.format(f=data_format))
        data_format = 'Maximum' if 'MAXIMUM' in data_format.upper() else (
            'Average')

        # Add asset IDs to the return dict before additional keys are added
        # to the request body.
        for key, value in request_body.items():
            performance_details[self.convert_to_snake_case(key)] = value

        request_body['startDate'] = start_time
        request_body['endDate'] = end_time
        request_body[self._get_array_id_key(category)] = str(self.array_id)
        request_body['dataFormat'] = str(data_format)
        request_body['metrics'] = metrics_list

        response = self._post(
            category='performance', resource_level=category,
            resource_type='metrics', payload=request_body)

        performance_details.update({
            'result': self.get_iterator_results(response),
            'array_id': str(self.array_id),
            'start_date': start_time,
            'end_date': end_time,
            'timestamp': end_time,
            'reporting_level': self.convert_to_snake_case(category)})

        return performance_details

    def get_performance_key_list(self, category, response_key,
                                 start_time=None, end_time=None):
        """Get the list of registered performance keys for a category.

        :param category: Unisphere performance category -- str
        :param response_key: response key holding the key list -- str
        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: performance keys -- list
        """
        request_body = {self._get_array_id_key(category): self.array_id}
        if start_time is not None:
            request_body['startDate'] = str(start_time)
        if end_time is not None:
            request_body['endDate'] = str(end_time)

        response = self._post(
            category='performance', resource_level=category,
            resource_type='keys', payload=request_body)

        return (response or dict()).get(response_key, list())

    # ------------------------------------------------------------------ #
    # Array                                                              #
    # ------------------------------------------------------------------ #

    def get_array_slo_info(self):
        """Get array SLO provisioning details.

        :returns: array details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id) or dict()

    def get_array_system_info(self):
        """Get array system details.

        :returns: array details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id) or dict()

    def get_migration_info(self):
        """Get array migration details.

        :returns: migration details -- dict
        """
        return self._get(
            category='mobility', resource_level='symmetrix',
            resource_level_id=self.array_id) or dict()

    def get_array_migration_capabilities(self):
        """Get array migration capabilities.

        :returns: migration capabilities -- dict
        """
        response = self._get(
            category='mobility', resource_level='capabilities',
            resource_type='symmetrix')
        for symm in (response or dict()).get(
                'storageArrayCapability', list()):
            if symm.get('arrayId') == self.array_id:
                return symm
        return dict()

    def get_array_replication_capabilities(self):
        """Get array replication capabilities.

        :returns: replication capabilities -- dict
        """
        response = self._get(
            category='replication', resource_level='capabilities',
            resource_type='symmetrix')
        for symm in (response or dict()).get('symmetrixCapability', list()):
            if symm.get('symmetrixId') == self.array_id:
                return symm
        return dict()

    def get_system_health(self):
        """Get array health details.

        :returns: health details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='health') or dict()

    def get_alert_summary(self):
        """Get the Unisphere alert summary.

        :returns: alert summary -- dict
        """
        return self._get(
            category='system', resource_level='alert_summary') or dict()

    def get_array_stats(self, metrics, start_time, end_time):
        """Get Array performance statistics.

        :param metrics: metrics setting -- list/str
        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: performance metrics -- dict
        """
        return self.get_performance_stats(
            'Array', metrics, start_time, end_time)

    # ------------------------------------------------------------------ #
    # SRP                                                                #
    # ------------------------------------------------------------------ #

    def get_srp_list(self):
        """Get a list of SRPs.

        :returns: SRP IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='srp')
        return response.get('srpId', list()) if response else list()

    def get_srp(self, srp_id):
        """Get SRP details.

        :param srp_id: SRP ID -- str
        :returns: SRP details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='srp',
            resource_type_id=srp_id) or dict()

    def get_srp_keys(self):
        """Get the list of performance registered SRPs.

        :returns: SRP performance keys -- list
        """
        return self.get_performance_key_list('SRP', 'srpInfo')

    def get_srp_stats(self, metrics, srp_id, start_time, end_time):
        """Get SRP performance statistics.

        :param metrics: metrics setting -- list/str
        :param srp_id: SRP ID -- str
        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: performance metrics -- dict
        """
        return self.get_performance_stats(
            'SRP', metrics, start_time, end_time,
            request_body={'srpId': srp_id})

    # ------------------------------------------------------------------ #
    # Storage Group                                                      #
    # ------------------------------------------------------------------ #

    def get_storage_group_list(self):
        """Get a list of Storage Groups.

        :returns: Storage Group IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='storagegroup')
        return response.get('storageGroupId', list()) if response else list()

    def get_storage_group(self, storage_group_id):
        """Get Storage Group details.

        :param storage_group_id: Storage Group ID -- str
        :returns: Storage Group details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='storagegroup',
            resource_type_id=storage_group_id) or dict()

    def get_storage_group_stats(self, metrics, storage_group_id, start_time,
                                end_time):
        """Get Storage Group performance statistics.

        :param metrics: metrics setting -- list/str
        :param storage_group_id: Storage Group ID -- str
        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: performance metrics -- dict
        """
        return self.get_performance_stats(
            'StorageGroup', metrics, start_time, end_time,
            request_body={'storageGroupId': storage_group_id})

    # ------------------------------------------------------------------ #
    # Director & Port                                                    #
    # ------------------------------------------------------------------ #

    def get_director_list(self, iscsi_only=False):
        """Get a list of directors.

        :param iscsi_only: only return iSCSI capable directors -- bool
        :returns: director IDs -- list
        """
        response = self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director')
        director_list = response.get(
            'directorId', list()) if response else list()

        if not iscsi_only:
            return director_list

        if not self.is_v4:
            return [d for d in director_list if re.match(r'^SE-\d[A-Z]$', d)]

        # V4 arrays expose iSCSI capability on OR director ports.
        iscsi_directors = list()
        for director in director_list:
            if 'OR-' not in director:
                continue
            port_list = self.get_director_port_list(
                director, filters={'enabled_protocol': 'iSCSI'})
            for port in port_list:
                iscsi_directors.append(port.get('directorId'))

        return list(set(iscsi_directors))

    def get_director(self, director_id):
        """Get director details.

        :param director_id: director ID -- str
        :returns: director details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director',
            resource_type_id=director_id) or dict()

    def get_director_port_list(self, director_id, filters=None):
        """Get a list of ports for a director.

        :param director_id: director ID -- str
        :param filters: query filters -- dict
        :returns: director port keys -- list
        """
        response = self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director',
            resource_type_id=director_id, resource='port', params=filters)
        return response.get(
            'symmetrixPortKey', list()) if response else list()

    def get_director_port(self, director_id, port_id):
        """Get director port details.

        :param director_id: director ID -- str
        :param port_id: port ID -- str
        :returns: port details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director',
            resource_type_id=director_id, resource='port',
            resource_id=port_id) or dict()

    def get_port_list(self, filters=None):
        """Get a list of ports.

        :param filters: query filters e.g. {'iscsi_target': True} -- dict
        :returns: port keys -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='port',
            params=filters)
        return response.get(
            'symmetrixPortKey', list()) if response else list()

    def get_fe_director_stats(self, metrics, director_id, start_time,
                              end_time):
        """Get FE Director performance statistics."""
        return self.get_performance_stats(
            'FEDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_be_director_stats(self, metrics, director_id, start_time,
                              end_time):
        """Get BE Director performance statistics."""
        return self.get_performance_stats(
            'BEDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_rdf_director_stats(self, metrics, director_id, start_time,
                               end_time):
        """Get RDF Director performance statistics."""
        return self.get_performance_stats(
            'RDFDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_im_director_stats(self, metrics, director_id, start_time,
                              end_time):
        """Get IM Director performance statistics."""
        return self.get_performance_stats(
            'IMDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_eds_director_stats(self, metrics, director_id, start_time,
                               end_time):
        """Get EDS Director performance statistics."""
        return self.get_performance_stats(
            'EDSDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_em_director_stats(self, metrics, director_id, start_time,
                              end_time):
        """Get EM Director performance statistics."""
        return self.get_performance_stats(
            'EMDirector', metrics, start_time, end_time,
            request_body={'directorId': director_id})

    def get_fe_port_stats(self, metrics, director_id, port_id, start_time,
                          end_time):
        """Get FE Port performance statistics."""
        return self.get_performance_stats(
            'FEPort', metrics, start_time, end_time,
            request_body={'directorId': director_id, 'portId': port_id})

    def get_be_port_stats(self, metrics, director_id, port_id, start_time,
                          end_time):
        """Get BE Port performance statistics."""
        return self.get_performance_stats(
            'BEPort', metrics, start_time, end_time,
            request_body={'directorId': director_id, 'portId': str(port_id)})

    def get_rdf_port_stats(self, metrics, director_id, port_id, start_time,
                           end_time):
        """Get RDF Port performance statistics."""
        return self.get_performance_stats(
            'RDFPort', metrics, start_time, end_time,
            request_body={'directorId': director_id, 'portId': port_id})

    # ------------------------------------------------------------------ #
    # Port Group                                                         #
    # ------------------------------------------------------------------ #

    def get_port_group_list(self):
        """Get a list of Port Groups.

        :returns: Port Group IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='portgroup')
        return response.get('portGroupId', list()) if response else list()

    def get_port_group(self, port_group_id):
        """Get Port Group details.

        :param port_group_id: Port Group ID -- str
        :returns: Port Group details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='portgroup',
            resource_type_id=port_group_id) or dict()

    def get_port_group_stats(self, metrics, port_group_id, start_time,
                             end_time):
        """Get Port Group performance statistics."""
        return self.get_performance_stats(
            'PortGroup', metrics, start_time, end_time,
            request_body={'portGroupId': port_group_id})

    # ------------------------------------------------------------------ #
    # Host & Initiator                                                   #
    # ------------------------------------------------------------------ #

    def get_host_list(self):
        """Get a list of hosts.

        :returns: host IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='host')
        return response.get('hostId', list()) if response else list()

    def get_host(self, host_id):
        """Get host details.

        :param host_id: host ID -- str
        :returns: host details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='host',
            resource_type_id=host_id) or dict()

    def get_host_keys(self, start_time, end_time):
        """Get the list of performance registered hosts.

        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: host performance keys -- list
        """
        return self.get_performance_key_list(
            'Host', 'hostInfo', start_time=start_time, end_time=end_time)

    def get_host_stats(self, metrics, host_id, start_time, end_time):
        """Get Host performance statistics."""
        return self.get_performance_stats(
            'Host', metrics, start_time, end_time,
            request_body={'hostId': host_id})

    def get_initiator_list(self):
        """Get a list of initiators.

        :returns: initiator IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='initiator')
        return response.get('initiatorId', list()) if response else list()

    def get_initiator(self, initiator_id):
        """Get initiator details.

        :param initiator_id: initiator ID -- str
        :returns: initiator details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='initiator',
            resource_type_id=initiator_id) or dict()

    def get_initiator_keys(self, start_time, end_time):
        """Get the list of performance registered initiators.

        :param start_time: timestamp in milliseconds since epoch -- str/int
        :param end_time: timestamp in milliseconds since epoch -- str/int
        :returns: initiator performance keys -- list
        """
        return self.get_performance_key_list(
            'Initiator', 'initiatorInfo', start_time=start_time,
            end_time=end_time)

    def get_initiator_stats(self, metrics, initiator_id, start_time,
                            end_time):
        """Get Initiator performance statistics."""
        return self.get_performance_stats(
            'Initiator', metrics, start_time, end_time,
            request_body={'initiatorId': initiator_id})

    # ------------------------------------------------------------------ #
    # Masking View                                                      #
    # ------------------------------------------------------------------ #

    def get_masking_view_list(self):
        """Get a list of Masking Views.

        :returns: Masking View IDs -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='maskingview')
        return response.get('maskingViewId', list()) if response else list()

    def get_masking_view(self, masking_view_id):
        """Get Masking View details.

        :param masking_view_id: Masking View ID -- str
        :returns: Masking View details -- dict
        """
        return self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='maskingview',
            resource_type_id=masking_view_id) or dict()

    def get_masking_view_connections(self, masking_view_id):
        """Get connections for a Masking View.

        :param masking_view_id: Masking View ID -- str
        :returns: Masking View connections -- list
        """
        response = self._get(
            category='sloprovisioning', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='maskingview',
            resource_type_id=masking_view_id, resource='connections')
        return response.get(
            'maskingViewConnection', list()) if response else list()

    def get_masking_view_stats(self, metrics, masking_view_id, start_time,
                               end_time):
        """Get Masking View performance statistics."""
        return self.get_performance_stats(
            'MaskingView', metrics, start_time, end_time,
            request_body={'maskingViewId': masking_view_id})

    # ------------------------------------------------------------------ #
    # iSCSI                                                              #
    # ------------------------------------------------------------------ #

    def get_ip_interface_list(self, director_id, port_id):
        """Get a list of IP interfaces for a director port.

        :param director_id: director ID -- str
        :param port_id: port ID -- str
        :returns: IP interface IDs -- list
        """
        response = self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director',
            resource_type_id=director_id, resource='port',
            resource_id=port_id, object_type='ipinterface')
        return response.get('ipInterfaceId', list()) if response else list()

    def get_ip_interface(self, director_id, port_id, interface_id):
        """Get IP interface details.

        :param director_id: director ID -- str
        :param port_id: port ID -- str
        :param interface_id: IP interface ID -- str
        :returns: IP interface details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='director',
            resource_type_id=director_id, resource='port',
            resource_id=port_id, object_type='ipinterface',
            object_type_id=interface_id) or dict()

    def get_ip_interface_stats(self, metrics, ip_interface_id, start_time,
                               end_time):
        """Get IP Interface performance statistics."""
        return self.get_performance_stats(
            'IPInterface', metrics, start_time, end_time,
            request_body={'ipInterfaceId': ip_interface_id})

    def get_endpoint_stats(self, metrics, endpoint_id, start_time,
                           end_time):
        """Get Endpoint performance statistics."""
        return self.get_performance_stats(
            'Endpoint', metrics, start_time, end_time,
            request_body={'endpointId': endpoint_id})

    # ------------------------------------------------------------------ #
    # RDF                                                                #
    # ------------------------------------------------------------------ #

    def get_rdf_group_list(self):
        """Get a list of RDF groups.

        :returns: RDF groups -- list
        """
        response = self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='rdf_group')
        return response.get('rdfGroupID', list()) if response else list()

    def get_rdf_group(self, rdf_group_number):
        """Get RDF group details.

        :param rdf_group_number: RDF group number -- str/int
        :returns: RDF group details -- dict
        """
        return self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='rdf_group',
            resource_type_id=rdf_group_number) or dict()

    def get_rdf_group_volume_list(self, rdf_group_number):
        """Get a list of volumes in an RDF group.

        :param rdf_group_number: RDF group number -- str/int
        :returns: volume names -- list
        """
        response = self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='rdf_group',
            resource_type_id=rdf_group_number, resource='volume')
        return response.get('name', list()) if response else list()

    def get_rdf_group_volume(self, rdf_group_number, device_id):
        """Get RDF pair details for a volume.

        :param rdf_group_number: RDF group number -- str/int
        :param device_id: device ID -- str
        :returns: RDF pair details -- dict
        """
        return self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='rdf_group',
            resource_type_id=rdf_group_number, resource='volume',
            resource_id=device_id) or dict()

    def get_rdfs_keys(self):
        """Get the list of performance registered RDF/S groups.

        :returns: RDF/S performance keys -- list
        """
        return self.get_performance_key_list('RDFS', 'rdfsInfo')

    def get_rdfa_keys(self):
        """Get the list of performance registered RDF/A groups.

        :returns: RDF/A performance keys -- list
        """
        return self.get_performance_key_list('RDFA', 'rdfaInfo')

    def get_rdfs_stats(self, metrics, rdf_group_number, start_time, end_time):
        """Get RDF/S performance statistics."""
        return self.get_performance_stats(
            'RDFS', metrics, start_time, end_time,
            request_body={'raGroupId': rdf_group_number})

    def get_rdfa_stats(self, metrics, rdf_group_number, start_time, end_time):
        """Get RDF/A performance statistics."""
        return self.get_performance_stats(
            'RDFA', metrics, start_time, end_time,
            request_body={'raGroupId': rdf_group_number})

    # ------------------------------------------------------------------ #
    # Metro DR & Snapshot Policy                                         #
    # ------------------------------------------------------------------ #

    def get_metrodr_environment_list(self):
        """Get a list of Metro DR environments.

        :returns: Metro DR environment names -- list
        """
        response = self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='metrodr')
        return response.get('names', list()) if response else list()

    def get_metrodr_environment(self, environment_name):
        """Get Metro DR environment details.

        :param environment_name: Metro DR environment name -- str
        :returns: Metro DR environment details -- dict
        """
        return self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='metrodr',
            resource_type_id=environment_name,
            params={'config': True}) or dict()

    def get_snapshot_policy_list(self):
        """Get a list of Snapshot Policies.

        :returns: Snapshot Policy names -- list
        """
        response = self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='snapshot_policy')
        return response.get('name', list()) if response else list()

    def get_snapshot_policy(self, snapshot_policy_name):
        """Get Snapshot Policy details.

        :param snapshot_policy_name: Snapshot Policy name -- str
        :returns: Snapshot Policy details -- dict
        """
        return self._get(
            category='replication', resource_level='symmetrix',
            resource_level_id=self.array_id, resource_type='snapshot_policy',
            resource_type_id=snapshot_policy_name) or dict()

    # ------------------------------------------------------------------ #
    # Alerts & Audit Logs                                                #
    # ------------------------------------------------------------------ #

    def get_alert_ids(self, acknowledged=False):
        """Get a list of alert IDs for the array.

        :param acknowledged: filter on acknowledged alerts -- bool
        :returns: alert IDs -- list
        """
        response = self._get(
            category='system', resource_level='alert',
            params={'acknowledged': acknowledged, 'array': self.array_id})
        return response.get('alertId', list()) if response else list()

    def get_alert_details(self, alert_id):
        """Get alert details.

        :param alert_id: alert ID -- str
        :returns: alert details -- dict
        """
        return self._get(
            category='system', resource_level='alert',
            resource_level_id=alert_id) or dict()

    def get_audit_log_list(self, start_time, end_time):
        """Get a list of audit log records for a time window.

        Unisphere requires the ``entry_date`` range operators to be sent
        un-encoded, so the query string is appended to the target URI
        directly rather than being passed as request parameters.

        :param start_time: timestamp in milliseconds since epoch -- int
        :param end_time: timestamp in milliseconds since epoch -- int
        :returns: audit log records -- list
        """
        start_seconds = int(start_time) // 1000
        end_seconds = int(end_time) // 1000

        target_uri = self._build_uri(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id,
            resource_type='audit_log_record')
        target_uri += '?entry_date=>{s}&entry_date=<{e}'.format(
            s=start_seconds, e=end_seconds)

        response = self._get_uri(target_uri)
        if response and int(response.get('count', 0)) > 0:
            return self.get_iterator_results(response)
        return list()

    def get_audit_log_record(self, record_id):
        """Get audit log record details.

        :param record_id: audit log record ID -- str/int
        :returns: audit log record details -- dict
        """
        return self._get(
            category='system', resource_level='symmetrix',
            resource_level_id=self.array_id,
            resource_type='audit_log_record',
            resource_type_id=record_id) or dict()

    # ------------------------------------------------------------------ #
    # Enhanced bulk API                                                  #
    # ------------------------------------------------------------------ #

    @staticmethod
    def _extract_bulk_list(response, key):
        """Extract the instance list from an enhanced API response.

        Response key casing has varied between Unisphere builds, the
        published schema documents ``metric_Instances`` while the server
        returns ``metric_instances``, so the lookup is case-insensitive.

        :param response: enhanced API response -- dict
        :param key: key holding the instance list -- str
        :returns: instances -- list
        """
        if not response:
            return list()

        for response_key, value in response.items():
            if str(response_key).lower() == key.lower() and isinstance(
                    value, list):
                return value

        return list()

    def get_bulk_category_metrics(self, category, metric_type=None):
        """Get performance metrics for every instance in a category.

        A single request replaces one request per object instance.

        :param category: Unisphere performance category -- str
        :param metric_type: 'All' for all metrics, None for KPI only -- str
        :returns: metric instances -- list
        """
        params = {'metric_type': metric_type} if metric_type else None
        response = self._get_enhanced(
            'systems/{a}/performance-categories/{c}'.format(
                a=self.array_id, c=category), params=params)
        
        # Try multiple possible keys for the instance list
        # Unisphere has used different key names in different versions
        possible_keys = ['metric_instances', 'metric_Instances', 'instances', 'result']
        for key in possible_keys:
            instances = self._extract_bulk_list(response, key)
            if instances:
                return instances
        
        # If no instances found, return empty list
        return list()

    # Configuration data is deliberately not retrieved from the enhanced bulk
    # endpoints. Their attribute set does not match the legacy provisioning
    # and system endpoints, so using them would drop or rename fields that
    # PowerMax for Splunk events currently contain, for example Storage Group
    # slo_compliance and unprotected, and Initiator logged_in, on_fabric and
    # flags_in_effect. Configuration therefore stays on the legacy per-object
    # endpoints and only performance data uses the bulk API.
    #
    # Exception: Initiator configuration can be retrieved from the enhanced
    # bulk endpoint because the nested initiator_paths array contains all the
    # per-path attributes that the legacy per-path calls return.

    # Fields to request for bulk initiator config to get all needed data
    INITIATOR_SELECT_FIELDS = [
        'id', 'name', 'type', 'alias', 'protocol', 'host_id',
        'num_of_initiator_paths', 'initiator_paths',
        'num_of_masking_views', 'masking_views',
        'num_of_powerpath_hosts', 'num_of_hosts', 'hosts',
    ]

    def get_bulk_initiators(self):
        """Get configuration detail for every initiator.

        The bulk endpoint returns one instance per initiator with a nested
        initiator_paths array, one entry per path, holding the per-path
        attributes that the legacy per-path calls return.

        :returns: initiator instances dict keyed by WWN -- dict
        """
        initiators = dict()
        params = {'select': ','.join(self.INITIATOR_SELECT_FIELDS)}
        
        response = self._get_enhanced(
            'systems/{a}/initiators'.format(a=self.array_id), params=params)
        
        # Handle pagination if needed
        results = self._extract_bulk_list(response, 'results')
        while results:
            for initiator in results:
                initiator_id = initiator.get('name')
                if initiator_id:
                    initiators[initiator_id] = initiator
            
            # Check for more pages
            if response and response.get('paging', {}).get('resume_token'):
                params['resume_token'] = response['paging']['resume_token']
                response = self._get_enhanced(
                    'systems/{a}/initiators'.format(a=self.array_id), params=params)
                results = self._extract_bulk_list(response, 'results')
            else:
                break
        
        return initiators

    def get_bulk_srp_metrics(self, metric_type=None):
        """Get SRP performance metrics using bulk API.

        :param metric_type: 'All' for all metrics, None for KPI only -- str
        :returns: metric instances -- list
        """
        return self.get_bulk_category_metrics('SRP', metric_type)

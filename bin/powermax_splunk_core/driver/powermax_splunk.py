"""bin/powermax_splunk_core/driver/powermax_splunk.py"""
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

import datetime
import json
import math
import re

from .unisphere_client import UnisphereApiError
from .unisphere_client import UnisphereClient
from .unisphere_client import UnisphereNotFoundError
from .utils import powermax_constants as pc
from .utils import powermax_key_consistency

consistent_keys = powermax_key_consistency.consistent_keys


class PMaxSplunk:
    """PowerMax for Splunk common functions."""

    def __init__(self, helper, event_writer):
        self.helper = helper
        self.ew = event_writer
        self.source_type = None
        self.index = helper.get_output_index()
        self.timestamp = None
        self.interval = None
        self.source = None
        # Set to True when the Unisphere version does not support the
        # metric_type filter on bulk performance endpoints.
        self.bulk_perf_limited = False

        self.client = self._establish_unisphere_client()
        self.array_id = self.client.array_id
        self.name = self.helper.get_arg('name')

        # Port Group details are reused when collecting Masking Views, cache
        # them so each Port Group is only retrieved once per collection run.
        self._pg_cache = dict()
        # OR directors report both FE and RDF events from the same director
        # details response, cache them so it is only retrieved once.
        self._dir_cache = dict()
        # Masking View details are needed again when collecting Masking View
        # connections, cache them so each is only retrieved once.
        self._mv_cache = dict()
        # Bulk performance results, one request per category per run.
        self._bulk_perf_cache = dict()

        self.enabled_categories = dict()
        self.enabled_metrics = dict()
        self._set_env_configuration_settings()
        self._set_enabled_categories()
        self._validate_configuration()
        self._set_enabled_metrics()

    def _establish_unisphere_client(self):
        """Establish connection with Unisphere REST API.

        :returns: Unisphere REST client -- UnisphereClient
        """
        ip_address = self.helper.get_arg('u4v_ip_address')
        port = self.helper.get_arg('u4v_port')
        username = self.helper.get_arg('u4v_username')
        password = self.helper.get_arg('u4v_password')
        array_id = self.helper.get_arg('u4v_vmax_id')
        rest_timeout = float(self.helper.get_arg('rest_request_timeout'))

        return UnisphereClient(
            ip_address=ip_address, port=port, username=username,
            password=password, array_id=array_id,
            ssl_verify=self._get_ssl_verify_setting(), timeout=rest_timeout,
            app_type='Splunk-{}'.format(pc.VERSION))

    def _get_ssl_verify_setting(self):
        """Load the SSL verification setting for the data input.

        SSL verification is controlled by two input fields:

        - ``u4v_ssl_verify``: ``true`` (default) or ``false`` — enables or
          disables certificate verification.
        - ``u4v_ssl_ca_bundle``: optional absolute path on the Splunk server
          to a PEM file containing the CA certificate used to sign the
          Unisphere server certificate.  When set and SSL is enabled, the TA
          verifies the Unisphere certificate against this specific CA bundle
          rather than the built-in Certifi store.  This is the recommended
          approach for self-signed or internal CA certificates.

        Resolution logic:
          ssl_verify=false              -> False  (no verification)
          ssl_verify=true, ca_bundle='' -> True   (verify with Certifi bundle)
          ssl_verify=true, ca_bundle=<path> -> <path> (verify with CA bundle)

        :returns: SSL verification setting -- bool/str
        """
        setting = self.helper.get_arg('u4v_ssl_verify')

        # Setting absent from inputs.conf — default to verifying certificates
        if setting is None or setting == '':
            ssl_enabled = True
        elif isinstance(setting, bool):
            ssl_enabled = setting
        elif str(setting).strip().lower() in ('false', '0', 'no', 'off'):
            ssl_enabled = False
        else:
            ssl_enabled = True

        # If verification is disabled, ignore ca_bundle entirely
        if not ssl_enabled:
            return False

        # SSL is enabled — check for a CA bundle path
        ca_bundle = self.helper.get_arg('u4v_ssl_ca_bundle')
        if ca_bundle and str(ca_bundle).strip():
            return str(ca_bundle).strip()

        # No CA bundle supplied — use the built-in Certifi store
        return True

    def _set_env_configuration_settings(self):
        """Set PowerMax for Splunk enabled categories"""
        # Set the log level
        log_level = self.helper.get_log_level()
        self.helper.set_log_level(log_level)
        # Set the metrics collection interval
        self.interval = int(self.helper.get_arg('interval'))
        # Set the PowerMax TA source type
        self.source_type = self.helper.get_sourcetype()
        # Set the PowerMax TA target Splunk Index
        self.index = self.helper.get_output_index()
        # Define the PowerMax TA input source
        self.source = 'vmax://{ip}::{id}'.format(
            ip=self.helper.get_arg('u4v_ip_address'),
            id=self.array_id)

    def _set_enabled_categories(self):
        """Set enabled performance categories for data input."""
        # Set the PowerMax TA enabled categories
        levels = pc.REPORTING_LEVELS
        # For each reporting level in categories
        for rl_key in levels:
            input_key = pc.REPORTING_LEVELS_KEY_MAP.get(rl_key)
            is_enabled = self._is_category_enabled(input_key)
            self.enabled_categories[rl_key] = is_enabled
            self.log_debug('Performance category {c} enabled: {e}'.format(
                c=rl_key, e=is_enabled))

    def _is_category_enabled(self, input_key):
        """Load a PowerMax for Splunk performance category is_enabled status.

        :param input_key: data input category enabled key setting -- str
        :returns: is category enabled -- bool
        """
        is_enabled = False
        # PowerMax for Splunk v2.x and earlier environments may still use
        # True/False for turning on/off reporting categories. If this scenario
        # is met, follow old add-on precedent and return all performance
        # metrics. Onus on the user to move PowerMax settings in input.conf
        # to v3.x standards.
        if isinstance(self.helper.get_arg(input_key), bool):
            if self.helper.get_arg(input_key):
                is_enabled = True
        # If the category settings does not match '*_off' it is enabled
        elif not re.search(r'^[a-z_]*off$', self.helper.get_arg(input_key)):
            is_enabled = True

        return is_enabled

    def _set_enabled_metrics(self):
        """Set enabled metrics for performance category."""
        # Set the PowerMax TA enabled metrics
        perf_categories = pc.PERFORMANCE_CATEGORIES
        perf_map = pc.PERFORMANCE_KEY_MAP
        for pc_key in perf_categories:
            # Dont set anything for BEPort, EDSDirector and IMDirector for V4, not valid
            if self.client.is_v4:
                if pc_key in [pc.BE_PORT, pc.IM_DIRECTOR,
                              pc.EDS_DIRECTOR]:
                    self.log_debug(msg=(
                        'Category {c} not supported in V4, removing from list '
                        'of enabled category targets.'.format(c=pc_key)))
                    continue
            # Dont set anything for EMDirector for V3, not valid
            else:
                if pc_key in [pc.EM_DIRECTOR]:
                    self.log_debug(msg=(
                        'Category {c} not supported in V3, removing from list '
                        'of enabled category targets.'.format(c=pc_key)))
                    continue

            metrics = list()
            perf_cat = perf_map.get(pc_key)
            input_key = perf_cat.get(pc.INPUT_KEY)
            input_setting = self.helper.get_arg(input_key)

            if self._is_category_enabled(input_key):
                # If legacy format with True setting use ALL metrics
                if isinstance(input_setting, bool):
                    metrics = 'ALL'
                elif input_setting == perf_cat[pc.ALL]:
                    metrics = 'ALL'
                elif input_setting == perf_cat[pc.KPI]:
                    metrics = 'KPI'
                elif input_setting == perf_cat[pc.CUSTOM]:
                    metrics = self._load_custom_metrics(pc_key, perf_cat)

                # Unisphere versions before 10.5 can only return KPI metrics
                # from the bulk performance endpoints.
                if self.bulk_perf_limited and metrics != 'KPI':
                    self.log_debug(
                        '{p} metrics downgraded from {m} to KPI, the '
                        'connected Unisphere version does not support bulk '
                        'collection of all metrics.'.format(
                            p=pc_key, m=metrics))
                    metrics = 'KPI'

                self.log_debug('{p} metric configuration setting: {m}'.format(
                    p=pc_key, m=metrics))

            self.enabled_metrics[pc_key] = metrics

    def _load_custom_metrics(self, reporting_level, perf_cat):
        """Load user custom metrics list and validate.

        Note: If a user specifies custom metrics but none of the metrics
        are valid the value then set for metrics is 'KPI'. This is due to user
        changing from default 'OFF' value indicating intention to report on
        a given reporting category. In this case it is better to return some
        metrics and notify the user with WARNING and ERROR messages indicating
        a problem.

        :param reporting_level: the Unisphere performance category -- str
        :param perf_cat: the performance category to load metrics for -- str
        :returns: validated performance metrics -- list
        """
        # Get reporting level custom metrics list
        metrics_key = perf_cat[pc.METRICS]
        custom_metrics = self.helper.get_arg(metrics_key)
        if custom_metrics:
            # Split comma separated string into list, strip white space
            custom_metrics = [x.strip() for x in custom_metrics.split(',')]
            # Get the full list of performance metrics
            full_metric_list = self.client.get_performance_metrics_list(
                category=perf_cat[pc.U4P_CAT])
            # Verify we have custom metrics set and all metrics are valid, if
            # not remove the metric from the custom list and warn user
            if custom_metrics and not (
                    all(m in set(full_metric_list) for m in custom_metrics)):
                for metric in custom_metrics:
                    if metric not in set(full_metric_list):
                        self.log_warning(
                            '{r} metric {m} from custom metric list is not '
                            'valid, removing from targeted level '
                            'metrics.'.format(
                                r=reporting_level, m=metric))
                        custom_metrics.remove(metric)

        # If there are no custom metrics left or user has not set list
        # correctly in inputs.conf set the metrics list to KPI only
        if not custom_metrics:
            self.log_error(
                'There have been no valid performance metrics specified for '
                'reporting level {r}. Defaulting to KPI metrics only.'.format(
                    r=reporting_level))
            return 'KPI'
        else:
            return custom_metrics

    @staticmethod
    def _fmt_ts(timestamp_ms):
        """Convert a millisecond-epoch timestamp to a human-readable UTC string.

        :param timestamp_ms: timestamp in milliseconds since epoch -- int
        :returns: formatted UTC timestamp, e.g. '2026-09-14 15:43:00 UTC' -- str
        """
        return datetime.datetime.fromtimestamp(
            timestamp_ms / 1000,
            tz=datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')

    def _validate_configuration(self):
        """Run array and input param validation checks.

        There is a facility to run validation checks from input_module_inputs
        but it is too restrictive, it is better run here so detailed
        environment checks can be run against Unisphere REST API.

        :raises: ValueError, EnvironmentError
        """
        self.log_info('Starting environment validations checks.')
        # 1. Check that the interval is divisible by 300 and no lower than 300
        if self.interval % 300 != 0 or self.interval < 300:
            self.log_critical('Interval must be divisible by 300.',
                              raise_exception=True, exc=ValueError)
        else:
            self.log_info('Passed collection interval check.')

        # 2. Check if Unisphere is responding & is required min version
        version, major_version = self.client.get_uni_version()
        self.log_info('Unisphere version: {v} ({m}).'.format(
            v=version, m=major_version))
        if int(major_version) < pc.MINIMUM_UNISPHERE_VERSION:
            msg = ('Unisphere {v} is not a supported version. PowerMax for '
                   'Splunk requires Unisphere 10.1 or later. Please upgrade '
                   'Unisphere to a supported version. Please see '
                   'https://powermax-for-splunk.readthedocs.io/en/latest/ '
                   'Exiting metrics collection run.'.format(v=version))
            self.log_critical(msg, raise_exception=True, exc=EnvironmentError)
        elif int(major_version) < pc.RECOMMENDED_UNISPHERE_VERSION:
            self.bulk_perf_limited = True
            self.log_warning(
                'Unisphere {v} does not support the metric_type filter on '
                'bulk performance endpoints, this requires Unisphere 10.5 or '
                'later. Performance metrics collection is limited to KPI '
                'metrics only for this run, configuration data collection is '
                'unaffected. Upgrade Unisphere to 10.5 or later to collect '
                'all or custom performance metrics.'.format(v=version))
        else:
            self.bulk_perf_limited = False
            self.log_info('Passed Unisphere version check.')

        # 3. Check if array is V3 model or newer
        env_v3_list = self.client.get_v3_or_newer_array_list()
        if self.array_id not in set(env_v3_list):
            msg = ('Array not found on specified Unisphere instance. Please '
                   'check array ID in data input configuration. Exiting '
                   'metrics collection run.')
            self.log_critical(msg, raise_exception=True, exc=EnvironmentError)
        else:
            self.log_info('Passed array model check.')

        # 4. Check is array local & performance registered
        if not self.client.is_array_diagnostic_performance_registered():
            msg = ('Array not performance registered or is not local to '
                   'Unisphere. Exiting metrics collection run.')
            self.log_critical(msg, raise_exception=True, exc=EnvironmentError)
        else:
            self.log_info('Passed performance registration check.')

        # 5. Fetch and store the current Unisphere performance timestamp.
        # The freshness check (has Unisphere advanced since our last run?) is
        # done in is_new_timestamp() after __init__ returns, so that the
        # collect_events loop can handle a "nothing new" condition as a clean
        # skip rather than an error-level exception.
        self.timestamp = int(self.client.get_last_available_timestamp())
        self.log_info(
            'Passed performance timestamp check: {t}.'.format(
                t=self._fmt_ts(self.timestamp)))

    def is_new_timestamp(self):
        """Check whether Unisphere has a new performance sample since last run.

        Reads the checkpoint written by :meth:`save_timestamp_checkpoint` at
        the end of the previous successful run and compares it against
        ``self.timestamp``.  On the very first run (no checkpoint) collection
        always proceeds.

        :returns: (should_collect, skip_message) -- bool, str or None
        """
        ckpt_key = 'last_perf_ts_{n}_{a}'.format(
            n=self.name or 'default', a=self.array_id)
        last_ts = self.helper.get_check_point(ckpt_key)

        if last_ts is not None and self.timestamp <= int(last_ts):
            msg = (
                'Unisphere performance timestamp ({t}) is not newer than the '
                'last successfully collected timestamp ({l}). Unisphere '
                'publishes a new 5-minute performance sample at each '
                'collection interval — this run will be skipped and retried '
                'at the next interval. If skips persist for more than two '
                'consecutive intervals, Unisphere may have stopped collecting '
                'performance data. Verify that collection is still enabled at '
                'Settings > Performance > Data Collection in the Unisphere UI '
                'and restart it if needed.'.format(
                    t=self._fmt_ts(self.timestamp),
                    l=self._fmt_ts(int(last_ts))))
            return False, msg

        return True, None

    def save_timestamp_checkpoint(self):
        """Persist the collected timestamp for comparison on the next run.

        Called once at the end of every successful collection run so that
        :meth:`is_new_timestamp` can determine whether Unisphere has advanced
        its performance sample window before the next scheduled run.
        """
        ckpt_key = 'last_perf_ts_{n}_{a}'.format(
            n=self.name or 'default', a=self.array_id)
        self.helper.save_check_point(ckpt_key, self.timestamp)
        self.log_info(
            'Saved performance timestamp checkpoint: {t}.'.format(
                t=self._fmt_ts(self.timestamp)))

    def _merge_dicts(self, *dict_args, timestamp=None):
        """Merge one or more dictionaries together.

        This function will convert camel-case to snake-case and make
        adjustments for spelling errors to ensure consistent keys with previous
        releases.

        :param dict_args: data for merging -- dicts
        :returns: merged data -- JSON
        """
        result = dict()
        # For each dict passed in
        for dictionary in dict_args:
            # Check the dict is populated
            if dictionary is not None:
                # Write the results to the new dict, at the same time convert
                # mixed case standards to snake case standard
                for k, v in dictionary.items():
                    # We can ignore duplicate redundant keys
                    if k not in {'arrayId', 'symmetrixId', 'symmId', 'array',
                                 'timestamp'}:
                        new_key = self.client.convert_to_snake_case(k)
                        if consistent_keys.get(new_key):
                            new_key = consistent_keys.get(new_key)
                        result[new_key] = v

        result['timestamp'] = timestamp if timestamp else self.timestamp
        result['array_id'] = self.array_id

        return json.dumps(result)

    def _flatten_dict(self, src_dict):
        """Recursively flatten dictionary.

        This is required from Unisphere 10.x and newer because responses can
        now contain up to four layers deep of nested dictionaries. Iteratively
        cycling through these was no longer feasible

        :param src_dict: source data -- dict
        :returns: exploded data -- dict
        """
        def items():
            if isinstance(src_dict, dict):
                for k, v in src_dict.items():
                    if isinstance(v, dict):
                        for sk, sv in self._flatten_dict(v).items():
                            yield k + '_' + sk, sv
                    elif isinstance(v, list):
                        for x in v:
                            if isinstance(x, dict):
                                for sk, sv in self._flatten_dict(v).items():
                                    yield k + '_' + sk, sv
                    else:
                        yield k, v
            elif isinstance(src_dict, list):
                info = src_dict[0]
                for k, v in info.items():
                    yield k, v

        return dict(items())

    def _extract_array_alert_summary(self, summary):
        """Extract array alert summary from the Unisphere response.

        :param summary: source alert data -- dict
        :returns: exploded alert data -- dict
        """
        response = dict()
        found_symm = False
        if summary:
            for symm in summary.get('symmAlertSummary'):
                if symm.get('symmId') == self.array_id:
                    found_symm = True
                    perf_alerts = symm.get('performanceAlertSummary')
                    for k, v in perf_alerts.items():
                        response['array_performance_alert_{k}'.format(k=k)] = v
                    array_alerts = symm.get('arrayAlertSummary')
                    for k, v in array_alerts.items():
                        response['array_alert_{k}'.format(k=k)] = v

            if not found_symm:
                response['array_alert_details'] = False
                response['array_alert_message'] = (
                    'No Array alerts summary data available')

        return response

    @staticmethod
    def _process_bulk_performance_response(metric_instance,
                                           requested_metrics=None):
        """Extract performance data from a bulk metric instance.

        The bulk endpoint returns one entry per object instance, each holding
        a single metrics dict with an additional ``timestamp`` key. The
        timestamp is promoted to the ``start_date`` and ``end_date`` fields
        used by the legacy per-object responses so that the resulting Splunk
        event fields are unchanged.

        :param metric_instance: bulk metric instance -- dict
        :param requested_metrics: metrics selected for the category, used to
                                  filter the response when a custom metric
                                  list is configured -- list/str
        :returns: performance results -- dict
        """
        metrics = (metric_instance.get('metrics') or [dict()])[0]
        timestamp = metrics.get('timestamp')

        performance = {k: v for k, v in metrics.items() if k != 'timestamp'}

        # Unisphere returns KPI or all metrics, when the user has configured
        # a custom metric list the response is reduced to that list so the
        # event fields match the requested configuration. Metrics vary by
        # array model and category, so any metric which is not returned is
        # simply absent rather than an error.
        if isinstance(requested_metrics, list):
            performance = {k: v for k, v in performance.items()
                           if k in set(requested_metrics)}

        if timestamp:
            performance['start_date'] = str(timestamp)
            performance['end_date'] = str(timestamp)

        return performance

    def _get_bulk_metric_type(self, reporting_level):
        """Get the bulk metric_type filter for a reporting level.

        Unisphere accepts ``Kpi`` or ``All``. ``Kpi`` is the default when the
        parameter is omitted. Custom metric lists request all metrics and are
        filtered client side.

        :param reporting_level: the Unisphere performance category -- str
        :returns: metric type -- str/None
        """
        metrics = self.enabled_metrics.get(reporting_level)
        if metrics == 'KPI' or not metrics:
            return None
        return 'All'

    def get_bulk_performance(self, reporting_level):
        """Get performance metrics for every instance in a category.

        :param reporting_level: the PowerMax for Splunk category -- str
        :returns: performance data keyed by instance ID -- dict
        """
        category = pc.PERFORMANCE_KEY_MAP[reporting_level][pc.U4P_CAT]
        requested_metrics = self.enabled_metrics.get(reporting_level)

        self.log_debug('Collecting bulk {c} performance data.'.format(
            c=category))
        instances = self.client.get_bulk_category_metrics(
            category=category,
            metric_type=self._get_bulk_metric_type(reporting_level))

        results = dict()
        for instance in instances:
            instance_id = instance.get('id')
            if instance_id is None:
                continue
            results[instance_id] = self._process_bulk_performance_response(
                instance, requested_metrics=requested_metrics)

        self.log_debug('Collected bulk {c} performance data for {n} '
                       'instances.'.format(c=category, n=len(results)))

        return results

    def _get_bulk_perf(self, reporting_level, instance_id):
        """Get performance data for a single instance from the bulk results.

        The bulk result for a category is retrieved once per collection run
        and reused for every instance in that category.

        :param reporting_level: the PowerMax for Splunk category -- str
        :param instance_id: the object instance ID -- str
        :returns: performance results -- dict
        """
        if reporting_level not in self._bulk_perf_cache:
            self._bulk_perf_cache[reporting_level] = self.get_bulk_performance(
                reporting_level)
        
        return self._bulk_perf_cache[reporting_level].get(instance_id)

    @staticmethod
    def _process_performance_response(performance_data):
        """Extract raw performance data and merge with outer response dict.

        :param performance_data: Unisphere performance response -- dict
        :returns: updated performance results -- dict
        """
        if performance_data.get('result'):
            raw_data = performance_data.get('result')[0].copy()
            performance_data.update(raw_data)
            performance_data.pop('result')
            performance_data.pop('reporting_level')
        return performance_data

    def write_event(self, data):
        """Write a PowerMax event to the Splunk index.

        :param data: data for writing -- JSON
        """
        self.ew.write_event(self.helper.new_event(
            source=self.source, index=self.index, sourcetype=self.source_type,
            data=data))

    def log_debug(self, msg):
        """Log formatted debug message.

        :param msg: message -- str
        """
        self.helper.log_debug(
            'Input: {i} | Array: {a} | {m}'.format(
                i=self.name, a=self.array_id, m=msg))

    def log_info(self, msg):
        """Log formatted info message.

        :param msg: message -- str
        """
        self.helper.log_info(
            'Input: {i} | Array: {a} | {m}'.format(
                i=self.name, a=self.array_id, m=msg))

    def log_warning(self, msg):
        """Log formatted warning message.

        :param msg: message -- str
        """
        self.helper.log_warning(
            'Input: {i} | Array: {a} | {m}'.format(
                i=self.name, a=self.array_id, m=msg))

    def log_critical(self, msg, raise_exception=False, exc=None):
        """Log formatted critical message.

        :param msg: message -- str
        :param raise_exception: if exception should be raised -- bool
        :param exc: exception to raise -- exception
        :raises Exception
        """
        log_msg = 'Input: {i} | Array: {a} | {m}'.format(
            i=self.name, a=self.array_id, m=msg)
        self.helper.log_critical(log_msg)
        if raise_exception:
            raise exc(log_msg)

    def log_error(self, msg, raise_exception=False, exc=None):
        """Log formatted error message.

        :param msg: message -- str
        :param raise_exception: if exception should be raised -- bool
        :param exc: exception to raise -- exception
        :raises Exception
        """
        log_msg = 'Input: {i} | Array: {a} | {m}'.format(
            i=self.name, a=self.array_id, m=msg)
        self.helper.log_error(log_msg)
        if raise_exception:
            raise exc(log_msg)

    def log_collection_error(self, asset_type, asset_id=None):
        """Log an error when an issue has been encountered during collection.

        :param asset_type: failed asset type -- str
        :param asset_id: failed asset ID -- str
        """
        prefix = ''
        if asset_id:
            prefix = '{a}: {a_id} | '.format(a=asset_type, a_id=asset_id)

        msg = prefix + (
            'There was an issue collecting {at} metrics, please check status '
            'code for further information. This may be a temporary Unisphere '
            'response error which will clear itself.'.format(at=asset_type))
        self.log_error(msg)

    def process_collection_duration(self, start_time, end_time):
        """Determine if the interval is suitable for collection run duration.

        :param start_time: start time in seconds since epoch -- int
        :param end_time: end time in seconds since epoch -- int
        """
        run_time = end_time - start_time
        # 300 here is the lowest granularity available in seconds by
        # Unisphere, intervals are calculated in increments of 300
        suggested_interval = int(math.ceil(run_time / 300)) * 300

        if suggested_interval == 0:
            suggested_interval = 300

        if suggested_interval > self.interval:
            self.log_critical(
                'Interval of {i} has been set in input configuration but run '
                'required {r} seconds to complete. This has a negative impact '
                'on PowerMax for Splunk performance. Please refine enabled '
                'performance categories to meet interval or increase interval '
                'to {s} seconds.'.format(
                    i=self.interval, r=int(run_time), s=suggested_interval))
        else:
            self.log_info(
                'Completed metrics collection run in {r} seconds.'.format(
                    r=int(run_time)))

    def get_array_details(self):
        """Get array level information from Unisphere.

        Get all array level details for the following reporting levels:
        summary, system, WLP, migration, replication details, replication
        capabilities, alert summary, performance details.

        :returns: array summary -- JSON
        """
        self.log_debug('Collecting array data.')
        # 1. Get array SLO provisioning info
        array_slo_pro = self._flatten_dict(
            self.client.get_array_slo_info())
        if not array_slo_pro:
            array_slo_pro = {
                'array_summary_details': False,
                'array_summary_message': 'No Array summary data available'}
        array_slo_pro['reporting_level'] = 'Array'

        # 2. Get array System info
        array_system = self._flatten_dict(
            self.client.get_array_system_info())
        if not array_system:
            array_system = {
                'array_system_details': False,
                'array_system_message': 'No Array system data available'}

        # 3. Get array WLP info
        array_wlp = {
                'array_wlp_details': False,
                'array_wlp_message': 'No Array WLP data available'}

        # 4. Get array migration info
        array_migration_info = self.client.get_migration_info()
        if not array_migration_info:
            array_migration_info = {
                'array_migration_details': False,
                'array_migration_message': 'No Array migration data available'}

        array_migration_cap = (
            self.client.get_array_migration_capabilities())
        if not array_migration_cap:
            array_migration_cap = {
                'array_migration_capabilities_detail': False,
                'array_migration_capabilities_message':
                    'No Array migration capability data available'}

        # 5. Get array replication details
        array_rep_cap = (
            self.client.get_array_replication_capabilities())
        if not array_rep_cap:
            array_rep_cap = {
                'array_replication_capability_details': False,
                'array_replication_capability_message':
                    'No Array replication data available'}

        # 6. Get array health details
        array_system_health = self.client.get_system_health()
        array_health_stats = dict()
        if array_system_health:
            for hsm in array_system_health.get('health_score_metric'):
                key = 'health_{h}'.format(
                    h=self.client.convert_to_snake_case(
                        hsm.get('metric')))
                value = hsm.get('health_score')
                array_health_stats[key] = value
        else:
            array_health_stats = {
                'array_health_details': False,
                'array_health_message': 'No Array health data available'}

        # Get Array Alert summary
        array_alerts = self._extract_array_alert_summary(
            self.client.get_alert_summary())
        if not array_alerts:
            array_alerts = {
                'array_alert_details': False,
                'array_alert_message': 'No Array alert data available'}

        # Get Array performance details
        array_performance = self._get_bulk_perf(pc.ARRAY, self.array_id)
        if not array_performance:
            msg = 'No Array performance data available.'
            self.log_warning(msg)
            array_performance = {
                'array_perf_details': False, 'array_perf_message': msg}

        return self._merge_dicts(
            array_slo_pro, array_system, array_wlp, array_migration_info,
            array_migration_cap, array_rep_cap, array_alerts,
            array_health_stats, array_performance)

    def get_srp_details(self, srp_id):
        """Get all SRP details for a given SRP.

        :param srp_id: SRP ID -- str
        :returns: SRP details -- JSON
        """
        self.log_debug(
            'SRP: {s} | Collecting SRP data.'.format(s=srp_id))
        # Get SRP details
        srp_details = self._flatten_dict(
            self.client.get_srp(srp_id=srp_id))
        srp_details['reporting_level'] = 'SRP'

        return self._merge_dicts(srp_details)

    def get_srp_performance_info(self, srp_id):
        """Get all SRP details for a given SRP.

        We can no longer rely on SRP ID from sloprovisioning endpoints,
        performance endpoints required SRP ID and emulation (FBA/CKD) for V4.

        :param srp_id: SRP ID -- str
        :returns: SRP performance details -- JSON
        """
        # Get SRP performance metrics
        metrics = self.enabled_metrics.get(pc.SRP)

        srp_info = dict()
        srp_info['reporting_level'] = 'SRP_PERFORMANCE'
        srp_info['srp_performance_id'] = srp_id
        srp_info['srp_src_id'] = srp_id.split(' ')[0]

        srp_performance = self.client.get_srp_stats(
            metrics=metrics, srp_id=srp_id,
            start_time=self.timestamp, end_time=self.timestamp)
        srp_performance = self._process_performance_response(srp_performance)
        if not srp_performance:
            msg = 'No SRP performance data available.'
            self.log_warning('SRP: {s} | {m}'.format(s=srp_id, m=msg))
            srp_performance = {
                'srp_perf_details': False, 'srp_perf_message': msg}

        return self._merge_dicts(srp_info, srp_performance)

    def get_storage_group_details(self, storage_group_id):
        """Get all Storage Group details for a given Storage Group.

        :param storage_group_id: storage group id -- str
        :returns: storage group details -- JSON
        """
        self.log_debug(
            'SG: {s} | Collecting Storage Group data.'.format(
                s=storage_group_id))
        # Get SG details
        sg_details = self.client.get_storage_group(storage_group_id)
        sg_details = self._flatten_dict(sg_details)
        sg_details['service_level'] = sg_details.get('service_level', 'NONE')
        sg_details['workload'] = sg_details.get('workload', 'NONE')
        sg_details['srp'] = sg_details.get('srp', 'NONE')
        sg_details['reporting_level'] = 'SG'

        # Get SG performance details
        sg_performance = self._get_bulk_perf(
            pc.STORAGE_GROUP, storage_group_id)

        if not sg_performance:
            msg = 'No SG performance data available.'
            self.log_warning(
                'SG: {s} | {m}'.format(s=storage_group_id, m=msg))
            sg_performance = {
                'sg_perf_details': False, 'sg_perf_message': msg}

        return self._merge_dicts(sg_details, sg_performance)

    def get_director_details(self, director_id):
        """Get director details for a given director.

        :param director_id: director ID -- str
        :returns: director details -- JSON
        """
        self.log_debug(
            'Director: {d} | Collecting Director data.'.format(d=director_id))
        dir_details = self.client.get_director(director_id)
        # Cache the raw response, OR directors need it a second time when
        # collecting their RDF director event.
        self._dir_cache[director_id] = dict(dir_details)
        dir_details['reporting_level'] = 'Director'
        if dir_details.get('srdf_groups'):
            dir_details['num_srdf_groups'] = len(dir_details['srdf_groups'])
            dir_details.pop('srdf_groups')

        perf_level, dir_performance = None, None

        if any(x in director_id for x in ['DF', 'DX']):
            perf_level = pc.BE_DIRECTOR
            dir_details['director_type'] = 'BE'
        elif any(x in director_id for x in ['EF', 'FA', 'FE', 'SE', 'OR']):
            perf_level = pc.FE_DIRECTOR
            dir_details['director_type'] = 'FE'
        elif any(x in director_id for x in ['RF', 'RE']):
            perf_level = pc.RDF_DIRECTOR
            dir_details['director_type'] = 'RDF'
        elif 'IM' in director_id:
            perf_level = pc.IM_DIRECTOR
            dir_details['director_type'] = 'IM'
        elif 'ED' in director_id:
            perf_level = pc.EDS_DIRECTOR
            dir_details['director_type'] = 'EDS'
        elif any(x in director_id for x in ['EM']):
            perf_level = pc.EM_DIRECTOR
            dir_details['director_type'] = 'EM'
        else:
            msg = (
                'Director: {d} | Not able to determine director type'.format(
                    d=director_id))
            self.log_error(msg, raise_exception=True, exc=UnisphereApiError)

        if perf_level:
            dir_performance = self._get_bulk_perf(perf_level, director_id)

        if not dir_performance:
            msg = 'No Director performance data available.'
            self.log_warning(
                'Director: {d} | {m}'.format(d=director_id, m=msg))
            dir_performance = {
                'dir_perf_details': False, 'dir_perf_message': msg}

        return self._merge_dicts(dir_details, dir_performance)

    def get_director_or_rdf_details(self, director_id, dir_details_raw=None):
        """Get OR director RDF details for a given director.

        :param director_id: director ID -- str
        :param dir_details_raw: director details already retrieved from
                                Unisphere, avoids a duplicate request -- dict
        :returns: director details -- JSON
        """
        self.log_debug(
            'OR Director: {d} | Collecting RDF Director data.'.format(d=director_id))
        if dir_details_raw is None:
            dir_details_raw = self._dir_cache.get(director_id)
        if dir_details_raw is None:
            dir_details_raw = self.client.get_director(director_id)

        dir_details = dict(dir_details_raw)
        dir_details['reporting_level'] = 'Director'
        if dir_details.get('srdf_groups'):
            dir_details['num_srdf_groups'] = len(dir_details['srdf_groups'])
            dir_details.pop('srdf_groups')

        perf_level, dir_performance = None, None

        if any(x in director_id for x in ['OR']):
            perf_level = pc.RDF_DIRECTOR
            dir_details['director_type'] = 'RDF'
        else:
            msg = (
                'Director: {d} | Not able to determine director type'.format(
                    d=director_id))
            self.log_error(msg, raise_exception=True, exc=UnisphereApiError)

        if perf_level:
            dir_performance = self._get_bulk_perf(perf_level, director_id)

        if not dir_performance:
            msg = 'No OR Director RDF performance data available.'
            self.log_warning(
                'Director: {d} | {m}'.format(d=director_id, m=msg))
            dir_performance = {
                'dir_perf_details': False, 'dir_perf_message': msg}

        return self._merge_dicts(dir_details, dir_performance)

    def get_port_details(self, port_key):
        """Get Port details for a given Port.

        :param port_key: director id & port id -- tuple(str, str)
        :returns: port details -- JSON
        """
        director_id = port_key['directorId']
        port_id = port_key['portId']
        self.log_debug(
            'Port: {d}:{p} | Collecting Port data.'.format(
                d=director_id, p=port_id))

        try:
            raw = self.client.get_director_port(
                director_id=director_id, port_id=port_id)
            port_details = raw.get('symmetrixPort')
            port_details['reporting_level'] = 'Port'
            port_details['port_id'] = port_id
            port_details['director_id'] = director_id
            # Normalize port_id to remove leading zeros to match bulk API
            # format. Config API returns "007" but bulk API uses "7".
            normalized_port_id = (
                str(int(port_id)) if port_id.isdigit() else port_id)
            port_details['dir_port_key'] = '{d}:{p}'.format(
                d=director_id, p=normalized_port_id)
            port_details.pop('symmetrixPortKey')
        except (UnisphereNotFoundError, UnisphereApiError):
            # Port exists in the port list but has no config record — it is
            # offline or not yet brought online. Write a minimal warning event
            # rather than flagging a collection error.
            msg = 'Port offline or not available in Unisphere.'
            self.log_warning(
                'Port: {d}:{p} | {m}'.format(d=director_id, p=port_id, m=msg))
            normalized_port_id = (
                str(int(port_id)) if port_id.isdigit() else port_id)
            port_details = {
                'reporting_level': 'Port',
                'port_id': port_id,
                'director_id': director_id,
                'dir_port_key': '{d}:{p}'.format(
                    d=director_id, p=normalized_port_id),
                'port_perf_details': False,
                'port_perf_message': msg,
            }
            return self._merge_dicts(port_details)

        perf_level, port_performance = None, None
        if any(x in director_id for x in ['DF', 'DX']):
            perf_level = pc.BE_PORT
            port_details['port_dir_type'] = 'Back End Director'
        elif any(x in director_id for x in ['EF', 'FA', 'FE', 'SE', 'OR']):
            perf_level = pc.FE_PORT
            port_details['port_dir_type'] = 'Front End Director'
        elif any(x in director_id for x in ['RF', 'RE', 'OR']):
            perf_level = pc.RDF_PORT
            port_details['port_dir_type'] = 'RDF Director'
        else:
            msg = 'Port: {d}:{p} | Not able to determine port type'.format(
                d=director_id, p=port_id)
            self.log_error(msg, raise_exception=True, exc=UnisphereApiError)

        if perf_level:
            port_performance = self._get_bulk_perf(
                perf_level, port_details['dir_port_key'])

        if not port_performance and perf_level:
            # Bulk API did not return this port (not active at the bulk
            # timestamp). Fall back to the legacy per-port performance API
            # which returns data (possibly all zeros) for any registered port.
            metrics = self.enabled_metrics.get(perf_level)
            self.log_debug(
                'Port: {d}:{p} | Not in bulk response, falling back to '
                'legacy per-port API.'.format(d=director_id, p=port_id))
            try:
                if perf_level == pc.FE_PORT:
                    port_performance = self.client.get_fe_port_stats(
                        metrics=metrics, director_id=director_id,
                        port_id=port_id,
                        start_time=self.timestamp, end_time=self.timestamp)
                elif perf_level == pc.BE_PORT:
                    port_performance = self.client.get_be_port_stats(
                        metrics=metrics, director_id=director_id,
                        port_id=port_id,
                        start_time=self.timestamp, end_time=self.timestamp)
                else:
                    port_performance = self.client.get_rdf_port_stats(
                        metrics=metrics, director_id=director_id,
                        port_id=port_id,
                        start_time=self.timestamp, end_time=self.timestamp)
                port_performance = self._process_performance_response(
                    port_performance)
            except UnisphereApiError:
                port_performance = None

        if not port_performance:
            msg = 'No Port performance data available.'
            self.log_warning(
                'Port: {d}:{p} | {m}'.format(d=director_id, p=port_id, m=msg))
            port_performance = {
                'port_perf_details': False, 'port_perf_message': msg}

        return self._merge_dicts(port_details, port_performance)

    def get_port_group_details(self, port_group_id):
        """Get Port Group details for a given Port Group.

        :param port_group_id: port group ID -- str
        :returns: port group details -- dict
        """
        self.log_debug(
            'Port Group: {p} | Collecting Port Group data.'.format(
                p=port_group_id))

        port_group_details = self.client.get_port_group(port_group_id)
        # Cache the raw response, Masking View collection reuses it to build
        # its port list.
        self._pg_cache[port_group_id] = dict(port_group_details)
        port_group_details['reporting_level'] = 'Port Group'
        if port_group_details.get('symmetrixPortKey'):
            port_list = list()
            for dir_port in port_group_details.get('symmetrixPortKey'):
                port_list.append('{d}:{p}'.format(
                    d=dir_port.get('directorId'), p=dir_port.get('portId')))
            port_group_details['port_list'] = port_list
            port_group_details.pop('symmetrixPortKey')

        port_group_performance = self._get_bulk_perf(
            pc.PORT_GROUP, port_group_id)

        if not port_group_performance:
            msg = 'No Port Group performance data available.'
            self.log_warning(
                'Port Group: {p} | {m}'.format(p=port_group_id, m=msg))
            port_group_performance = {
                'pg_perf_details': False, 'pg_perf_message': msg}

        return self._merge_dicts(port_group_details, port_group_performance)

    def get_active_host_set(self):
        """Get active hosts with performance metrics gathered.

        :returns: hosts -- set
        """
        active_hosts = self.client.get_host_keys(
            start_time=self.timestamp, end_time=self.timestamp)
        active_host_list = list()
        for host in active_hosts:
            active_host_list.append(host.get('hostId'))

        return set(active_host_list)

    def get_host_details(self, host_id, active_host_set):
        """Get host details for a given host.

        :param host_id: host id -- str
        :param active_host_set: active hosts -- set
        :returns: host details -- JSON
        """
        self.log_debug(
            'Host: {h} | Collecting Host data.'.format(h=host_id))
        host_details = self.client.get_host(host_id)
        host_details['reporting_level'] = 'Host'

        # Change flags from comma separated string to list
        for f in ['enabled_flags', 'disabled_flags']:
            if host_details.get(f):
                host_details[f] = [
                    x.strip() for x in host_details[f].split(',')]
            else:
                host_details[f] = []

        host_performance = dict()
        active_host = False
        if host_id in active_host_set:
            active_host = True
            host_performance = self._get_bulk_perf(pc.HOST, host_id)

        if not host_performance:
            if not active_host:
                msg = 'Host is not active, no performance data to collect.'
                log_func = self.log_debug
            else:
                msg = 'No Host performance data available.'
                log_func = self.log_warning

            log_func('Host: {h} | {m}'.format(h=host_id, m=msg))
            host_performance = {
                'host_perf_details': False, 'host_perf_message': msg,
                'performance_metrics': False}
        else:
            host_performance = dict(host_performance)
            host_performance['performance_metrics'] = True

        return self._merge_dicts(host_details, host_performance)

    def get_active_initiator_set(self):
        """Get active initiators with performance metrics gathered.

        :returns: initiators -- set
        """
        active_inits = self.client.get_initiator_keys(
            start_time=self.timestamp, end_time=self.timestamp)
        active_init_list = list()
        for init in active_inits:
            active_init_list.append(init.get('initiatorId'))

        return set(active_init_list)

    def get_bulk_initiator_config(self):
        """Get configuration detail for every initiator using bulk API.

        :returns: initiator instances dict keyed by WWN -- dict
        """
        return self.client.get_bulk_initiators()

    def get_initiator_details(self, initiator_id=None, active_initiator_set=None,
                            instance=None, path=None):
        """Get initiator details for a given initiator.

        Can be called in two modes:
        1. Legacy mode: with initiator_id (uses legacy per-path call)
        2. Bulk mode: with instance and path (uses bulk initiator_paths data)

        :param initiator_id: initiator id (legacy mode) -- str
        :param active_initiator_set: active initiators -- set
        :param instance: bulk initiator instance (bulk mode) -- dict
        :param path: single initiator_path entry (bulk mode) -- dict
        :returns: initiator details -- JSON
        """
        # Legacy mode: use existing per-path call
        if initiator_id and not instance:
            self.log_debug(
                'Initiator: {i} | Collecting Initiator data.'.format(
                    i=initiator_id))
            init_details = self.client.get_initiator(initiator_id)
            init_details['reporting_level'] = 'Initiator'

            # Convert director/port list of dicts to list of str
            dir_port_list = list()
            for dir_port in init_details.get('symmetrixPortKey'):
                dir_port_list.append('{d}:{p}'.format(
                    d=dir_port.get('directorId'), p=dir_port.get('portId')))
            init_details['dir_port_keys'] = dir_port_list
            init_details.pop('symmetrixPortKey')

            if init_details.get('host'):
                init_details['host_id'] = init_details.get('host')
                init_details.pop('host')
            else:
                init_details['host_id'] = 'No Host associated'

            # Change flags from comma separated string to list
            for f in ['flags_in_effect', 'enabled_flags', 'disabled_flags']:
                if init_details.get(f):
                    init_details[f] = [
                        x.strip() for x in init_details[f].split(',')]
                else:
                    init_details[f] = []

            init_performance = dict()
            active_init = False
            if init_details.get('initiatorId') in active_initiator_set:
                active_init = True
                init_performance = self._get_bulk_perf(
                    pc.INITIATOR, init_details.get('initiatorId'))
            else:
                self.log_debug(
                    'Initiator: {i} | Initiator is not active, no performance '
                    'data to collect.'.format(i=initiator_id))

            if not init_performance:
                if init_details.get('type') == 'iSCSI':
                    msg = 'No iSCSI Initiator performance data available.'
                    log_func = self.log_debug
                elif not active_init:
                    msg = 'No active Initiator performance data available.'
                    log_func = self.log_debug
                else:
                    msg = 'No Initiator performance data available.'
                    log_func = self.log_warning

                log_func(
                    'Initiator: {i} | {m}'.format(i=initiator_id, m=msg))
                init_performance = {
                    'initiator_perf_details': False,
                    'initiator_perf_message': msg,
                    'performance_metrics': False}
            else:
                init_performance = dict(init_performance)
                init_performance['performance_metrics'] = True

            return self._merge_dicts(init_details, init_performance)

        # Bulk mode: use nested initiator_paths data
        elif instance and path:
            init_id = instance.get('name')
            self.log_debug(
                'Initiator: {i} | Collecting Initiator data from bulk.'.format(
                    i=init_id))
            
            # Build initiator details from bulk instance
            init_details = dict(instance)
            init_details['reporting_level'] = 'Initiator'
            init_details['initiatorId'] = init_id

            # Build dir_port_keys from nested path data
            port = path.get('port', {})
            director_id = port.get('director', '')
            port_number = port.get('port_number', '')
            # Normalize port_number to remove leading zeros to match bulk API format
            normalized_port_number = str(int(port_number)) if port_number.isdigit() else port_number
            init_details['dir_port_keys'] = ['{d}:{p}'.format(
                d=director_id, p=normalized_port_number)]

            # Map per-path fields from initiator_paths
            init_details['logged_in'] = path.get('logged_in')
            init_details['on_fabric'] = path.get('on_fabric')
            init_details['fabric_name'] = path.get('fabric_name')
            init_details['fc_id'] = path.get('fcid')
            init_details['fcid_lockdown'] = path.get('fcid_lockdown')
            init_details['port_flags_override'] = path.get('port_flags_override')
            
            # Flags are already arrays in bulk, no split needed
            init_details['flags_in_effect'] = path.get('flags_in_effect', [])
            init_details['enabled_flags'] = path.get('enabled_flags', [])
            init_details['disabled_flags'] = path.get('disabled_flags', [])

            # Map top-level fields
            if init_details.get('host_id'):
                # Already in correct format
                pass
            else:
                init_details['host_id'] = 'No Host associated'

            # Performance data collection (same as legacy)
            init_performance = dict()
            active_init = False
            if init_id in active_initiator_set:
                active_init = True
                init_performance = self._get_bulk_perf(
                    pc.INITIATOR, init_id)
            else:
                self.log_debug(
                    'Initiator: {i} | Initiator is not active, no performance '
                    'data to collect.'.format(i=init_id))

            if not init_performance:
                if init_details.get('type') == 'iSCSI':
                    msg = 'No iSCSI Initiator performance data available.'
                    log_func = self.log_debug
                elif not active_init:
                    msg = 'No active Initiator performance data available.'
                    log_func = self.log_debug
                else:
                    msg = 'No Initiator performance data available.'
                    log_func = self.log_warning

                log_func(
                    'Initiator: {i} | {m}'.format(i=init_id, m=msg))
                init_performance = {
                    'initiator_perf_details': False,
                    'initiator_perf_message': msg,
                    'performance_metrics': False}
            else:
                init_performance = dict(init_performance)
                init_performance['performance_metrics'] = True

            return self._merge_dicts(init_details, init_performance)

        else:
            raise ValueError(
                'get_initiator_details requires either initiator_id or '
                'instance+path parameters')

    def get_masking_view_details(self, masking_view_id):
        """Get Masking View details for a given Masking View.

        :param masking_view_id: masking view ID -- str
        :returns: masking view details -- JSON
        """
        self.log_debug(
            'MV: {m} | Collecting Masking View data.'.format(
                m=masking_view_id))
        mv_details = self.client.get_masking_view(masking_view_id)
        # Cache the raw response, Masking View connections reuse it.
        self._mv_cache[masking_view_id] = dict(mv_details)
        mv_details['reporting_level'] = 'Masking View'
        if not mv_details.get('hostId'):
            mv_details['hostId'] = 'None'
        if not mv_details.get('hostGroupId'):
            mv_details['hostGroupId'] = 'None'

        port_group_details = self._get_cached_port_group(
            mv_details.get('portGroupId'))
        port_list = list()
        if port_group_details.get('symmetrixPortKey'):
            for dir_port in port_group_details.get('symmetrixPortKey'):
                port_list.append('{d}:{p}'.format(
                    d=dir_port.get('directorId'), p=dir_port.get('portId')))
            port_group_details['port_list'] = port_list
        mv_details['port_list'] = port_list

        mv_performance = self._get_bulk_perf(
            pc.MASKING_VIEW, masking_view_id)

        if not mv_performance:
            msg = 'No Masking View performance data available.'
            self.log_warning(
                'MV: {mv} | {m}'.format(mv=masking_view_id, m=msg))
            mv_performance = {
                'mv_perf_details': False, 'mv_perf_message': msg}

        return self._merge_dicts(mv_details, mv_performance)

    def _get_cached_port_group(self, port_group_id):
        """Get Port Group details, using the collection run cache.

        Many Masking Views share the same Port Group, and Port Groups are
        commonly collected in their own reporting category, so the details
        are only ever retrieved once per collection run.

        :param port_group_id: port group ID -- str
        :returns: port group details -- dict
        """
        if port_group_id not in self._pg_cache:
            self._pg_cache[port_group_id] = self.client.get_port_group(
                port_group_id)
        return self._pg_cache[port_group_id]

    def get_masking_view_connections(self, masking_view_id,
                                     mv_details=None):
        """Get connections for a given Masking View.

        :param masking_view_id: masking view ID -- str
        :param mv_details: masking view details already retrieved from
                           Unisphere, avoids a duplicate request -- dict
        :returns: masking view connection details -- list
        """
        self.log_debug(
            'MV: {m} | Collecting Masking View connection data.'.format(
                m=masking_view_id))

        if mv_details is None:
            mv_details = self._mv_cache.get(masking_view_id)
        if mv_details is None:
            mv_details = self.client.get_masking_view(masking_view_id)

        mv_details = dict(mv_details)
        if not mv_details.get('hostId'):
            mv_details['hostId'] = 'None'
        if not mv_details.get('hostGroupId'):
            mv_details['hostGroupId'] = 'None'

        mv_conn_details = self.client.get_masking_view_connections(
            masking_view_id)
        for mv_conn in mv_conn_details:
            mv_conn['reporting_level'] = 'Masking View Connection'

        response = list()
        for mv_conn in mv_conn_details:
            response.append(self._merge_dicts(mv_conn, mv_details))

        return response

    def get_ip_interface_list(self):
        """Get a list of IP interfaces.

        :returns: IP interfaces with dir/port keys --  list
        """
        iscsi_dir_list = self.client.get_director_list(iscsi_only=True)
        iscsi_dir_ports = list()
        for iscsi_dir in iscsi_dir_list:
            port_list = self.client.get_director_port_list(iscsi_dir)
            for port in port_list:
                ip_ints = self.client.get_ip_interface_list(
                    director_id=port.get('directorId'),
                    port_id=port.get('portId'))
                if ip_ints:
                    iscsi_dir_ports.append({
                        'director_id': port.get('directorId'),
                        'port_id': port.get('portId'),
                        'ip_interface_list': ip_ints})

        return iscsi_dir_ports

    def get_ip_interface_details(self, director_id, port_id, interface_id):
        """Get IP interface details for a given dir/port/IP interface.

        :param director_id: director ID -- str
        :param port_id: port ID -- str
        :param interface_id: interface ID -- str
        :returns: IP interface details -- dict
        """
        self.log_debug(
            'IP Interface: {i} | Collecting IP Interface data.'.format(
                i=interface_id))

        # Config calls — the interface may exist in the port list but have no
        # accessible config record (inactive/offline). Treat identically to
        # offline ports: return a warning event rather than raising.
        try:
            int_details = self.client.get_ip_interface(
                director_id, port_id, interface_id)
            int_details['reporting_level'] = 'IP Interface'
            int_details['director_id'] = director_id
            int_details['port_id'] = port_id

            dir_details = self.client.get_director_port(
                director_id, str(int_details.get('iscsi_target_port')))
            dir_details = dir_details.get('symmetrixPort')
            int_details['iscsi_target_iqn'] = dir_details.get(
                'identifier', 'None')
        except (UnisphereNotFoundError, UnisphereApiError):
            msg = 'IP Interface offline or not available in Unisphere.'
            self.log_warning(
                'IP Interface: {i} | {m}'.format(i=interface_id, m=msg))
            return self._merge_dicts({
                'reporting_level': 'IP Interface',
                'director_id': director_id,
                'port_id': port_id,
                'ip_interface_perf_details': False,
                'ip_interface_perf_message': msg,
            })

        int_key = '{d}:{p}:{n}:{ip}'.format(
            d=director_id, p=port_id, n=int_details.get('network_id'),
            ip=int_details.get('ip_address'))
        metrics = self.enabled_metrics.get(pc.IP_INTERFACE)
        try:
            int_performance = self.client.get_ip_interface_stats(
                metrics=metrics, ip_interface_id=int_key,
                start_time=self.timestamp, end_time=self.timestamp)
        except UnisphereApiError:
            # Interface exists in config but has no performance record in
            # Unisphere — it is inactive or not performance-registered.
            int_performance = None

        if not int_performance:
            msg = 'No IP Interface performance data available.'
            self.log_warning(
                'IP Interface: {i} | {m}'.format(i=interface_id, m=msg))
            int_performance = {
                'ip_interface_perf_details': False,
                'ip_interface_perf_message': msg}
        else:
            int_performance = self._process_performance_response(
                int_performance)
            int_performance.pop('ip_interface_id')

        return self._merge_dicts(int_details, int_performance)

    def get_endpoint_list(self):
        """Get list of Endpoint ports by dir/virtual port.

        :returns: Endpoint dir/virtual port -- list
        """
        return self.client.get_port_list(filters={'iscsi_target': True})

    def get_endpoint_details(self, port_key):
        """Get Endpoint details for a given dir/virtual port key.

        :param port_key: dir/virtual port -- dict
        :returns: Endpoint details -- dict
        """
        director_id = port_key['directorId']
        port_id = port_key['portId']
        tgt_details = self.client.get_director_port(
            director_id=director_id, port_id=port_id)

        tgt_details = tgt_details.get('symmetrixPort')
        tgt_details['reporting_level'] = 'Endpoint'
        tgt_details['port_id'] = port_id
        tgt_details['director_id'] = director_id
        # Normalize port_id to remove leading zeros to match bulk API format
        normalized_port_id = str(int(port_id)) if port_id.isdigit() else port_id
        tgt_details['dir_port_key'] = '{d}:{p}'.format(
            d=director_id, p=normalized_port_id)
        tgt_details.pop('symmetrixPortKey')

        self.log_debug(
            'Endpoint: {i} | Collecting Endpoint data.'.format(
                i=tgt_details.get('identifier')))

        # Endpoint bulk API is not supported (returns HTTP 400), use legacy
        metrics = self.enabled_metrics.get(pc.ENDPOINT)
        tgt_performance = self.client.get_endpoint_stats(
            metrics=metrics, endpoint_id=tgt_details.get('identifier'),
            start_time=self.timestamp, end_time=self.timestamp)

        if not tgt_performance:
            msg = 'No Endpoint performance data available.'
            self.log_warning(
                'Endpoint: {i} | {m}'.format(
                    i=tgt_details.get('identifier'), m=msg))
            tgt_performance = {
                'endpoint_perf_details': False, 'endpoint_perf_message': msg}
        else:
            tgt_performance = self._process_performance_response(
                tgt_performance)

        return self._merge_dicts(tgt_details, tgt_performance)

    def get_rdf_group_map(self):
        """Get mapping of RDF groups and associated performance registrations.

        :returns: RDFG mapping with performance reg -- dict
        """
        rdfg_list = self.client.get_rdf_group_list()
        try:
            rdfs_list = self.client.get_rdfs_keys()
        except UnisphereNotFoundError:
            self.log_debug('RDF Group | There are no configured RDFS Groups.')
            rdfs_list = list()
        try:
            rdfa_list = self.client.get_rdfa_keys()
        except UnisphereNotFoundError:
            self.log_debug('RDF Group | There are no configured RDFS Groups.')
            rdfa_list = list()

        rdfg_mapping = dict()
        for rdfg in rdfg_list:
            rdfg_mapping[str(rdfg.get('rdfgNumber'))] = {
                'label': rdfg.get('label'), 'sync_perf': False,
                'async_perf': False}

        if rdfs_list:
            for rdfs in rdfs_list:
                rdfg_mapping[str(rdfs.get('raGroupId'))]['sync_perf'] = True
        if rdfa_list:
            for rdfa in rdfa_list:
                rdfg_mapping[str(rdfa.get('raGroupId'))]['async_perf'] = True

        return rdfg_mapping

    def get_rdf_group_details(self, rdf_group_number, rdf_group_map):
        """Return RDF group details for a given RDF group.

        :param rdf_group_number: RDFG number -- str
        :param rdf_group_map: RDFG mapping with performance reg -- dict
        :returns: RDFG details -- JSON
        """
        self.log_debug(
            'RDFG: {r} | Collecting RDF Group data.'.format(
                r=rdf_group_number))
        rdfg_details = self.client.get_rdf_group(rdf_group_number)
        rdfg_details = self._flatten_dict(rdfg_details)
        rdfg_details['reporting_level'] = 'RDF Group'
        # ra_group_id aliases the group number for backward compat with v7.x events
        rdfg_details.setdefault('ra_group_id', str(rdf_group_number))

        rdfg_performance = dict()
        if rdf_group_map[rdf_group_number].get('sync_perf'):
            rdfg_details['rdfs'] = True
            rdfg_performance = self._get_bulk_perf(
                pc.RDFS, str(rdf_group_number))
        elif rdf_group_map[rdf_group_number].get('async_perf'):
            rdfg_details['rdfa'] = True
            rdfg_performance = self._get_bulk_perf(
                pc.RDFA, str(rdf_group_number))

        if not rdfg_performance:
            msg = 'No RDFG performance data available.'
            self.log_warning(
                'RDFG: {r} | {m}'.format(r=rdf_group_number, m=msg))
            rdfg_performance = {
                'rdfg_perf_details': False, 'rdfg_perf_message': msg}

        return self._merge_dicts(rdfg_details, rdfg_performance)

    def get_rdf_pair_details(self, rdfg_data, device_id):
        """Return RDF device pair details for a given RDF pair.

        :param rdfg_data: RDF group data -- JSON
        :param device_id: RDF pair local device ID -- str
        :returns: RDF pair details -- JSON
        """
        rdfg_data_dict = json.loads(rdfg_data)
        rdfg_number = rdfg_data_dict.get('rdfg_number')
        self.log_debug(
            'RDFG: {r} | Collecting RDF Pair data.'.format(r=rdfg_number))
        pair_details = self.client.get_rdf_group_volume(
            rdfg_number, device_id)
        pair_details['reporting_level'] = 'RDF Pair'
        pair_details['type'] = rdfg_data_dict.get('type')
        pair_details['rdfg_label'] = rdfg_data_dict.get('label')

        return self._merge_dicts(pair_details)

    def get_metro_dr_environment_details(self, metro_dr_env_name):
        """Get Metro DR environment details.

        :param metro_dr_env_name: Metro DR environment name -- str
        :returns: Metro DR environment details -- JSON
        """
        self.log_debug(
            'Metro DR: {r} | Collecting Metro DR data.'.format(
                r=metro_dr_env_name))
        mdr_env_details = self.client.get_metrodr_environment(
            environment_name=metro_dr_env_name)
        mdr_env_details['reporting_level'] = 'Metro DR'

        if mdr_env_details.get('environment_state'):
            env_state = mdr_env_details.get('environment_state')
            env_state = env_state.replace(',', '')
            env_state = env_state.replace(' ', '_')
            mdr_env_details['environment_state'] = env_state
        if mdr_env_details.get('dr_rdf_mode'):
            rdf_mode = mdr_env_details.get('dr_rdf_mode')
            rdf_mode = rdf_mode.replace(',', '')
            rdf_mode = rdf_mode.replace(' ', '_')
            mdr_env_details['dr_rdf_mode'] = rdf_mode

        return self._merge_dicts(mdr_env_details)

    def get_snapshot_policy_details(self, snap_policy_name):
        """Get Snapshot Policy details.

        :param snap_policy_name: Snapshot Policy name -- str
        :returns: Snapshot Policy details -- JSON
        """
        self.log_debug(
            'Snap Policy: {s} | Collecting Snapshot Policy data.'.format(
                s=snap_policy_name))
        sp_details = self.client.get_snapshot_policy(snap_policy_name)
        sp_details['reporting_level'] = 'Snapshot Policy'

        if sp_details.get('provider_name'):
            sp_details['policy_type'] = 'cloud'
        else:
            sp_details['policy_type'] = 'local'
            sp_details['provider_name'] = 'N/A'

        return self._merge_dicts(sp_details)

    def get_alert_list(self):
        """Get a list of alerts from Unisphere.

        :returns: alert IDs -- list
        """
        return self.client.get_alert_ids()

    def get_alert(self, alert_id):
        """Get alert ID details.

        :param alert_id: alert ID -- str
        :returns: alert details -- dict
        """
        self.log_debug(
            'Alert: {a} | Collecting Alert data.'.format(a=alert_id))
        alert_details = self.client.get_alert_details(alert_id)

        alert_response = {
            'reporting_level': 'Alert',
            'array_id': alert_details.get('array'),
            'asset_id': alert_details.get('object'),
            'timestamp': self.timestamp,
            'u4v_source': self.helper.get_arg('u4v_ip_address')}

        return self._merge_dicts(alert_details, alert_response)

    def get_audit_log_record_list(self):
        """Get a list of audit record from the current timestamp - interval.

        :returns: record IDs -- list
        """
        audit_list = self.client.get_audit_log_list(
            start_time=self.timestamp - (self.interval * 1000),
            end_time=self.timestamp)

        return [x.get('record_id') for x in audit_list]

    def get_audit_log_record_details(self, record_id):
        """Get audit log details for a given audit record ID.

        :param record_id: audit record id -- str
        :returns: record details -- JSON
        """
        self.log_debug(
            'Audit Log: {a} | Collecting Audit Log data.'.format(a=record_id))
        record_details = self.client.get_audit_log_record(record_id)
        record_details['reporting_level'] = 'Audit Log'

        if not record_details.get('username'):
            record_details['username'] = 'None'
        if not record_details.get('activity_id'):
            record_details['activity_id'] = 'None'
        # We need to change \ to / because of issues working with non-escaped
        # chars in Splunk
        if '\\' in record_details.get('username'):
            formatted_username = record_details['username'].replace('\\', '/')
            record_details['username'] = formatted_username

        if record_details.get('message'):
            record_details['message'] = record_details['message'].strip()

        # We want to use the timestamp from the audit log instead of the
        # usual interval timestamp, convert to milliseconds since epoch
        timestamp = None
        if record_details.get('entry_date'):
            timestamp = record_details.get('entry_date') * 1000

        return self._merge_dicts(record_details, timestamp=timestamp)

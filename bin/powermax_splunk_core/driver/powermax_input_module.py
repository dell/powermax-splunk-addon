"""bin/powermax_splunk_core/driver/powermax_input_module.py"""
# encoding = utf-8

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

import time

# Try/Except needed for variation in production/test environments
try:
    import ta_dellemc_vmax_declare
except (ImportError, ValueError):
    from ... import ta_dellemc_vmax_declare # NOQA

from .powermax_splunk import PMaxSplunk
from .unisphere_client import UnisphereApiError
from .unisphere_client import UnisphereInvalidInputError
from .unisphere_client import UnisphereNotFoundError
from .utils import powermax_constants as pc

UNISPHERE_EXCEPTIONS = (UnisphereNotFoundError, UnisphereInvalidInputError,
                        UnisphereApiError)


def is_physical_port(port_id):
    """Check if a port ID is a physical, addressable director port.

    Physical ports are numbered 0-15 without zero padding. Zero-padded IDs
    (e.g. '017') are virtual iSCSI targets, collected under Endpoint, and
    IDs above 15 (e.g. '32') are virtual NVMe/FC ports.

    :param port_id: port ID -- str
    :returns: bool
    """
    port_id = str(port_id)
    return (port_id.isdigit()
            and (len(port_id) == 1 or not port_id.startswith('0'))
            and int(port_id) <= pc.PHYSICAL_PORT_MAX)


def validate_input(*args, **kwargs):
    """Validation of input and environment is handled in PMaxSplunk.

    Note: Thorough validations tests are run when data input is instantiated
    in PMaxSplunk().
    """


def collect_events(helper, ew):
    """Implement your data collection logic here"""
    # Initialise connection to Unisphere
    start_time = time.time()
    pmax = PMaxSplunk(helper=helper, event_writer=ew)

    # Skip this run if Unisphere has not published a new 5-minute performance
    # sample since the last successful collection.  This replaces a fragile
    # wall-clock recency check with a checkpoint comparison that is immune to
    # Splunk scheduler jitter.
    should_collect, skip_msg = pmax.is_new_timestamp()
    if not should_collect:
        pmax.log_warning(skip_msg)
        pmax.client.close_session()
        return

    pmax.log_info('Starting metrics collection run.')

    # Collect Array level metrics
    if pmax.enabled_categories.get('array'):
        try:
            array_details = pmax.get_array_details()
            pmax.write_event(data=array_details)
        except UNISPHERE_EXCEPTIONS:
            pmax.log_collection_error(asset_type='Array')
        pmax.log_info('Array collection complete.')

    # Collect SRP level metrics
    if pmax.enabled_categories.get('srp'):
        try:
            # SRP config events — one per logical SRP (e.g. 'SRP_1')
            srp_list = pmax.client.get_srp_list()
            if not srp_list:
                pmax.log_info('No SRP resources found on this array. Skipping SRP collection.')
            for srp in srp_list:
                try:
                    srp_details = pmax.get_srp_details(srp_id=srp)
                    pmax.write_event(data=srp_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(asset_type='SRP', asset_id=srp)

            # SRP_PERFORMANCE events — use the legacy per-object performance API
            # (POST /performance/SRP/metrics) which returns the full metric set
            # including backend I/O, capacity, and data reduction fields.  The
            # bulk API only returns a small KPI subset for SRP regardless of
            # metric_type, so it cannot replace this call for backward compat.
            # get_srp_keys() returns performance-registered IDs with emulation
            # suffix (e.g. 'SRP_1 (FBA)', 'SRP_1 (CKD)') which the per-object
            # endpoint requires — these differ from the plain IDs in get_srp_list().
            for srp_key in pmax.client.get_srp_keys():
                # get_srp_keys() returns key objects {srpId: ..., firstAvailableDate:
                # ..., lastAvailableDate: ...}; extract the string ID.
                srp_perf_key = (srp_key.get('srpId')
                                if isinstance(srp_key, dict) else srp_key)
                if not srp_perf_key:
                    continue
                try:
                    srp_perf = pmax.get_srp_performance_info(srp_id=srp_perf_key)
                    pmax.write_event(data=srp_perf)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='SRP_PERFORMANCE', asset_id=srp_perf_key)
            pmax.log_info('SRP collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('SRP collection failed: {e}'.format(e=str(e)))

    # Collect SG level metrics
    if pmax.enabled_categories.get('storage_group'):
        try:
            sg_list = pmax.client.get_storage_group_list()
            if not sg_list:
                pmax.log_info('No Storage Group resources found on this array. Skipping Storage Group collection.')
            for sg in sg_list:
                try:
                    sg_details = pmax.get_storage_group_details(
                        storage_group_id=sg)
                    pmax.write_event(data=sg_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Storage Group', asset_id=sg)
            pmax.log_info('Storage Group collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Storage Group collection failed: {e}'.format(e=str(e)))

    # Collect Director level metrics
    if pmax.enabled_categories.get('director'):
        try:
            director_list = pmax.client.get_director_list()
            if not director_list:
                pmax.log_info('No Director resources found on this array. Skipping Director collection.')
            for director in director_list:
                try:
                    dir_details = pmax.get_director_details(director_id=director)
                    pmax.write_event(data=dir_details)
                    # OR directors report both an FE and an RDF event, the
                    # director details are reused from the collection run cache.
                    if any(x in director for x in ['OR']):
                        rdf_dir_details = pmax.get_director_or_rdf_details(
                            director_id=director)
                        pmax.write_event(data=rdf_dir_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Director', asset_id=director)
            pmax.log_info('Director collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Director collection failed: {e}'.format(e=str(e)))

    # Get Port level metrics
    if pmax.enabled_categories.get('port'):
        try:
            # Only physical ports 0-15 are collected. The port list also
            # contains virtual ports: zero-padded iSCSI targets (e.g. '017',
            # collected under Endpoint) and NVMe/FC ports (e.g. '32').
            port_list = [p for p in pmax.client.get_port_list()
                         if is_physical_port(p.get('portId', ''))]
            if not port_list:
                pmax.log_info('No Port resources found on this array. Skipping Port collection.')
            for port in port_list:
                try:
                    port_details = pmax.get_port_details(port_key=port)
                    pmax.write_event(data=port_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Port', asset_id=port)
            pmax.log_info('Port collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Port collection failed: {e}'.format(e=str(e)))

    # Get Port Group level metrics
    if pmax.enabled_categories.get('port_group'):
        try:
            port_group_list = pmax.client.get_port_group_list()
            if not port_group_list:
                pmax.log_info('No Port Group resources found on this array. Skipping Port Group collection.')
            for port_group in port_group_list:
                try:
                    pg_details = pmax.get_port_group_details(
                        port_group_id=port_group)
                    pmax.write_event(data=pg_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Port Group', asset_id=port_group)
            pmax.log_info('Port Group collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Port Group collection failed: {e}'.format(e=str(e)))

    # Get Host level metrics
    if pmax.enabled_categories.get('host'):
        try:
            active_hosts = pmax.get_active_host_set()
            host_list = pmax.client.get_host_list()
            if not host_list:
                pmax.log_info('No Host resources found on this array. Skipping Host collection.')
            for host in host_list:
                try:
                    host_details = pmax.get_host_details(
                        host_id=host, active_host_set=active_hosts)
                    pmax.write_event(data=host_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Host', asset_id=host)
            pmax.log_info('Host collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Host collection failed: {e}'.format(e=str(e)))

    # Get Initiator level metrics
    if pmax.enabled_categories.get('initiator'):
        try:
            active_inits = pmax.get_active_initiator_set()
            initiator_list = pmax.client.get_initiator_list()
            if not initiator_list:
                pmax.log_info('No Initiator resources found on this array. Skipping Initiator collection.')
            # Use legacy per-path API for initiator config.  The enhanced bulk
            # endpoint (/v1/systems/{array}/initiators) returns initiator_paths
            # objects with only an opaque 'id' field — port, logged_in, on_fabric,
            # flags_in_effect and other per-path fields are absent.  The legacy
            # per-path endpoint reproduces the full v7.x event schema including
            # flags_in_effect, num_of_host_groups and num_of_vols.
            for initiator_id in initiator_list:
                try:
                    init_details = pmax.get_initiator_details(
                        initiator_id=initiator_id,
                        active_initiator_set=active_inits)
                    pmax.write_event(data=init_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Initiator', asset_id=initiator_id)
            pmax.log_info('Initiator collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Initiator collection failed: {e}'.format(e=str(e)))

    # Get Masking View metrics
    if pmax.enabled_categories.get('masking_view'):
        try:
            mv_list = pmax.client.get_masking_view_list()
            if not mv_list:
                pmax.log_info('No Masking View resources found on this array. Skipping Masking View collection.')
            for mv in mv_list:
                try:
                    mv_details = pmax.get_masking_view_details(
                        masking_view_id=mv)
                    pmax.write_event(data=mv_details)
                    for conn in pmax.get_masking_view_connections(
                            masking_view_id=mv):
                        pmax.write_event(data=conn)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Masking View', asset_id=mv)
            pmax.log_info('Masking View collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Masking View collection failed: {e}'.format(e=str(e)))

    # Get iSCSI related metrics
    if pmax.enabled_categories.get('iscsi'):
        try:
            # Get IP interface metrics
            ip_int_list = pmax.get_ip_interface_list()
            if not ip_int_list:
                pmax.log_info('No IP Interface resources found on this array. Skipping IP Interface collection.')
            for ip_int in ip_int_list:
                for ip in ip_int.get('ip_interface_list'):
                    try:
                        int_data = pmax.get_ip_interface_details(
                            director_id=ip_int.get('director_id'),
                            port_id=ip_int.get('port_id'),
                            interface_id=ip)
                        pmax.write_event(data=int_data)
                    except UNISPHERE_EXCEPTIONS:
                        pmax.log_collection_error(
                            asset_type='IP Interface', asset_id=ip)
            pmax.log_info('IP Interface collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('IP Interface collection failed: {e}'.format(e=str(e)))
        try:
            # Get Endpoint data
            endpoint_port_list = pmax.get_endpoint_list()
            if not endpoint_port_list:
                pmax.log_info('No Endpoint resources found on this array. Skipping Endpoint collection.')
            for endpoint in endpoint_port_list:
                try:
                    endpoint_details = pmax.get_endpoint_details(endpoint)
                    pmax.write_event(data=endpoint_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Endpoint', asset_id='{d}:{p}'.format(
                            d=endpoint.get('director_id'),
                            p=endpoint.get('port_id')))
            pmax.log_info('Endpoint collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Endpoint collection failed: {e}'.format(e=str(e)))

    # Get RDFG related metrics
    if pmax.enabled_categories.get('rdf'):
        try:
            rdfg_map = pmax.get_rdf_group_map()
            if not rdfg_map:
                pmax.log_info('No RDF Group resources found on this array. Skipping RDF collection.')
            for rdfg_num in rdfg_map.keys():
                try:
                    rdfg_data = pmax.get_rdf_group_details(rdfg_num, rdfg_map)
                    pmax.write_event(data=rdfg_data)
                    rdfg_pair_list = (
                        pmax.client.get_rdf_group_volume_list(
                            rdf_group_number=rdfg_num))
                    for vol in rdfg_pair_list:
                        try:
                            vol_data = pmax.get_rdf_pair_details(rdfg_data, vol)
                            pmax.write_event(data=vol_data)
                        except UNISPHERE_EXCEPTIONS:
                            pmax.log_collection_error(
                                asset_type='RDF Pair', asset_id=vol)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='RDF Group', asset_id=rdfg_num)
            pmax.log_info('RDF Group collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            # Unisphere RDF endpoint bug: returns HTTP 500 when no SRDF groups
            # exist instead of HTTP 200 with empty list (like Metro DR) or HTTP 204.
            # Verified: endpoint works correctly when SRDF groups exist (tested on
            # array 000220002429 which returned HTTP 200 with 37 RDF groups).
            # Log the full error with status code for visibility.
            pmax.log_error('RDF Group collection failed: {e}'.format(e=str(e)))

    # Get Metro DR metrics
    if pmax.enabled_categories.get('metro_dr'):
        try:
            mdr_env_list = pmax.client.get_metrodr_environment_list()
            if not mdr_env_list:
                pmax.log_info('No Metro DR resources found on this array. Skipping Metro DR collection.')
            for mdr_env in mdr_env_list:
                try:
                    mdr_env_data = pmax.get_metro_dr_environment_details(mdr_env)
                    pmax.write_event(data=mdr_env_data)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Metro DR', asset_id=mdr_env)
            pmax.log_info('Metro DR collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Metro DR collection failed: {e}'.format(e=str(e)))

    # Get Snapshot Policy metrics
    if pmax.enabled_categories.get('snap_policy'):
        try:
            snap_policy_list = pmax.client.get_snapshot_policy_list()
            if not snap_policy_list:
                pmax.log_info('No Snapshot Policy resources found on this array. Skipping Snapshot Policy collection.')
            for sp in snap_policy_list:
                try:
                    sp_data = pmax.get_snapshot_policy_details(sp)
                    pmax.write_event(data=sp_data)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Snapshot Policy', asset_id=sp)
            pmax.log_info('Snapshot Policy collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Snapshot Policy collection failed: {e}'.format(e=str(e)))

    # Collect Alerts
    if pmax.enabled_categories.get('alerts'):
        try:
            alert_list = pmax.get_alert_list()
            if not alert_list:
                pmax.log_info('No Alert resources found on this array. Skipping Alerts collection.')
            for alert in alert_list:
                try:
                    alert_details = pmax.get_alert(alert_id=alert)
                    pmax.write_event(data=alert_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(asset_type='Alert', asset_id=alert)
            pmax.log_info('Alerts collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Alerts collection failed: {e}'.format(e=str(e)))

    # Get Audit Logs
    if pmax.enabled_categories.get('audit_logs'):
        try:
            audit_list = pmax.get_audit_log_record_list()
            if not audit_list:
                pmax.log_info('No Audit Log resources found on this array. Skipping Audit Logs collection.')
            for audit in audit_list:
                try:
                    audit_details = pmax.get_audit_log_record_details(
                        record_id=audit)
                    pmax.write_event(data=audit_details)
                except UNISPHERE_EXCEPTIONS:
                    pmax.log_collection_error(
                        asset_type='Audit Log', asset_id=audit)
            pmax.log_info('Audit Logs collection complete.')
        except UNISPHERE_EXCEPTIONS as e:
            pmax.log_error('Audit Logs collection failed: {e}'.format(e=str(e)))

    end_time = time.time()

    # Checkpoint the timestamp so the next run can detect a new Unisphere
    # performance sample before doing any work.
    pmax.save_timestamp_checkpoint()

    # Close the session and finish array collection run
    pmax.client.close_session()
    pmax.log_info('Finished collection run.')
    pmax.process_collection_duration(start_time=start_time, end_time=end_time)

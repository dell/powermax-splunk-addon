"""bin/powermax_splunk_core/tests/unit_tests/test_powermax_input_module.py"""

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

import testtools
from unittest import mock

from bin.powermax_splunk_core.driver.unisphere_client import (
    UnisphereClient, UnisphereNotFoundError)

from . import splunk_common_data
from . import splunk_fakes
from bin.powermax_splunk_core.driver import powermax_input_module
from bin.powermax_splunk_core.driver.powermax_splunk import PMaxSplunk


class PowerMaxInputModule(testtools.TestCase):
    """Test test_powermax_input_module.py"""

    def setUp(self):
        """setUp."""
        super().setUp()
        self.data = splunk_common_data.CommonData()
        self.helper = splunk_fakes.FakeSplunkHelper()
        self.writer = splunk_fakes.FakeSplunkWriter()
        # Reset all performance categories to false for individual testing
        for cat in self.data.HELPER_ARG_MAP_LIST:
            self.helper.arg_mapping[cat] = False

    @staticmethod
    def test_validate_input():
        """Test validate_input - coverage requirement only no return."""
        powermax_input_module.validate_input(helper=None, definition=None)

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_array_success(self, mck_write):
        """Test collect_events array level metrics success."""
        self.helper.arg_mapping['select_array'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.assert_called_once()

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_array_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_array_exception(self, mck_get, mck_log):
        """Test collect_events array level metrics exception."""
        self.helper.arg_mapping['select_array'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.assert_called_once()

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_srp_success(self, mck_write):
        """Test collect_events SRP level metrics success."""
        self.helper.arg_mapping['select_srp'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_srp_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_srp_exception(self, mck_get, mck_log):
        """Test collect_events SRP level metrics exception."""
        self.helper.arg_mapping['select_srp'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_storage_group_success(self, mck_write):
        """Test collect_events Storage Group level metrics success."""
        self.helper.arg_mapping['select_sg'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_storage_group_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_storage_group_exception(self, mck_get, mck_log):
        """Test collect_events Storage Group level metrics exception."""
        self.helper.arg_mapping['select_sg'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_director_success(self, mck_write):
        """Test collect_events director level metrics success."""
        self.helper.arg_mapping['select_director'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 5

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_director_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_director_exception(self, mck_get, mck_log):
        """Test collect_events director level metrics exception."""
        self.helper.arg_mapping['select_director'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 5

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_port_success(self, mck_write):
        """Test collect_events port level metrics success."""
        self.helper.arg_mapping['select_port'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_port_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_port_exception(self, mck_get, mck_log):
        """Test collect_events port level metrics exception."""
        self.helper.arg_mapping['select_port'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    def test_is_physical_port(self):
        """Test is_physical_port accepts only unpadded ports 0-15."""
        for port_id in ['0', '1', '9', '10', '15']:
            self.assertTrue(powermax_input_module.is_physical_port(port_id))
        for port_id in ['000', '001', '017', '060', '16', '32', '33', '',
                        'abc']:
            self.assertFalse(powermax_input_module.is_physical_port(port_id))

    @mock.patch.object(PMaxSplunk, 'write_event')
    @mock.patch.object(PMaxSplunk, 'log_warning')
    @mock.patch.object(PMaxSplunk, 'get_port_details', return_value={})
    def test_collect_events_port_skips_virtual_ports(
            self, mck_get, mck_warn, mck_write):
        """Test collect_events skips virtual ports in the port list."""
        self.helper.arg_mapping['select_port'] = True
        port_list = [{'directorId': 'OR-1C', 'portId': p}
                     for p in ['1', '001', '017', '15', '32']]
        with mock.patch.object(UnisphereClient, 'get_port_list',
                               return_value=port_list):
            with splunk_fakes.fake_unisphere_session():
                powermax_input_module.collect_events(
                    helper=self.helper, ew=self.writer)
        collected = [c.kwargs['port_key']['portId']
                     for c in mck_get.call_args_list]
        self.assertEqual(['1', '15'], collected)
        mck_warn.assert_not_called()

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_port_group_success(self, mck_write):
        """Test collect_events Port Group level metrics success."""
        self.helper.arg_mapping['select_pg'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_port_group_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_port_group_exception(self, mck_get, mck_log):
        """Test collect_events Port Group level metrics exception."""
        self.helper.arg_mapping['select_pg'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_host_success(self, mck_write):
        """Test collect_events Host level metrics success."""
        self.helper.arg_mapping['select_host'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_host_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_host_exception(self, mck_get, mck_log):
        """Test collect_events Host level metrics exception."""
        self.helper.arg_mapping['select_host'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_initiator_success(self, mck_write):
        """Test collect_events initiator level metrics success."""
        self.helper.arg_mapping['select_initiator'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_initiator_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_initiator_exception(self, mck_get, mck_log):
        """Test collect_events initiator level metrics exception."""
        self.helper.arg_mapping['select_initiator'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_masking_view_success(self, mck_write):
        """Test collect_events masking_view level metrics success."""
        self.helper.arg_mapping['select_mv'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_masking_view_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_masking_view_exception(self, mck_get, mck_log):
        """Test collect_events masking_view level metrics exception."""
        self.helper.arg_mapping['select_mv'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_iscsi_success(self, mck_write):
        """Test collect_events iSCSI level metrics success."""
        self.helper.arg_mapping['select_iscsi'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_endpoint_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_endpoint_exception(self, mck_get, mck_log):
        """Test collect_events iSCSI level metrics exception."""
        self.helper.arg_mapping['select_iscsi'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_ip_interface_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_ip_interface_exception(self, mck_get, mck_log):
        """Test collect_events IP Interface level metrics exception."""
        self.helper.arg_mapping['select_iscsi'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_rdf_success(self, mck_write):
        """Test collect_events RDF level metrics success."""
        self.helper.arg_mapping['select_rdf'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_rdf_pair_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_rdf_inner_exception(self, mck_get, mck_log):
        """Test collect_events RDF level metrics exception."""
        self.helper.arg_mapping['select_rdf'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_rdf_group_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_rdf_outter_exception(self, mck_get, mck_log):
        """Test collect_events RDF level metrics exception."""
        self.helper.arg_mapping['select_rdf'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_metro_dr_success(self, mck_write):
        """Test collect_events Metro DR level metrics success."""
        self.helper.arg_mapping['select_metro_dr'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_metro_dr_environment_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_metro_dr_exception(self, mck_get, mck_log):
        """Test collect_events Metro DR level metrics exception."""
        self.helper.arg_mapping['select_metro_dr'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_snapshot_policy_success(self, mck_write):
        """Test collect_events Snapshot Policy level metrics success."""
        self.helper.arg_mapping['select_snap_policy'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_snapshot_policy_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_snapshot_policy_exception(self, mck_get, mck_log):
        """Test collect_events Snapshot Policy level metrics exception."""
        self.helper.arg_mapping['select_snap_policy'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_alert_success(self, mck_write):
        """Test collect_events Alert level metrics success."""
        self.helper.arg_mapping['select_alerts'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_alert',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_alert_exception(self, mck_get, mck_log):
        """Test collect_events Alert level metrics exception."""
        self.helper.arg_mapping['select_alerts'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_audit_logs_success(self, mck_write):
        """Test collect_events Audit Log level metrics success."""
        self.helper.arg_mapping['select_audit_logs'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_write.call_count = 4

    @mock.patch.object(PMaxSplunk, 'log_collection_error')
    @mock.patch.object(PMaxSplunk, 'get_audit_log_record_details',
                       side_effect=UnisphereNotFoundError('not found'))
    def test_collect_events_audit_logs_exception(self, mck_get, mck_log):
        """Test collect_events Audit Log level metrics exception."""
        self.helper.arg_mapping['select_audit_logs'] = True
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_log.call_count = 2

    @mock.patch.object(PMaxSplunk, 'process_collection_duration')
    @mock.patch.object(UnisphereClient, 'close_session')
    def test_collect_events_finish(self, mck_close, mck_process):
        """Test collect_events finish processes."""
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
            mck_close.assert_called_once()
            mck_process.assert_called_once()

    # ------------------------------------------------------------------ #
    # Timestamp checkpoint tests                                          #
    # ------------------------------------------------------------------ #

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_first_run_no_checkpoint_proceeds(self, mck_write):
        """First run (no checkpoint) always collects — nothing to compare against."""
        self.helper.arg_mapping['select_array'] = True
        # No checkpoint set — get_check_point returns None by default
        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
        # Collection ran: write_event was called for the Array category
        mck_write.assert_called_once()

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_skips_when_timestamp_not_advanced(self, mck_write):
        """Run is skipped when the Unisphere timestamp equals the checkpoint.

        Simulates the case where the Splunk scheduler fires again before
        Unisphere has published a new 5-minute sample.
        """
        self.helper.arg_mapping['select_array'] = True
        # Pre-seed the checkpoint with the same timestamp the fake Unisphere
        # session will return (scd.TIMESTAMP from get_array_keys).
        ckpt_key = 'last_perf_ts_test_input_name_{a}'.format(
            a=self.data.U4P_POWERMAX_ID_A)
        self.helper.save_check_point(ckpt_key, self.data.TIMESTAMP)

        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
        # Collection must NOT have run — no events written
        mck_write.assert_not_called()

    @mock.patch.object(PMaxSplunk, 'write_event')
    def test_collect_events_proceeds_when_timestamp_advances(self, mck_write):
        """Run proceeds when Unisphere has a timestamp newer than the checkpoint."""
        self.helper.arg_mapping['select_array'] = True
        # Pre-seed the checkpoint with a timestamp 5 minutes *older* than
        # what the fake Unisphere session will return.
        ckpt_key = 'last_perf_ts_test_input_name_{a}'.format(
            a=self.data.U4P_POWERMAX_ID_A)
        self.helper.save_check_point(ckpt_key, self.data.TIMESTAMP - 300000)

        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)
        # Newer timestamp → collection ran
        mck_write.assert_called_once()

    @mock.patch.object(UnisphereClient, 'close_session')
    def test_collect_events_saves_checkpoint_after_success(self, _mck_close):
        """Checkpoint is updated with the current timestamp after a successful run."""
        ckpt_key = 'last_perf_ts_test_input_name_{a}'.format(
            a=self.data.U4P_POWERMAX_ID_A)
        # No prior checkpoint
        self.assertIsNone(self.helper.get_check_point(ckpt_key))

        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)

        saved = self.helper.get_check_point(ckpt_key)
        self.assertIsNotNone(saved)
        self.assertEqual(int(saved), self.data.TIMESTAMP)

    @mock.patch.object(UnisphereClient, 'close_session')
    def test_collect_events_skipped_run_does_not_update_checkpoint(
            self, _mck_close):
        """A skipped run must not overwrite the existing checkpoint value."""
        ckpt_key = 'last_perf_ts_test_input_name_{a}'.format(
            a=self.data.U4P_POWERMAX_ID_A)
        self.helper.save_check_point(ckpt_key, self.data.TIMESTAMP)

        with splunk_fakes.fake_unisphere_session():
            powermax_input_module.collect_events(
                helper=self.helper, ew=self.writer)

        # Checkpoint must still hold the original value, not be overwritten
        self.assertEqual(
            int(self.helper.get_check_point(ckpt_key)), self.data.TIMESTAMP)

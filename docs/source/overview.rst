Overview
========

About the PowerMax for Splunk Add-on
------------------------------------
The Splunk Technology Add-on for PowerMax allows a Splunk Enterprise
administrator to collect inventory, performance information, alert, and audit
log information from VMAX/PowerMax storage arrays. The TA communicates
directly with the Unisphere for PowerMax REST API. You can directly analyse
data or use it as a contextual data feed to correlate with other operational or
security data in Splunk Enterprise.

The TA can be downloaded from Splunk Base:

- `Dell EMC PowerMax Add-on for Splunk Enterprise`_

The TA source code is maintained on the public Dell GitHub repo:

- `Dell EMC PowerMax Add-on for Splunk Enterprise source`_


What's New in PowerMax for Splunk 8.0
--------------------------------------
- Removed PyU4V dependency; TA now communicates with the Unisphere REST API directly
- Migrated performance data collection to bulk Unisphere REST API; collection time reduced by ~80%
- Added SSL Verification as a first-class data input field
- Renamed ``iSCSI Target`` category to ``Endpoint`` to reflect updated Unisphere terminology
- Added ``IP Interface`` as a new metric category
- Updated bundled libraries to latest versions; minimum Python raised to 3.13

Contact
-------
For all issues or queries please contact
``powermax.splunk.support@dell.com``. When contacting please include the
following information:

- Detailed information about the problem you are having
- PowerMax for Splunk version
- Unisphere version
- Splunk Enterprise version
- Splunk Operating system version
- PowerMax for Splunk TA logs and splunkd logs if required

You can find out more support information including where to get logs in :doc:`support`.

Hours of Operation
------------------
Working Hours - Ireland (GMT+00:00):

+-----------+---------------+
| Monday    | 08:00 - 16:30 |
+-----------+---------------+
| Tuesday   | 08:00 - 16:30 |
+-----------+---------------+
| Wednesday | 08:00 - 16:30 |
+-----------+---------------+
| Thursday  | 08:00 - 16:30 |
+-----------+---------------+
| Friday    | 08:00 - 15:30 |
+-----------+---------------+
| Saturday  | Closed        |
+-----------+---------------+
| Sunday    | Closed        |
+-----------+---------------+

.. URL LINKS

.. _`Dell EMC PowerMax Add-on for Splunk Enterprise`: https://splunkbase.splunk.com/app/3416/
.. _`Dell EMC PowerMax Add-on for Splunk Enterprise source`: https://github.com/dell/powermax-splunk-addon

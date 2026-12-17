..  toctree::
    :maxdepth: 2
    :hidden:

    overview
    installation
    ssl_configuration
    configuration
    metrics
    support

Welcome to the official PowerMax for Splunk documentation!
==========================================================

Overview
--------
PowerMax for Splunk provides Splunk users with a Technology Add-on (TA) for
Splunk Enterprise.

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


Version Info
------------
+---------------------------------+----------------------------------------+
| **PowerMax for Splunk**         | 8.0.0                                  |
+---------------------------------+----------------------------------------+
| **Technology Add-On**           | 8.0.0                                  |
+---------------------------------+----------------------------------------+
| **Minimum Unisphere Version**   | 10.1.0                                 |
+---------------------------------+----------------------------------------+
| **Array Model**                 | VMAX-3, VMAX AFA, PowerMax             |
+---------------------------------+----------------------------------------+
| **Array uCode**                 | HyperMax OS, PowerMax OS               |
+---------------------------------+----------------------------------------+
| **Minimum Splunk Version**      | Splunk Enterprise 10.4                 |
+---------------------------------+----------------------------------------+
| **Platforms**                   | Linux, Windows                         |
+---------------------------------+----------------------------------------+
| **Python**                      | Splunk Native 3.13                     |
+---------------------------------+----------------------------------------+

.. note::
    For PowerMax 2500 and 8500 models, minimum operating environment of PowerMax OS 10 and Management Software Unisphere
    for PowerMax version 10. For older PowerMax models Unisphere 10 is required.

.. note::
    PowerMax for Splunk has been tested and verified only against Python 3.x.
    There is **no** support for Python 2.x, it reached end-of-life in
    January 2020.


Getting Started
---------------
:doc:`overview`
    About the TA, what's new, contact information, and hours of operation.

:doc:`installation`
    Supported versions, enabling performance metrics collection in Unisphere,
    configuring Unisphere user permissions for Splunk, SSL configuration, and
    installing the TA.

:doc:`ssl_configuration`
    Configuring Unisphere server certificates, trusting them on the Splunk
    server, the ``SSL Verification`` data input setting, and troubleshooting
    certificate errors.

:doc:`configuration`
    Configuring the PowerMax for Splunk TA for your environment.

:doc:`metrics`
    Detailed list of all Splunk supported Unisphere performance category
    metrics.

:doc:`support`
    How to get open issues or get support for PowerMax for Splunk.


Build your own Docs
-------------------
PowerMax for Splunk docs are included with the TA source code. To build them
locally:

.. code-block:: bash

   $ pip install sphinx
   $ pip install sphinx-rtd-theme
   $ cd {powermax_for_splunk}/docs
   $ make clean && make html

All of the necessary ``make`` files and Sphinx configuration files are included
with PowerMax for Splunk so you can build the docs after the required
dependencies have been installed.

Once the above commands have been run you will find newly generated html files
within the ``{powermax_for_splunk}/docs/build`` folder. Open ``index.html``
within a browser of your choosing to view the docs offline. Generating the docs
is not required, we have bundled the most up-to-date docs with PowerMax for
Splunk so you can still navigate to
``{powermax_for_splunk}/docs/build/index.html`` within your browser to view
PowerMax for Splunk docs offline.


Disclaimer
----------
PowerMax for Splunk 3.x is distributed under the Splunk EULA for Third-Party
Content. Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an **"as is" basis, without
warranties conditions of any kind**, either express or implied. See the
`License`_ for the specific language governing permissions and limitations under
the License.


.. URL LINKS

.. _`Dell EMC PowerMax Add-on for Splunk Enterprise`: https://splunkbase.splunk.com/app/3416/
.. _`Dell EMC PowerMax Add-on for Splunk Enterprise source`: https://github.com/dell/powermax-splunk-addon
.. _License: https://github.com/dell/powermax-splunk-addon/blob/master/LICENSE

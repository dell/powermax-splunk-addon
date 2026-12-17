Installation
============

Supported Versions
------------------
+---------------------------------+----------------------------------------+
| **PowerMax for Splunk**         | 8.0.0                                  |
+---------------------------------+----------------------------------------+
| **Technology Add-On**           | 8.0.0                                  |
+---------------------------------+----------------------------------------+
| **Minimum Unisphere Version**   | 10.1.0.0                               |
+---------------------------------+----------------------------------------+
| **Array Model**                 | VMAX-3, VMAX AFA, PowerMax             |
+---------------------------------+----------------------------------------+
| **Array uCode**                 | HyperMax OS, PowerMax OS               |
+---------------------------------+----------------------------------------+
| **Minimum Splunk Version**      | Splunk Enterprise 9.2                  |
+---------------------------------+----------------------------------------+
| **Platforms**                   | Linux, Windows                         |
+---------------------------------+----------------------------------------+
| **Python**                      | Splunk Native 3.7                      |
+---------------------------------+----------------------------------------+

.. note::
    For PowerMax 2500 and 8500 models, minimum operating environment of PowerMax OS 10 and Management Software Unisphere
    for PowerMax version 10. For older PowerMax models Unisphere 10 is required.

.. note::
    Unisphere 10.5 or later is recommended. Unisphere 10.1 to 10.4 are
    supported, but performance metric collection is limited to KPI metrics
    only on those versions because the bulk performance endpoints do not
    accept the ``metric_type`` filter before 10.5. The add-on logs a warning
    and continues when it detects one of these versions.


.. note::
    PowerMax for Splunk has been tested and verified only against Python 3.x.
    There is **no** support for Python 2.x, it reached end-of-life in
    January 2020.


Enable Unisphere Performance Metric Collection
----------------------------------------------
To enable Splunk to gather performance data on the array(s) in your
environment it is necessary to first enable performance metrics for the given
array(s) by registering the system to collect performance data. To register
your array(s) follow these steps:

1. Log in to Unisphere and navigate to ``Settings > Performance > System
Registrations``.

2. Beside ``All`` click the arrow to reveal the local arrays to that instance of
Unisphere.

3. For each array that you want to register for performance metrics check the
box under ``Diagnostic``.

.. image:: images/system_reg.png

5. Click ``Apply`` to apply the changes.

4. With the registration process complete after 30 minutes Unisphere will
start recording performance metrics which can be ingested into Splunk.

For more information on Unisphere for PowerMax performance registrations please
consult the official guide via the Unisphere UI in ``Help Options >
Online Help``.


Setup Unisphere User Account
----------------------------
It is highly recommended that before using PowerMax for Splunk to capture
data a Splunk specific user profile is created in Unisphere with the required
read-only roles.

1. Navigate to ``Settings > Users and Groups > Local Users``, click ``Create``
to create a new user.

.. image:: images/local-user-create.png

2. Set the ``Username`` and ``Password`` as standard, select the array you want
to collect data for in Splunk under the ``System`` heading.

3. Set the following roles only; ``Auditor``, ``Monitor``, and ``PerfMonitor``.
PowerMax for Splunk does not require any further roles.

.. image:: images/configure-user.png

4. Click ``OK`` to to create the user. It is now ready for use in Splunk data
input configuration.


SSL Configuration
-----------------
SSL certificate verification is enabled by default in the TA when adding
inputs. For this to succeed, Unisphere for PowerMax must serve a certificate
that the Splunk server trusts.

Each data input has an ``SSL Verification`` setting which accepts ``true``
(the default), ``false``, or the path to a CA bundle on the Splunk server.

.. seealso::
    :doc:`ssl_configuration` provides the complete procedure for generating
    and signing a Unisphere certificate, trusting it on the Splunk server,
    and troubleshooting certificate errors.

For a self-signed certificate, or as a quick check of what Unisphere is
serving, the certificate can be retrieved with ``openssl``:

.. code-block:: bash

    $ openssl s_client -showcerts -connect {unisphere_host}:8443 \
      </dev/null 2> /dev/null|openssl x509 -outform PEM > unisphere.pem

Where ``{unisphere_host}`` is the hostname or IP address of your Unisphere for
PowerMax server. By default Unisphere uses port ``8443`` so you will need to
change this if not using the default Unisphere port.

.. note::
    Extracting the server certificate this way is only appropriate for
    self-signed certificates. When Unisphere uses a CA-signed certificate you
    should trust the issuing CA instead, so that renewed certificates continue
    to validate. See :doc:`ssl_configuration`.


Installing the TA and App
-------------------------
The PowerMax for Splunk TA can be installed from the Unisphere UI in two ways:

1. Installed from local copies of the TA and App ``.spl`` files downloaded from
Splunk Base.

or...

2. Installed directly from the Splunk Enterprise UI via ``Find More Apps`` and
searching for ``PowerMax``. The TA and App will appear in the search,
simply click install for the add-on to install it in your Splunk environment.
You will need to restart to complete the installation process.

For the remainder of this section the process of installing from a local file
will be detailed.

1. Download the TA from Splunk Base.

- `Dell EMC PowerMax Add-on for Splunk Enterprise`_

2. From your Splunk home screen, click the cog icon beside ``Apps`` to navigate
to the Apps section.

.. image:: images/app-cog.png

3. Within the Apps section, click the button ``Install App from file`` in the
top right corner of the page.

4. Click ``Choose File``, select the PowerMax Add-on for Splunk, and click
``Upload``.

5. Once the upload is complete you will be prompted to restart Splunk to
complete the installation, click ``Restart now``. When Splunk restarts,
navigate back to the home screen and you will now see the PowerMax for Splunk
TA in your app list.

.. note::
    The process for adding arrays to the Splunk environment is detailed in the
    :doc:`configuration` section of this documentation.

.. URL LINKS

.. _`Dell EMC PowerMax Add-on for Splunk Enterprise`: https://splunkbase.splunk.com/app/3416/

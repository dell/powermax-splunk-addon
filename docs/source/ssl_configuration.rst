SSL Configuration
=================

PowerMax for Splunk communicates with Unisphere for PowerMax over HTTPS and
verifies the Unisphere server certificate by default. This section describes
how to configure certificates on the Unisphere server, how to trust those
certificates on the Splunk server, and how to control verification from the
data input configuration.

.. contents::
    :local:
    :depth: 2


Overview
--------
There are three parts to a working SSL configuration:

1. Unisphere for PowerMax presents a certificate that is signed by a
   Certificate Authority (CA) your organisation trusts.
2. The Splunk server trusts that CA, so the certificate can be validated.
3. The PowerMax data input is configured with the appropriate
   ``SSL Verification`` setting.

.. note::
    Complete the parts in order. Attempting to configure the Splunk server
    before Unisphere is serving a valid certificate is the most common cause
    of support requests.


The SSL Data Input Settings
---------------------------
Each PowerMax data input has two SSL fields in the data input configuration
form and in ``inputs.conf``:

**SSL Verification** (``u4v_ssl_verify``)

+-----------------------------+-------------------------------------------------+
| **Value**                   | **Behaviour**                                   |
+-----------------------------+-------------------------------------------------+
| ``true`` *(default)*        | Verify the Unisphere certificate. Uses the CA   |
|                             | bundle specified in *CA Certificate Path*, or   |
|                             | the trust store bundled with the TA if that     |
|                             | field is left blank.                            |
+-----------------------------+-------------------------------------------------+
| ``false``                   | Do not verify the Unisphere certificate.        |
+-----------------------------+-------------------------------------------------+

.. warning::
    Setting ``SSL Verification`` to ``false`` (Disabled) disables certificate
    validation and exposes the connection to man-in-the-middle attacks. It is
    intended only for short-lived connectivity testing in lab environments and
    is not supported for production use. Re-enable verification as soon as
    connectivity has been confirmed.

**CA Certificate Path** (``u4v_ssl_ca_bundle``)

An optional field that specifies the absolute path on the Splunk server to a
PEM file containing the CA certificate used to sign the Unisphere server
certificate. This field is only used when ``SSL Verification`` is enabled.

+----------------------------------+------------------------------------------+
| **Value**                        | **Behaviour**                            |
+----------------------------------+------------------------------------------+
| *(blank — default)*              | Use the Certifi CA bundle bundled with   |
|                                  | the TA.                                  |
+----------------------------------+------------------------------------------+
| ``/absolute/path/to/ca.pem``     | Verify the Unisphere certificate against |
|                                  | this specific CA bundle file.            |
+----------------------------------+------------------------------------------+

Specifying a CA bundle path is the recommended approach for self-signed or
internal CA certificates, as the bundled Certifi trust store is replaced
when the TA is upgraded but the CA bundle file at the specified path is not.

.. note::
    The ``SSL Verification`` and ``CA Certificate Path`` settings were
    introduced in v8.0.0. In v7.0.0 ``SSL Verification`` was a single field
    that accepted ``true``, ``false``, or a CA bundle path. In releases
    earlier than 7.0.0 there was no SSL setting.


Part 1 - Configure the Unisphere Server
---------------------------------------

Generate a Certificate Signing Request
``````````````````````````````````````
1. Log in to Unisphere and navigate to
   ``Settings > Security > Server Certificates``.

2. Select **Generate Certificate Signing Request (CSR)**. This is the
   Dell recommended approach.

3. Complete the CSR fields:

   - **Common Name** - the fully qualified domain name or IP address that
     Splunk will use to reach Unisphere. This must match the value entered
     in the data input configuration.
   - **Subject Alternative Names** - any additional IP addresses or DNS
     names used to reach the server.
   - **Organization**, **Organizational Unit**, **Location**, **State** and
     **Country**.

4. Click **Download CSR** and save the request file.

.. important::
    The **Common Name** or one of the **Subject Alternative Names** must
    match exactly what is configured as the Unisphere IP address or hostname
    in the Splunk data input. A certificate issued for a hostname will fail
    verification if the data input is configured with an IP address, and
    vice versa.

Sign the request
````````````````
5. Sign the CSR with your organisation's Root CA. This step is performed
   with your own PKI tooling and is outside the scope of this guide.

Upload the certificates
```````````````````````
6. Return to ``Settings > Security > Server Certificates`` and select
   **Upload Certificate**, then upload the following in order:

   a. The **Root CA certificate**.
   b. Any **Intermediate CA certificate(s)**. Skip this step if your PKI
      does not use intermediate CAs.
   c. The **CA Reply**, that is the signed certificate returned by your CA.

7. Restart the Dell Symmetrix Management Application Server so the new
   certificates are loaded. On Windows this is done from the Service
   Manager by restarting the SMAS service.

Verify from a browser
`````````````````````
8. Install the Root CA certificate in the browser trust store of the machine
   you are testing from:

   - Right-click ``RootCA.crt`` and select **Install Certificate**.
   - Set the Store Location to **Local Machine** and click **Next**.
   - Select **Place all certificates in the following store**, click
     **Browse**, choose **Trusted Root Certification Authorities**, then
     click **OK**.
   - Confirm the import succeeded.

9. Close and relaunch the browser, then navigate to Unisphere. The address
   bar should report that the connection is secure, with no certificate
   warning.

.. note::
    If a valid certificate cannot be configured on Unisphere, raise a
    support request with the Unisphere for PowerMax team before continuing.
    The Splunk server cannot be configured to trust a certificate that
    Unisphere is not correctly serving.


Part 2 - Configure the Splunk Server
------------------------------------

**Prerequisite:** Unisphere must be serving a valid certificate and the
browser check in Part 1 must succeed before starting this part.

Option A - Point the data input at a CA bundle
``````````````````````````````````````````````
This is the recommended option because it survives a TA upgrade.

1. Copy your Root CA certificate, and any intermediate CA certificates, to
   the Splunk server, for example
   ``/opt/splunk/etc/apps/TA-DellEMC_VMAX/local/unisphere_ca.pem``.

2. If you have more than one certificate in the chain, concatenate them into
   a single file:

.. code-block:: bash

    $ cat RootCA.crt IntermediateCA.crt > unisphere_ca.pem

3. Set **CA Certificate Path** on the data input to the full path of that
   file. Ensure **SSL Verification** is set to ``Enabled``.

Option B - Append to the trust store bundled with the TA
````````````````````````````````````````````````````````
1. Copy the Unisphere certificate and the Root CA certificate to the Splunk
   server.

2. Back up the bundled trust store before modifying it:

.. code-block:: bash

    $ cd /opt/splunk/etc/apps/TA-DellEMC_VMAX/bin/py_lib_dir/aob_py3/certifi/
    $ cp cacert.pem cacert.pem.bak

3. Append the certificates to the bundle:

.. code-block:: bash

    $ cat RootCA.crt >> cacert.pem
    $ cat unisphere.crt >> cacert.pem

4. Restart Splunk so the TA picks up the modified trust store.

.. warning::
    The bundled ``cacert.pem`` is replaced when the TA is upgraded, so these
    changes must be reapplied after every upgrade. Prefer Option A.


Troubleshooting
---------------

Confirm what certificate Unisphere is serving
`````````````````````````````````````````````
The following command prints the certificate chain presented by Unisphere,
which is the quickest way to confirm that Part 1 completed successfully:

.. code-block:: bash

    $ openssl s_client -showcerts -connect {unisphere_host}:8443 </dev/null

Where ``{unisphere_host}`` is the hostname or IP address of your Unisphere
server. Replace ``8443`` if you are not using the default Unisphere port.

To extract the server certificate to a ``.pem`` file:

.. code-block:: bash

    $ openssl s_client -showcerts -connect {unisphere_host}:8443 \
      </dev/null 2>/dev/null | openssl x509 -outform PEM > unisphere.pem

.. note::
    Extracting and trusting the server certificate directly works for
    self-signed certificates, but it is not the correct approach for
    CA-signed certificates. Trust the issuing CA instead, so that renewed
    server certificates continue to validate without reconfiguration.

Isolate an SSL problem from a connectivity problem
``````````````````````````````````````````````````
If you are unsure whether a failure is caused by certificate validation or
by network or credential problems, temporarily set **SSL Verification** to
``Disabled`` on the data input and restart the input. If collection then
succeeds, the problem is certificate related.

Check ``$SPLUNK_HOME/var/log/splunk/ta_dellemc_vmax_inputs.log`` for the
validation sequence:

.. code-block:: text

    Passed collection interval check.
    Passed Unisphere version check.
    Passed array model check.
    Passed performance registration check.
    Passed performance timestamp recency check: 1782742800000.
    Starting metrics collection run.

.. important::
    Remember to set **SSL Verification** back to ``Enabled`` and restore the
    **CA Certificate Path** once the cause has been identified.

Common errors
`````````````
+------------------------------------------+--------------------------------+
| **Error**                                | **Cause and resolution**       |
+------------------------------------------+--------------------------------+
| ``certificate verify failed: unable to   | The issuing CA is not trusted  |
| get local issuer certificate``           | by the Splunk server. Complete |
|                                          | Part 2.                        |
+------------------------------------------+--------------------------------+
| ``certificate verify failed: self        | Unisphere is serving a         |
| signed certificate``                     | self-signed certificate.       |
|                                          | Complete Part 1, or trust the  |
|                                          | certificate itself.            |
+------------------------------------------+--------------------------------+
| ``hostname '10.0.0.1' doesn't match``    | The certificate was issued for |
|                                          | a different name. Reissue with |
|                                          | the correct Common Name or     |
|                                          | Subject Alternative Name, or   |
|                                          | change the data input to use   |
|                                          | the name on the certificate.   |
+------------------------------------------+--------------------------------+
| ``certificate has expired``              | Renew the Unisphere server     |
|                                          | certificate.                   |
+------------------------------------------+--------------------------------+

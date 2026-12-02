import truststore

# Verify TLS against the operating system's trust store instead of certifi's bundle,
# so corporate TLS-inspection roots (e.g. Zscaler) trusted by the OS are honoured.
truststore.inject_into_ssl()

__version__ = "1.0.0"

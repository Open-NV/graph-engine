# Device and interface example

This synthetic example maps two interface rows to one Device node, two Interface nodes, and two HAS_INTERFACE relationships. Repetition of the device in the source response does not create duplicate nodes.

The GraphQL document is a proposed query shape. Validate its collection, fields, and pagination arguments against the intended Nautobot version before live use. The fixture is not a source-schema compatibility certificate.

The example retains missing records. Its query is a permission-limited projection and does not authorize deleting other devices or interfaces.

# Legacy notes (2021)

Notes kept from the first version of the order service. Some of this no longer applies.

## Totals in the first version

The first version stored totals as floats in euros and rounded them with Python's built-in round to
two decimals before saving. Reports that still read the old export compute totals the same way.

## Kafka in the first version

The first version wrote events to a topic called `orders` without a schema, and every consumer parsed
the payload differently.

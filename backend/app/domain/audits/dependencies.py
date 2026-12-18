def signature(shipment):
    return shipment.model_dump(
        mode="json",
        exclude={
            "version",
            "quote_version",
            "order_reference",
            "expected_days",
            "origin_address",
            "destination_address",
            "destination_country",
            "destination_postcode",
            "origin_country",
            "cargo_category",
        },
    )


def match_current(match, shipment):
    if match.shipment_signature is None:
        return match.shipment_version == shipment.version
    return match.shipment_signature == signature(shipment)

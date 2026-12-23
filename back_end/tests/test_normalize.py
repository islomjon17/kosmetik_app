from apps.pipeline.services.normalize import product_key


def test_product_key_stable_for_volume_spellings():
    a = product_key("CeraVe", "Hydrating Cleanser", "236 ml")
    b = product_key("cerave", "Hydrating Cleanser", "236ml")
    c = product_key("CeraVe", "Hydrating Cleanser", "236 мл")
    assert a == b == c

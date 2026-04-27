from mapping import infer_category
from models import SignalCategory


def test_infer_category_distinguishes_bit_and_word_addresses():
    assert infer_category({"address": "%IX0.0"}) == SignalCategory.DI
    assert infer_category({"address": "%IW0"}) == SignalCategory.AI
    assert infer_category({"address": "%QX0.0"}) == SignalCategory.DO
    assert infer_category({"address": "%QW0"}) == SignalCategory.AO

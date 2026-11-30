"""Cards in a language YGOPRODeck has no database for (Spanish, Japanese...) use the English one.

Resolving an ambiguous Spanish card asked the API for a Spanish database, got HTTP 400 and the
variant could not be added.
"""

import asyncio

from src.core.models import ApiCard, ApiCardImage, ApiCardSet
from src.services import ygo_api
from src.services.ygo_api import YugiohService, database_language


def card():
    return ApiCard(id=1, name='Dark City', type='Spell', frameType='spell', desc='x',
                   card_images=[ApiCardImage(id=1, image_url='u', image_url_small='s')],
                   card_sets=[ApiCardSet(set_name='Beyond the Brave', set_code='BETB-EN095', set_rarity='Common')])


def test_languages_with_their_own_database_keep_it():
    for language in ('en', 'de', 'fr', 'it', 'pt', 'DE'):
        assert database_language(language) == language.lower()


def test_languages_without_a_database_use_english():
    for language in ('es', 'ES', 'jp', 'kr', 'zh', '', None):
        assert database_language(language) == 'en'


def test_adding_a_spanish_variant_does_not_ask_the_api_for_a_spanish_database(monkeypatch):
    service = YugiohService()
    service._cards_cache['en'] = [card()]
    asked = []

    async def no_download(language='en'):
        asked.append(language)
        raise AssertionError('must not download')

    async def no_save(cards, language='en'):
        asked.append(('save', language))

    monkeypatch.setattr(service, 'fetch_card_database', no_download)
    monkeypatch.setattr(service, 'save_card_database', no_save)

    added = asyncio.run(service.add_card_variant(card_id=1, set_name='Beyond the Brave', set_code='BETB-SP095',
                                                 set_rarity='Common', language='es'))

    assert added is not None and added.set_code == 'BETB-SP095'
    assert asked == [('save', 'en')]


def test_a_spanish_lookup_finds_the_card_in_the_english_database():
    service = YugiohService()
    service._cards_cache['en'] = [card()]
    assert service.get_card(1, 'es').name == 'Dark City'

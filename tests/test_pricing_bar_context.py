"""The value bar draws inside its own container, whatever started the reload.

Two quick clicks on the view switch redraw the header while the second reload is still running;
the button that started it is gone by then, and the bar's loader failed with "The parent element
this slot belongs to has been deleted".
"""

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCENARIO = '''
import asyncio, gc
from nicegui import Client, ui
from src.core.models import Collection
from src.ui.components import pricing_bar

pricing_bar.account_root = lambda: 'unused'


async def scenario():
    client = Client(ui.page('/pricing-bar-test'), request=None)
    with client:
        container = ui.column()
        clicked = ui.column()
    slot = clicked.default_slot
    clicked.delete()
    del clicked
    gc.collect()
    with slot:  # the context a handler keeps after its element was redrawn
        pricing_bar.render_pricing_bar(container, Collection(name='c'), 'yugioh', None)
    assert any(isinstance(child, ui.timer) for child in container.descendants())

asyncio.run(scenario())
print('BAR DRAWN')
'''


def test_the_bar_is_drawn_even_when_the_button_that_asked_for_it_is_gone():
    # Own process: other test files replace nicegui with a mock for the whole run.
    done = subprocess.run([sys.executable, '-c', SCENARIO], cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert 'BAR DRAWN' in done.stdout, done.stderr[-2000:]

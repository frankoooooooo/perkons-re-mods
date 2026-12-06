"""voice-zvargulis: circuit-modelled hi-hats, 808 / 909 / CR-78 (M7). An extra voice-map
engine (the engine page column of its slot), on the platform's voice map."""
import os

from perkons.patch import PatchError

TARGET = 'v1.3.0'
SUMMARY = 'voice-zvargulis hi-hat voice for voice-map: 808 / 909 / CR-78 metal'

MOD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(MOD, 'src', 'm7')


def slot(arg):
    if not arg:
        return None
    try:
        return int(arg)
    except ValueError:
        raise PatchError(f'voice-zvargulis: slot must be a number, not {arg!r}') from None


def apply(p, arg=None):
    """arg: the voice slot (engine number, 5-16) it's installed in; none: the next free one."""
    vm = p.shared.setdefault('voice_map', {'engines': {}})
    if 'zvargulis' in vm['engines']:
        raise PatchError('voice-map engine name zvargulis already taken')
    vm['engines']['zvargulis'] = {'sources': [os.path.join(SRC, 'zvargulis.c')], 'include_dirs': [SRC],
                                  'build': 'pk_zv_build', 'slot': slot(arg)}

    def needs_voice_map():
        if not p.shared['voice_map'].get('m7'):
            raise PatchError('voice-zvargulis is a voice-map engine: build it together with voice_map')
    p.on_finish(needs_voice_map)

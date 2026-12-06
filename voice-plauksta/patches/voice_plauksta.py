"""voice-plauksta: hand drums: 808 conga, modal membrane, tabla (M7). An extra voice-map
engine (the engine page column of its slot), on the platform's voice map."""
import os

from perkons.patch import PatchError

TARGET = 'v1.3.0'
SUMMARY = 'voice-plauksta hand-drum voice for voice-map: 808 conga / membrane / tabla'

MOD = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(MOD, 'src', 'm7')


def slot(arg):
    if not arg:
        return None
    try:
        return int(arg)
    except ValueError:
        raise PatchError(f'voice-plauksta: slot must be a number, not {arg!r}') from None


def apply(p, arg=None):
    """arg: the voice slot (engine number, 5-16) it's installed in; none: the next free one."""
    vm = p.shared.setdefault('voice_map', {'engines': {}})
    if 'plauksta' in vm['engines']:
        raise PatchError('voice-map engine name plauksta already taken')
    vm['engines']['plauksta'] = {'sources': [os.path.join(SRC, 'plauksta.c')], 'include_dirs': [SRC],
                                 'build': 'pk_pl_build', 'slot': slot(arg)}

    def needs_voice_map():
        if not p.shared['voice_map'].get('m7'):
            raise PatchError('voice-plauksta is a voice-map engine: build it together with voice_map')
    p.on_finish(needs_voice_map)

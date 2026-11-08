"""Client command language and offline scenario planning. No vehicle I/O."""
from dataclasses import dataclass, asdict
import re


@dataclass(frozen=True)
class Action:
    feature: str
    value: int | bool | None


ALIASES = {'ЗИМА': 'W24', 'ЛЕТО': 'C22', 'СТОП': 'OFF', 'СТАТУС': 'S',
           'ОТКЛ': 'DIS', 'ВКЛ': 'ENA', 'УДАЛИТЬ': 'DEL',
           'W': 'W24', 'C': 'C22'}


def temperature(text):
    text = text.replace(',', '.')
    if not re.fullmatch(r'\d{2}(?:\.[05])?', text):
        raise ValueError('Temperature syntax: 24 or 22.5')
    value = int(float(text) * 2)
    # Saved MCU parser range; live firmware/UI endpoints still need validation.
    if not 35 <= value <= 65:
        raise ValueError('Decoded MCU range is 17.5..32.5 C, in steps of 0.5')
    return value


def parse(text):
    if not isinstance(text, str) or len(text) > 80:
        raise ValueError('Command too long')
    if any(ord(c) < 32 for c in text):
        raise ValueError('Use spaces, not control characters')
    text = ' '.join(text.strip().upper().replace(',', '.').split(' '))
    text = ' '.join(part for part in text.split(' ') if part)
    text = ALIASES.get(text, text)
    if text == 'S':
        return text, [Action('status', None)]
    if text in ('FLASH', 'FIND'):
        return text, [Action('vehicle.flash' if text == 'FLASH' else 'vehicle.find', True)]
    if text == 'CP':
        return 'CP', [Action('charge_port.open', True)]
    if text == 'TEST':
        return text, [Action('research.comfort_test', None)]
    if text == 'OFF':
        return text, [Action('session.stop', None)]
    if text in ('DIS', 'ENA', 'DEL'):
        return text, [Action({'DIS': 'agent.disable', 'ENA': 'agent.enable',
                              'DEL': 'agent.uninstall'}[text], None)]
    if re.fullmatch(r'[WC]\d{2}(?:\.[05])?', text):
        t = temperature(text[1:])
        text = text[0] + str(t // 2) + ('.5' if t % 2 else '')
        if text[0] == 'W':
            return text, [Action('climate.target_half_c', t), Action('front_seats.heat', 2),
                          Action('front.defrost', True), Action('rear_window.heat', True),
                          Action('mirrors.heat', True)]
        return text, [Action('climate.target_half_c', t), Action('front_seats.vent', 2)]
    actions = []
    for token in text.split(' '):
        if token.startswith('AC'):
            actions.append(Action('climate.target_half_c', temperature(token[2:])))
        elif re.fullmatch(r'[HV][0-3]', token):
            actions.append(Action('front_seats.' + ('heat' if token[0] == 'H' else 'vent'), int(token[1])))
        elif token in ('DF0','RR0'):
            actions.append(Action('front.defrost' if token=='DF0' else 'rear_window.heat', False))
        elif token in ('DF', 'RR', 'MR'):
            actions.append(Action({'DF': 'front.defrost', 'RR': 'rear_window.heat',
                                   'MR': 'mirrors.heat'}[token], True))
        else:
            raise ValueError(f'Unknown command token: {token!r}')
    features = [a.feature for a in actions]
    if len(features) != len(set(features)):
        raise ValueError('Duplicate feature')
    if 'front_seats.heat' in features and 'front_seats.vent' in features:
        raise ValueError('Heating and ventilation cannot be combined in one request')
    order = ['climate.target_half_c', 'front_seats.heat', 'front_seats.vent',
             'front.defrost', 'rear_window.heat', 'mirrors.heat']
    actions.sort(key=lambda a: order.index(a.feature))
    tokens = []
    for a in actions:
        if a.feature == 'climate.target_half_c':
            tokens.append('AC' + str(a.value // 2) + ('.5' if a.value % 2 else ''))
        elif a.feature.startswith('front_seats.'):
            tokens.append(('H' if a.feature.endswith('heat') else 'V') + str(a.value))
        else:
            tokens.append('DF0' if a.feature == 'front.defrost' and a.value is False else 'RR0' if a.feature == 'rear_window.heat' and a.value is False else {'front.defrost': 'DF', 'rear_window.heat': 'RR', 'mirrors.heat': 'MR'}[a.feature])
    return ' '.join(tokens), actions


def plan(text, verified_features=()):
    command, actions = parse(text)
    missing = [a.feature for a in actions if a.feature not in verified_features]
    return {'command': command, 'actions': [asdict(a) for a in actions],
            'missing_capabilities': missing, 'preflight_passes': not missing,
            'executable': False, 'reason': 'No vehicle executor in this reference implementation',
            'failure_policy': 'Check all capabilities before first action; no silent partial scenario',
            'stop_policy': 'Stop only session-owned functions; local user takeover ends ownership; '
                           'OFF is not ignition-off and not an unconditional emergency stop'}

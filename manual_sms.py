"""Plain SMS admission policy. Sender allowlist is NOT cryptographic identity.

No modem or actuator access. No claim of replay protection for manually typed
commands: ordinary SMS has no authenticated sequence/expiry.
"""
import re
from commands import plan


def normalize_sender(value):
    if not isinstance(value, str) or len(value) > 32:
        raise ValueError('Invalid sender')
    # Accept +international or bare international digits only. Do not guess
    # national prefixes (8/0), suffix-match, or accept alphanumeric sender IDs.
    if value.startswith('+'):
        value = value[1:]
    if not re.fullmatch(r'[1-9][0-9]{7,14}', value):
        raise ValueError('International sender number required')
    return '+' + value


def admit(sender, text, owner_phone, verified_features=(), *, disabled=False):
    if normalize_sender(sender) != normalize_sender(owner_phone):
        raise ValueError('Sender not allowed')
    result = plan(text, verified_features)
    if disabled and result['command'] not in ('S', 'OFF', 'ENA', 'DEL', 'DIS'):
        raise ValueError('Agent disabled; allowed commands: S OFF ENA DEL DIS')
    result.update(transport='plain_sms', authentication='sender_allowlist_only',
                  cryptographic_authentication=False, replay_protected=False)
    return result

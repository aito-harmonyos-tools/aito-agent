"""Build-time string masking. Raises static-analysis cost; NOT encryption/DRM.

No executable packing, debugger checks, fake vehicle frames or altered commands.
Masked data is decoded once before main starts callbacks. Runtime memory and
RPC traffic remain inspectable by the device owner.
"""
import ast
import re
import secrets

TOKENS = re.compile(r'(?m:^[ \t]*#[^\n]*(?:\\\n[^\n]*)*)|/\*[\s\S]*?\*/|//[^\n]*|\'(?:\\.|[^\'\\])*\'|"(?:\\.|[^"\\])*"')


def protect_source(source, name):
    arrays = []
    operations = []
    def replace(match):
        literal = match.group()
        if not literal.startswith('"'):
            return literal
        # Current native sources use ordinary ASCII C string literals only.
        raw = ast.literal_eval(literal).encode('ascii') + b'\0'
        pad = secrets.token_bytes(len(raw))
        cipher = bytes(a ^ b for a, b in zip(raw, pad))
        index = len(operations)
        symbol = f'aito_{name}_s_{index}'
        values = lambda data: ','.join(str(x) for x in data)
        arrays.append(f'static unsigned char {symbol}[]={{'+values(cipher)+'};')
        arrays.append(f'static volatile const unsigned char aito_{name}_k_{index}[]={{'+values(pad)+'};')
        operations.append(f'for(unsigned j=0;j<{len(raw)};j++){symbol}[j]^=aito_{name}_k_{index}[j];')
        return f'((const char *){symbol})'
    transformed = TOKENS.sub(replace, source)
    prefix = '\n'.join(arrays)
    prefix += f'\n__attribute__((noinline)) void aito_literals_init_{name}(void){{\n'+'\n'.join(operations)+'\n}\n'
    return prefix + transformed


def protected_owner_header(owner):
    source = 'static const char *aito_owner_value(void){return '+repr(owner).replace("'",'"')+';}\n#define OWNER_NUMBER aito_owner_value()\n'
    return protect_source(source, 'owner')

"""Offline experimental current parser, wire and result tests."""
import ctypes
from test_locator import LocatorTests
from test_native import Command,Result
class CurrentTests(LocatorTests):
 def test_current_contract(self):
  lib=self.lib
  lib.parse_command.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.POINTER(Command)]
  lib.current_frame.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int]
  for n in range(6,33):
   for text in (f'I{n}',f'i {n}'):
    b=text.encode();c=Command();self.assertEqual(lib.parse_command(b,len(b),ctypes.byref(c)),0);self.assertEqual(c.heat,n)
   out=ctypes.create_string_buffer(13);self.assertEqual(lib.current_frame(out,13,n),13)
   self.assertEqual(out.raw,bytes([0,9,144,4,49,7,0,0,0,0,20,1,n]))
  for text in (b'I0',b'I5',b'I33',b'I256',b'I-1',b'I16.5',b'I16 AC24',b'AC24 I16',b'I'):
   c=Command();self.assertEqual(lib.parse_command(text,len(text),ctypes.byref(c)),-1)
  r=Result(102,1000,1000,20,1,0)
  check=lambda:lib.locator_result(ctypes.byref(r),100,1000,20)
  self.assertEqual(check(),1)
  r.flag=0;self.assertEqual(check(),-1)
  r.flag=1;r.reason=4096;self.assertEqual(check(),-1)
  r.reason=0;r.received_at=99;self.assertEqual(check(),0)
  r.received_at=102;r.subtype=19;self.assertEqual(check(),0)

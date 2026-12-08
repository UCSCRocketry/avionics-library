"""Winbond W25N04KV Rev C sections 3.1/3.2 and 10.1 pinout regression."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import kicad_lib_merge as merge

CLI = os.environ.get('KICAD_CLI') or shutil.which('kicad-cli')


def symbol():
    return merge.split_tops((ROOT / 'Avionics_Symbols.kicad_sym').read_text())[0]['W25N04KVZEIR']


def pins(block):
    for match in re.finditer(r'\(pin\s', block):
        yield block[match.start():merge._expr_end(block, match.start())]


class W25N04KVTests(unittest.TestCase):
    def test_manufacturer_pinout_and_quad_spi_types(self):
        expected = {'1': '~{CS}', '2': 'DO/IO_{1}', '3': '~{WP}/IO_{2}',
                    '4': 'GND', '5': 'DI/IO_{0}', '6': 'CLK',
                    '7': '~{HOLD}/IO_{3}', '8': 'VCC', '9': 'EP'}
        self.assertEqual(dict(merge.pins(symbol())), expected)
        types = {re.search(r'\(number "([^"]+)"', pin).group(1):
                 pin.split()[1] for pin in pins(symbol())}
        for number in ('2', '3', '5', '7'):
            self.assertEqual(types[number], 'bidirectional')
        for number in ('1', '6'):
            self.assertEqual(types[number], 'input')
        self.assertEqual(types['9'], 'passive')

    @unittest.skipUnless(CLI, 'set KICAD_CLI to check physical nets with KiCad')
    def test_exposed_pad_remains_independent_on_export(self):
        block = symbol()
        uid = lambda: str(uuid.uuid4())
        root_id = uid()
        labels, seen, expected = [], set(), {}
        for pin in pins(block):
            name = re.search(r'\(name "([^"]+)"', pin).group(1)
            number = re.search(r'\(number "([^"]+)"', pin).group(1)
            at = re.search(r'\(at ([^)]*)', pin).group(1).split()
            x, y = 100 + float(at[0]), 100 - float(at[1])
            net = {'VOUT': 'LOAD_RAIL', 'GND': 'LOCAL_RETURN'}.get(name, 'LM_' + re.sub(r'[^A-Za-z0-9_]', '', name))
            expected[number] = '/' + net
            if (x, y) not in seen:
                seen.add((x, y))
                labels.append(f'(label "{net}" (at {x:g} {y:g} 0) '
                              f'(effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid()}"))')
        cache = block.replace('(symbol "W25N04KVZEIR"', '(symbol "Test:W25N04KVZEIR"', 1)
        instance = f'''(symbol (lib_id "Test:W25N04KVZEIR") (at 100 100 0) (unit 1)
          (in_bom yes) (on_board yes) (uuid "{uid()}")
          (property "Reference" "U1" (at 100 80 0) (effects (font (size 1.27 1.27))))
          (property "Value" "W25N04KVZEIR" (at 100 85 0) (effects (font (size 1.27 1.27))))
          (instances (project "fixture" (path "/{root_id}" (reference "U1") (unit 1)))))'''
        with tempfile.TemporaryDirectory() as folder:
            source, output = Path(folder) / 'fixture.kicad_sch', Path(folder) / 'fixture.xml'
            source.write_text(f'(kicad_sch (version 20260306) (generator "eeschema") '
                              f'(uuid "{root_id}") (paper "A4") (lib_symbols {cache})'
                              + instance + ''.join(labels) + ')')
            subprocess.run([CLI, 'sch', 'export', 'netlist', '--format', 'kicadxml',
                            '-o', str(output), str(source)], check=True, capture_output=True)
            actual = {node.get('pin'): net.get('name')
                      for net in ET.parse(output).findall('.//nets/net')
                      for node in net.findall('node') if node.get('ref') == 'U1'}
        self.assertEqual(actual, expected)
        self.assertNotEqual(actual['9'], actual['4'])
        self.assertNotEqual(actual['9'], actual['8'])

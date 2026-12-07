"""Manufacturer-backed pinout and KiCad netlist regression for the 2 W E22.

Source: https://www.cdebyte.com/pdf-down.aspx?id=3667, section 3.
Pad 10 is VCC on the M33S, unlike GND on the smaller M22S.
"""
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
    return merge.split_tops((ROOT / 'Avionics_Symbols.kicad_sym').read_text())[0]['E22-400M33S']


def pins(block):
    for match in re.finditer(r'\(pin\s', block):
        yield block[match.start():merge._expr_end(block, match.start())]


class E22M33STests(unittest.TestCase):
    def test_manufacturer_pinout(self):
        expected = {str(n): 'GND' for n in (1, 2, 3, 4, 5, 11, 12, 20, 22)}
        expected.update({'6': 'RXEN', '7': 'TXEN', '8': 'DIO2',
                         '9': 'VCC', '10': 'VCC', '13': 'DIO1', '14': 'BUSY',
                         '15': 'NRST', '16': 'MISO', '17': 'MOSI', '18': 'SCK',
                         '19': 'NSS', '21': 'ANT'})
        found = merge.pins(symbol())
        self.assertEqual(len(found), 22)
        self.assertEqual(dict(found), expected)

    @unittest.skipUnless(CLI, 'set KICAD_CLI to check physical nets with KiCad')
    def test_supply_and_ground_stacks_survive_export(self):
        block = symbol()
        uid = lambda: str(uuid.uuid4())
        root_id = uid()
        labels, seen, expected = [], set(), {}
        for pin in pins(block):
            name = re.search(r'\(name "([^"]+)"', pin).group(1)
            number = re.search(r'\(number "([^"]+)"', pin).group(1)
            at = re.search(r'\(at ([^)]*)', pin).group(1).split()
            x, y = 100 + float(at[0]), 100 - float(at[1])
            net = {'VCC': 'RADIO_SUPPLY', 'GND': 'RADIO_RETURN'}.get(name, 'RADIO_' + name)
            expected[number] = '/' + net
            if (x, y) not in seen:
                seen.add((x, y))
                labels.append(f'(label "{net}" (at {x:g} {y:g} 0) '
                              f'(effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid()}"))')
        cache = block.replace('(symbol "E22-400M33S"', '(symbol "Test:E22-400M33S"', 1)
        instance = f'''(symbol (lib_id "Test:E22-400M33S") (at 100 100 0) (unit 1)
          (in_bom yes) (on_board yes) (uuid "{uid()}")
          (property "Reference" "U1" (at 100 80 0) (effects (font (size 1.27 1.27))))
          (property "Value" "E22-400M33S" (at 100 85 0) (effects (font (size 1.27 1.27))))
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
        self.assertEqual(actual['9'], '/RADIO_SUPPLY')
        self.assertEqual(actual['10'], '/RADIO_SUPPLY')
        self.assertEqual(actual['1'], '/RADIO_RETURN')

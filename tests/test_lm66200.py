"""TI LM66200 datasheet Table 5-1 and physical-net regression.
Source: https://www.ti.com/lit/ds/symlink/lm66200.pdf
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
    return merge.split_tops((ROOT / 'Avionics_Symbols.kicad_sym').read_text())[0]['LM66200DRLR']


def pins(block):
    for match in re.finditer(r'\(pin\s', block):
        yield block[match.start():merge._expr_end(block, match.start())]


class LM66200Tests(unittest.TestCase):
    def test_manufacturer_pinout(self):
        expected = {'1': 'GND', '2': 'VOUT', '3': 'VIN1', '4': '~{ON}',
                    '5': 'GND', '6': 'VIN2', '7': 'VOUT', '8': 'ST'}
        found = merge.pins(symbol())
        self.assertEqual(len(found), 8)
        self.assertEqual(dict(found), expected)
        types = {re.search(r'\(number "([^\"]+)"', pin).group(1):
                 pin.split()[1] for pin in pins(symbol())}
        self.assertEqual(types['8'], 'open_collector')
        self.assertEqual(types['4'], 'input')
        self.assertEqual(types['2'], 'power_out')
        self.assertEqual(types['3'], 'power_in')
        self.assertEqual(types['6'], 'power_in')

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
            net = {'VOUT': 'LOAD_RAIL', 'GND': 'LOCAL_RETURN'}.get(name, 'LM_' + re.sub(r'[^A-Za-z0-9_]', '', name))
            expected[number] = '/' + net
            if (x, y) not in seen:
                seen.add((x, y))
                labels.append(f'(label "{net}" (at {x:g} {y:g} 0) '
                              f'(effects (font (size 1.27 1.27)) (justify left bottom)) (uuid "{uid()}"))')
        cache = block.replace('(symbol "LM66200DRLR"', '(symbol "Test:LM66200DRLR"', 1)
        instance = f'''(symbol (lib_id "Test:LM66200DRLR") (at 100 100 0) (unit 1)
          (in_bom yes) (on_board yes) (uuid "{uid()}")
          (property "Reference" "U1" (at 100 80 0) (effects (font (size 1.27 1.27))))
          (property "Value" "LM66200DRLR" (at 100 85 0) (effects (font (size 1.27 1.27))))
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
        self.assertEqual(actual['2'], '/LOAD_RAIL')
        self.assertEqual(actual['7'], '/LOAD_RAIL')
        self.assertEqual(actual['1'], '/LOCAL_RETURN')
        self.assertEqual(actual['5'], '/LOCAL_RETURN')
        self.assertNotEqual(actual['3'], actual['6'])
